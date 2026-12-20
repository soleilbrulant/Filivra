"""Replay-filtered structured supervision. Splits are pinned before observing success."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from financial_evidence_engine.benchmark import ROOT, Case, Truth, load_cases, prepare
from financial_evidence_engine.evaluation import benchmark_inputs, load_report
from financial_evidence_engine.evidence import AnalysisError, read_json, write_json
from financial_evidence_engine.planning import INSTRUCTIONS, Plan
from financial_evidence_engine.rewards import score
from financial_evidence_engine.traces import canonical, digest, read_records, seal

PARTITIONS = ("train", "dev", "test")


def prompt(question: str) -> str:
    return f"{INSTRUCTIONS}\nQuestion: {question}\nPlan: "


def _target(trace: dict) -> Plan:
    response = [e["response"] for e in trace["events"] if e["kind"] == "model"][-1]
    operation = response["operation"] or "report"
    if operation == "abstain":
        return Plan("abstain", "unsupported", (), ())
    calls = [e["arguments"] for e in trace["events"] if e["kind"] == "tool"]
    first = calls[0]
    tickers = first["tickers"] if "tickers" in first else [first["ticker"]]
    return Plan.parse(
        {
            "operation": operation,
            "metric": first["metric"],
            "tickers": tickers,
            "years": [c["fiscal_year"] for c in calls],
        }
    )


def _example(case: Case, trace: dict, truth: Truth) -> dict:
    # Never include provider prose, answer amounts or retrieved records in the training text.
    anchors = read_json((ROOT / "anchors-v1.json").read_bytes())
    refs = [anchors[f"{t}-{y}"] for t in case.plan.tickers for y in case.plan.years]
    return {
        "id": case.id,
        "split": case.split,
        "case_hash": case.identity(),
        "prompt": prompt(case.question),
        "completion": canonical(_target(trace).to_dict()).decode(),
        "accessions": sorted({a["accession"] for a in refs}),
        "issuers": sorted({a["cik"] for a in refs}),
        "bundles": list(truth.sources),
        "fact_sources": sorted(
            {fact["sha256"] for row in truth.rows for fact in row["facts"].values()}
        ),
        "trace_sha256": trace["sha256"],
        **(
            {"scope_guard": trace["final"]["scope_guard"]}
            if "scope_guard" in trace["final"]
            else {}
        ),
    }


def check_partitions(examples: list[dict]):
    """Block cross-split reuse even if an identical issuer is renamed or rephrased."""
    owners, ids = {}, set()
    for row in examples:
        split = row["split"]
        if split not in PARTITIONS or row["id"] in ids:
            raise AnalysisError("Invalid or duplicate supervised example")
        ids.add(row["id"])
        keys = [
            ("prompt", re.sub(r"\W+", "", row["prompt"].casefold())),
            ("trace", row["trace_sha256"]),
        ]
        for name in ("accessions", "issuers", "bundles", "fact_sources"):
            keys.extend((name, v) for v in row[name])
        for key in keys:
            if owners.setdefault(key, split) != split:
                raise AnalysisError(f"Cross-split leakage in {key[0]}")


def export_verified(
    db_path: Path, run: Path, output: Path, *, exclude_guarded: bool = False
) -> dict:
    report = load_report(run)
    ids = [r["id"] for r in report["results"]]
    cases = load_cases(report["dataset"], ids=ids)
    truths = prepare(db_path, cases)
    if any(report.get(k) != v for k, v in benchmark_inputs(cases, truths).items()):
        raise AnalysisError("Benchmark cases, anchors or source observations changed")
    records = list(read_records(run / "traces.jsonl"))
    if len(records) != len(cases):
        raise AnalysisError("Experiment and trajectory counts differ")
    accepted, excluded = [], {}
    for row, trace, case in zip(report["results"], records, cases, strict=True):
        truth = truths[case.id]
        if row["id"] != case.id or row["run_id"] != trace.get("run_id"):
            raise AnalysisError("Trace identity mismatch")
        if case.split == "challenge":
            excluded[case.id] = "cross_issuer_challenge"
        elif (
            not row["verified"]
            or trace.get("sha256") != row["trace_sha256"]
            or not score(trace, truth, db_path)["verified"]
        ):
            excluded[case.id] = "unverified"
        elif (
            exclude_guarded
            and truth.termination == "abstained_unsupported"
            and trace["final"].get("scope_guard") is not False
        ):
            excluded[case.id] = "guarded_or_unattributed"
        else:
            accepted.append(_example(case, trace, truth))
    check_partitions(accepted)
    if not accepted:
        raise AnalysisError("No verified examples to export")
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    parts = {}
    for split in PARTITIONS:
        rows = [row for row in accepted if row["split"] == split]
        raw = b"".join(canonical(r) + b"\n" for r in rows)
        (output / f"{split}.jsonl").write_bytes(raw)
        parts[split] = {"count": len(rows), "sha256": hashlib.sha256(raw).hexdigest()}
    manifest = seal(
        {
            "version": 1,
            "dataset": report["dataset"],
            "source_run": report["id"],
            "source_report": report["sha256"],
            "provider": report["provider"],
            "kind": report["kind"],
            "exclude_guarded": exclude_guarded,
            "partitions": parts,
            "excluded": excluded,
        }
    )
    write_json(output / "manifest.json", manifest)
    return manifest


def load_partition(directory: Path, split: str = "train") -> tuple[str, list[dict]]:
    """Read only the requested split. Validate labels again against the frozen public task."""
    if split not in PARTITIONS:
        raise AnalysisError("Unknown SFT partition")
    try:
        manifest = read_json((directory / "manifest.json").read_bytes())
        if (
            manifest["version"] != 1
            or digest({k: v for k, v in manifest.items() if k != "sha256"}) != manifest["sha256"]
        ):
            raise AnalysisError("SFT manifest integrity mismatch")
        raw = (directory / f"{split}.jsonl").read_bytes()
        part = manifest["partitions"][split]
        if hashlib.sha256(raw).hexdigest() != part["sha256"]:
            raise AnalysisError("SFT partition integrity mismatch")
        rows = [read_json(line) for line in raw.splitlines()]
        if not rows or len(rows) != part["count"]:
            raise AnalysisError("Empty or incomplete SFT partition")
        check_partitions(rows)
        cases = {c.id: c for c in load_cases(manifest["dataset"], split=split)}
        for row in rows:
            case = cases[row["id"]]
            plan = Plan.parse(json.loads(row["completion"]))
            if (
                row["split"] != split
                or row["case_hash"] != case.identity()
                or row["prompt"] != prompt(case.question)
                or row["completion"] != canonical(plan.to_dict()).decode()
                or plan.metric != case.plan.metric
                or plan.operation != case.plan.operation
                or (
                    plan.operation != "abstain"
                    and (
                        set(plan.tickers) != set(case.plan.tickers)
                        or set(plan.years) != set(case.plan.years)
                    )
                )
                or (plan.operation == "abstain" and (plan.tickers or plan.years))
            ):
                raise AnalysisError("SFT example diverged from frozen task")
        return manifest["dataset"], rows
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise AnalysisError("Malformed SFT export") from exc
