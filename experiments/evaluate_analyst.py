"""Small offline evaluation of the scripted analyst; no model API is used."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from financial_evidence_engine.analyst import _validate, ask, replay_trajectory
from financial_evidence_engine.evidence import timestamp


def evaluate(database: Path, cases: Path) -> dict:
    rows = json.loads(cases.read_text())
    results = []
    with tempfile.TemporaryDirectory(prefix="fee-agent-eval-") as temporary:
        trace = Path(temporary) / "trace.jsonl"
        for case in rows:
            output = ask(case["question"], database, as_of=case["as_of"], trajectory_path=trace)
            citations = output.get("citations", [])
            record = json.loads(trace.read_text().splitlines()[-1])
            tool_events = [event for event in record["events"] if event["kind"] == "tool"]
            claimed = {item["ticker"]: item["value"] for item in citations}
            source_valid = all(
                item["filing_url"].startswith("https://www.sec.gov/")
                and item["accession"]
                and all(
                    fact["source_url"].startswith("https://data.sec.gov/")
                    and len(fact["sha256"]) == 64
                    and fact["json_pointer"].startswith("/")
                    for fact in item["facts"].values()
                )
                for item in citations
            )
            temporal_valid = all(
                timestamp(company["available_from"]) <= timestamp(case["as_of"])
                for event in tool_events
                if event["result"]["ok"]
                for company in event["result"]["data"].get("companies", [event["result"]["data"]])
            )
            unit_valid = all(
                len({fact["unit"] for fact in item["facts"].values()}) == 1 for item in citations
            )
            try:
                for event in tool_events:
                    _validate(event["name"], event["arguments"])
            except Exception:
                arguments_valid = False
            else:
                arguments_valid = True
            results.append(
                {
                    "id": case["id"],
                    "answer": output.get("answer"),
                    "signals": {
                        "numerical_correctness": "pass" if claimed == case["expected"] else "fail",
                        "evidence_citation_validity": "pass" if source_valid else "fail",
                        "temporal_correctness": "pass" if temporal_valid else "fail",
                        "financial_unit_consistency": "pass" if unit_valid else "fail",
                        "tool_argument_validity": "pass" if arguments_valid else "fail",
                        "unsupported_claim_detection": "pass"
                        if output["status"] == "success"
                        else "fail",
                        "appropriate_abstention": "pass"
                        if output["termination_reason"] == case["termination"]
                        else "fail",
                    },
                }
            )
        replay = replay_trajectory(trace, database)
    return {
        "evaluation_kind": "scripted_offline",
        "cases": results,
        "trajectory_replay": "pass" if len(replay) == len(rows) else "fail",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("evidence/fee.duckdb"))
    parser.add_argument("--cases", type=Path, default=Path("experiments/analyst-cases.json"))
    parser.add_argument("--output", type=Path, default=Path("experiments/analyst-evaluation.json"))
    args = parser.parse_args()
    result = evaluate(args.db, args.cases)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(
        json.dumps(
            {
                "cases": len(result["cases"]),
                "failures": [r["id"] for r in result["cases"] if "fail" in r["signals"].values()],
                "replay": result["trajectory_replay"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
