"""Evidence-linked annual factor observations, cross-sectional ranks and formation panels."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, DecimalException, localcontext

from financial_evidence_engine.evidence import AnalysisError, Unavailable, timestamp
from financial_evidence_engine.planning import TICKER
from financial_evidence_engine.store import annual

# Symbolic inputs are looked up in verified statement data, never evaluated as code.
FORMULAS = {
    "revenue_growth": (
        "(revenue - previous_revenue) / previous_revenue * 100",
        ("revenue", "previous_revenue"),
        "percent",
    ),
    "net_profit_margin": ("net_income / revenue * 100", ("net_income", "revenue"), "percent"),
    "operating_cash_flow": ("operating_cash_flow", ("operating_cash_flow",), "currency"),
    "cash_flow_margin": (
        "operating_cash_flow / revenue * 100",
        ("operating_cash_flow", "revenue"),
        "percent",
    ),
    "cash_conversion": (
        "operating_cash_flow / net_income",
        ("operating_cash_flow", "net_income"),
        "x",
    ),
    "liabilities_to_assets": (
        "total_liabilities / total_assets * 100",
        ("total_liabilities", "total_assets"),
        "percent",
    ),
    "financial_leverage": (
        "average_assets / average_equity",
        ("total_assets", "prior.total_assets", "shareholders_equity", "prior.shareholders_equity"),
        "x",
    ),
    "return_on_assets": (
        "net_income / average_assets * 100",
        ("net_income", "total_assets", "prior.total_assets"),
        "percent",
    ),
    "return_on_equity": (
        "net_income / average_equity * 100",
        ("net_income", "shareholders_equity", "prior.shareholders_equity"),
        "percent",
    ),
}
LOWER = {"financial_leverage", "liabilities_to_assets"}
DEFAULT_WEIGHTS = {
    k: "1"
    for k in ("revenue_growth", "net_profit_margin", "cash_flow_margin", "liabilities_to_assets")
}
CONTEXT = Context(prec=34, rounding=ROUND_HALF_EVEN)


def _weights(weights: dict | None) -> dict[str, Decimal]:
    settings = DEFAULT_WEIGHTS if weights is None else weights
    if not isinstance(settings, dict) or not settings or set(settings) - FORMULAS.keys():
        raise AnalysisError("Unknown or empty factor selection")
    try:
        selected = {}
        # Decimal addition at finite precision is sensitive to iteration order.
        for name, value in sorted(settings.items()):
            if not isinstance(value, str) or len(value) > 24:
                raise ValueError
            w = Decimal(value)
            if not w.is_finite() or not 0 < w <= 1000 or w.as_tuple().exponent < -8:
                raise ValueError
            selected[name] = w
        return selected
    except (ValueError, DecimalException) as exc:
        raise AnalysisError("Use positive decimal factor weights up to 1000") from exc


def _calculate(name: str, inputs: list[Decimal]) -> Decimal:
    if name == "operating_cash_flow":
        return inputs[0]
    if name == "revenue_growth":
        top, bottom = inputs[0] - inputs[1], inputs[1]
    elif name in ("return_on_assets", "return_on_equity", "financial_leverage"):
        balances = inputs if name == "financial_leverage" else inputs[1:]
        if any(v <= 0 for v in balances):
            raise Unavailable("Both opening and closing balances must be positive")
        top = (inputs[0] + inputs[1]) / 2 if name == "financial_leverage" else inputs[0]
        bottom = (inputs[-1] + inputs[-2]) / 2
    else:
        top, bottom = inputs
    if bottom <= 0:
        raise Unavailable("Nonpositive denominator")
    value = top / bottom
    return value * 100 if FORMULAS[name][2] == "percent" else value


def _provenance(selection, prefix: str) -> tuple[dict, dict]:
    """Expose each input once. Composite scores point to these same evidence-backed factors."""
    source = next(iter(selection.observations.values()))
    filing = source["filing"]
    metadata = {
        "cik": source["company"]["cik"],
        "currency": source["query"]["currency"],
        "period": source["period"],
        "accession": filing["accession"],
        "filing_url": filing["source_url"],
        "available_from": filing["available_from"],
        "filed": filing["filed"],
        "acceptance_datetime_raw": filing["acceptance_datetime_raw"],
    }
    facts = {}
    for bundle_id, observation in selection.observations.items():
        captured_at = max(timestamp(s["retrieved_at"]) for s in observation["sources"])
        for key, fact in observation["facts"].items():
            if prefix and key not in ("total_assets", "shareholders_equity"):
                continue
            facts.setdefault(
                prefix + key,
                {**fact, "bundle_id": bundle_id, "captured_at": captured_at.isoformat()},
            )
    return metadata, facts


def _company(db, ticker: str, year: int, as_of: str, observed_only: bool) -> dict:
    current = annual(db, ticker, year, as_of, observed_only=observed_only)
    metadata, facts = _provenance(current, "")
    prior_metadata = None
    prior_error = "Opening balance unavailable"
    try:
        if year <= 1900:
            raise Unavailable("Beginning of supported history")
        prior = annual(db, ticker, year - 1, as_of, observed_only=observed_only)
        prior_metadata, prior_facts = _provenance(prior, "prior.")
        if (
            prior_metadata["cik"] != metadata["cik"]
            or prior_metadata["currency"] != metadata["currency"]
        ):
            raise AnalysisError("Incompatible prior company identity or currency")
        start = date.fromisoformat(metadata["period"]["start"])
        if start - date.fromisoformat(prior_metadata["period"]["end"]) != timedelta(days=1):
            raise Unavailable("Prior annual reporting period is not adjacent")
        facts.update(prior_facts)
    except Unavailable as exc:
        prior_error = str(exc)
        prior_metadata = None

    factors = {}
    for name, (formula, keys, unit) in FORMULAS.items():
        config = {
            "formula": formula,
            "inputs": list(keys),
            "direction": "low" if name in LOWER else "high",
            "unit": metadata["currency"] if unit == "currency" else unit,
        }
        try:
            missing = [k for k in keys if k not in facts]
            if missing:
                reason = (
                    prior_error
                    if prior_metadata is None and missing[0].startswith("prior.")
                    else ("Missing compatible inputs: " + ", ".join(missing))
                )
                raise Unavailable(reason)
            if len({facts[k]["unit"] for k in keys}) != 1:
                raise AnalysisError("Incompatible units in factor inputs")
            values = [Decimal(facts[k]["value"]) for k in keys]
            value = _calculate(name, values)
            available = max(timestamp(facts[k]["available_from"]) for k in keys)
            captured = max(timestamp(facts[k]["captured_at"]) for k in keys)
            eligible = max(available, captured) if observed_only else available
            factors[name] = {
                **config,
                "value": format(value, "f"),
                "available_from": available.isoformat(),
                "captured_at": captured.isoformat(),
                "eligible_from": eligible.isoformat(),
            }
        except Unavailable as exc:
            factors[name] = {**config, "value": None, "reason": str(exc)}
    return {
        "ticker": ticker,
        **metadata,
        "prior": prior_metadata,
        "facts": facts,
        "factors": factors,
    }


def _standardize(values: dict[str, Decimal], low: bool = False) -> tuple[dict, dict]:
    """Population z-score, favorable direction positive, with shared competition ranks."""
    n = len(values)
    if not n:
        return {"count": 0, "mean": None, "stddev": None}, {}
    ordered = sorted(values.values())
    # Do not lose a small spread to rounding a large common offset. Allow enough
    # significant digits for the full input range before rounding published values.
    span = max(v.adjusted() for v in ordered) - min(v.as_tuple().exponent for v in ordered) + 1
    with localcontext(CONTEXT) as ctx:
        ctx.prec = max(CONTEXT.prec, span) + 8
        mean = sum(ordered) / n
        sigma = (sum((v - mean) ** 2 for v in ordered) / n).sqrt()
        output = {}
        for ticker, amount in values.items():
            z = Decimal(0) if sigma == 0 else ((mean - amount) if low else (amount - mean)) / sigma
            rank = 1 + sum(other < amount if low else other > amount for other in ordered)
            output[ticker] = {
                "z": format(CONTEXT.plus(z), "f") if n >= 2 else None,
                "rank": rank if n >= 2 else None,
            }
        return {
            "count": n,
            "mean": format(CONTEXT.plus(mean), "f"),
            "stddev": format(CONTEXT.plus(sigma), "f"),
        }, output


def _rank(rows: list[dict], weights: dict[str, Decimal]) -> dict:
    stats = {}
    for name in FORMULAS:
        raw = {
            r["ticker"]: Decimal(r["factors"][name]["value"])
            for r in rows
            if r["factors"][name]["value"] is not None
        }
        stats[name], normalized = _standardize(raw, name in LOWER)
        for row in rows:
            row["factors"][name].update(normalized.get(row["ticker"], {"rank": None, "z": None}))
    complete = [r for r in rows if all(r["factors"][k]["value"] is not None for k in weights)]
    scores = {}
    if len(complete) >= 2:
        # Normalize composite components on the same complete set, with no imputed returns.
        components = {
            k: _standardize(
                {r["ticker"]: Decimal(r["factors"][k]["value"]) for r in complete}, k in LOWER
            )[1]
            for k in weights
        }
        for row in complete:
            t = row["ticker"]
            scores[t] = sum(Decimal(components[k][t]["z"]) * w for k, w in weights.items()) / sum(
                weights.values()
            )
    _, ranks = _standardize(scores)
    for row in rows:
        t = row["ticker"]
        if t in scores:
            row["composite"] = {
                "value": format(scores[t], "f"),
                "rank": ranks[t]["rank"],
                "component_z": {k: components[k][t]["z"] for k in weights},
            }
        else:
            row["composite"] = {
                "value": None,
                "rank": None,
                "reason": "Need at least two complete companies"
                if row in complete
                else "Missing required factor",
            }
    return {"factor_statistics": stats, "complete_count": len(complete)}


def screen(
    db,
    tickers: list[str],
    fiscal_year: int,
    as_of: str,
    *,
    weights: dict | None = None,
    observed_only: bool = False,
) -> dict:
    if (
        not isinstance(tickers, list)
        or not 1 <= len(tickers) <= 50
        or any(not isinstance(t, str) or not TICKER.fullmatch(t.upper()) for t in tickers)
        or len(set(t.upper() for t in tickers)) != len(tickers)
    ):
        raise AnalysisError("Select 1-50 unique tickers")
    tickers = [t.upper() for t in tickers]
    selected = _weights(weights)
    rows, missing = [], []
    with localcontext(CONTEXT):
        for ticker in tickers:
            try:
                rows.append(_company(db, ticker, fiscal_year, as_of, observed_only))
            except Unavailable as exc:
                missing.append({"ticker": ticker, "reason": str(exc)})
            except DecimalException as exc:
                raise AnalysisError("Unsupported factor precision") from exc
        if len({r["currency"] for r in rows}) > 1:
            raise AnalysisError("Incompatible currencies across the universe")
        if len({r["cik"] for r in rows}) != len(rows):
            raise AnalysisError("Repeated issuer in universe, select one ticker per CIK")
        summary = _rank(rows, selected)
    return {
        "as_of": timestamp(as_of).isoformat(),
        "fiscal_year": fiscal_year,
        "universe": tickers,
        "time_basis": "observed_snapshots" if observed_only else "filing_availability",
        "weights": {k: format(v, "f") for k, v in selected.items()},
        "rows": rows,
        "missing": missing,
        "normalization": "population z, favorable sign, complete-case weighted mean",
        "scope": "User-selected annual fundamentals only. No market data or returns.",
        **summary,
    }


def formation_panel(
    db, schedule: list[dict], *, weights: dict | None = None, observed_only: bool = False
) -> dict:
    """Create dated research inputs. No prices, trades, costs or performance are inferred."""
    if not isinstance(schedule, list) or not 1 <= len(schedule) <= 50:
        raise AnalysisError("Expected 1-50 ordered formation dates")
    history = []
    last = None
    issuers = {}
    for entry in schedule:
        if not isinstance(entry, dict) or set(entry) != {
            "tickers",
            "fiscal_year",
            "as_of",
            "membership_as_of",
        }:
            raise AnalysisError("Invalid formation schedule fields")
        cutoff = timestamp(entry["as_of"])
        if last is not None and cutoff <= last:
            raise AnalysisError("Formation cutoffs must increase strictly")
        membership = entry["membership_as_of"]
        if membership is not None and timestamp(membership) > cutoff:
            raise AnalysisError("Future universe membership is forbidden")
        item = screen(
            db,
            entry["tickers"],
            entry["fiscal_year"],
            entry["as_of"],
            weights=weights,
            observed_only=observed_only,
        )
        for row in item["rows"]:
            if issuers.setdefault(row["ticker"], row["cik"]) != row["cik"]:
                raise AnalysisError("Ticker maps to different issuers across formation dates")
        item["membership_as_of"] = membership
        item["membership_basis"] = "user_declared" if membership else "unverified_static_selection"
        history.append(item)
        last = cutoff
    return {"kind": "formation_inputs_only", "formations": history}
