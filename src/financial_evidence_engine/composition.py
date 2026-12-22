"""A bounded, typed annual plan. Only host-defined operations can consume a claim."""

from __future__ import annotations

import operator
import re
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, Inexact, localcontext

from financial_evidence_engine.analysis import DURATION_METRICS, METRICS, _percentage
from financial_evidence_engine.analyst import _check_measurement, _citation, _redact
from financial_evidence_engine.evidence import AnalysisError, Unavailable, timestamp
from financial_evidence_engine.planning import fact_issue, normalize_ticker, paired_question
from financial_evidence_engine.proof import claim_graph
from financial_evidence_engine.store import annual, selection_checks
from financial_evidence_engine.traces import seal

VERSION = "fee-composition-v1"
RESEARCH_VERSION = "fee-composition-v2"
PAIRED_VERSION = "fee-composition-v3"
MAX_NODES = 16
MAX_DEPTH = 8
IDENTIFIER = re.compile(r"[a-z][a-z0-9_]{0,23}")
ARITHMETIC = "Decimal precision 34, ROUND_HALF_EVEN, no display rounding between nodes"


PREDICATES = {
    "gt": operator.gt,
    "ge": operator.ge,
    "lt": operator.lt,
    "le": operator.le,
    "eq": operator.eq,
}
RATIOS = {
    ("net_income", "revenue"),
    ("operating_cash_flow", "revenue"),
    ("total_liabilities", "total_assets"),
}
CHANGES = ("percentage_points", "difference", "absolute_difference", "relative_growth")
NUMERIC = ("amount", "percentage", "percentage_points", "ratio")
THRESHOLD = re.compile(r"-?(?:0|[1-9][0-9]{0,23})(?:\.[0-9]{1,12})?")


class GraphError(AnalysisError):
    """Invalid or unsupported structured requests fail before reading financial data."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _identifier(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) and _redact(value) == value


@dataclass(frozen=True)
class Node:
    id: str
    op: str
    inputs: tuple[str, ...] = ()
    metric: str | None = None
    year: int | None = None
    direction: str | None = None
    operator: str | None = None
    threshold: str | None = None
    unit: str | None = None
    ticker: str | None = None

    @classmethod
    def parse(cls, obj, *, allow_report=False, paired=False):
        if not isinstance(obj, dict) or not _identifier(obj.get("id")):
            raise GraphError("invalid_node", "Expected a short lowercase operation identifier")
        op = obj.get("op")
        if op == "select":
            required = {"id", "op", "metric", "year"}
            if paired:
                required.add("ticker")
                try:
                    obj = {**obj, "ticker": normalize_ticker(obj.get("ticker"))}
                except AnalysisError as exc:
                    raise GraphError("invalid_universe", "Each operand needs an issuer") from exc
            if set(obj) != required or obj["metric"] not in METRICS:
                raise GraphError(
                    "invalid_selection", "Expected an annual financial metric and year"
                )
            if type(obj["year"]) is not int or not 1900 <= obj["year"] <= 9998:
                raise GraphError("invalid_period", "Expected a fiscal year")
            return cls(**obj)
        fields = {"id", "op", "inputs"}
        if paired and op not in ("report", *CHANGES):
            raise GraphError("unsupported_operation", "Unsupported paired operation")
        if (
            paired
            and op in ("absolute_difference", "relative_growth", "percentage_points")
            and "direction" in obj
        ):
            fields.add("direction")
            if obj["direction"] not in ("higher", "lower"):
                raise GraphError("invalid_direction", "Expected a higher or lower premise")
        if op not in (*CHANGES, "rank", "ratio", "compare", "filter") and not (
            allow_report and op == "report"
        ):
            raise GraphError("unsupported_operation", "Unsupported composition operation")
        refs = obj.get("inputs")
        limit = MAX_NODES - 1 if op == "report" else 4
        if not isinstance(refs, list) or not 1 <= len(refs) <= limit:
            raise GraphError("invalid_inputs", f"Expected one to {limit} input references")
        if op == "rank":
            fields.add("direction")
            if obj.get("direction") not in ("asc", "desc"):
                raise GraphError("invalid_direction", "Specify ascending or descending order")
            arity = 1
        elif op in CHANGES or op == "ratio":
            arity = 2
        elif op == "compare":
            fields.add("operator")
            if not isinstance(obj.get("operator"), str) or obj["operator"] not in PREDICATES:
                raise GraphError("invalid_predicate", "Specify a supported comparison operator")
            if len(refs) == 1:
                fields.update(("threshold", "unit"))
                if (
                    not isinstance(obj.get("threshold"), str)
                    or not THRESHOLD.fullmatch(obj["threshold"])
                    or not isinstance(obj.get("unit"), str)
                ):
                    raise GraphError(
                        "invalid_threshold", "Supply a bounded decimal string and unit"
                    )
                arity = 1
            else:
                arity = 2
        else:  # filter or report
            arity = len(refs)
        if (
            set(obj) != fields
            or len(refs) != arity
            or not all(_identifier(r) for r in refs)
            or len(set(refs)) != len(refs)
        ):
            raise GraphError("invalid_inputs", "Invalid operation fields or input references")
        return cls(**{**obj, "inputs": tuple(refs)})

    def to_dict(self):
        obj = {k: v for k, v in asdict(self).items() if v is not None}
        if not isinstance(self.inputs, tuple):
            raise GraphError("invalid_inputs", "Expected a tuple of input node identifiers")
        if self.op == "select" and not self.inputs:
            del obj["inputs"]
        else:
            obj["inputs"] = list(self.inputs)
        return obj


@dataclass(frozen=True)
class Series:
    """Financial meaning and fiscal basis of one value per issuer."""

    kind: str
    unit: str
    measure: str
    context: str
    years: tuple[int, ...]

    def to_dict(self):
        return {**asdict(self), "years": list(self.years)}


def _signature(node: Node, args: list[Series], currency: str) -> Series:
    if node.op == "select":
        metric = node.metric
        pct = metric in ("net_profit_margin", "revenue_growth")
        context = "duration" if pct or metric in DURATION_METRICS else "instant"
        return Series(
            "percentage" if pct else "amount",
            "percent" if pct else currency,
            metric,
            context,
            (node.year,),
        )
    left = args[0]
    if node.op == "filter":
        if any(s.kind != "predicate" for s in args):
            raise GraphError("incompatible_input", "Filter accepts only validated predicates")
        if len({s.years[-1] for s in args}) != 1:
            raise GraphError("incompatible_period", "Predicates must share an ending fiscal year")
        years = tuple(sorted({year for s in args for year in s.years}))
        return Series("selection", "membership", "all predicates", "issuer", years)
    if any(s.kind not in NUMERIC for s in args):
        raise GraphError("incompatible_input", "Operation requires numerical series")
    if node.op == "report":
        # A report displays separate columns. It never adds or compares unlike cells.
        if len(set(args)) != len(args):
            raise GraphError("duplicate_column", "Report columns must describe distinct series")
        years = tuple(sorted({year for s in args for year in s.years}))
        return Series("report", "by_column", "annual report", "issuer", years)
    if node.op == "rank":
        return Series("ranking", left.unit, left.measure, left.context, left.years)
    if node.op == "compare" and len(args) == 1:
        if left.unit != node.unit:
            raise GraphError("incompatible_unit", "Threshold unit differs from financial input")
        return Series("predicate", "boolean", left.measure, left.context, left.years)
    right = args[1]
    if node.op == "ratio":
        if left.kind != "amount" or right.kind != "amount":
            raise GraphError("incompatible_unit", "Ratios require two monetary amounts")
        if left.context != right.context or (left.measure, right.measure) not in RATIOS:
            raise GraphError("incompatible_context", "Unsupported ratio or accounting basis")
        if len(left.years) != 1 or left.years != right.years:
            raise GraphError("incompatible_period", "Ratios require the same fiscal year")
        return Series("ratio", "x", left.measure + " / " + right.measure, left.context, left.years)
    if left.kind != right.kind or left.unit != right.unit:
        raise GraphError("incompatible_unit", "Operands require matching units")
    if node.op == "percentage_points" and left.kind != "percentage":
        raise GraphError("incompatible_unit", "Percentage-point changes require percentages")
    if node.op in ("difference", "absolute_difference") and left.kind not in ("amount", "ratio"):
        raise GraphError("incompatible_unit", "Use percentage_points for changes in percentages")
    if left.context != right.context or left.measure != right.measure:
        raise GraphError("incompatible_context", "Operands require the same financial measure")
    if len(left.years) != 1 or right.years != (left.years[0] - 1,):
        raise GraphError(
            "incompatible_period", "Supply [current, previous] consecutive fiscal years"
        )
    years = right.years + left.years
    if node.op == "compare":
        return Series("predicate", "boolean", left.measure, left.context, years)
    if node.op == "relative_growth":
        return Series(
            "percentage", "percent", "relative growth in " + left.measure, left.context, years
        )
    if node.op == "percentage_points":
        return Series("percentage_points", "pp", "change in " + left.measure, left.context, years)
    return Series(left.kind, left.unit, node.op + " in " + left.measure, left.context, years)


@dataclass(frozen=True)
class Composition:
    tickers: tuple[str, ...]
    currency: str
    nodes: tuple[Node, ...]
    output: str
    version: str = VERSION

    @classmethod
    def parse(cls, obj) -> Composition:
        fields = {"version", "tickers", "currency", "nodes", "output"}
        version = obj.get("version") if isinstance(obj, dict) else None
        if version in (RESEARCH_VERSION, PAIRED_VERSION):
            fields.add("coverage_policy")
            if obj.get("coverage_policy") != "complete":
                raise GraphError("invalid_schema", "Reports require complete coverage")
        if version not in (VERSION, RESEARCH_VERSION, PAIRED_VERSION) or set(obj) != fields:
            raise GraphError("invalid_schema", "Expected a supported composition request")
        tickers = obj["tickers"]
        if not isinstance(tickers, list) or not 1 <= len(tickers) <= 10:
            raise GraphError("invalid_universe", "Declare one to ten distinct ticker symbols")
        try:
            tickers = [normalize_ticker(t) for t in tickers]
        except AnalysisError as exc:
            raise GraphError("invalid_universe", "Invalid ticker") from exc
        if any(_redact(t) != t for t in tickers) or len(set(tickers)) != len(tickers):
            raise GraphError("invalid_universe", "Declare one to ten distinct ticker symbols")
        currency = obj["currency"]
        if not (version == PAIRED_VERSION and currency == "reported") and (
            not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency)
        ):
            raise GraphError("invalid_currency", "Declare a three-letter reporting currency")
        nodes = obj["nodes"]
        if not isinstance(nodes, list) or not 1 <= len(nodes) <= MAX_NODES:
            raise GraphError("graph_size", "Specify one to sixteen operations")
        if not _identifier(obj["output"]):
            raise GraphError("invalid_output", "Specify one output operation")
        parsed = tuple(
            Node.parse(n, allow_report=version != VERSION, paired=version == PAIRED_VERSION)
            for n in nodes
        )
        graph = cls(tuple(tickers), currency, parsed, obj["output"], version)
        graph.schedule()
        if len(graph.years) > 5 or len(graph.selections) > 32:
            raise GraphError("graph_size", "Limit scope to five years and 32 issuer-years")
        return graph

    @property
    def years(self):
        return tuple(sorted({n.year for n in self.nodes if n.op == "select"}))

    @property
    def selections(self):
        if self.version == PAIRED_VERSION:
            return tuple((n.ticker, n.year) for n in self.nodes if n.op == "select")
        return tuple((ticker, year) for ticker in self.tickers for year in self.years)

    def to_dict(self):
        if (
            not isinstance(self.tickers, tuple)
            or not isinstance(self.nodes, tuple)
            or not all(isinstance(n, Node) for n in self.nodes)
        ):
            raise GraphError("invalid_schema", "Use Composition.parse to load a JSON request")
        return {
            "version": self.version,
            **({"coverage_policy": "complete"} if self.version != VERSION else {}),
            "tickers": list(self.tickers),
            "currency": self.currency,
            "nodes": [n.to_dict() for n in self.nodes],
            "output": self.output,
        }

    def schedule(self) -> list[tuple[Node, Series]]:
        """Visit dependencies in declared input order. No hidden or ignored operations."""
        index = {n.id: n for n in self.nodes}
        if len(index) != len(self.nodes):
            raise GraphError("duplicate_node", "Operation identifiers must be unique")
        active, depths, types = set(), {}, {}

        def visit(key):
            if key not in index:
                raise GraphError("unknown_dependency", "Unknown output or operation dependency")
            if key in active:
                raise GraphError("cycle", "Cyclic operation dependency")
            if key in depths:
                return
            active.add(key)
            node = index[key]
            for parent in node.inputs:
                visit(parent)
            active.remove(key)
            depths[key] = 1 + max((depths[p] for p in node.inputs), default=0)
            if depths[key] > MAX_DEPTH:
                raise GraphError("graph_depth", "Operation depth exceeds eight")
            if node.op == "rank" and len(self.tickers) < 2:
                raise GraphError("invalid_universe", "Ranking requires at least two issuer symbols")

        visit(self.output)
        if len(depths) != len(index):
            raise GraphError("unreachable_node", "All operations must contribute to the output")
        for key in depths:
            node = index[key]
            args = [types[p] for p in node.inputs]
            if self.version == PAIRED_VERSION and key == self.output:
                types[key] = self._paired_type(node, [index[p] for p in node.inputs], args)
            else:
                if self.version == PAIRED_VERSION and node.op != "select":
                    raise GraphError(
                        "invalid_inputs", "Paired inputs must be individual selections"
                    )
                types[key] = _signature(node, args, self.currency)
        return [(index[key], series) for key, series in types.items()]

    def _paired_type(self, root, leaves, args):
        """A closed scalar reduction over explicitly identified issuer-period cells."""
        if len(leaves) < 2 or len(set(self.selections)) != len(leaves):
            raise GraphError("invalid_inputs", "Specify distinct issuer-period operands")
        if set(self.tickers) != {leaf.ticker for leaf in leaves}:
            raise GraphError(
                "invalid_universe", "Operands must cover exactly the declared universe"
            )
        if len({s.measure for s in args}) != 1:
            raise GraphError("incompatible_context", "Compare one financial measure at a time")
        left = args[0]
        years = tuple(leaf.year for leaf in leaves)
        if root.op == "report":
            return Series("pairs", left.unit, left.measure, left.context, years)
        if leaves[0].ticker == leaves[1].ticker and abs(years[0] - years[1]) != 1:
            raise GraphError("incompatible_period", "Changes require consecutive fiscal years")
        if root.op == "relative_growth":
            kind, unit = "percentage", "percent"
        elif root.op == "percentage_points" and left.kind == "percentage":
            kind, unit = "percentage_points", "pp"
        elif root.op in ("difference", "absolute_difference") and left.kind == "amount":
            kind, unit = left.kind, left.unit
        else:
            raise GraphError("incompatible_unit", "Use percentage points for percentage gaps")
        return Series(kind, unit, root.op + " in " + left.measure, left.context, years)


def report(
    tickers: list[str] | tuple[str, ...],
    years: list[int] | tuple[int, ...],
    metrics: list[str] | tuple[str, ...],
    *,
    currency: str = "USD",
    trend: bool = False,
) -> Composition:
    """Build a strict, chronological panel. Trends add signed adjacent-year changes."""
    if not isinstance(tickers, (list, tuple)) or not 1 <= len(tickers) <= 10:
        raise GraphError("invalid_universe", "Provide an ordered list of issuer symbols")
    if (
        not isinstance(years, (list, tuple))
        or not 1 <= len(years) <= 5
        or not all(type(y) is int and 1900 <= y <= 9998 for y in years)
        or len(set(years)) != len(years)
    ):
        raise GraphError("invalid_period", "Specify one to five distinct fiscal years")
    if (
        not isinstance(metrics, (list, tuple))
        or not 1 <= len(metrics) <= len(METRICS)
        or not all(m in METRICS for m in metrics)
        or len(set(metrics)) != len(metrics)
    ):
        raise GraphError("invalid_selection", "Specify distinct supported metrics")
    if type(trend) is not bool:
        raise GraphError("invalid_schema", "Trend must be a boolean")
    periods = sorted(years)
    if trend and (len(periods) < 2 or periods[-1] - periods[0] + 1 != len(periods)):
        raise GraphError("incompatible_period", "Trends require consecutive fiscal years")
    nodes = []
    for index, metric in enumerate(metrics, 1):
        prior = None
        for year in periods:
            key = f"m{index}_{year}"
            nodes.append(Node(key, "select", metric=metric, year=year))
            if trend and prior:
                op = (
                    "percentage_points"
                    if metric in ("net_profit_margin", "revenue_growth")
                    else "difference"
                )
                nodes.append(Node(f"change{index}_{year}", op, (key, prior)))
            prior = key
    nodes.append(Node("report", "report", tuple(n.id for n in nodes)))
    graph = Composition(tuple(tickers), currency, tuple(nodes), "report", RESEARCH_VERSION)
    return Composition.parse(graph.to_dict())


def interpret(text: str, *, legacy=False, rc2=False) -> Composition:
    """Resolve only the bounded research grammar, independent of coverage or answers."""
    if not legacy and isinstance(text, str) and len(text) <= 512 and (issue := fact_issue(text)):
        raise GraphError(*issue)
    if not legacy and not rc2 and isinstance(text, str):
        from financial_evidence_engine.interpretation import monetary_reference

        if monetary_reference(text):
            raise GraphError(
                "unsupported_question", "Price adjustment requires a separate price index"
            )
    if not legacy and paired_question(text):
        from financial_evidence_engine.interpretation import parse_pair

        return parse_pair(text, rc2=rc2)
    try:
        return parse_question(text)
    except GraphError as exc:
        if exc.code != "unsupported_question":
            raise
    from financial_evidence_engine.interpretation import parse_research

    return parse_research(text, legacy=legacy)


def is_composed_question(text) -> bool:
    if not isinstance(text, str):
        return False
    # Reserve the original rank/filter entry points and explicit research formulations.
    # A normal single-metric analyst question without a currency retains its v1 path.
    return bool(
        paired_question(text)
        or re.match(r"\s*(?:please\s+)?(?:rank|sort|order|filter|screen|track|trend)\b", text, re.I)
        or re.search(r"\btrends?\b", text, re.I)
        or re.search(
            r"(?:\b(?:in|using|currency)\s+[A-Z]{3}\b|\bUSD\b|\([A-Z]{3}\))\s*[.?]?\s*$", text
        )
        or re.search(r"\busd\s*[.?]?\s*$", text, re.I)
    )


def parse_question(text: str) -> Composition:
    """Two full-string forms. No implicit universe, direction, cutoff or threshold units."""
    if not isinstance(text, str) or len(text) > 512 or not text.isascii() or _redact(text) != text:
        raise GraphError("unsupported_question", "Invalid compositional question")
    question = " ".join(text.split())
    ticker = r"\$[A-Z0-9][A-Z0-9.-]{0,14}"
    universe = rf"(?P<issuers>{ticker}(?:, ?{ticker}){{0,9}})"
    currency = r" using (?P<currency>[A-Z]{3})[.?]?"
    flags = re.IGNORECASE | re.ASCII
    change = re.fullmatch(
        "rank " + universe + r" by net profit margin change in percentage points from "
        r"FY([0-9]{4}) to FY([0-9]{4}) (ascending|descending)" + currency,
        question,
        flags,
    )
    screen = re.fullmatch(
        "filter "
        + universe
        + r" for FY([0-9]{4}) revenue growth at least ("
        + THRESHOLD.pattern
        + r")% and net profit margin at least ("
        + THRESHOLD.pattern
        + r")%"
        + currency,
        question,
        flags,
    )
    match = change or screen
    if not match:
        raise GraphError(
            "unsupported_question",
            "Specify exact rank or filter syntax, explicit tickers, fiscal years and currency",
        )
    if change:
        nodes = [
            Node("prior", "select", metric="net_profit_margin", year=int(change[2])),
            Node("current", "select", metric="net_profit_margin", year=int(change[3])),
            Node("change", "percentage_points", ("current", "prior")),
            Node(
                "leaders",
                "rank",
                ("change",),
                direction="asc" if change[4].lower() == "ascending" else "desc",
            ),
        ]
    else:
        year = int(screen[2])
        nodes = [
            Node("growth", "select", metric="revenue_growth", year=year),
            Node("margin", "select", metric="net_profit_margin", year=year),
            Node(
                "fast", "compare", ("growth",), operator="ge", threshold=screen[3], unit="percent"
            ),
            Node(
                "profitable",
                "compare",
                ("margin",),
                operator="ge",
                threshold=screen[4],
                unit="percent",
            ),
            Node("eligible", "filter", ("fast", "profitable")),
        ]
    tickers = tuple(t.strip()[1:].upper() for t in match["issuers"].split(","))
    return Composition.parse(
        Composition(tickers, match["currency"].upper(), tuple(nodes), nodes[-1].id).to_dict()
    )


def _scope(plan, observations):
    """Exclude future observations before resolving identities or validating currencies."""
    issuers, errors, by_cik = [], {}, {}
    for ticker in plan.tickers:
        eligible = [o for o in observations if o["ticker"] == ticker and not o["exclusions"]]
        ids = sorted({o["cik"] for o in eligible})
        issuers.append(
            {
                "ticker": ticker,
                "ciks": ids,
                "evidence": "absent" if not ids else "resolved" if len(ids) == 1 else "ambiguous",
            }
        )
        if len(ids) > 1:
            errors[ticker] = "identity_conflict"
        elif ids:
            other = by_cik.setdefault(ids[0], ticker)
            if other != ticker:
                errors[ticker] = errors[other] = "identity_conflict"
        if plan.currency != "reported" and any(o["currency"] != plan.currency for o in eligible):
            errors[ticker] = "unit_conflict"
    if (
        plan.currency == "reported"
        and len({o["currency"] for o in observations if not o["exclusions"]}) > 1
    ):
        errors.update(dict.fromkeys(plan.tickers, "unit_conflict"))
    return issuers, errors


def _selection(db, ticker, year, as_of, observed, candidates):
    eligible = [o for o in candidates if not o["exclusions"]]
    if not eligible:
        reasons = {reason for o in candidates for reason in o["exclusions"]}
        if not reasons:
            return "missing_evidence"
        return (
            "capture_after_cutoff"
            if any(o["exclusions"] == ["capture_after_cutoff"] for o in candidates)
            else "filing_after_cutoff"
        )
    try:
        item = annual(db, ticker, year, as_of, observed_only=observed)
    except AnalysisError as exc:
        if str(exc).startswith(("Ambiguous", "Conflicting")):
            return "conflicting_observations"
        raise
    if set(item.observations) != {o["bundle_id"] for o in eligible}:
        raise AnalysisError("Annual evidence and candidate set diverged")
    return item, selection_checks(item)


def _leaf(selection, ticker, node, claims):
    if isinstance(selection, str):
        return {"error": selection}
    item, checks = selection
    try:
        row = item.metric(node.metric)
    except Unavailable as exc:
        return {"error": "invalid_denominator" if "denominator" in str(exc) else "missing_operands"}
    try:
        _check_measurement(
            row, ticker, node.year, node.metric, timestamp(item.as_of), item.observed_only
        )
    except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
        raise AnalysisError("Invalid composed financial observation") from exc
    claims.append({"measurement": row, **claim_graph(item, row, checks)})
    return {"value": row["result"]["value"], "claims": [len(claims) - 1]}


def _period_check(current, previous, claims):
    """Like-for-like changes require aligned original fiscal years and stable concepts."""
    for new, old in zip(current["claims"], previous["claims"], strict=True):
        newer, older = (claims[i]["measurement"] for i in (new, old))
        if (
            newer["cik"] != older["cik"]
            or newer["metric"] != older["metric"]
            or newer["fiscal_year"] != older["fiscal_year"] + 1
            or date.fromisoformat(newer["period"]["start"])
            != date.fromisoformat(older["period"]["end"]) + timedelta(days=1)
        ):
            return "incompatible_period"
        for name, fact in newer["facts"].items():
            if fact["concept"] != older["facts"][name]["concept"]:
                return "incompatible_concept"
    return None


def _compute(node, args, claims, input_type):
    """Evaluate a single issuer. Never round intermediate results for display."""
    blocked = [key for key, row in zip(node.inputs, args, strict=True) if "error" in row]
    if blocked:
        return {"error": "dependency_failed", "blocked_by": blocked}
    refs = list(dict.fromkeys(i for cell in args for i in cell["claims"]))
    if node.op == "report":
        values = {key: row["value"] for key, row in zip(node.inputs, args, strict=True)}
        return {"claims": refs, "value": values}
    if node.op == "rank":
        return {"claims": refs, "value": args[0]["value"]}
    if node.op == "filter":
        return {"claims": refs, "value": all(cell["value"] for cell in args)}
    left = Decimal(args[0]["value"])
    right = Decimal(args[1]["value"] if len(args) == 2 else node.threshold)
    if node.op == "ratio":
        rows = [claims[i]["measurement"] for i in refs]
        if (
            len(
                {(r["cik"], r["accession"], r["period"]["start"], r["period"]["end"]) for r in rows}
            )
            != 1
        ):
            return {"error": "incompatible_period"}
        if right <= 0:
            return {"error": "invalid_denominator"}
        with localcontext(Context(prec=34, rounding=ROUND_HALF_EVEN)):
            return {"claims": refs, "value": format(left / right, "f")}
    if len(args) == 2 and (problem := _period_check(*args, claims)):
        return {"error": problem}
    if node.op == "compare":
        return {"claims": refs, "value": PREDICATES[node.operator](left, right)}
    computed = _change(node.op, left, right, input_type["kind"], input_type["unit"])
    if "error" not in computed:
        computed["claims"] = refs
    return computed


def _change(op, left, right, kind, unit):
    """Numerical kernel after period, measure and unit validation."""
    with localcontext(Context(prec=34, rounding=ROUND_HALF_EVEN)) as ctx:
        # Never silently round a monetary difference to fit the working precision.
        ctx.traps[Inexact] = kind == "amount"
        try:
            delta = left - right
        except Inexact:
            return {"error": "calculation_range"}
        if op == "relative_growth":
            if right <= 0:
                return {"error": "invalid_denominator"}
            ctx.traps[Inexact] = False
            try:
                growth = _percentage(
                    delta, right, "(current - previous) / previous * 100", ["current", "previous"]
                )
            except AnalysisError:
                return {"error": "calculation_range"}
            return {
                "value": growth["value"],
                "difference": {
                    "value": format(delta, "f"),
                    "unit": "pp" if unit == "percent" else unit,
                },
                "ratio": {"value": format(delta / right, "f"), "unit": "x"},
            }
        if op == "absolute_difference":
            delta = delta.copy_abs()
        return {"value": format(delta, "f")}


def _rank(rows, direction):
    """Competition ranking. Ties share a rank, with ticker used only for presentation."""
    order = sorted(
        sorted(rows), key=lambda t: Decimal(rows[t]["value"]), reverse=direction == "desc"
    )
    rank, last = 0, None
    for position, ticker in enumerate(order, 1):
        value = Decimal(rows[ticker]["value"])
        if value != last:
            rank = position
        last = value
        rows[ticker]["rank"] = rank
    return order


def _paired_change(root, cells, claims, basis):
    """Preserve the order of the question. The second operand is the relative base."""
    refs = [cell["claims"][0] for cell in cells]
    a, b = (claims[i]["measurement"] for i in refs)
    if a["cik"] == b["cik"]:
        current, previous = sorted(cells, key=lambda c: c["fiscal_year"], reverse=True)
        if issue := _period_check(current, previous, claims):
            return {"error": issue}
    if any(f["concept"] != b["facts"][k]["concept"] for k, f in a["facts"].items()):
        return {"error": "incompatible_concept"}
    left, right = (Decimal(cell["value"]) for cell in cells)
    if (root.direction == "higher" and left <= right) or (
        root.direction == "lower" and left >= right
    ):
        return {"error": "false_premise"}
    computed = _change(root.op, left, right, basis["kind"], basis["unit"])
    if "error" not in computed:
        computed["claims"] = refs
        if root.direction and root.op != "absolute_difference":
            computed["signed_value"] = computed["value"]
            computed["value"] = format(Decimal(computed["value"]).copy_abs(), "f")
    return computed


def _reduce_pairs(root, series, nodes, claims, failures):
    """Finish an explicitly scoped graph without forming issuer × period combinations."""
    cells, labels = [], []
    for ref in root.inputs:
        node = nodes[ref]
        symbol, year = node["ticker"], node["year"]
        labels.append(f"{symbol} FY{year}")
        cells.append({"ticker": symbol, "fiscal_year": year, **node["rows"][symbol]})
    covered = [label for label, cell in zip(labels, cells, strict=True) if "error" not in cell]
    complete = len(covered) == len(cells)
    status = "complete" if complete else "partial" if covered else "unavailable"
    unit = series.unit
    if root.op == "report":
        rows = dict(zip(labels, cells, strict=True))
        formula = "Report only the ordered issuer-year selections"
    else:
        formula = {
            "absolute_difference": "abs(first − second)",
            "difference": "first − second",
            "percentage_points": "first percent − second percent",
            "relative_growth": "(first − second) ÷ positive second × 100",
        }[root.op]
        if root.direction:
            formula += f" · magnitude only if first is {root.direction}"
        key = " vs ".join(labels)
        if complete:
            computed = _paired_change(root, cells, claims, nodes[root.inputs[0]]["type"])
            if "error" in computed:
                failures.append({"node": root.id, "ticker": key, "code": computed["error"]})
                status = "unavailable"
        else:
            computed = {"error": "dependency_failed"}
        rows = {key: {"label": key, **computed}}
    nodes[root.id] = {
        **root.to_dict(),
        "type": series.to_dict(),
        "formula": formula,
        "status": status,
        "rows": rows,
    }
    result = {"unit": unit, "rows": list(rows.values())} if status == "complete" else None
    answer = ""
    citations = []
    if result:
        subject = series.measure.replace("_", " ")
        if root.direction:
            subject += f" ({root.direction})"
        answer = " ".join(
            f"{label} {subject}: {row['value']} {unit}." for label, row in rows.items()
        )
        citations = [
            _citation(claims[cell["claims"][0]]["measurement"], ref)
            for cell, ref in zip(cells, root.inputs, strict=True)
        ]
    else:
        answer = "Comparison withheld. " + ", ".join(f["code"].replace("_", " ") for f in failures)
    return {
        "status": "success" if result else "abstained",
        "coverage": status,
        "termination_reason": "completed" if result else failures[0]["code"],
        "covered": covered,
        "failures": failures,
        "result": result,
        "answer": answer,
        "citations": citations,
        "comparison_evidence": [],
    }


def evaluate(db, plan: Composition, observations, as_of, observed_only):
    """Build typed result rows and attach each selected value to its annual proof."""
    issuers, errors = _scope(plan, observations)
    if plan.currency == "reported":
        currencies = {o["currency"] for o in observations if not o["exclusions"]}
        if len(currencies) == 1:
            plan = replace(plan, currency=currencies.pop())
    selections, leaves = {}, {}
    nodes, claims, failures = {}, [], []
    for node, series in plan.schedule():
        if plan.version == PAIRED_VERSION and node.id == plan.output:
            final = _reduce_pairs(node, series, nodes, claims, failures)
            return issuers, _proof_graph(plan, nodes, claims), final
        rows = {}
        scope = (node.ticker,) if node.ticker else plan.tickers
        for ticker in scope:
            if node.op == "select":
                key = (ticker, node.year)
                if key not in selections:
                    candidates = [o for o in observations if (o["ticker"], o["fiscal_year"]) == key]
                    selections[key] = errors.get(ticker) or _selection(
                        db, ticker, node.year, as_of, observed_only, candidates
                    )
                leaf = (ticker, node.year, node.metric)
                if leaf not in leaves:
                    leaves[leaf] = _leaf(selections[key], ticker, node, claims)
                cell = leaves[leaf]
            else:
                args = [nodes[ref]["rows"][ticker] for ref in node.inputs]
                cell = _compute(node, args, claims, nodes[node.inputs[0]]["type"])
            rows[ticker] = cell
            if "error" in cell and cell["error"] != "dependency_failed":
                failures.append({"node": node.id, "ticker": ticker, "code": cell["error"]})
        available = sum("error" not in cell for cell in rows.values())
        status = (
            "complete" if available == len(scope) else "partial" if available else "unavailable"
        )
        formula = {
            "select": "annual measurement from original 10-K",
            "ratio": "numerator ÷ positive denominator",
            "difference": "current − previous",
            "absolute_difference": "abs(current − previous)",
            "relative_growth": "(current − previous) ÷ previous × 100",
            "percentage_points": "current percent − previous percent",
            "compare": "input "
            + str(node.operator)
            + (" threshold" if node.threshold is not None else " previous"),
            "filter": "all input predicates are true",
            "report": "independent columns in input order, each retains its own unit and period",
            "rank": "competition rank by unrounded value, ties share rank",
        }[node.op]
        nodes[node.id] = {
            **node.to_dict(),
            "type": series.to_dict(),
            "formula": formula,
            "status": status,
            "rows": rows,
        }
    root = nodes[plan.output]
    rows = root["rows"]
    complete = root["status"] == "complete"
    covered = [ticker for ticker in plan.tickers if "error" not in rows[ticker]]
    order = _rank(rows, root["direction"]) if root["op"] == "rank" and complete else covered
    # A partial series may be inspected, never presented as a complete universe result.
    result = None
    if complete:
        result = {"unit": root["type"]["unit"], "rows": [{"ticker": t, **rows[t]} for t in order]}
        if root["type"]["kind"] == "report":
            result["columns"] = root["inputs"]
        if root["type"]["kind"] == "selection":
            result["included"] = [t for t in order if rows[t]["value"]]
            result["excluded"] = [t for t in order if not rows[t]["value"]]
    final = {
        "status": "success" if complete else "abstained",
        "coverage": root["status"],
        "termination_reason": "completed" if complete else "incomplete_universe",
        "covered": covered,
        "failures": failures,
        "result": result,
    }
    return issuers, _proof_graph(plan, nodes, claims), final


def _proof_graph(plan, nodes, claims):
    return seal(
        {
            "format": plan.version,
            "arithmetic": ARITHMETIC,
            "root": plan.output,
            "order": list(nodes),
            "nodes": nodes,
            "claims": claims,
        }
    )
