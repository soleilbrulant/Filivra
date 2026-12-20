"""Annual US-GAAP analysis from SEC-extracted, entity-wide XBRL companyfacts.

Selection policy is deliberately narrow: one original 10-K, one currency, exact
periods, explicit concepts. No arbitrary tag inference or amendment substitution.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, DecimalException, localcontext
from zoneinfo import ZoneInfo

from financial_evidence_engine.evidence import (
    AnalysisError,
    EvidenceSession,
    Unavailable,
    timestamp,
)

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
CONCEPTS = {
    "revenue": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
    ),
    "net_income": ("NetIncomeLoss",),
    "total_assets": ("Assets",),
    "total_liabilities": ("Liabilities",),
    "shareholders_equity": ("StockholdersEquity",),
    "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities",),
}
DURATION_METRICS = {"revenue", "net_income", "operating_cash_flow"}
METRICS = (*CONCEPTS, "net_profit_margin", "revenue_growth")
POLICY = "original-10k-us-gaap-v1"
AVAILABILITY = "midnight New York after filing and raw acceptance calendar dates"


class MissingInput(AnalysisError):
    """A supported filing lacks an operand. Conflicts must still stop selection."""


def _date(value: str) -> date:
    try:
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError
        return date.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise AnalysisError(f"Invalid reporting or filing date: {value!r}") from exc


def _mapping(value: object, label: str) -> dict:
    if not isinstance(value, dict):
        raise AnalysisError(f"Expected object: {label}")
    return value


def _list(value: object, label: str) -> list:
    if not isinstance(value, list):
        raise AnalysisError(f"Expected array: {label}")
    return value


def _cik(value: object) -> str:
    if isinstance(value, bool) or not re.fullmatch(r"\d{1,10}", str(value)):
        raise AnalysisError("Invalid SEC CIK")
    if int(value) <= 0:
        raise AnalysisError("Invalid SEC CIK")
    return f"{int(value):010d}"


def _reference(source: dict, pointer: str) -> dict:
    return {**source, "json_pointer": pointer}


def _resolve(session: EvidenceSession, ticker: str) -> dict:
    payload, source = session.fetch(TICKERS_URL)
    entries = _mapping(payload, "ticker directory")
    matches = []
    for key, entry in entries.items():
        entry = _mapping(entry, "ticker entry")
        if entry.get("ticker") == ticker:
            if not isinstance(entry.get("title"), str) or not entry["title"].strip():
                raise AnalysisError("Missing SEC company name")
            matches.append(
                {
                    "ticker": ticker,
                    "cik": _cik(entry.get("cik_str")),
                    "name": entry.get("title"),
                    "identity_basis": "current SEC ticker directory; no historical membership",
                    "evidence": _reference(source, "/" + key.replace("~", "~0").replace("/", "~1")),
                }
            )
    if len(matches) != 1:
        raise AnalysisError(f"Ticker {ticker}: expected one match, found {len(matches)}")
    return matches[0]


def _entries(facts: dict, metric: str, currency: str, source: dict) -> list[dict]:
    result = []
    for concept in CONCEPTS[metric]:
        if concept not in facts:
            continue
        node = _mapping(facts[concept], concept)
        units = _mapping(node.get("units"), f"{concept}.units")
        for index, row in enumerate(_list(units.get(currency, []), f"{concept}.{currency}")):
            row = _mapping(row, "financial fact")
            result.append(
                {
                    **row,
                    "concept": f"us-gaap:{concept}",
                    "currency": currency,
                    "evidence": _reference(
                        source, f"/facts/us-gaap/{concept}/units/{currency}/{index}"
                    ),
                }
            )
    return result


def _annual(row: dict) -> bool:
    if not row.get("start"):
        return False
    # Includes calendar years and 52/53-week years, rejects quarters and transition years.
    return 350 <= (_date(row.get("end")) - _date(row["start"])).days + 1 <= 380


def _available_from(row: dict) -> str:
    """Conservative daily availability; SEC's Z suffix is not reliable intraday.

    Use midnight New York after both the official filing date and the raw
    acceptance calendar date. Keeping the later date also handles after-hours
    submissions assigned the next business day's filing date.
    """
    raw = row["acceptanceDateTime"]
    timestamp(raw)  # Validate syntax without claiming the suffix establishes the true instant.
    last_date = max(_date(row["filingDate"]), _date(raw[:10]))
    if last_date == date.max:
        raise AnalysisError("Invalid final filing date")
    boundary = datetime.combine(
        last_date + timedelta(days=1), time.min, tzinfo=ZoneInfo("America/New_York")
    )
    return boundary.astimezone(UTC).isoformat()


def _filing_rows(table: dict, source: dict, prefix: str) -> list[dict]:
    columns = (
        "accessionNumber",
        "filingDate",
        "reportDate",
        "acceptanceDateTime",
        "form",
        "primaryDocument",
    )
    table = _mapping(table, "submissions table")
    values = {key: _list(table.get(key), f"submissions.{key}") for key in columns}
    if len({len(value) for value in values.values()}) != 1:
        raise AnalysisError("Submission columns have inconsistent lengths")
    if any(not isinstance(value, str) for value in values["accessionNumber"]):
        raise AnalysisError("Invalid submission accession number")
    return [
        {
            **{key: values[key][i] for key in columns},
            "evidence": _reference(source, f"{prefix}/accessionNumber/{i}"),
        }
        for i in range(len(values["form"]))
    ]


def _select_filing(
    session: EvidenceSession,
    cik: str,
    revenue: list[dict],
    fiscal_year: int,
    as_of: str,
) -> tuple[dict, list[dict]]:
    cutoff = timestamp(as_of)
    candidates = [
        row
        for row in revenue
        if row.get("form") == "10-K"
        and row.get("fy") == fiscal_year
        and row.get("fp") == "FY"
        and _annual(row)
        and _date(row.get("filed")) <= cutoff.date()
    ]
    if not candidates:
        raise Unavailable("No annual revenue facts for the requested fiscal year/currency/cutoff")
    if any(
        not isinstance(c.get("accn"), str)
        or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", c["accn"])
        for c in candidates
    ):
        raise AnalysisError("Invalid fact accession number")
    accessions = {row["accn"] for row in candidates}
    payload, source = session.fetch(f"https://data.sec.gov/submissions/CIK{cik}.json")
    payload = _mapping(payload, "submissions")
    if _cik(payload.get("cik")) != cik:
        raise AnalysisError("Submissions CIK does not match resolved company")
    filings = _mapping(payload.get("filings"), "filings")
    rows = _filing_rows(filings.get("recent"), source, "/filings/recent")
    missing = accessions - {row["accessionNumber"] for row in rows}
    archives = _list(filings.get("files", []), "historical submissions files")
    if len(archives) > 1024:
        raise AnalysisError("Excessive submissions history")
    for archive in archives:
        if not missing:
            break
        archive = _mapping(archive, "historical submissions file")
        first, last = _date(archive.get("filingFrom")), _date(archive.get("filingTo"))
        if not any(first <= _date(c["filed"]) <= last for c in candidates if c["accn"] in missing):
            continue
        name = archive.get("name", "")
        if not isinstance(name, str) or not re.fullmatch(rf"CIK{cik}-submissions-\d+\.json", name):
            raise AnalysisError("Invalid historical submissions filename")
        older, older_source = session.fetch(f"https://data.sec.gov/submissions/{name}")
        rows.extend(_filing_rows(older, older_source, ""))
        missing = accessions - {row["accessionNumber"] for row in rows}
    if missing:
        raise AnalysisError("Cannot verify filing metadata for candidate accession(s)")

    # Index once, including for untrusted archives with repeated accession rows.
    by_accession = {}
    for item in candidates:
        by_accession.setdefault((item["accn"], item["end"]), []).append(item)
    selected, metadata = {}, {}
    for row in rows:
        accession = row["accessionNumber"]
        if accession not in accessions:
            continue
        # Check before filtering by period, form or time. Otherwise a conflicting
        # record could make the other one appear eligible on its own.
        values = {key: value for key, value in row.items() if key != "evidence"}
        if accession in metadata:
            if metadata[accession] != values:
                raise AnalysisError("Conflicting submissions metadata for one accession")
            continue
        metadata[accession] = values
        if row["form"] != "10-K":
            continue
        if not isinstance(row["reportDate"], str):
            raise AnalysisError("Invalid submissions report date")
        matching = by_accession.get((accession, row["reportDate"]))
        if not matching:
            continue  # Comparative facts' fy refers to the filing, not their own fiscal period.
        filed = _date(row["filingDate"])
        if _date(row["reportDate"]) > filed:
            raise AnalysisError("Reporting date is later than filing date")
        if timestamp(_available_from(row)) > cutoff:
            continue
        if any(c["filed"] != row["filingDate"] for c in matching):
            raise AnalysisError("Fact filing date disagrees with submissions metadata")
        selected.setdefault(accession, (row, matching))
    if not selected:
        raise Unavailable("Expected one available original annual filing; found 0")
    if len(selected) != 1:
        raise AnalysisError(f"Expected one available original annual filing; found {len(selected)}")
    row, matching = next(iter(selected.values()))
    document = row["primaryDocument"]
    if not isinstance(document, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]*\.html?", document
    ):
        raise AnalysisError("Invalid filing primary document name")
    accession = row["accessionNumber"]
    filing = {
        "accession": accession,
        "form": "10-K",
        "filed": row["filingDate"],
        "acceptance_datetime_raw": row["acceptanceDateTime"],
        "available_from": _available_from(row),
        "availability_policy": AVAILABILITY,
        "report_date": row["reportDate"],
        "source_url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
        f"{accession.replace('-', '')}/{document}",
        "evidence": row["evidence"],
    }
    return filing, matching


def _select_fact(
    rows: list[dict], metric: str, filing: dict, start: str | None, end: str, fiscal_year: int
) -> dict:
    selected = [
        row
        for row in rows
        if row.get("accn") == filing["accession"]
        and row.get("end") == end
        and row.get("start") == start
        and row.get("form") == "10-K"
    ]
    if not selected:
        raise MissingInput(f"Missing {metric} for exact period {start or 'instant'} to {end}")
    for row in selected:
        if row.get("filed") != filing["filed"]:
            raise AnalysisError(f"Inconsistent filing date for {metric}")
        if row.get("fp") != "FY" or type(row.get("fy")) is not int or row["fy"] != fiscal_year:
            raise AnalysisError(f"Inconsistent fiscal context for {metric}")
        value = row.get("val")
        if isinstance(value, bool) or not isinstance(value, int | Decimal):
            raise AnalysisError(f"Non-numeric fact for {metric}")
        if not Decimal(value).is_finite():
            raise AnalysisError(f"Non-finite fact for {metric}")
        if abs(Decimal(value).as_tuple().exponent) > 256 or Decimal(value).adjusted() > 256:
            raise AnalysisError("Calculation exceeds supported Decimal precision/range")
    # Identical duplicates can differ only in optional SEC frame annotations.
    distinct = {(row["concept"], Decimal(row["val"])) for row in selected}
    if len(distinct) != 1:
        raise AnalysisError(
            f"Ambiguous {metric}: conflicting values or multiple accounting concepts"
        )
    row = selected[0]
    return {
        "value": format(Decimal(row["val"]), "f"),
        "unit": row["currency"],
        "concept": row["concept"],
        "period_start": start,
        "period_end": end,
        "accession": filing["accession"],
        "filed": filing["filed"],
        "available_from": filing["available_from"],
        "filing_url": filing["source_url"],
        "evidence": [item["evidence"] for item in selected],
    }


def _percentage(numerator: Decimal, denominator: Decimal, formula: str, inputs: list[str]) -> dict:
    if denominator <= 0:
        raise MissingInput("Percentage denominator must be positive")
    with localcontext(Context(prec=34, rounding=ROUND_HALF_EVEN)):
        try:
            value = numerator / denominator * Decimal(100)
            displayed = format(value.quantize(Decimal("0.01")), ".2f")
        except DecimalException as exc:
            raise AnalysisError("Calculation exceeds supported Decimal precision/range") from exc
        return {
            "value": format(value, "f"),
            "unit": "percent",
            "display_value": displayed,
            "formula": formula,
            "inputs": inputs,
            "arithmetic": "Decimal; precision=34; ROUND_HALF_EVEN; display=2 decimal places",
        }


def analyze(
    session: EvidenceSession,
    *,
    ticker: str,
    fiscal_year: int,
    as_of: str,
    currency: str = "USD",
    metrics: list[str] | None = None,
) -> dict:
    """Compute requested metrics or fail explicitly; never return partial success."""
    if not isinstance(ticker, str):
        raise AnalysisError("Ticker must be text")
    ticker = ticker.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,14}", ticker):
        raise AnalysisError("Invalid ticker")
    if (
        isinstance(fiscal_year, bool)
        or not isinstance(fiscal_year, int)
        or not 1900 <= fiscal_year <= 9998
    ):
        raise AnalysisError("Fiscal year must be an integer between 1900 and 9998")
    if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
        raise AnalysisError("Currency must be a three-letter uppercase code")
    cutoff = timestamp(as_of).isoformat()
    if metrics is not None and (
        not isinstance(metrics, list) or any(not isinstance(metric, str) for metric in metrics)
    ):
        raise AnalysisError("Metrics must be an array of names")
    metrics = list(dict.fromkeys(METRICS if metrics is None else metrics))
    if not metrics or any(metric not in METRICS for metric in metrics):
        raise AnalysisError("Unknown or empty metric selection")
    session.set_query(
        {
            "ticker": ticker,
            "fiscal_year": fiscal_year,
            "currency": currency,
            "as_of": cutoff,
            "metrics": metrics,
        }
    )
    company = _resolve(session, ticker)
    payload, source = session.fetch(
        f"https://data.sec.gov/api/xbrl/companyfacts/CIK{company['cik']}.json"
    )
    payload = _mapping(payload, "companyfacts")
    if _cik(payload.get("cik")) != company["cik"]:
        raise AnalysisError("Companyfacts CIK does not match resolved company")
    facts = _mapping(_mapping(payload.get("facts"), "facts").get("us-gaap"), "us-gaap facts")
    revenue_rows = _entries(facts, "revenue", currency, source)
    filing, current_rows = _select_filing(
        session, company["cik"], revenue_rows, fiscal_year, cutoff
    )
    starts = {row["start"] for row in current_rows}
    if len(starts) != 1:
        raise AnalysisError("Ambiguous annual reporting period start")
    start, end = next(iter(starts)), filing["report_date"]
    needed = {"revenue"} | (set(metrics) & set(CONCEPTS))
    if "net_profit_margin" in metrics:
        needed.add("net_income")
    extracted = {}
    for metric in CONCEPTS:
        if metric in needed:
            extracted[metric] = _select_fact(
                _entries(facts, metric, currency, source),
                metric,
                filing,
                start if metric in DURATION_METRICS else None,
                end,
                fiscal_year,
            )
    calculations = {}
    if "net_profit_margin" in metrics:
        calculations["net_profit_margin"] = _percentage(
            Decimal(extracted["net_income"]["value"]),
            Decimal(extracted["revenue"]["value"]),
            "net_income / revenue * 100",
            ["net_income", "revenue"],
        )
    if "revenue_growth" in metrics:
        if _date(start) == date.min:
            raise AnalysisError("Missing immediately preceding annual revenue period")
        previous_end = (_date(start) - timedelta(days=1)).isoformat()
        previous_rows = [
            row
            for row in revenue_rows
            if row.get("accn") == filing["accession"]
            and row.get("end") == previous_end
            and _annual(row)
        ]
        previous_starts = {row["start"] for row in previous_rows}
        if not previous_starts:
            raise MissingInput("Missing or ambiguous immediately preceding annual revenue period")
        if len(previous_starts) != 1:
            raise AnalysisError("Missing or ambiguous immediately preceding annual revenue period")
        previous = _select_fact(
            previous_rows,
            "previous_revenue",
            filing,
            next(iter(previous_starts)),
            previous_end,
            fiscal_year,
        )
        if previous["concept"] != extracted["revenue"]["concept"]:
            raise AnalysisError("Revenue growth requires the same accounting concept in both years")
        extracted["previous_revenue"] = previous
        with localcontext(Context(prec=34, rounding=ROUND_HALF_EVEN)):
            change = Decimal(extracted["revenue"]["value"]) - Decimal(previous["value"])
            calculations["revenue_growth"] = _percentage(
                change,
                Decimal(previous["value"]),
                "(revenue - previous_revenue) / previous_revenue * 100",
                ["revenue", "previous_revenue"],
            )
    return {
        "schema_version": 1,
        "selection_policy": POLICY,
        "query": session.query,
        "company": company,
        "filing": filing,
        "period": {
            "fiscal_year": fiscal_year,
            "start": start,
            "end": end,
            "days": (_date(end) - _date(start)).days + 1,
        },
        "facts": extracted,
        "calculations": calculations,
        "sources": session.sources,
        "limitations": [
            "Original 10-K only; amendments and later restatements are excluded.",
            "Cutoff uses conservative daily availability; intraday timing is not established.",
            "Current API snapshots and ticker membership are not historical vintages.",
            "SEC companyfacts contains entity-wide standard XBRL concepts, not every custom fact.",
            "Growth uses the same filing's comparative revenue; week counts are not normalized.",
        ],
    }
