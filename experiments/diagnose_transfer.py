"""Diagnose a frozen CPU checkpoint without updating weights or modifying evaluation cases.

Greedy predictions run through the production harness. The teacher-forced loss
and correct-action controls are computed separately. No generated text is saved.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from financial_evidence_engine.analyst import run_agent
from financial_evidence_engine.benchmark import ROOT, Case, load_cases
from financial_evidence_engine.datasets import load_partition, prompt
from financial_evidence_engine.environment import FinancialEnvironment
from financial_evidence_engine.evaluation import code_fingerprint, load_report
from financial_evidence_engine.evidence import AnalysisError, read_json, write_json
from financial_evidence_engine.planning import Plan
from financial_evidence_engine.rewards import score
from financial_evidence_engine.traces import canonical, digest, seal


def gold(case: Case) -> Plan:
    # The benchmark includes issuer metadata even for unsupported requests.
    return Plan("abstain", "unsupported", (), ()) if case.plan.operation == "abstain" else case.plan


def classify(content: str, ended: bool, case: Case, training_tickers: set[str]) -> dict:
    """Report slot mismatches only. Never persist arbitrary decoded completions."""
    if not ended:
        return {"format": "truncated"}
    try:
        value = read_json(content.encode())
    except (AnalysisError, ValueError):
        return {"format": "invalid_json"}
    try:
        plan = Plan.parse(value)
    except AnalysisError:
        return {"format": "invalid_schema"}
    target = gold(case)
    matches = {
        "operation": plan.operation == target.operation,
        "metric": plan.metric == target.metric,
        "tickers": set(plan.tickers) == set(target.tickers),
        "years": set(plan.years) == set(target.years),
    }
    return {
        "format": "parsed",
        "mismatches": [k for k, v in matches.items() if not v],
        "copied_train_ticker": not matches["tickers"]
        and bool(set(plan.tickers) & training_tickers),
        "guard_refusal": plan != Plan("abstain", "unsupported", (), ())
        and not plan.matching_tickers(case.question),
    }


def summarize(rows: list[dict]) -> dict:
    parsed = [r for r in rows if r["format"] == "parsed"]
    count = sum(r["target_tokens"] for r in rows)
    unseen = sum(r["tokens_absent_from_train_targets"] for r in rows)
    loss = sum(r["target_nll"] for r in rows)
    novel_loss = sum(r["absent_token_nll"] for r in rows)
    return {
        "cases": len(rows),
        "verified": sum(r["verified"] for r in rows),
        "gold_control_passes": sum(r["gold_verified"] for r in rows),
        "tool_calls": sum(r["tool_calls"] for r in rows),
        "formats": dict(Counter(r["format"] for r in rows)),
        "exact_plan": sum(not r["mismatches"] for r in parsed),
        "slot_errors_on_parsed": dict(Counter(k for r in parsed for k in r["mismatches"])),
        "copied_train_ticker": sum(r["copied_train_ticker"] for r in parsed),
        "guard_refusals": sum(r["guard_refusal"] for r in parsed),
        "max_target_length": max(r["target_tokens"] for r in rows),
        "teacher_nll_per_token": loss / count,
        "target_tokens": count,
        "tokens_absent_from_train_targets": unseen,
        "absent_token_nll_share": novel_loss / loss if loss else None,
    }


def inspect_case(adapter, env, case, train_tickers, seen_tokens):
    adapter.observed = None
    output, trace = run_agent(case.question, env.db_path, as_of=case.as_of, model=adapter)
    if not adapter.observed:
        raise AnalysisError("Model did not finish a diagnostic generation")
    checks = score(trace, env.truths[case.id], env.db_path)
    tokens = adapter.observed
    eos = adapter.tokenizer.eos_token_id
    info = classify(adapter.decode(tokens), tokens[-1] == eos, case, train_tickers)
    expected = canonical(gold(case).to_dict()).decode()
    target = adapter.tokenizer.encode(expected, add_special_tokens=False) + [eos]
    if adapter.decode(target) != expected:
        raise AnalysisError("Gold action failed tokenizer round-trip")
    if len(target) > adapter.max_length:
        raise AnalysisError("Target exceeds generation budget")
    with adapter.torch.no_grad():
        inputs = adapter.encode(prompt(case.question))
        losses = -adapter.logps(adapter.model, inputs, target).double()
        unseen = [t not in seen_tokens for t in target]
    control = env.episode(case.id, expected)
    if not control["verified"]:
        raise AnalysisError(f"Gold action did not verify for {case.id}")
    return {
        "id": case.id,
        "verified": checks["verified"],
        "reward": checks["reward"],
        "signals": checks["signals"],
        "tool_calls": checks["tool_calls"],
        "termination": output["termination_reason"],
        "usage": output["usage"],
        "gold_verified": control["verified"],
        "target_tokens": len(target),
        "tokens_absent_from_train_targets": sum(unseen),
        "absent_token_nll": losses[unseen].sum().item(),
        "target_nll": losses.sum().item(),
        **info,
    }


def compare_original(report, model_name, dataset, results, sources, identities):
    split = report["split"]
    expected = results.get(split, {}).get("results", [])
    keys = ("id", "verified", "signals", "tool_calls", "reward", "usage", "termination")
    if (
        report["provider"] != model_name
        or report["dataset"] != dataset
        or report["dataset_hash"]
        != digest(
            {
                "cases": identities.get(split),
                "anchors": hashlib.sha256((ROOT / "anchors-v1.json").read_bytes()).hexdigest(),
            }
        )
        or report["source_ids"] != sources.get(split)
        or len(report["results"]) != len(expected)
        or any(a[k] != b[k] for a, b in zip(report["results"], expected, strict=True) for k in keys)
    ):
        raise AnalysisError("Diagnostic outcome diverges from the original benchmark")


def diagnose(model, examples, database, include_test=False, original=None):
    from financial_evidence_engine.transformer import Transformer

    class Observer(Transformer):
        def sample(self, inputs, greedy=False):
            self.observed = super().sample(inputs, greedy)
            return self.observed

    dataset, train = load_partition(examples)
    metadata = json.loads((model / "training.json").read_bytes())
    if (
        metadata.pop("sha256") != digest(metadata)
        or metadata["examples_hash"] != digest(train)
        or metadata["dataset"] != dataset
    ):
        raise AnalysisError("Training report or examples mismatch")
    adapter = Observer(model, metadata["config"]["seed"], metadata["max_length"])
    if metadata["after"] != adapter.identity:
        raise AnalysisError("Checkpoint contents differ from training report")
    train_tickers = {t for r in train for t in json.loads(r["completion"])["tickers"]}
    seen_tokens = {adapter.tokenizer.eos_token_id}
    for row in train:
        seen_tokens.update(adapter.tokenizer.encode(row["completion"], add_special_tokens=False))

    results, sources, identities = {}, {}, {}
    for split in ("train", "dev", "test") if include_test else ("train", "dev"):
        ids = [r["id"] for r in train] if split == "train" else None
        cases = load_cases(dataset, split, ids)
        env = FinancialEnvironment(database, cases)
        if split == "train" and any(
            list(env.truths[row["id"]].sources) != row["bundles"] for row in train
        ):
            raise AnalysisError("Training sources changed")
        sources[split] = sorted({k for truth in env.truths.values() for k in truth.sources})
        identities[split] = [c.identity() for c in cases]
        rows = [inspect_case(adapter, env, c, train_tickers, seen_tokens) for c in cases]
        results[split] = {"summary": summarize(rows), "results": rows}
    reference = load_report(original) if original else None
    if reference:
        compare_original(reference, adapter.name, dataset, results, sources, identities)
    return seal(
        {
            "kind": "offline_transfer_diagnostic",
            "model": adapter.name,
            "parameters": sum(p.numel() for p in adapter.model.parameters()),
            "code_hash": code_fingerprint(),
            "script_hash": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "checks_against_run": reference["id"] if reference else None,
            "dataset": dataset,
            "benchmark_files": {
                x: hashlib.sha256((ROOT / x).read_bytes()).hexdigest()
                for x in (f"{dataset}.json", "anchors-v1.json")
            },
            "cases": identities,
            "source_ids": sources,
            "train_tickers": sorted(train_tickers),
            "examples_hash": digest(train),
            "max_length": adapter.max_length,
            "splits": results,
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--db", type=Path, default=Path("evidence/research.duckdb"))
    parser.add_argument("--include-test", action="store_true")
    parser.add_argument("--original", type=Path, help="Verify agreement with an existing report")
    args = parser.parse_args()
    try:
        args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
        report = diagnose(args.model, args.examples, args.db, args.include_test, args.original)
        write_json(args.output / "diagnosis.json", report)
        print(json.dumps({k: v["summary"] for k, v in report["splits"].items()}, indent=2))
    except (AnalysisError, OSError) as exc:
        raise SystemExit(str(exc)) from exc
