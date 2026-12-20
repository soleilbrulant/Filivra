"""Offline release acceptance through the installed Filivra entry point on preserved SEC data."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from financial_evidence_engine.evidence import AnalysisError, write_json
from financial_evidence_engine.traces import seal


def require(passed: bool, message: str):
    if not passed:
        raise AnalysisError(message)


def accept(db: Path, output: Path, source_run: Path | None = None) -> dict:
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    runs = output / "experiments"
    # Child commands are fixed and offline. Do not propagate credential variables.
    env = {k: os.environ[k] for k in ("PATH", "LANG", "TMPDIR", "PYTHONPATH") if k in os.environ}

    def fee(command, *args, missing=False):
        cli = [sys.executable, "-m", "financial_evidence_engine", command, *map(str, args)]
        if command != "compare-runs":
            cli.extend(["--db", str(db)])
        proc = subprocess.run(cli, env=env, capture_output=True, timeout=180, check=False)
        if missing:
            require(proc.returncode == 1, "Expected unavailable evidence")
            err = json.loads(proc.stderr)["error"]
            require(err["type"] == "Unavailable", "Unexpected error in cutoff control")
            return err
        require(proc.returncode == 0, f"Failed {command} command: {proc.stderr.decode()[:300]}")
        return json.loads(proc.stdout)

    names = ("AAPL", "MSFT", "GOOGL")
    years = (2023, 2024, 2025)
    as_of = ("--as-of", "2026-03-01T00:00:00Z")
    observed = ("--as-of", datetime.now(UTC).isoformat(), "--observed-only")
    panel = fee("panel", *names, "--years", *years, *observed)
    require(len(panel["rows"]) == 72 and not panel["missing"], "Unexpected coverage")
    sources = sorted({key for r in panel["rows"] for key in r["bundle_ids"]})
    require(len(sources) == len(names) * len(years), "Expected one capture per company-year")
    lookup = ("AAPL", "--fiscal-year", 2024, "--metric", "net-profit-margin")
    fee("query", *lookup, "--as-of", "2024-11-02T03:59:59Z", missing=True)
    fee("query", *lookup, *as_of, "--observed-only", missing=True)
    row = fee("query", *lookup, "--as-of", "2024-11-02T04:00:00Z")
    require(row["time_basis"] == "filing_availability", "Invalid time basis")
    verified = fee("verify", "AAPL", "--fiscal-year", 2024, *observed)
    comparison = fee("compare", *names, "--fiscal-year", 2024, *as_of)["companies"]
    require(len({r["period"]["end"] for r in comparison}) == 3, "Company periods were lost")
    require(comparison[0]["result"] == row["result"], "Calculation changed across paths")
    trace = output / "questions.jsonl"
    answer = fee(
        "ask", "Compare MSFT and GOOGL revenue in FY2023 and FY2024.", "--trajectory", trace, *as_of
    )
    require(len(answer["citations"]) == 4, "Incomplete multi-year answer")
    replay = fee("replay-trajectory", trace)
    require(replay[0]["answer_replay"] == "pass", "Agent replay failed")

    def benchmark(provider, *options):
        return fee("benchmark", "--provider", provider, "--runs", runs, *options)

    scripted = benchmark("scripted")
    history = benchmark("scripted", "--dataset", "history-v1")
    baseline = benchmark("abstain")
    for report in (scripted, history):
        summary = report["summary"]
        require(summary["verified"] == summary["cases"], "Scripted control failed")
    diff = fee("compare-runs", baseline["directory"], scripted["directory"])
    require(diff["pass_rate_delta"] > 0, "Uninformative baseline comparison")
    source = source_run or Path(scripted["directory"])
    examples = output / "examples"
    export = fee("export-sft", source, "--output", examples)
    fit = output / "sft"
    trained = fee("train", examples, "--method", "sft", "--steps", 15, "--output", fit)
    require(trained["changed"], "SFT did not change policy")
    action = json.loads((examples / "train.jsonl").read_text().splitlines()[0])
    episode = fee("episode", "--case", action["id"], "--action", action["completion"])
    bad = fee("episode", "--case", action["id"], "--action", "{}")
    require(episode["verified"] and not bad["verified"], "Episode verification failed")
    ablation = fee(
        "ablate",
        examples,
        "--initial",
        fit / "policy.json",
        "--steps",
        4,
        "--output",
        output / "variants",
    )
    require(
        set(ablation) == {"grpo", "dr_grpo", "dapo"}
        and all(r["before"] == trained["after"] and r["changed"] for r in ablation.values()),
        "Expected three updated policies from the same supervised checkpoint",
    )
    test = benchmark("policy", "--model", fit / "policy.json", "--split", "test")
    screen = fee("factors", *names, "--fiscal-year", 2024, *as_of)
    require(
        len(screen["rows"]) == len(names) and all(r["composite"]["rank"] for r in screen["rows"]),
        "Missing factor ranks",
    )
    dates = ["2025-02-06T04:59:59Z", "2025-02-06T05:00:00Z"]
    schedule = output / "schedule.json"
    write_json(
        schedule,
        [
            {"as_of": when, "fiscal_year": 2024, "membership_as_of": None, "tickers": names}
            for when in dates
        ],
    )
    formations = fee("formations", schedule)["formations"]
    counts = [len(item["rows"]) for item in formations]
    require(counts == [2, 3], "Incorrect formation cutoff eligibility")
    report = seal(
        {
            "kind": "offline_platform_acceptance",
            "measurements": len(panel["rows"]),
            "source_ids": sources,
            "observed_as_of": panel["as_of"],
            "verification": verified["checks"],
            "cutoff_controls": "pass",
            "answer_replay": replay[0]["answer_replay"],
            "benchmarks": [scripted, history, baseline, test],
            "export": export["partitions"],
            "source_run": export["source_run"],
            "episode_rewards": [episode["reward"], bad["reward"]],
            "ablation": ablation,
            "formation_coverage": counts,
        }
    )
    write_json(output / "acceptance.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("evidence/research.duckdb"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-run", type=Path, help="Optional existing annual run for SFT")
    args = parser.parse_args()
    try:
        result = accept(args.db, args.output, args.source_run)
        print(
            json.dumps({"report": str(args.output / "acceptance.json"), "sha256": result["sha256"]})
        )
    except (AnalysisError, OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(str(exc)) from exc
