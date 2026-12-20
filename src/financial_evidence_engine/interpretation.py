"""A closed grammar for the annual research profile. No inferred peer list or cutoff."""

from __future__ import annotations

import re

from financial_evidence_engine.analyst import _redact
from financial_evidence_engine.composition import (
    RESEARCH_VERSION,
    THRESHOLD,
    Composition,
    GraphError,
    Node,
    report,
)
from financial_evidence_engine.planning import PHRASES, QUESTION_WORDS

# Input is bounded and these placeholders cannot occur in a question. Each group
# (issuer list @, fiscal years #, metrics ~) must occur exactly once in the frame.
_METRIC = re.compile(r"\b(?:" + "|".join(f"(?P<{k}>{p})" for k, p in PHRASES.items()) + r")\b")
_CURRENCY = re.compile(
    r"(?:,? (?i:using|in|reported in|denominated in|with currency) ([A-Z]{3}|(?i:usd))"
    r"|,? \(([A-Z]{3})\)|,? (?i:(USD)))$"
)
_SYMBOL = re.compile(
    r"(?<![\w$.])(?:\$([A-Za-z0-9][A-Za-z0-9.-]{0,14})|"
    r"([A-Z](?:[A-Z0-9.-]{0,13}[A-Z0-9])?))\b"
)
_RESERVED = QUESTION_WORDS | {
    "RANK",
    "ORDER",
    "SORT",
    "FILTER",
    "SCREEN",
    "FIND",
    "TREND",
    "TRENDS",
    "TRACK",
    "CFO",
    "PP",
    "EPS",
    "CAGR",
    "ROA",
    "ROE",
    "EBITDA",
    "OR",
    "NOT",
    "USD",
    "Q1",
    "Q2",
    "Q3",
    "Q4",
}
_JOIN = r"(?:, *(?:and )?| (?:and|&|versus|vs\.?) )"
_YEARS = re.compile(
    r"\b(?:fys?|fiscal years?) *[0-9]{4}\b"
    r"(?:(?:" + _JOIN + r"| (?:to|through) | *- *)(?:(?:fys?|fiscal years?) *)?[0-9]{4}\b)*"
)
_RANK = r"(?:rank|order|sort|list in order)"
_SCREEN = (
    r"(?:screen|filter|find|identify|list|select|show|which)"
    r"(?: (?:of|among|companies|issuers|tickers|me|only))*"
)
_REPORT = (
    r"(?:show|display|compare|report|list|give|provide|present|retrieve|get|tell|calculate|"
    r"tabulate|what (?:are|were|is|was)|how did|track|trend)(?: me)?"
)
_OPERATORS = {
    ">=": "ge",
    "at least": "ge",
    "no less than": "ge",
    "greater than or equal to": "ge",
    "<=": "le",
    "at most": "le",
    "no more than": "le",
    "less than or equal to": "le",
    ">": "gt",
    "above": "gt",
    "over": "gt",
    "greater than": "gt",
    "more than": "gt",
    "<": "lt",
    "below": "lt",
    "under": "lt",
    "less than": "lt",
    "=": "eq",
    "equal to": "eq",
    "exactly": "eq",
}
_CONDITION = re.compile(
    r"~ *(?:(?:is|was|of|by) )?("
    + "|".join(map(re.escape, _OPERATORS))
    + r") *("
    + THRESHOLD.pattern
    + r") *(%|percent\b)?"
)
_TRANSLATE = str.maketrans({"’": "'", "–": "-", "—": "-", "≥": ">=", "≤": "<=", "−": "-"})


def _unsupported(message="Unsupported research question. Use a structured annual graph."):
    raise GraphError("unsupported_question", message)


def _scope(text):
    tickers = []

    def symbol(match):
        explicit, bare = match.groups()
        if bare and (bare in _RESERVED or re.fullmatch(r"FY[0-9]*(?:-(?:FY)?[0-9]{4})?", bare)):
            return bare
        tickers.append((explicit or bare).upper())
        return "@"

    text = _SYMBOL.sub(symbol, text).lower()
    text = re.sub(r"@(?:" + _JOIN + r"@)+", "@", text)
    text = text.replace("(@)", "@").replace("@'s", "@")
    periods = list(_YEARS.finditer(text))
    if not periods or not tickers:
        raise GraphError("ambiguous_request", "Specify ticker symbols and explicit fiscal years")
    if text.count("@") != 1 or len(periods) != 1:
        raise GraphError("ambiguous_request", "Specify one issuer list and one fiscal year group")
    period = periods[0]
    years = [int(y) for y in re.findall(r"[0-9]{4}", period[0])]
    if re.search(r"\b(to|through)\b|-", period[0]):
        if len(years) != 2 or not 1 <= years[1] - years[0] <= 4:
            raise GraphError("incompatible_period", "Specify an increasing two-to-five-year range")
        years = list(range(years[0], years[1] + 1))
    text = text[: period.start()] + "#" + text[period.end() :]
    return text.replace("(#)", "#"), tuple(tickers), years


def _frame(text, *, conditions=False):
    """Require full consumption. Never discard a modifier, negation or second scope."""
    links = r"for|in|over|across|among|of|on|from|between|during|by|the|their|annual|each of"
    if conditions:
        links += r"|with|where|whose|that|have|had|has|having|meet|meeting|reported"
    parts = text.replace(",", " ").split()
    if sorted(p for p in parts if p in ("@", "#", "~")) != ["#", "@", "~"]:
        _unsupported()
    if not re.fullmatch(rf"(?:(?:(?:{links}) ){{0,4}}[@#~] ?){{3}}", " ".join(parts)):
        _unsupported()


def _graph(tickers, currency, nodes):
    graph = Composition(tickers, currency, tuple(nodes), nodes[-1].id, RESEARCH_VERSION)
    return Composition.parse(graph.to_dict())


def _rank(text, tickers, years, metrics, currency):
    directions = re.findall(
        r"\b(?:ascending|descending|asc|desc|(?:from )?(?:highest to lowest|lowest to highest|"
        r"high to low|low to high)|highest first|lowest first|largest first|smallest first)\b",
        text,
    )
    if len(directions) != 1:
        raise GraphError("ambiguous_request", "Specify one explicit ranking direction")
    direction = directions[0]
    asc = direction.removeprefix("from ").startswith(("asc", "low", "small"))
    text = re.sub(r"(?:\bin )?" + re.escape(direction) + r"(?: order)?", " ", text)
    text = " ".join(text.split())
    if len(metrics) != 1:
        raise GraphError("ambiguous_request", "Rank one explicit financial measure")
    nodes = [Node("current", "select", metric=metrics[0], year=years[-1])]
    if len(years) == 2:
        if "dollar" in text and currency != "USD":
            raise GraphError("incompatible_unit", "Dollar changes require USD")
        changes = {
            "percentage_points": r"(?:percentage[ -]points?|pp)",
            "relative_growth": r"(?:relative|relative percent|relative percentage)",
            "difference": r"(?:signed|dollar|amount)",
            "absolute_difference": r"absolute",
        }
        for op, word in changes.items():
            name = r"(?:change|difference)" if op != "relative_growth" else r"(?:change|growth)"
            pattern = (
                rf"(?:{word} {name} in ~|~ {name} in {word}|{name} in ~ in {word}|"
                rf"~ {word} {name}|{name} in ~ \({word}\))"
            )
            text, count = re.subn(pattern, "~", text)
            if count:
                nodes += [
                    Node("previous", "select", metric=metrics[0], year=years[0]),
                    Node("change", op, ("current", "previous")),
                ]
                break
        else:
            _unsupported("Specify a percentage-point, relative, signed or absolute change")
    elif len(years) != 1:
        raise GraphError("incompatible_period", "Rank one year or one consecutive change")
    _frame(text)
    nodes.append(Node("rank", "rank", (nodes[-1].id,), direction="asc" if asc else "desc"))
    return _graph(tickers, currency, nodes)


def _screen(text, tickers, years, metrics, currency):
    if len(years) != 1:
        raise GraphError("incompatible_period", "A screen needs one ending fiscal year")
    conditions = list(_CONDITION.finditer(text))
    if not conditions or len(conditions) != len(metrics):
        _unsupported("Give each metric a threshold and specify % for percentages")
    text = _CONDITION.sub("~ ", text)
    text = re.sub(r"~(?: +and +~)+", "~", text)
    _frame(text, conditions=True)
    nodes, filters = [], []
    for index, (metric, match) in enumerate(zip(metrics, conditions, strict=True), 1):
        op, threshold, pct = match.groups()
        percentage = metric in ("revenue_growth", "net_profit_margin")
        if percentage and not pct:
            _unsupported("Percentage predicates require an explicit %")
        if not percentage and pct:
            raise GraphError("incompatible_unit", "Amount predicates require reporting currency")
        key = f"m{index}"
        nodes.append(Node(key, "select", metric=metric, year=years[0]))
        filters.append(f"test{index}")
        nodes.append(
            Node(
                filters[-1],
                "compare",
                (key,),
                operator=_OPERATORS[op],
                threshold=threshold,
                unit="percent" if pct else currency,
            )
        )
    nodes.append(Node("matches", "filter", tuple(filters)))
    return _graph(tickers, currency, nodes)


def parse_research(text: str) -> Composition:
    if not isinstance(text, str) or len(text) > 512 or _redact(text) != text:
        _unsupported()
    text = " ".join(text.translate(_TRANSLATE).split())
    if not text.isascii() or re.search(r"[@#~]|(?:\bas[ -]of\b)|\bor\b", text, re.I):
        _unsupported()
    text = text.removesuffix("?").removesuffix(".")
    money = _CURRENCY.search(text)
    if not money:
        if re.match(r"(rank|filter)\b", text, re.I):
            _unsupported("Specify tickers, fiscal years and reporting currency")
        raise GraphError(
            "ambiguous_request", "End the request with an explicit currency, e.g. in USD"
        )
    currency = next(group for group in money.groups() if group).upper()
    text, tickers, years = _scope(text[: money.start()])
    text = re.sub(r"^(?:please |can you |could you )", "", text)
    text = re.sub(r"\byear-over-year\b", "year over year", text)
    text = re.sub(r"\bnet-profit\b", "net profit", text)
    if re.search(r"(?<!net )\bprofit margins?\b|\bnet loss\b", text):
        raise GraphError("ambiguous_request", "Specify net profit margin or signed net income")
    metrics = [match.lastgroup for match in _METRIC.finditer(text)]
    if not metrics:
        if re.search(r"\bmargins?\b", text):
            raise GraphError("ambiguous_request", "Specify net profit margin")
        _unsupported("Specify a supported annual metric")
    text = _METRIC.sub("~", text)
    if command := re.match(_RANK + " ", text):
        return _rank(text[command.end() :], tickers, years, metrics, currency)
    if re.search(r"\bby #", text):
        raise GraphError("ambiguous_request", "Give the fiscal period and cutoff separately")
    if re.search(r"\b(?:screen|filter|which|where|whose)\b|[<>=]", text) or _CONDITION.search(text):
        if command := re.match(_SCREEN + " ", text):
            return _screen(text[command.end() :], tickers, years, metrics, currency)
        _unsupported()
    command = re.match(_REPORT + " ", text)
    trend = bool(re.search(r"\b(?:trends?|track)\b", text))
    if command:
        if command[0].startswith("how did") and not trend:
            _unsupported("Specify a trend or an explicit change operation")
        text = text[command.end() :]
    elif not trend:
        _unsupported()
    text = re.sub(r"\btrends?\b", " ", text)
    text = " ".join(text.split())
    text = re.sub(r"~(?:" + _JOIN + r"~)+", "~", text).replace("(~)", "~")
    _frame(text)
    return report(tickers, years, metrics, currency=currency, trend=trend)
