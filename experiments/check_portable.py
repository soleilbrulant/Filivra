"""Check the FY2024 review ZIP offline against separately transcribed 10-K amounts."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from importlib.resources import files
from pathlib import Path
from zipfile import ZipFile


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def deny_network(event, args):
    if event.startswith(("socket.", "subprocess.")) or event in ("os.system", "os.exec"):
        raise PermissionError("Network or provider subprocess blocked during offline review")


def check(path: Path, expected: str | None):
    from financial_evidence_engine.portable import reproduce

    record = reproduce(path, expected_sha256=expected)
    trace = record["trajectory"]
    require(trace["kind"] == "scripted", "Expected the scripted comparison")
    require(
        record["verification"]
        == {
            "tool_replay": "pass",
            "answer_replay": "pass",
            "temporal": "pass",
            "claims": "pass",
            "filings_for_review": [],
            "evidence_integrity": "pass",
        },
        "Incomplete replay checks",
    )
    request = record["request"]
    require(
        request["as_of"] == "2025-06-01T00:00:00+00:00" and not request["observed_only"],
        "Wrong cutoff policy",
    )
    require(
        record["validated_plan"]
        == {
            "metric": "net_profit_margin",
            "operation": "report",
            "tickers": ["AAPL", "MSFT"],
            "years": [2024],
        },
        "Wrong validated scope",
    )
    anchors = json.loads(
        (files("financial_evidence_engine") / "benchmarks" / "anchors-v1.json").read_bytes()
    )
    claims = record["proof"]["claims"]
    require(len(claims) == 2 and len(record["observations"]) == 2, "Wrong evidence coverage")
    results = {}
    with ZipFile(path) as archive, localcontext(Context(prec=34, rounding=ROUND_HALF_EVEN)):
        objects = [key for key in archive.namelist() if key.startswith("objects/")]
        require(len(objects) == 5, "Expected one shared ticker directory and four issuer sources")
        for claim in claims:
            row = claim["measurement"]
            ticker = row["ticker"]
            ref = anchors[ticker + "-2024"]
            require(
                all(
                    row[key] == ref[key] for key in ("cik", "accession", "filed", "available_from")
                ),
                "Issuer, filing or eligibility disagreement",
            )
            require(
                row["period"] == {"start": ref["start"], "end": ref["end"]}, "Mismatched period"
            )
            require(row["available_from"] <= request["as_of"], "Ineligible filing")
            for metric in ("net_income", "revenue"):
                fact = row["facts"][metric]
                content = archive.read("objects/" + fact["sha256"] + ".json")
                require(hashlib.sha256(content).hexdigest() == fact["sha256"], "Source mismatch")
                pointer = json.loads(content, parse_float=Decimal)
                for key in fact["json_pointer"].split("/")[1:]:
                    pointer = pointer[int(key)] if isinstance(pointer, list) else pointer[key]
                require(
                    pointer["accn"] == ref["accession"]
                    and fact["unit"] == "USD"
                    and str(pointer["val"]) == fact["value"] == ref["amounts"][metric],
                    "Source operand disagrees with 10-K transcription",
                )
            amounts = ref["amounts"]
            percent = Decimal(amounts["net_income"]) / Decimal(amounts["revenue"]) * 100
            require(
                format(percent, "f") == row["result"]["value"], "Full-precision margin disagreement"
            )
            require(
                claim["nodes"]["ratio"]["inputs"] == ["net_income", "revenue"],
                "Dependency mismatch",
            )
            results[ticker] = format(percent.quantize(Decimal("0.01")), ".2f")
    require(
        set(results) == {"AAPL", "MSFT"}
        and trace["final"]["answer"]
        == f"AAPL FY2024: {results['AAPL']}%. MSFT FY2024: {results['MSFT']}%.",
        "Rendered comparison disagrees",
    )
    return {
        "execution_sha256": record["sha256"],
        "margins_percent": results,
        "snapshots": len(objects),
        "verified_operands": 4,
        "checks": record["verification"],
    }


def check_recorded_runs(path: Path, expected: str | None, decisions: Path) -> list[dict]:
    """Replay the saved Apple decisions without the native binary or a source store."""
    from financial_evidence_engine.execution import execution_record
    from financial_evidence_engine.portable import _historical
    from financial_evidence_engine.store import connect
    from financial_evidence_engine.traces import read_records

    outcomes = []
    with tempfile.TemporaryDirectory(prefix="fee-recorded-") as root:
        db_path = Path(root) / "inputs.duckdb"
        original = _historical(path, expected, root, db_path)
        with connect(db_path, read_only=True) as db:
            for trace in read_records(decisions):
                require(trace.get("rerun_of") == original["sha256"], "Unrelated recorded run")
                record = execution_record(db, trace)
                require(record["request"] == original["request"], "Changed request")
                if record["proof"]:
                    require(record["proof"] == original["proof"], "Changed proof")
                outcomes.append(
                    {
                        "proposal": record["validated_plan"],
                        "attribution": record["attribution"],
                        "reason": trace["final"]["termination_reason"],
                    }
                )
    return outcomes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--decisions", type=Path, help="Also replay recorded provider traces")
    args = parser.parse_args()
    sys.addaudithook(deny_network)
    result = check(args.archive, args.sha256)
    if args.decisions:
        result["recorded_runs"] = check_recorded_runs(args.archive, args.sha256, args.decisions)
    print(json.dumps(result, indent=2))
