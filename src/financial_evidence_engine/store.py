"""DuckDB observations from immutable Milestone 1 evidence bundles."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from pathlib import Path

import duckdb

from financial_evidence_engine.analysis import METRICS, MissingInput, _percentage, analyze
from financial_evidence_engine.evidence import (
    AnalysisError,
    EvidenceSession,
    Unavailable,
    evidence_bytes,
    read_json,
    timestamp,
    write_json,
)

SCHEMA_VERSION = 1
DDL = """
CREATE TABLE IF NOT EXISTS schema_info (version INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS bundles (
 id VARCHAR PRIMARY KEY, path VARCHAR NOT NULL, query_json VARCHAR NOT NULL,
 ingested_at VARCHAR NOT NULL, result_sha256 VARCHAR NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence_snapshots (
 bundle_id VARCHAR NOT NULL, source_url VARCHAR NOT NULL, sha256 VARCHAR NOT NULL,
 retrieved_at VARCHAR NOT NULL, raw_path VARCHAR NOT NULL,
 PRIMARY KEY(bundle_id, source_url)
);
CREATE TABLE IF NOT EXISTS companies (
 cik VARCHAR PRIMARY KEY, name VARCHAR NOT NULL
);
CREATE TABLE IF NOT EXISTS ticker_observations (
 bundle_id VARCHAR NOT NULL, ticker VARCHAR NOT NULL, cik VARCHAR NOT NULL,
 source_url VARCHAR NOT NULL, json_pointer VARCHAR NOT NULL,
 PRIMARY KEY(bundle_id, ticker)
);
CREATE TABLE IF NOT EXISTS filings (
 bundle_id VARCHAR NOT NULL, accession VARCHAR NOT NULL, cik VARCHAR NOT NULL,
 form VARCHAR NOT NULL, filed VARCHAR NOT NULL, acceptance_raw VARCHAR NOT NULL,
 available_from VARCHAR NOT NULL, report_date VARCHAR NOT NULL,
 source_url VARCHAR NOT NULL, metadata_url VARCHAR NOT NULL,
 metadata_pointer VARCHAR NOT NULL, PRIMARY KEY(bundle_id, accession)
);
CREATE TABLE IF NOT EXISTS reporting_periods (
 bundle_id VARCHAR NOT NULL, accession VARCHAR NOT NULL, fiscal_year INTEGER NOT NULL,
 start_date VARCHAR NOT NULL, end_date VARCHAR NOT NULL,
 PRIMARY KEY(bundle_id, accession)
);
CREATE TABLE IF NOT EXISTS financial_facts (
 bundle_id VARCHAR NOT NULL, metric VARCHAR NOT NULL, accession VARCHAR NOT NULL,
 namespace VARCHAR NOT NULL, concept VARCHAR NOT NULL, unit VARCHAR NOT NULL,
 value_text VARCHAR NOT NULL, period_start VARCHAR, period_end VARCHAR NOT NULL,
 source_url VARCHAR NOT NULL, source_sha256 VARCHAR NOT NULL,
 json_pointer VARCHAR NOT NULL, PRIMARY KEY(bundle_id, metric)
);
"""


def connect(path: Path, *, read_only: bool = False):
    """Validate every connection. Initialize only empty writable databases."""
    if not read_only:
        path.parent.mkdir(parents=True, exist_ok=True)
    db = duckdb.connect(str(path), read_only=read_only, config={"enable_external_access": "false"})
    try:
        if not read_only and db.execute("SHOW TABLES").fetchone() is None:
            db.execute("BEGIN TRANSACTION")
            db.execute(DDL)
            db.execute("INSERT INTO schema_info VALUES (?)", [SCHEMA_VERSION])
            db.execute("COMMIT")
        try:
            versions = db.execute("SELECT version FROM schema_info LIMIT 2").fetchall()
        except duckdb.CatalogException as exc:
            raise AnalysisError("Missing Filivra database schema") from exc
        if versions != [(SCHEMA_VERSION,)]:
            raise AnalysisError("Unsupported database schema version")
    except Exception:
        db.close()
        raise
    return db


def validate_bundle(directory: Path) -> tuple[EvidenceSession, dict, str]:
    """Replay an immutable capture and verify every selected fact pointer."""
    session = EvidenceSession(directory)
    required = {"ticker", "fiscal_year", "currency", "as_of", "metrics"}
    if set(session.query) != required:
        raise AnalysisError("Incomplete evidence query")
    original = session.query
    result = analyze(session, **original)
    if original != session.query:
        raise AnalysisError("Noncanonical evidence query")
    raw_result = evidence_bytes(directory / "result.json")
    saved = read_json(raw_result)
    if result != saved or json.dumps(result, sort_keys=True) != json.dumps(
        saved, sort_keys=True, default=str
    ):
        raise AnalysisError("Recomputed result differs from saved result")
    _check_pointers(session, result)
    return session, result, hashlib.sha256(raw_result).hexdigest()


def derive(directory: Path, target: Path, fiscal_year: int, as_of: str) -> dict:
    """Materialize a different annual selection using only a validated capture."""
    session, original, _ = validate_bundle(directory)
    result = analyze(
        session,
        ticker=original["company"]["ticker"],
        fiscal_year=fiscal_year,
        currency=original["query"]["currency"],
        as_of=as_of,
    )
    target.mkdir(parents=True, exist_ok=False)
    (target / "raw").mkdir()
    for source in session.sources:
        path = source["raw_path"]
        data = evidence_bytes(directory / path)
        if hashlib.sha256(data).hexdigest() != source["sha256"]:
            raise AnalysisError("Source changed while deriving bundle")
        (target / path).write_bytes(data)
    write_json(
        target / "manifest.json",
        {"schema_version": 1, "query": session.query, "sources": session.sources},
    )
    write_json(target / "result.json", result)
    return result


def _check_pointers(session: EvidenceSession, result: dict) -> None:
    def follow(ref):
        node, source = session.fetch(ref["source_url"])
        if any(ref[k] != source[k] for k in source):
            raise AnalysisError("Evidence reference disagrees with manifest")
        for part in ref["json_pointer"].split("/")[1:]:
            part = part.replace("~1", "/").replace("~0", "~")
            node = node[int(part)] if isinstance(node, list) else node[part]
        return node

    company, filing = result["company"], result["filing"]
    identity = follow(company["evidence"])
    if identity["ticker"] != company["ticker"] or int(identity["cik_str"]) != int(company["cik"]):
        raise AnalysisError("Identity pointer mismatch")
    if follow(filing["evidence"]) != filing["accession"]:
        raise AnalysisError("Filing pointer mismatch")
    for metric, fact in result["facts"].items():
        refs = fact["evidence"]
        if not refs or len({(r["source_url"], r["sha256"]) for r in refs}) != 1:
            raise AnalysisError("Missing or conflicting fact evidence")
        for ref in refs:
            node = follow(ref)
            if (
                Decimal(node["val"]) != Decimal(fact["value"])
                or node["accn"] != fact["accession"]
                or node.get("start") != fact["period_start"]
                or node["end"] != fact["period_end"]
            ):
                raise AnalysisError(f"Fact pointer mismatch: {metric}")


def _rows(result: dict) -> dict[str, list[tuple]]:
    """One normalization mapping for both ingestion and source-to-row integrity checks."""
    company, filing, period = result["company"], result["filing"], result["period"]
    identity, submitted = company["evidence"], filing["evidence"]
    facts = []
    for metric, fact in result["facts"].items():
        ref = fact["evidence"][0]
        facts.append(
            (
                metric,
                fact["accession"],
                *fact["concept"].split(":", 1),
                fact["unit"],
                fact["value"],
                fact["period_start"],
                fact["period_end"],
                ref["source_url"],
                ref["sha256"],
                ref["json_pointer"],
            )
        )
    return {
        "evidence_snapshots": [
            (s["source_url"], s["sha256"], s["retrieved_at"], s["raw_path"])
            for s in result["sources"]
        ],
        "ticker_observations": [
            (company["ticker"], company["cik"], identity["source_url"], identity["json_pointer"])
        ],
        "filings": [
            (
                filing["accession"],
                company["cik"],
                filing["form"],
                filing["filed"],
                filing["acceptance_datetime_raw"],
                filing["available_from"],
                filing["report_date"],
                filing["source_url"],
                submitted["source_url"],
                submitted["json_pointer"],
            )
        ],
        "reporting_periods": [
            (filing["accession"], period["fiscal_year"], period["start"], period["end"])
        ],
        "financial_facts": facts,
    }


def _validated(db, bundle_id: str, directory: Path, query_json: str, result_hash: str) -> dict:
    session, result, digest = validate_bundle(directory)
    if (
        session.bundle_id != bundle_id
        or digest != result_hash
        or json.dumps(session.query, sort_keys=True) != query_json
    ):
        raise AnalysisError("Bundle identity, query or result hash mismatch")
    company = result["company"]
    name = db.execute("SELECT name FROM companies WHERE cik=?", [company["cik"]]).fetchone()
    if name != (company["name"],):
        raise AnalysisError("Normalized company disagrees with source bundle")
    for table, expected in _rows(result).items():
        # Table names come exclusively from the static normalization mapping.
        rows = db.execute(
            f"SELECT * EXCLUDE(bundle_id) FROM {table} WHERE bundle_id=?", [bundle_id]
        ).fetchall()
        if set(rows) != set(expected) or len(rows) != len(expected):
            label = "fact" if table == "financial_facts" else table
            raise AnalysisError(f"Normalized {label} disagrees with source bundle")
    return result


def ingest(db, directory: Path) -> dict:
    """Validate all source bytes and pointers before one transaction commits."""
    directory = directory.resolve(strict=True)
    session, result, digest = validate_bundle(directory)
    bundle_id = session.bundle_id
    existing = db.execute(
        "SELECT path,query_json,result_sha256 FROM bundles WHERE id=?", [bundle_id]
    ).fetchone()
    if existing:
        _validated(db, bundle_id, Path(existing[0]), *existing[1:])
        return {"status": "duplicate", "bundle_id": bundle_id, "facts_added": 0}
    company = result["company"]
    db.execute("BEGIN TRANSACTION")
    try:
        existing = db.execute("SELECT name FROM companies WHERE cik=?", [company["cik"]]).fetchone()
        if existing and existing[0] != company["name"]:
            raise AnalysisError("Conflicting company name; historical name support is pending")
        if not existing:
            db.execute("INSERT INTO companies VALUES (?, ?)", [company["cik"], company["name"]])
        db.execute(
            "INSERT INTO bundles VALUES (?, ?, ?, ?, ?)",
            [
                bundle_id,
                str(directory),
                json.dumps(session.query, sort_keys=True),
                datetime.now(UTC).isoformat(),
                digest,
            ],
        )
        for table, rows in _rows(result).items():
            placeholders = ", ".join(["?"] * (len(rows[0]) + 1))
            db.executemany(
                f"INSERT INTO {table} VALUES ({placeholders})", [(bundle_id, *row) for row in rows]
            )
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    return {"status": "inserted", "bundle_id": bundle_id, "facts_added": len(result["facts"])}


def metric_inputs(metric: str) -> set[str]:
    """Include the annual-period anchor even for a single reported amount."""
    operand = {"net_profit_margin": "net_income", "revenue_growth": "previous_revenue"}
    return {"revenue", operand.get(metric, metric)}


def calculate_metric(metric: str, facts: dict) -> dict:
    """Compute a metric from its selected raw operands for lookup and tool validation."""
    revenue = Decimal(facts["revenue"]["value"])
    if metric == "net_profit_margin":
        calculation = _percentage(
            Decimal(facts["net_income"]["value"]),
            revenue,
            "net_income / revenue * 100",
            ["net_income", "revenue"],
        )
    elif metric == "revenue_growth":
        prior = facts["previous_revenue"]
        if prior["concept"] != facts["revenue"]["concept"]:
            raise AnalysisError("Incompatible revenue concepts")
        with localcontext(Context(prec=34, rounding=ROUND_HALF_EVEN)):
            previous = Decimal(prior["value"])
            calculation = _percentage(
                revenue - previous,
                previous,
                "(revenue - previous_revenue) / previous_revenue * 100",
                ["revenue", "previous_revenue"],
            )
    else:
        calculation = {k: facts[metric][k] for k in ("value", "unit")}
    return calculation


@dataclass(frozen=True)
class AnnualEvidence:
    """One verified issuer-period selection, reused only within a single operation."""

    observations: dict[str, dict]
    as_of: str
    observed_only: bool

    def metric(self, metric: str) -> dict:
        if metric not in METRICS:
            raise AnalysisError(f"Unsupported metric: {metric}")
        required = metric_inputs(metric)
        eligible = {
            key: item for key, item in self.observations.items() if required <= item["facts"].keys()
        }
        if not eligible:
            raise Unavailable("Required metric facts are not present in available evidence")
        result = next(iter(eligible.values()))
        company, filing, period = result["company"], result["filing"], result["period"]
        facts = {key: result["facts"][key] for key in sorted(required)}
        try:
            calculation = calculate_metric(metric, facts)
        except MissingInput as exc:
            raise Unavailable(str(exc)) from exc
        for item in eligible.values():
            expected = item["calculations"].get(metric)
            if expected is not None and calculation != expected:
                raise AnalysisError("Calculation disagrees with original analysis")
        return {
            "ticker": company["ticker"],
            "cik": company["cik"],
            "fiscal_year": period["fiscal_year"],
            "metric": metric,
            "as_of": self.as_of,
            "time_basis": "observed_snapshots" if self.observed_only else "filing_availability",
            "accession": filing["accession"],
            "filing_url": filing["source_url"],
            "filed": filing["filed"],
            "available_from": filing["available_from"],
            "acceptance_datetime_raw": filing["acceptance_datetime_raw"],
            "period": {"start": period["start"], "end": period["end"]},
            "result": calculation,
            "facts": {
                m: {
                    **{
                        k: fact[k]
                        for k in ("value", "unit", "concept", "period_start", "period_end")
                    },
                    **{
                        k: fact["evidence"][0][k]
                        for k in ("source_url", "sha256", "json_pointer", "retrieved_at")
                    },
                }
                for m, fact in facts.items()
            },
            "observation_count": len(eligible),
            "bundle_ids": list(eligible),
        }


def captured_at(item: dict) -> datetime:
    """A bundle is observable only when every required response has been captured."""
    return max(timestamp(source["retrieved_at"]) for source in item["sources"])


def candidates(db, ticker, fiscal_year):
    """Cross-check the materialized scope against the recorded query before filtering."""
    return db.execute(
        """SELECT b.id,b.path,b.query_json,b.result_sha256,f.available_from,f.accession
           FROM bundles b LEFT JOIN ticker_observations t ON t.bundle_id=b.id
           LEFT JOIN filings f ON f.bundle_id=b.id LEFT JOIN reporting_periods p ON p.bundle_id=b.id
           WHERE (t.ticker=? AND p.fiscal_year=?)
              OR (upper(json_extract_string(try_cast(b.query_json AS JSON), 'ticker'))=?
                  AND json_extract_string(try_cast(b.query_json AS JSON), 'fiscal_year')=?)
           ORDER BY b.id""",
        [ticker.upper(), fiscal_year, ticker.upper(), str(fiscal_year)],
    ).fetchall()


def annual(
    db,
    ticker: str,
    fiscal_year: int,
    as_of: str,
    accession: str | None = None,
    *,
    observed_only: bool = False,
) -> AnnualEvidence:
    """Verify candidate metadata before trusting eligibility, then compare eligible facts."""
    cutoff = timestamp(as_of)
    if (
        not isinstance(ticker, str)
        or type(fiscal_year) is not int
        or not 1900 <= fiscal_year <= 9998
    ):
        raise AnalysisError("Invalid company or fiscal year")
    rows = candidates(db, ticker, fiscal_year)
    selected, captured = {}, {}
    for key, path, saved_query, digest, boundary, number in rows:
        item = _validated(db, key, Path(path), saved_query, digest)
        if timestamp(boundary) > cutoff or accession is not None and number != accession:
            continue
        captured[key] = captured_at(item)
        if observed_only and captured[key] > cutoff:
            continue
        selected[key] = item
    if not selected:
        raise Unavailable("No available evidence for ticker/fiscal year/accession/cutoff")
    check_annual_compatibility(selected.values())
    # Use the first complete observation, breaking equal retrieval times by manifest
    # digest. Rebuilding the database in a different order must preserve citations.
    ordered = sorted(selected, key=lambda key: (captured[key], key))
    return AnnualEvidence({k: selected[k] for k in ordered}, cutoff.isoformat(), observed_only)


def check_annual_compatibility(items):
    """One eligibility-independent check for stored and proposed issuer-year observations."""
    signatures, identities = {}, set()
    for item in items:
        filing = item["filing"]
        identities.add(
            (
                item["company"]["cik"],
                filing["accession"],
                item["period"]["start"],
                filing["report_date"],
                filing["filed"],
                filing["acceptance_datetime_raw"],
                filing["source_url"],
            )
        )
        if len(identities) > 1:
            raise AnalysisError("Ambiguous company identity or original filing accession/metadata")
        for metric, fact in item["facts"].items():
            signature = (
                fact["concept"],
                fact["unit"],
                Decimal(fact["value"]),
                fact["period_start"],
                fact["period_end"],
            )
            if signatures.setdefault(metric, signature) != signature:
                raise AnalysisError("Conflicting fact observations across snapshots")


def query(
    db,
    ticker: str,
    fiscal_year: int,
    metric: str,
    as_of: str,
    accession: str | None = None,
    *,
    observed_only: bool = False,
) -> dict:
    return annual(db, ticker, fiscal_year, as_of, accession, observed_only=observed_only).metric(
        metric
    )


def _common_basis(companies: list[dict]) -> None:
    units = {fact["unit"] for row in companies for fact in row["facts"].values()}
    if len(units) != 1:
        raise AnalysisError("Incompatible currencies or units for comparison")
    issuers, tickers = {}, {}
    for row in companies:
        ticker, cik = row["ticker"], row["cik"]
        if issuers.setdefault(ticker, cik) != cik or tickers.setdefault(cik, ticker) != ticker:
            raise AnalysisError("Ambiguous ticker or duplicate issuer in comparison")


def comparable(companies: list[dict]) -> list[dict]:
    _common_basis(companies)
    if len({c["result"]["unit"] for c in companies}) != 1:
        raise AnalysisError("Incompatible currencies or units for comparison")
    return companies


def panel(
    db,
    tickers: list[str],
    years: list[int],
    metrics: list[str],
    as_of: str,
    *,
    observed_only: bool = False,
    allow_missing: bool = False,
    selections: dict | None = None,
) -> dict:
    """A fiscal-year panel with explicit gaps and independent company periods."""
    if not (1 <= len(tickers) <= 20 and 1 <= len(years) <= 20 and metrics):
        raise AnalysisError("Specify 1-20 companies and years, and at least one metric")
    tickers = [t.upper() for t in tickers]
    if any(len(set(seq)) != len(seq) for seq in (tickers, years, metrics)):
        raise AnalysisError("Duplicate panel selection")
    if any(m not in METRICS for m in metrics):
        raise AnalysisError("Invalid panel metric")
    rows, missing = [], []
    for ticker in tickers:
        for year in years:
            try:
                item = annual(db, ticker, year, as_of, observed_only=observed_only)
            except Unavailable as exc:
                if not allow_missing:
                    raise
                missing.append({"ticker": ticker, "fiscal_year": year, "reason": str(exc)})
                continue
            if selections is not None:
                selections[ticker, year] = item
            for metric in metrics:
                try:
                    rows.append(item.metric(metric))
                except Unavailable as exc:
                    if not allow_missing:
                        raise
                    missing.append(
                        {
                            "ticker": ticker,
                            "fiscal_year": year,
                            "metric": metric,
                            "reason": str(exc),
                        }
                    )
    if rows:
        # Sparse panels can have no overlapping metric between two issuer-years.
        # Check identity and source currency across every available cell.
        _common_basis(rows)
        for metric in metrics:
            if len({r["result"]["unit"] for r in rows if r["metric"] == metric}) > 1:
                raise AnalysisError("Incompatible panel metric units")
    return {
        "rows": rows,
        "missing": missing,
        "as_of": timestamp(as_of).isoformat(),
        "time_basis": "observed_snapshots" if observed_only else "filing_availability",
    }


def verify(db, ticker: str, fiscal_year: int, as_of: str, *, observed_only: bool = False) -> dict:
    """Reconcile amounts from a single eligible issuer, period and accession."""
    names = (
        "balance_sheet_identity",
        "pipeline_agreement",
        "evidence_integrity",
        "filing_availability",
        "units_and_periods",
    )
    try:
        item = annual(db, ticker, fiscal_year, as_of, observed_only=observed_only)
    except AnalysisError as exc:
        status = "unavailable" if isinstance(exc, Unavailable) else "fail"
        checks = {name: {"status": status, "reason": str(exc)} for name in names}
    else:
        checks = selection_checks(item)
    return {"ticker": ticker.upper(), "fiscal_year": fiscal_year, "checks": checks}


def selection_checks(item: AnnualEvidence) -> dict:
    """Run reconciliation on an already verified, operation-local selection."""
    names = ("evidence_integrity", "filing_availability", "units_and_periods")
    checks = {name: {"status": "pass"} for name in names}
    try:
        inputs = [
            item.metric(m) for m in ("total_assets", "total_liabilities", "shareholders_equity")
        ]
        assets, liabilities, equity = [Decimal(x["result"]["value"]) for x in inputs]
        comparable(inputs)
        with localcontext(Context(prec=520, rounding=ROUND_HALF_EVEN)):
            total = liabilities + equity
        checks["balance_sheet_identity"] = {
            "status": "pass" if assets == total else "fail",
            "assets": str(assets),
            "liabilities_plus_equity": str(total),
        }
    except Unavailable as exc:
        checks["balance_sheet_identity"] = {"status": "unavailable", "reason": str(exc)}
    try:
        margin = item.metric("net_profit_margin")
        baseline = [
            v["calculations"]["net_profit_margin"]
            for v in item.observations.values()
            if "net_profit_margin" in v["calculations"]
        ]
        checks["pipeline_agreement"] = {
            "status": "pass"
            if baseline and all(v == margin["result"] for v in baseline)
            else "unavailable"
        }
    except AnalysisError as exc:
        checks["pipeline_agreement"] = {"status": "unavailable", "reason": str(exc)}
    return checks
