"""Run directories, diagnostics and like-for-like benchmark comparisons."""

from __future__ import annotations

import hashlib
import json
import platform
import re
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Context, Decimal, localcontext
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path
from uuid import uuid4

import duckdb
import httpx

from financial_evidence_engine.analyst import Budget, Model, run_agent
from financial_evidence_engine.benchmark import ROOT, Case, Truth, load_cases, prepare
from financial_evidence_engine.evidence import AnalysisError, evidence_bytes, read_json, write_json
from financial_evidence_engine.rewards import Reward, score
from financial_evidence_engine.traces import append_record, digest, seal

CODE_HASH_POLICY = "fee-package-python-v2"
LEGACY_CODE_HASH_POLICY = "legacy-cwd-v1"


def code_fingerprint() -> str:
    """Hash the engine's flat Python package. External providers are separate run inputs."""
    sources = {
        item.name: hashlib.sha256(item.read_bytes()).hexdigest()
        for item in files("financial_evidence_engine").iterdir()
        if item.name.endswith(".py") and item.is_file()
    }
    if not {"__init__.py", "evaluation.py"} <= sources.keys():
        raise AnalysisError("Python sources missing for experiment fingerprint")
    return digest({"policy": CODE_HASH_POLICY, "sources": sources})


def code_identity() -> dict[str, str]:
    return {"code_hash": code_fingerprint(), "code_hash_policy": CODE_HASH_POLICY}


def benchmark_inputs(cases: list[Case], truths: dict[str, Truth]) -> dict:
    """Bind the selection, reference file and source observations to the run."""
    return {
        "dataset_hash": digest(
            {
                "cases": [c.identity() for c in cases],
                "anchors": hashlib.sha256((ROOT / "anchors-v1.json").read_bytes()).hexdigest(),
            }
        ),
        "source_ids": sorted({key for truth in truths.values() for key in truth.sources}),
    }


def _runtime(model: Model) -> dict:
    from financial_evidence_engine.transformer import Transformer

    info = {
        "python": platform.python_version(),
        "duckdb": duckdb.__version__,
        "httpx": httpx.__version__,
        "platform": platform.system(),
    }
    if isinstance(model, Transformer):
        info["transformer"] = {
            "checkpoint": model.identity,
            "max_length": model.max_length,
            "decoding": "greedy",
            "device": "cpu",
            "dtype": "float32",
            **{k: version(k) for k in ("torch", "transformers", "tokenizers", "safetensors")},
        }
    return info


def _rate(count: int, total: int) -> float | None:
    return round(count / total, 6) if total else None


def summarize(results: list[dict]) -> dict:
    n = len(results)
    if not n:
        raise AnalysisError("Cannot summarize an empty experiment")
    elapsed = sorted(r["elapsed_ms"] for r in results)
    abstentions = [r for r in results if r["expected_termination"] != "completed"]
    answered = [r for r in results if r["expected_termination"] == "completed"]
    measured = [r["usage"] for r in results if r["usage"]]
    with localcontext(Context(prec=34)):
        mean = sum(Decimal(r["reward"]) for r in results) / n
    attribution = {}
    if all("scope_guard" in r for r in results):
        guarded = [r for r in results if r["scope_guard"] is True]
        attribution = {
            "guard_refusals": len(guarded),
            "verified_guard_refusals": sum(r["verified"] for r in guarded),
            "unattributed_refusals": sum(
                r["termination"] == "abstained_unsupported" and r["scope_guard"] is None
                for r in results
            ),
        }
    return {
        "cases": n,
        "verified": sum(r["verified"] for r in results),
        "pass_rate": _rate(sum(r["verified"] for r in results), n),
        "answer_pass_rate": _rate(sum(r["verified"] for r in answered), len(answered)),
        "abstention_pass_rate": _rate(sum(r["verified"] for r in abstentions), len(abstentions)),
        "tool_calls": sum(r["tool_calls"] for r in results),
        "successful_calls": sum(r["successful_calls"] for r in results),
        "expected_unavailable_calls": sum(r["expected_unavailable_calls"] for r in results),
        "tool_policy_rate": _rate(sum(r["signals"]["tool_policy"] for r in results), n),
        "execution_failures": sum(r["status"] == "failure" for r in results),
        **attribution,
        "mean_reward": str(mean),
        "latency_ms": {
            "median": (elapsed[(n - 1) // 2] + elapsed[n // 2]) / 2,
            "p95": elapsed[(95 * n + 99) // 100 - 1],
        },
        "token_measurements": len(measured),
        "tokens": {
            k: sum(usage.get(k, 0) for usage in measured)
            for k in sorted({k for usage in measured for k in usage})
        }
        or None,
        "signal_pass_counts": {
            k: sum(r["signals"][k] for r in results) for k in results[0]["signals"]
        },
    }


DEFAULT_BUDGET = Budget()
DEFAULT_REWARD = Reward()


def evaluate(
    db_path: Path,
    runs: Path,
    model: Model,
    *,
    dataset: str = "annual-v1",
    split: str | None = None,
    ids: list[str] | None = None,
    budget: Budget = DEFAULT_BUDGET,
    reward: Reward = DEFAULT_REWARD,
) -> dict:
    budget.validate()
    cases = load_cases(dataset, split, ids)
    truths = prepare(db_path, cases)
    run_id = uuid4().hex
    directory = runs / run_id
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    start = datetime.now(UTC).isoformat()
    metadata = {
        "version": 1,
        "id": run_id,
        "started_at": start,
        "dataset": dataset,
        **benchmark_inputs(cases, truths),
        "split": split or ("selected" if ids is not None else "all"),
        **code_identity(),
        "runtime": _runtime(model),
        "budget": asdict(budget),
        "reward": asdict(reward),
    }
    results = []
    for case in cases:
        output, trace = run_agent(
            case.question, db_path, as_of=case.as_of, model=model, budget=budget
        )
        append_record(directory / "traces.jsonl", trace)
        truth = truths[case.id]
        checks = score(trace, truth, db_path, reward)
        events = [e for e in trace["events"] if e["kind"] == "tool"]
        unavailable = sum(
            e["result"].get("error", {}).get("category") == "unavailable" for e in events
        )
        results.append(
            {
                "id": case.id,
                "split": case.split,
                "question": case.question,
                "as_of": case.as_of,
                "run_id": trace["run_id"],
                "trace_sha256": trace["sha256"],
                "elapsed_ms": output["elapsed_ms"],
                "usage": output["usage"],
                "answer": output.get("answer"),
                "status": output["status"],
                "termination": output["termination_reason"],
                "scope_guard": output.get("scope_guard"),
                "expected_termination": truth.termination,
                "successful_calls": sum(e["result"]["ok"] for e in events),
                "expected_unavailable_calls": unavailable
                if checks["signals"]["tool_policy"]
                else 0,
                **checks,
            }
        )
    report = seal(
        {
            **metadata,
            "provider": trace["provider"],
            "kind": trace["kind"],
            "completed_at": datetime.now(UTC).isoformat(),
            "summary": summarize(results),
            "results": results,
        }
    )
    write_json(directory / "report.json", report)
    return report


def load_report(path: Path) -> dict:
    if path.is_dir():
        path = path / "report.json"
    try:
        raw = evidence_bytes(path, 4 * 1024 * 1024)
        read_json(raw)  # Reject duplicate fields before reconstructing numeric measurement types.
        data = json.loads(raw)
        if (
            data.get("version") != 1
            or digest({k: v for k, v in data.items() if k != "sha256"}) != data["sha256"]
        ):
            raise ValueError
        if "code_hash_policy" in data:
            if data["code_hash_policy"] != CODE_HASH_POLICY:
                raise AnalysisError("Unsupported experiment fingerprint policy")
            if not re.fullmatch("[a-f0-9]{64}", data["code_hash"]):
                raise ValueError
        if summarize(data["results"]) != data["summary"]:
            raise ValueError
        return data
    except (KeyError, ValueError, TypeError, AttributeError, ArithmeticError) as exc:
        raise AnalysisError("Invalid experiment report or integrity mismatch") from exc


def compare_reports(left: dict, right: dict) -> dict:
    if (
        left["dataset_hash"] != right["dataset_hash"]
        or left["source_ids"] != right["source_ids"]
        or [r["id"] for r in left["results"]] != [r["id"] for r in right["results"]]
    ):
        raise AnalysisError("Compare experiments with the same cases and source observations")
    rows = []
    for a, b in zip(left["results"], right["results"], strict=True):
        rows.append(
            {
                "id": a["id"],
                "before": a["verified"],
                "after": b["verified"],
                "delta_ms": b["elapsed_ms"] - a["elapsed_ms"],
            }
        )
    policies = {
        "before": left.get("code_hash_policy", LEGACY_CODE_HASH_POLICY),
        "after": right.get("code_hash_policy", LEGACY_CODE_HASH_POLICY),
    }
    changes = [
        k
        for k in ("provider", "kind", "budget", "reward", "code_hash", "runtime")
        if left[k] != right[k]
    ]
    if policies["before"] != policies["after"]:
        changes.append("code_hash_policy")
    return {
        "from": left["id"],
        "to": right["id"],
        "dataset": left["dataset"],
        "before": left["summary"],
        "after": right["summary"],
        "direction": "after minus before",
        "pass_rate_delta": round(right["summary"]["pass_rate"] - left["summary"]["pass_rate"], 6),
        "code_hash_policies": policies,
        "changed_settings": changes,
        "improvements": [r["id"] for r in rows if not r["before"] and r["after"]],
        "regressions": [r["id"] for r in rows if r["before"] and not r["after"]],
        "cases": rows,
    }
