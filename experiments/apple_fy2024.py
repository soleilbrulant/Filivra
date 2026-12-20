"""Check an existing bundle against Apple's original filing; performs no requests.

Reference constants belong to this acceptance experiment, never production selection.
The required evidence-kind label prevents silently calling a synthetic run 'live'.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from financial_evidence_engine.analysis import analyze
from financial_evidence_engine.evidence import AnalysisError, EvidenceSession, read_json, write_json

REFERENCE_URL = (
    "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm"
)
EXPECTED = {
    "revenue": "391035000000",
    "net_income": "93736000000",
    "total_assets": "364980000000",
    "total_liabilities": "308030000000",
    "shareholders_equity": "56950000000",
    "operating_cash_flow": "118254000000",
    "previous_revenue": "383285000000",
}
EXPECTED_CONCEPTS = {
    "revenue": "RevenueFromContractWithCustomerExcludingAssessedTax",
    "previous_revenue": "RevenueFromContractWithCustomerExcludingAssessedTax",
    "net_income": "NetIncomeLoss",
    "total_assets": "Assets",
    "total_liabilities": "Liabilities",
    "shareholders_equity": "StockholdersEquity",
    "operating_cash_flow": "NetCashProvidedByUsedInOperatingActivities",
}


def _pointer(root: object, pointer: str):
    for token in pointer.split("/")[1:]:
        token = token.replace("~1", "/").replace("~0", "~")
        root = root[int(token)] if isinstance(root, list) else root[token]
    return root


def _provenance_matches(directory: Path, result: dict) -> bool:
    sources = {s["source_url"]: s for s in result["sources"]}
    payloads = {
        url: read_json((directory / s["raw_path"]).read_bytes()) for url, s in sources.items()
    }
    for name, fact in result["facts"].items():
        if not fact["evidence"]:
            return False
        for ref in fact["evidence"]:
            source = sources[ref["source_url"]]
            if {k: v for k, v in ref.items() if k != "json_pointer"} != source:
                return False
            expected_prefix = f"/facts/us-gaap/{EXPECTED_CONCEPTS[name]}/units/USD/"
            if not ref["json_pointer"].startswith(expected_prefix):
                return False
            row = _pointer(payloads[ref["source_url"]], ref["json_pointer"])
            if not (
                Decimal(row["val"]) == Decimal(fact["value"])
                and row["accn"] == fact["accession"]
                and row["form"] == "10-K"
                and row["filed"] == fact["filed"]
                and row.get("start") == fact["period_start"]
                and row["end"] == fact["period_end"]
            ):
                return False
    identity = result["company"]["evidence"]
    row = _pointer(payloads[identity["source_url"]], identity["json_pointer"])
    if row["ticker"] != "AAPL" or int(row["cik_str"]) != 320193:
        return False
    filing = result["filing"]
    ref = filing["evidence"]
    prefix, _, index = ref["json_pointer"].rsplit("/", 2)
    table = _pointer(payloads[ref["source_url"]], prefix)
    return (
        all(
            table[column][int(index)] == filing[field]
            for column, field in {
                "accessionNumber": "accession",
                "filingDate": "filed",
                "reportDate": "report_date",
                "acceptanceDateTime": "acceptance_datetime_raw",
                "form": "form",
            }.items()
        )
        and table["primaryDocument"][int(index)] == "aapl-20240928.htm"
    )


def _replay(directory: Path) -> subprocess.CompletedProcess:
    environment = os.environ.copy()
    environment.pop("SEC_USER_AGENT", None)
    return subprocess.run(
        [sys.executable, "-m", "financial_evidence_engine", "replay", str(directory)],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )


def check(directory: Path, evidence_kind: str) -> dict:
    session = EvidenceSession(directory)
    result = analyze(session, **session.query)
    if result != read_json((directory / "result.json").read_bytes()):
        raise AnalysisError("Replay differs from saved output")
    checks = {
        name: Decimal(result["facts"].get(name, {}).get("value", "NaN")) == Decimal(value)
        for name, value in EXPECTED.items()
    }
    checks.update(
        {
            "net_profit_margin": result["calculations"]
            .get("net_profit_margin", {})
            .get("display_value")
            == "23.97",
            "revenue_growth": result["calculations"].get("revenue_growth", {}).get("display_value")
            == "2.02",
            "fiscal_end": result["period"]["end"] == "2024-09-28",
            "filing_url": result["filing"]["source_url"] == REFERENCE_URL,
            "accession": result["filing"]["accession"] == "0000320193-24-000123",
        }
    )
    checks.update(
        {
            "company": result["company"]["cik"] == "0000320193"
            and result["company"]["ticker"] == "AAPL",
            "fiscal_period": result["period"]
            == {
                "fiscal_year": 2024,
                "start": "2023-10-01",
                "end": "2024-09-28",
                "days": 364,
            },
            "filing_date": result["filing"]["filed"] == "2024-11-01",
            "availability": result["filing"]["available_from"] == "2024-11-02T04:00:00+00:00",
            "currencies": all(f["unit"] == "USD" for f in result["facts"].values()),
            "all_accessions": all(
                f["accession"] == "0000320193-24-000123" for f in result["facts"].values()
            ),
            "all_concepts": all(
                f["concept"] == "us-gaap:" + EXPECTED_CONCEPTS[name]
                for name, f in result["facts"].items()
            ),
            "fact_periods": all(
                (f["period_start"], f["period_end"])
                == (
                    ("2022-09-25", "2023-09-30")
                    if name == "previous_revenue"
                    else (None, "2024-09-28")
                    if name in {"total_assets", "total_liabilities", "shareholders_equity"}
                    else ("2023-10-01", "2024-09-28")
                )
                for name, f in result["facts"].items()
            ),
            "provenance_pointers": _provenance_matches(directory, result),
        }
    )
    query = {**session.query, "as_of": "2024-09-28T23:59:59Z"}
    negative = None
    try:
        analyze(session, **query)
    except AnalysisError as exc:
        negative = {"error": {"type": type(exc).__name__, "message": str(exc)}}
        checks["rejects_pre_filing_cutoff"] = str(exc) == (
            "No annual revenue facts for the requested fiscal year/currency/cutoff"
        )
    else:
        checks["rejects_pre_filing_cutoff"] = False
    replay = _replay(directory)
    checks["cli_offline_replay"] = (
        replay.returncode == 0 and read_json(replay.stdout.encode()) == result
    )
    with tempfile.TemporaryDirectory(prefix="fee-tamper-") as temporary:
        copied = Path(temporary) / "bundle"
        shutil.copytree(directory, copied)
        # Change a financial value in a COPY; leave the captured original untouched.
        ref = result["facts"]["revenue"]["evidence"][0]
        target = copied / ref["raw_path"]
        content = target.read_bytes()
        needle = result["facts"]["revenue"]["value"].encode()
        if needle not in content:
            raise AnalysisError("Expected revenue number absent from evidence bytes")
        target.write_bytes(content.replace(needle, b"1", 1))
        tampered = _replay(copied)
        expected_error = f"Evidence hash mismatch: {target.name}"
        checks["cli_tamper_detection"] = (
            tampered.returncode == 1
            and read_json(tampered.stderr.encode())
            == {"error": {"type": "AnalysisError", "message": expected_error}}
            and tampered.stdout == ""
        )
    checks["original_evidence_unchanged"] = all(
        hashlib.sha256((directory / s["raw_path"]).read_bytes()).hexdigest() == s["sha256"]
        for s in result["sources"]
    )
    if not all(checks.values()):
        raise AnalysisError(
            f"Acceptance failures: {[k for k, passed in checks.items() if not passed]}"
        )
    return {
        "evidence_kind": evidence_kind,
        "reference_url": REFERENCE_URL,
        "selection_policy": result["selection_policy"],
        "query": result["query"],
        "checks": checks,
        "actual_values": {key: value["value"] for key, value in result["facts"].items()},
        "actual_calculations": result["calculations"],
        "source_hashes": [source["sha256"] for source in result["sources"]],
        "sources": result["sources"],
        "period": result["period"],
        "filing": result["filing"],
        "negative_cutoff": {"as_of": query["as_of"], "output": negative},
        "replay": {
            "exit_code": replay.returncode,
            "stderr": replay.stderr,
            "stdout_sha256": hashlib.sha256(replay.stdout.encode()).hexdigest(),
        },
        "tampered_replay": {
            "exit_code": tampered.returncode,
            "stdout": tampered.stdout,
            "stderr": tampered.stderr,
        },
        "note": "Evidence kind is an operator label, not independent source authentication.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--evidence-kind", choices=["synthetic_mock", "live_sec"], required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = check(args.bundle, args.evidence_kind)
    if args.output:
        write_json(args.output, result)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
