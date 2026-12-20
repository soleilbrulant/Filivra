"""Offline acceptance of three preserved live SEC bundles against original 10-Ks."""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from financial_evidence_engine.analysis import METRICS
from financial_evidence_engine.evidence import AnalysisError, EvidenceSession
from financial_evidence_engine.store import connect, ingest, query, verify

# Amounts in base USD units, read independently from each original filing.
REFERENCE = {
    "AAPL": (
        "2024-09-28",
        "0000320193-24-000123",
        {
            "revenue": "391035000000",
            "net_income": "93736000000",
            "total_assets": "364980000000",
            "total_liabilities": "308030000000",
            "shareholders_equity": "56950000000",
            "operating_cash_flow": "118254000000",
        },
    ),
    "MSFT": (
        "2024-06-30",
        "0000950170-24-087843",
        {
            "revenue": "245122000000",
            "net_income": "88136000000",
            "total_assets": "512163000000",
            "total_liabilities": "243686000000",
            "shareholders_equity": "268477000000",
            "operating_cash_flow": "118548000000",
        },
    ),
    "GOOGL": (
        "2024-12-31",
        "0001652044-25-000014",
        {
            "revenue": "350018000000",
            "net_income": "100118000000",
            "total_assets": "450256000000",
            "total_liabilities": "125172000000",
            "shareholders_equity": "325084000000",
            "operating_cash_flow": "125299000000",
        },
    ),
}
FOLDERS = {
    "AAPL": "apple-fy2024-live-network",
    "MSFT": "msft-fy2024-live",
    "GOOGL": "googl-fy2024-live",
}
CUTOFF = "2025-06-01T00:00:00Z"


def run(evidence_root: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix="fee-m2-acceptance-") as temporary:
        temp = Path(temporary)
        original_db = temp / "original.duckdb"
        rebuilt_db = temp / "rebuilt.duckdb"
        results = {}
        with connect(original_db) as db:
            for ticker, folder in FOLDERS.items():
                bundle = evidence_root / folder
                first, second = ingest(db, bundle), ingest(db, bundle)
                if first["status"] != "inserted" or second["status"] != "duplicate":
                    raise AnalysisError(f"Idempotency failed for {ticker}")
                results[ticker] = {
                    "bundle_id": first["bundle_id"],
                    "ingest": first,
                    "reingest": second,
                }
            for ticker in FOLDERS:
                end, accession, amounts = REFERENCE[ticker]
                measurements = {}
                for metric in METRICS:
                    item = query(db, ticker, 2024, metric, CUTOFF)
                    if item["period"]["end"] != end or item["accession"] != accession:
                        raise AnalysisError(f"Filing/period mismatch: {ticker} {metric}")
                    if metric in amounts and item["result"]["value"] != amounts[metric]:
                        raise AnalysisError(f"Original filing amount mismatch: {ticker} {metric}")
                    measurements[metric] = item
                checks = verify(db, ticker, 2024, CUTOFF)
                if any(v["status"] != "pass" for v in checks["checks"].values()):
                    raise AnalysisError(f"Verification failed: {ticker}")
                try:
                    query(db, ticker, 2024, "revenue", "2024-01-01T00:00:00Z")
                except AnalysisError as exc:
                    negative = str(exc)
                else:
                    raise AnalysisError(f"Pre-filing query succeeded: {ticker}")
                bundle = evidence_root / FOLDERS[ticker]
                session = EvidenceSession(bundle)
                results[ticker].update(
                    {
                        "filing": {
                            "accession": accession,
                            "period_end": end,
                            "url": measurements["revenue"]["filing_url"],
                            "filed": measurements["revenue"]["filed"],
                            "available_from": measurements["revenue"]["available_from"],
                        },
                        "metrics": {
                            m: {
                                "value": v["result"]["value"],
                                "unit": v["result"]["unit"],
                                "period": v["period"],
                            }
                            for m, v in measurements.items()
                        },
                        "verification": checks["checks"],
                        "pre_filing_error": negative,
                        "sources": session.sources,
                    }
                )
        with connect(rebuilt_db) as db:
            for folder in FOLDERS.values():
                ingest(db, evidence_root / folder)
            for ticker in FOLDERS:
                for metric, original in results[ticker]["metrics"].items():
                    rebuilt = query(db, ticker, 2024, metric, CUTOFF)
                    if rebuilt["result"]["value"] != original["value"]:
                        raise AnalysisError(f"Rebuild mismatch: {ticker} {metric}")
        # Tamper with one COPY, leaving the three source bundles intact.
        copy = temp / "tampered"
        shutil.copytree(evidence_root / FOLDERS["MSFT"], copy)
        source = EvidenceSession(copy).sources[1]
        target = copy / source["raw_path"]
        target.write_bytes(target.read_bytes() + b" ")
        try:
            with connect(temp / "tampered.duckdb") as db:
                ingest(db, copy)
        except AnalysisError as exc:
            tamper = str(exc)
        else:
            raise AnalysisError("Tampered evidence was accepted")
        return {
            "schema_version": 1,
            "cutoff": CUTOFF,
            "companies": results,
            "database_rebuild": "pass",
            "tampered_copy_error": tamper,
            "evidence_kind": "live_sec_bundles",
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-root", type=Path, default=Path("evidence"))
    parser.add_argument("--output", type=Path, default=Path("experiments/milestone-2-live.json"))
    args = parser.parse_args()
    result = run(args.evidence_root)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(
        json.dumps(
            {
                "companies": list(result["companies"]),
                "checks": "passed",
                "rebuild": result["database_rebuild"],
                "tamper": result["tampered_copy_error"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
