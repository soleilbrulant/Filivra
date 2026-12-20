"""A deterministic dependency graph for each annual claim, replayed from the store."""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from pathlib import Path

from financial_evidence_engine.analysis import METRICS
from financial_evidence_engine.evidence import AnalysisError, evidence_bytes, read_json, timestamp
from financial_evidence_engine.planning import TICKER
from financial_evidence_engine.store import AnnualEvidence, captured_at, panel, selection_checks
from financial_evidence_engine.traces import canonical, digest, seal

FORMAT = "fee-annual-analysis-v1"
LIMIT = 24 * 1024 * 1024


def claim_graph(selection: AnnualEvidence, row: dict, checks: dict) -> dict:
    """Edges point from the computed node to the exact inputs it uses."""
    bundle = row["bundle_ids"][0]
    item = selection.observations[bundle]
    nodes = {}

    def node(key, kind, label, inputs, /, **data):
        if key in nodes or not all(x in nodes for x in inputs):
            raise AnalysisError("Invalid evidence dependency")
        nodes[key] = {"kind": kind, "label": label, "inputs": inputs, "data": data}
        return key

    sources = {}
    for i, source in enumerate(item["sources"]):
        sources[source["source_url"]] = node(
            f"source-{i}", "snapshot", source["source_url"].rsplit("/", 1)[1], [], **source
        )
    company, filing = item["company"], item["filing"]
    node(
        "issuer",
        "identity",
        company["name"],
        [sources[company["evidence"]["source_url"]]],
        **company,
    )
    node(
        "filing",
        "filing",
        filing["accession"],
        ["issuer", sources[filing["evidence"]["source_url"]]],
        **filing,
    )
    node(
        "eligibility",
        "time",
        "Information cutoff",
        ["filing", *sources.values()],
        as_of=row["as_of"],
        basis=row["time_basis"],
        available_from=row["available_from"],
        captured_at=captured_at(item).isoformat(),
        bundle_id=bundle,
        period=row["period"],
    )
    for name, fact in row["facts"].items():
        node(
            name,
            "fact",
            name.replace("_", " ").capitalize(),
            ["filing", sources[fact["source_url"]]],
            **fact,
            references=item["facts"][name]["evidence"],
        )
    result = row["result"]
    metric = row["metric"]
    operand = metric
    if metric in ("net_profit_margin", "revenue_growth"):
        facts = row["facts"]
        with localcontext(Context(prec=34, rounding=ROUND_HALF_EVEN)):
            revenue = Decimal(facts["revenue"]["value"])
            if metric == "revenue_growth":
                denominator = "previous_revenue"
                numerator = "change"
                amount = revenue - Decimal(facts[denominator]["value"])
                node(
                    numerator,
                    "calculation",
                    "Change in revenue",
                    ["revenue", denominator],
                    formula="revenue − previous_revenue",
                    value=format(amount, "f"),
                    unit=facts["revenue"]["unit"],
                )
            else:
                numerator, denominator = "net_income", "revenue"
                amount = Decimal(facts[numerator]["value"])
            ratio = amount / Decimal(facts[denominator]["value"])
            node(
                "ratio",
                "calculation",
                "Ratio",
                [numerator, denominator],
                formula=f"{numerator} ÷ {denominator}",
                value=format(ratio, "f"),
                unit="x",
            )
            value = ratio * Decimal(100)
            if (
                format(value, "f") != result["value"]
                or format(value.quantize(Decimal("0.01")), ".2f") != result["display_value"]
            ):
                raise AnalysisError("Intermediate calculation disagrees with reported result")
            operand = node(
                "percentage",
                "calculation",
                "Convert to percent",
                ["ratio"],
                formula="ratio × 100",
                value=format(value, "f"),
                unit="percent",
                arithmetic=result["arithmetic"],
            )
    elif result != {k: row["facts"][metric][k] for k in ("unit", "value")}:
        raise AnalysisError("Claim disagrees with its source fact")
    node(
        "claim",
        "claim",
        metric.replace("_", " ").capitalize(),
        list(dict.fromkeys([operand, "revenue", "eligibility"])),
        **result,
    )
    node(
        "verification",
        "verification",
        "Filing and claim checks",
        ["claim"],
        checks=checks,
        observations=list(selection.observations),
        claim_agreement="pass",
        scope="The balance sheet and pipeline checks cover the filing.",
    )
    return {"root": "verification", "nodes": nodes}


def analysis_export(db, *, tickers, years, metrics, as_of, observed_only):
    for values, limit, test in (
        (tickers, 20, lambda v: isinstance(v, str) and TICKER.fullmatch(v)),
        (years, 10, lambda v: type(v) is int and 1900 <= v <= 9998),
        (metrics, len(METRICS), lambda v: isinstance(v, str) and v in METRICS),
    ):
        if (
            not isinstance(values, list)
            or not 1 <= len(values) <= limit
            or not all(test(v) for v in values)
            or len(values) != len(set(values))
        ):
            raise AnalysisError("Invalid analysis selection")
    if type(observed_only) is not bool:
        raise AnalysisError("Invalid analysis clock policy")
    request = {
        "tickers": tickers,
        "years": years,
        "metrics": metrics,
        "as_of": timestamp(as_of).isoformat(),
        "observed_only": observed_only,
    }
    selections = {}
    table = panel(db, **request, allow_missing=True, selections=selections)
    if not table["rows"]:
        raise AnalysisError("No eligible claims to export")
    checks = {key: selection_checks(v) for key, v in selections.items()}
    graphs = []
    for row in table["rows"]:
        key = row["ticker"], row["fiscal_year"]
        graphs.append({"measurement": row, **claim_graph(selections[key], row, checks[key])})
    packet = seal(
        {"format": FORMAT, "request": request, "claims": graphs, "missing": table["missing"]}
    )
    if len(canonical(packet)) > LIMIT - 1:
        raise AnalysisError("Reduce the number of companies or years in this export")
    return packet


def filings_for_review(packet: dict) -> list[str]:
    """Separate filing-level reconciliation warnings from claim arithmetic."""
    return sorted(
        {
            c["measurement"]["accession"]
            for c in packet["claims"]
            if any(
                check["status"] != "pass"
                for check in c["nodes"]["verification"]["data"]["checks"].values()
            )
        }
    )


def replay_export(db, path: Path):
    """The file provides bounded query choices only. Rebuild every edge from verified bytes."""
    packet = read_json(evidence_bytes(path, LIMIT))
    if (
        not isinstance(packet, dict)
        or set(packet) != {"format", "request", "claims", "missing", "sha256"}
        or packet["format"] != FORMAT
        or not isinstance(packet["request"], dict)
        or set(packet["request"]) != {"tickers", "years", "metrics", "as_of", "observed_only"}
    ):
        raise AnalysisError("Invalid analysis export format")
    try:
        checksum = digest({k: v for k, v in packet.items() if k != "sha256"})
    except (TypeError, ValueError, RecursionError) as exc:
        raise AnalysisError("Invalid analysis export values") from exc
    if packet["sha256"] != checksum:
        raise AnalysisError("Analysis export checksum mismatch")
    rebuilt = analysis_export(db, **packet["request"])
    if canonical(packet) != canonical(rebuilt):
        raise AnalysisError("Analysis export diverges from current verified evidence")
    return {
        "replay": "pass",
        "sha256": checksum,
        "claims": len(rebuilt["claims"]),
        "missing": len(rebuilt["missing"]),
        "filings_for_review": filings_for_review(rebuilt),
    }
