"""Fail-closed verification for evaluation, SFT selection and reinforcement learning."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Context, Decimal, InvalidOperation, localcontext
from pathlib import Path

import duckdb

from financial_evidence_engine.benchmark import Truth
from financial_evidence_engine.evidence import AnalysisError, timestamp
from financial_evidence_engine.planning import FACT_METRICS
from financial_evidence_engine.traces import canonical, replay_record


@dataclass(frozen=True)
class Reward:
    correct: str = "1"
    abstain: str = "1"
    wrong: str = "0"
    invalid: str = "-1"
    call_cost: str = "0"

    def __post_init__(self):
        try:
            if any(not isinstance(v, str) or len(v) > 32 for v in asdict(self).values()):
                raise ValueError
            values = [Decimal(v) for v in asdict(self).values()]
            if not all(
                v.is_finite() and v.copy_abs() <= 10 and v.as_tuple().exponent >= -8 for v in values
            ):
                raise ValueError
            correct, abstain, wrong, invalid, cost = values
            if not invalid <= wrong <= 0 < min(correct, abstain) or cost < 0:
                raise ValueError
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise AnalysisError("Invalid reward schedule") from exc

    def value(self, signals: dict, count: int, abstained: bool) -> str:
        if not all(signals[k] for k in ("replay", "temporal", "evidence", "units", "request")):
            return self.invalid
        if not all(signals.values()):
            return self.wrong
        with localcontext(Context(prec=34)):
            base = Decimal(self.abstain if abstained else self.correct)
            return format(max(Decimal(0), base - count * Decimal(self.call_cost)), "f")


def _key(row: dict) -> tuple:
    return row["ticker"], row["fiscal_year"], row["metric"]


def _matches(citations: list, rows: tuple[dict, ...]) -> dict:
    indexed = {_key(row): row for row in rows}
    coverage = len(citations) == len(rows) and {_key(c) for c in citations} == set(indexed)
    flags = {name: coverage for name in ("numbers", "units", "evidence")}
    if not coverage:
        return flags
    for c in citations:
        row = indexed[_key(c)]
        result = row["result"]
        flags["numbers"] &= c["value"] == result.get("display_value", result["value"]) and (
            c["exact_value"] == result["value"]
        )
        flags["units"] &= c["unit"] == result["unit"]
        flags["evidence"] &= all(
            canonical(c[k]) == canonical(row[k])
            for k in (
                "cik",
                "period",
                "accession",
                "filing_url",
                "facts",
                "bundle_ids",
                "filed",
                "available_from",
                "as_of",
                "time_basis",
            )
        )
    return flags


def _tool_policy(tools: list, truth: Truth) -> bool:
    plan = truth.case.plan
    if plan.operation == "abstain":
        return not tools
    required = (
        "compare_companies"
        if len(plan.tickers) > 1
        else "query_financial_fact"
        if plan.metric in FACT_METRICS
        else "calculate_financial_metric"
    )
    if len(tools) != len(plan.years) or {t["arguments"]["fiscal_year"] for t in tools} != set(
        plan.years
    ):
        return False
    for event in tools:
        args = event["arguments"]
        tickers = args["tickers"] if "tickers" in args else [args["ticker"]]
        if (
            event["name"] != required
            or set(tickers) != set(plan.tickers)
            or args["metric"] != plan.metric
        ):
            return False
        eligible = [r for r in truth.rows if r["fiscal_year"] == args["fiscal_year"]]
        if len(eligible) == len(plan.tickers):
            if not event["result"]["ok"]:
                return False
        elif event["result"] != {"ok": False, "error": {"category": "unavailable"}}:
            return False
    return True


def score(record: dict, truth: Truth, db_path: Path, reward: Reward = Reward()) -> dict:
    """Re-execute, then bind all claims and every requested tool to the frozen case."""
    signals = dict.fromkeys(
        (
            "request",
            "replay",
            "temporal",
            "numbers",
            "units",
            "evidence",
            "tool_policy",
            "abstention",
            "operation",
        ),
        False,
    )
    count = 0
    try:
        final = record["final"]
        tools = [e for e in record["events"] if e["kind"] == "tool"]
        decisions = [e["response"] for e in record["events"] if e["kind"] == "model"]
        count = len(tools)
        cutoff = timestamp(truth.case.as_of)
        signals["request"] = (
            record["question"] == truth.case.question
            and record["version"] == 2
            and not record.get("observed_only", False)
        )
        signals["temporal"] = (
            timestamp(record["as_of"]) == cutoff
            and all(timestamp(t["arguments"]["as_of"]) == cutoff for t in tools)
            and all(
                timestamp(c["available_from"]) <= cutoff and timestamp(c["as_of"]) == cutoff
                for c in final.get("citations", []) + final.get("comparison_evidence", [])
            )
        )
        signals["abstention"] = (
            final["status"] == "success" and final["termination_reason"] == truth.termination
        )
        signals["operation"] = (
            bool(decisions)
            and (decisions[-1]["operation"] or "report") == truth.case.plan.operation
        )
        signals["tool_policy"] = _tool_policy(tools, truth)
        claims = _matches(final.get("citations", []), truth.expected())
        peers = (
            truth.rows
            if (
                truth.termination == "completed"
                and truth.case.plan.operation in ("highest", "lowest")
            )
            else ()
        )
        comparison = _matches(final.get("comparison_evidence", []), peers)
        for name in claims:
            signals[name] = claims[name] and comparison[name]
        signals["replay"] = replay_record(record, db_path)["answer_replay"] == "pass"
    except (
        AnalysisError,
        OSError,
        duckdb.Error,
        KeyError,
        IndexError,
        ValueError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
    ):
        signals["replay"] = False
    verified = all(signals.values())
    return {
        "verified": verified,
        "signals": signals,
        "reward": reward.value(signals, count, truth.termination != "completed"),
        "tool_calls": count,
    }
