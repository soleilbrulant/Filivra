"""Rebuild a local research panel from the three preserved live captures. No network."""

import argparse
import json
from pathlib import Path

from financial_evidence_engine.analysis import METRICS
from financial_evidence_engine.evidence import AnalysisError, EvidenceSession, timestamp
from financial_evidence_engine.store import connect, derive, ingest, panel, verify

CAPTURES = ("apple-fy2024-live-network", "msft-fy2024-live", "googl-fy2024-live")


def build(root: Path, database: Path, years: list[int]) -> dict:
    companies, cutoffs, runs = [], [], []
    with connect(database) as db:
        for name in CAPTURES:
            source = root / name
            capture = EvidenceSession(source)
            ticker = capture.query["ticker"]
            companies.append(ticker)
            cutoff = max(timestamp(s["retrieved_at"]) for s in capture.sources).isoformat()
            cutoffs.append(cutoff)
            for year in years:
                target = source
                if year != capture.query["fiscal_year"]:
                    target = root / "derived" / capture.bundle_id / str(year)
                    if not target.exists():
                        derive(source, target, year, cutoff)
                    candidate = EvidenceSession(target)
                    if (
                        candidate.sources != capture.sources
                        or candidate.query["fiscal_year"] != year
                    ):
                        raise AnalysisError("Existing selection does not match capture")
                status = ingest(db, target)
                checks = verify(db, ticker, year, cutoff)["checks"]
                if any(v["status"] != "pass" for v in checks.values()):
                    raise AnalysisError(f"Failed to reconcile {ticker} FY{year}")
                runs.append({"ticker": ticker, "year": year, **status})
        table = panel(db, companies, years, list(METRICS), max(cutoffs), observed_only=True)
        return {
            "kind": "offline_reselection_from_sec_captures",
            "runs": runs,
            "measurements": len(table["rows"]),
            "observed_by": table["as_of"],
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("evidence"))
    parser.add_argument("--db", type=Path, default=Path("evidence/research.duckdb"))
    parser.add_argument("--years", nargs="+", type=int, default=[2023, 2024, 2025])
    args = parser.parse_args()
    print(json.dumps(build(args.root, args.db, args.years), indent=2))
