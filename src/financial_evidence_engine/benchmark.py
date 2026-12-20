"""Frozen questions, independent reference calculations and evidence-pinned answers."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from pathlib import Path

from financial_evidence_engine.analysis import METRICS
from financial_evidence_engine.evidence import AnalysisError, read_json, timestamp
from financial_evidence_engine.planning import Plan
from financial_evidence_engine.store import annual, connect
from financial_evidence_engine.traces import digest

ROOT = Path(__file__).with_name("benchmarks")
DATASETS = ("annual-v1", "history-v1")
SPLITS = ("train", "dev", "test", "challenge")


@dataclass(frozen=True)
class Case:
    id: str
    split: str
    question: str
    as_of: str
    plan: Plan

    def identity(self) -> str:
        return digest(asdict(self))


@dataclass(frozen=True)
class Truth:
    case: Case
    termination: str
    rows: tuple[dict, ...]
    # A fingerprint of all verified source bundles including pre-filing controls.
    sources: tuple[str, ...]

    def expected(self) -> tuple[dict, ...]:
        if self.termination != "completed":
            return ()
        if self.case.plan.operation == "report":
            return self.rows
        extreme = max if self.case.plan.operation == "highest" else min
        best = extreme(Decimal(r["result"]["value"]) for r in self.rows)
        return tuple(r for r in self.rows if Decimal(r["result"]["value"]) == best)


def load_cases(
    dataset: str = "annual-v1", split: str | None = None, ids: list[str] | None = None
) -> list[Case]:
    if dataset not in DATASETS or split not in (*SPLITS, None):
        raise AnalysisError("Unknown dataset or split")
    source = read_json((ROOT / f"{dataset}.json").read_bytes())
    if source["version"] != dataset:
        raise AnalysisError("Dataset version mismatch")
    cases = []
    for row in source["cases"]:
        if split and row["split"] != split or ids is not None and row["id"] not in ids:
            continue
        plan = Plan.parse(
            {
                "operation": row.get("operation", "report"),
                "metric": row["metric"],
                "tickers": row["tickers"],
                "years": row.get("years", source["default_years"]),
            }
        )
        case = Case(
            row["id"],
            row["split"],
            row["question"],
            row.get("as_of", source["default_as_of"]),
            plan,
        )
        timestamp(case.as_of)
        if (
            case.split not in SPLITS
            or not plan.tickers
            or not plan.years
            or not case.question
            or (plan.operation == "abstain") != (plan.metric == "unsupported")
        ):
            raise AnalysisError("Invalid dataset case")
        cases.append(case)
    if (
        not cases
        or len({c.id for c in cases}) != len(cases)
        or ids is not None
        and len(cases) != len(ids)
    ):
        raise AnalysisError("Empty, duplicate or unknown case selection")
    return cases


def reference_value(anchor: dict, metric: str) -> str:
    """Separate calculation from the production metrics. No answers are supplied to a provider."""
    amounts = anchor["amounts"]
    if metric in METRICS[:6]:
        return amounts[metric]
    with localcontext(Context(prec=60, rounding=ROUND_HALF_EVEN)):
        current = Decimal(amounts["revenue"])
        if metric == "net_profit_margin":
            ratio = Decimal(amounts["net_income"]) * 100 / current
        elif metric == "revenue_growth":
            ratio = (current / Decimal(amounts["previous_revenue"]) - 1) * 100
        else:
            raise AnalysisError("Unknown reference metric")
        return format(ratio.quantize(Decimal("0.01")), ".2f")


def prepare(db_path: Path, cases: list[Case]) -> dict[str, Truth]:
    """Check all seven reference amounts and filing clocks before starting any provider.

    For a negative control, establish that the target actually exists after filing.
    Those later bytes are never used in an answer or sent to a model.
    """
    anchors = read_json((ROOT / "anchors-v1.json").read_bytes())
    checked, truths = {}, {}
    with connect(db_path, read_only=True) as db:
        for case in cases:
            if case.plan.operation == "abstain":
                truths[case.id] = Truth(case, "abstained_unsupported", (), ())
                continue
            rows, sources = [], set()
            unavailable = False
            for year in case.plan.years:
                for ticker in case.plan.tickers:
                    key = f"{ticker}-{year}"
                    if key not in anchors:
                        raise AnalysisError("Missing benchmark anchor")
                    anchor = anchors[key]
                    early = timestamp(case.as_of) < timestamp(anchor["available_from"])
                    when = anchor["available_from"] if early else case.as_of
                    cache_key = key, when
                    if cache_key not in checked:
                        selection = annual(db, ticker, year, when)
                        for item in selection.observations.values():
                            filing, period = item["filing"], item["period"]
                            if (
                                any(
                                    filing[k] != anchor[k]
                                    for k in ("accession", "available_from", "filed")
                                )
                                or any(period[k] != anchor[k] for k in ("start", "end"))
                                or item["company"]["cik"] != anchor["cik"]
                                or item["query"]["currency"] != anchor["currency"]
                                or any(
                                    fact["value"] != anchor["amounts"][name]
                                    for name, fact in item["facts"].items()
                                )
                            ):
                                raise AnalysisError(f"Benchmark anchor mismatch for {key}")
                        if not any(
                            set(item["facts"]) == set(anchor["amounts"])
                            for item in selection.observations.values()
                        ):
                            raise AnalysisError(
                                f"Benchmark requires complete annual evidence for {key}"
                            )
                        checked[cache_key] = selection
                    selection = checked[cache_key]
                    sources.update(selection.observations)
                    if early:
                        unavailable = True
                        continue
                    row = selection.metric(case.plan.metric)
                    value = row["result"].get("display_value", row["result"]["value"])
                    if value != reference_value(anchor, case.plan.metric):
                        raise AnalysisError(f"Independent calculation mismatch for {key}")
                    rows.append(row)
            termination = "abstained_unavailable" if unavailable else "completed"
            truths[case.id] = Truth(case, termination, tuple(rows), tuple(sorted(sources)))
    return truths
