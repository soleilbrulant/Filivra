"""A closed grammar for the annual research profile. No inferred peer list or cutoff."""

from __future__ import annotations

import re

from financial_evidence_engine.analyst import _redact
from financial_evidence_engine.composition import (
    PAIRED_VERSION,
    RESEARCH_VERSION,
    THRESHOLD,
    Composition,
    GraphError,
    Node,
    report,
)
from financial_evidence_engine.planning import (
    ALIAS_PATTERN,
    ALIASES,
    INLINE_CUTOFF,
    PHRASES,
    QUESTION_WORDS,
    SYMBOL,
    UNSUPPORTED,
    YEAR,
    tickers_in,
)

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


_ISSUERS = {alias: key for key, aliases in ALIASES.items() for alias in aliases}
_DEGREE = r"higher|lower|larger|smaller|greater|more|less|bigger"
_DIRECTION = re.compile(
    rf"(?:by )?(?:(?P<relative>what (?:percent|percentage)|how much in percent)|how much|"
    rf"how many (?P<unit>percentage points?|pp|dollars?)) "
    rf"(?:(?P<degree>{_DEGREE}) )?(?P<body>.+)"
)
_GAP = re.compile(
    r"(?:(?:what (?:is|was)|give(?: me)?|compute|show|calculate|find|report|determine) )?"
    r"(?:the )?(?:(absolute|signed|relative|dollar|percentage point|pp|percent|percentage) )?"
    r"(?:(~) )?(?:difference|gap|spread|delta)(?: in)? (.+)"
)
_AMOUNT_LINKS = re.compile(
    r"\b(?:the|for|of|in|on|during|did|do|was|were|is|are|by|annual|reported|"
    r"report|generate|generated|earn|earned|have|had|at|end|that of)\b"
)
_PAIR_JOIN = re.compile(
    r" (and|with|vs\.?|versus|against|to|relative to|compared (?:to|with)|"
    r"than|minus|exceed(?:ed|s)?|fall below|fell below|over) "
)


def _issuer_symbol(match):
    """Never replace a substring of an explicit symbol or share class."""
    if (match.start() and match.string[match.start() - 1] in "$.-") or (
        match.end() < len(match.string) and match.string[match.end()] in ".-"
    ):
        return match[0]
    return "$" + _ISSUERS[match[0].lower()]


def _pair_slots(text):
    """Tokenize only recognized operands. Retain order, repetitions and all modifiers."""
    if len(text) > 512 or _redact(text) != text:
        _unsupported()
    text = " ".join(text.translate(_TRANSLATE).split()).rstrip("?.")
    if not text.isascii() or re.search(r"[@#~]|[<>;=]", text):
        _unsupported()
    currency = "reported"
    if money := _CURRENCY.search(text):
        currency = next(group for group in money.groups() if group).upper()
        text = text[: money.start()]
    if re.search(r"\b(?:in )?(?:US )?dollars?\b|(?<!\$)\bUSD\b", text, re.I):
        if currency not in ("reported", "USD"):
            raise GraphError("incompatible_unit", "Conflicting currency requirements")
        currency = "USD"
        text = re.sub(r"\b(?:in (?:US )?dollars?|(?:in )?USD)\b", " ", text, flags=re.I)
        text = re.sub(
            r"\bhow many (more|less|fewer) (?:US )?dollars\b", r"how much \1", text, flags=re.I
        )
    if INLINE_CUTOFF.search(text) or re.search(
        r"\b(?:not|never|neither|except|without)\b", text, re.I
    ):
        _unsupported("Supply the cutoff separately and avoid negated or qualified operands")
    if re.search(r"\b(?:loss(?:es)?|deficit|positive|negative)\b", text, re.I):
        raise GraphError("unsupported_premise", "Use signed net income without assuming a loss")
    tickers = []

    def symbol(match):
        explicit, bare = match.groups()
        if bare and (
            bare in _RESERVED or re.fullmatch(r"FY[0-9]*", bare) or UNSUPPORTED.fullmatch(bare)
        ):
            return bare
        tickers.append((explicit or bare).upper())
        return "@"

    # Resolve names to symbols before substituting them, keeping mixed name/ticker order.
    text = ALIAS_PATTERN.sub(_issuer_symbol, text)
    text = _SYMBOL.sub(symbol, text).lower().replace("@'s", "@")
    text = re.sub(r"\bfiscal years? +", "fy", text)
    years = [int(m[1]) for m in YEAR.finditer(text)]
    text = YEAR.sub("#", text).replace("percentage-point", "percentage point")
    text = text.replace("net-profit", "net profit").replace("year-over-year", "year over year")
    if re.search(r"(?<!net )\bprofit margins?\b", text):
        raise GraphError("ambiguous_request", "Specify net profit margin")
    metrics = [m.lastgroup for m in _METRIC.finditer(text)]
    if len(tickers) != 2 or not 1 <= len(years) <= 2:
        raise GraphError("ambiguous_request", "Specify two issuers and one or two fiscal years")
    if not metrics:
        if re.search(r"\b(?:margin|profitability|earnings)\b", text):
            raise GraphError("ambiguous_request", "Specify one exact financial measure")
        _unsupported("Specify one supported annual metric")
    if len(metrics) > 2 or len(set(metrics)) != 1:
        raise GraphError("incompatible_context", "Pair two observations of the same metric")
    frame = " ".join(_METRIC.sub("~", text).replace(",", " ").split())
    if re.search(r"\b(?:more|higher|lower|greater|less|smaller)\b", frame):
        frame = re.sub(
            r"^how much (.+?) in (?:percent|percentage terms)$", r"what percent \1", frame
        )
        frame = re.sub(
            r"^how much (.+?) in percentage points$", r"how many percentage points \1", frame
        )
    return frame.removeprefix("please "), tickers, years, metrics[0], currency


def _pair_operation(frame, metric, *, rc2=False):
    """Identify the operation before assigning any operand to a period."""
    direction = None
    kind = None
    if m := _DIRECTION.fullmatch(frame):
        body = m["body"]
        degree = m["degree"]
        if not degree and (post := re.search(rf" ({_DEGREE}) (?=than|compared)", body)):
            degree = post[1]
            body = body[: post.start()] + body[post.end() - 1 :]
        if degree:
            direction = "lower" if degree in ("lower", "less", "smaller") else "higher"
        elif re.search(r" exceed(?:ed|s)? ", body):
            direction = "higher"
        elif re.search(r" (?:fell|fall) below ", body):
            direction = "lower"
        else:
            raise GraphError("ambiguous_request", "Specify the comparison direction")
        kind = "relative" if m["relative"] else m["unit"] or "absolute"
    elif m := _GAP.fullmatch(frame):
        kind = m[1]
        body = ("~ " if m[2] else "") + m[3]
    elif " minus " in frame or frame.startswith("subtract "):
        body = re.sub(
            r"^(?:(?:what (?:is|was)|calculate|compute|show|give me|subtract) )", "", frame
        )
        kind = "signed"
    else:
        body = re.sub(
            r"^(?:compare only|compare|show|list|give(?: me)?|report|display|"
            r"what (?:were|are|was|is)|provide|retrieve) ",
            "",
            frame,
        )
        kind = "report"
    if re.search(r"\bbetween\b", body):
        if not rc2 and not (
            _GAP.fullmatch(frame)
            and re.fullmatch(r"(?:~ )?between [^@]*@[^@]* and [^@]*@[^@]*", body)
            and body.count("between") == 1
        ):
            _unsupported("Sales between issuers are not independent annual observations")
        if kind in ("relative", "percentage", "percent"):
            raise GraphError("ambiguous_request", "State which operand is the reference")
        body = re.sub(r"\bbetween ", "", body)
    if re.search(r"\b(?:exceeded|exceed|exceeds) by\b", body):
        raise GraphError("ambiguous_request", "Use an active comparison with the subject first")
    percentage = metric in ("net_profit_margin", "revenue_growth")
    if kind == "report":
        op = "report"
    elif kind in ("relative", "percentage", "percent"):
        op = "relative_growth"
    elif kind in ("percentage point", "percentage points", "pp"):
        op = "percentage_points"
    elif percentage:
        raise GraphError("ambiguous_request", "Specify percentage points or relative percent")
    elif kind == "signed":
        op = "difference"
    elif kind in ("dollar", "dollars", "absolute"):
        op = "absolute_difference"
    else:
        raise GraphError("ambiguous_request", "Specify an absolute, signed or relative difference")
    return body, op, direction


# Direction and the bridge between operands have already been consumed.
# Each side must describe one cell, including cases with shared metric/year.
_OPERAND = re.compile(
    r"(?:(?:was|were|is|are|did|does|that of|for|in|of|the) )?"
    r"(?:"
    r"@(?: #)?(?: (?:annual |reported )?~)?(?: (?:in |for |during )?#)?"
    r"|# (?:@(?: ~)?|~ (?:for |of )?@)"
    r"|~ (?:for |of |did |was )?@(?: (?:have|generate|report|earn))?"
    r"(?: (?:in |for |during )?#)?"
    r")"
)


def parse_pair(text: str, *, rc2=False) -> Composition:
    """Two explicitly bound cells, or one common year. Never infer their cross product."""
    frame, tickers, years, metric, currency = _pair_slots(text)
    reverse = frame.startswith("subtract ")
    if reverse:
        if frame.count(" from ") != 1:
            raise GraphError("ambiguous_request", "Use subtract X from Y or X minus Y")
        frame = frame.replace(" from ", " minus ")
    body, op, direction = _pair_operation(frame, metric, rc2=rc2)
    if re.search(r"\bdollars?\b", frame):
        if currency not in ("USD", "reported") or metric in ("revenue_growth", "net_profit_margin"):
            raise GraphError("incompatible_unit", "Dollar differences require USD amounts")
        currency = "USD"
    if body.endswith(" respectively"):
        if op != "report" or len(years) != 2:
            raise GraphError("ambiguous_request", "Specify two matching issuer-year lists")
        if not rc2 and not re.fullmatch(
            r"(?:~ (?:of |for )?)?(?:@ and @ (?:~ )?(?:in |for )?# and #|"
            r"# and # (?:~ )?(?:of |for )?@ and @)(?: ~)? respectively",
            body,
        ):
            _unsupported("Use parallel issuer and fiscal-year lists")
        slots = " ".join(_AMOUNT_LINKS.sub(" ", body.removesuffix(" respectively")).split())
        if not re.fullmatch(
            r"(?:~ )?(?:@ and @ (?:~ )?# and #|# and # (?:~ )?@ and @)(?: ~)?", slots
        ):
            _unsupported()
    else:
        sides = _PAIR_JOIN.split(body)
        if len(sides) != 3:
            raise GraphError("ambiguous_request", "Specify exactly two comparison operands")
        first, join, second = sides
        # A bare transfer or counterparty preposition is not a comparison.
        if (
            not rc2
            and join in ("to", "with")
            and not (frame.startswith("compare ") and "~" in first and "~" in second)
        ):
            _unsupported("Use an explicit comparison of two reported metrics")
        if (
            op == "report"
            and join
            not in (
                "and",
                "with",
                "vs",
                "vs.",
                "versus",
                "against",
                "to",
                "compared to",
                "compared with",
            )
            or op == "relative_growth"
            and join == "and"
            or direction
            and join in ("and", "minus")
            or direction == "lower"
            and join.startswith("exceed")
            or direction == "higher"
            and join in ("fall below", "fell below")
            or join in ("exceed", "exceeded", "exceeds", "fall below", "fell below")
            and not direction
        ):
            raise GraphError("ambiguous_request", "Specify an ordered comparison with one base")
        for side in (first, second):
            if not rc2 and not _OPERAND.fullmatch(side):
                _unsupported("Each comparison operand must identify an annual observation")
            tokens = _AMOUNT_LINKS.sub(" ", side).split()
            if any(t not in ("@", "#", "~") for t in tokens):
                _unsupported("Unsupported qualifier in comparison")
            if (
                tokens.count("@") != 1
                or tokens.count("~") > 1
                or tokens.count("#") > 1
                or len(years) == 2
                and "#" not in tokens
            ):
                raise GraphError("ambiguous_request", "Associate each year with one issuer")
    if len(years) == 1:
        years *= 2
    pairs = list(zip(tickers, years, strict=True))
    if reverse:
        pairs.reverse()
    leaves = [
        Node(key, "select", ticker=t, year=y, metric=metric)
        for key, (t, y) in zip(("first", "second"), pairs, strict=True)
    ]
    root = Node("comparison", op, ("first", "second"), direction=direction)
    return Composition.parse(
        Composition(
            tuple(dict.fromkeys(tickers)), currency, (*leaves, root), root.id, PAIRED_VERSION
        ).to_dict()
    )


def monetary_reference(text):
    """Detect a price basis before any four-digit numeral can become a period."""
    return re.search(
        r"\b(?:constant|real|inflation|deflat\w*|purchasing[ -]power|"
        r"(?:19|20|21)\d{2}[- ]+(?:US )?(?:dollars?|USD|prices))\b",
        text,
        re.I,
    )


def annual_form(text: str) -> bool:
    """Closed single-measure counterpart of _scope and _frame.

    Match each issuer and year exactly once. Only list conjunctions may
    connect issuers. No free stop-word deletion or implicit second scope.
    """
    if len(text) > 512 or re.search(r"[@#~]", text):
        return False
    text = " ".join(text.translate(_TRANSLATE).split()).rstrip("?.")
    if not text.isascii():
        return False
    text = re.sub(r"(?i) (?:in (?:US )?dollars?|in USD|USD)$", "", text)
    symbols = tickers_in(text)
    found = []

    def token(m):
        if m[1] not in symbols:
            return m[0]
        found.append(m[1])
        return "@"

    text = ALIAS_PATTERN.sub(_issuer_symbol, text)
    text = SYMBOL.sub(token, text).lower()
    if found != symbols:
        return False
    text = re.sub(r"@(?:,? (?:inc|corp|corporation)\.?)?(?:'s)?", "@", text)
    text = (
        text.replace("year-over-year", "year over year")
        .replace("net-profit", "net profit")
        .replace("cash-flow", "cash flow")
    )
    text = re.sub(r"\bfiscal years? ", "fy", text)
    text = YEAR.sub("#", text)
    text = re.sub(r"#(?:" + _JOIN + r"#)+", "#", text)
    text = re.sub(r"@(?:(?:" + _JOIN + r"| or | compared to )@)+", "@", text)
    if text.count("#") != 1 or text.count("@") > 1:
        return False
    text = text.removeprefix("please ")
    metric = _METRIC.search(text)
    if text.startswith("how fast ") and (not metric or metric.lastgroup != "revenue_growth"):
        return False
    text, count = _METRIC.subn("~", text)
    if count != 1:
        return False
    # An interactive implicit ranking appends its validated peer list after '?'.
    text = text.replace("? across @", " across @").replace(". across @", " across @")
    rank = (
        r"(?:highest|lowest|largest|smallest|higher|lower|most|least|"
        r"maximum|minimum|greatest|biggest)"
    )
    if re.fullmatch(
        rf"which(?: company| of @)? (?:had|has) (?:the )?{rank} "
        r"(?:# ~|~ (?:in |for )?#)(?:,? (?:across |among )?@)?",
        text,
    ):
        return True
    if re.fullmatch(r"(?:highest|lowest) ~ @ #", text):
        return True
    if not symbols:
        return False
    text = re.sub(
        r"^(?:what (?:was|were|is|are)|how (?:much|large|fast) (?:was|were|is)|"
        r"(?:give|show|tell|provide)(?: me| us)?|report|display|list|find|state|"
        r"retrieve|fetch|get|compare|calculate|present) (?:the )?",
        "",
        text,
    )
    return bool(
        re.fullmatch(
            r"(?:@ # ~|@ ~ (?:(?:for |in |during |at )?(?:both )?#(?: end)?)|"
            r"# @ ~|# ~ (?:of |for |across )?@|~ (?:for |of |across |by )?@ (?:in |for |during )?#|"
            r"~ (?:in |for )?# (?:for |of |across )?@|"
            r"what ~ was reported by @ (?:in |for )?#|"
            r"(?:how much|what) ~ did @ (?:report|generate|earn) (?:in |for )?#|"
            r"how much did @ # ~)",
            text,
        )
    )


def _scope(text):
    tickers = []

    def symbol(match):
        explicit, bare = match.groups()
        if bare and (bare in _RESERVED or re.fullmatch(r"FY[0-9]*(?:-(?:FY)?[0-9]{4})?", bare)):
            return bare
        tickers.append((explicit or bare).upper())
        return "@"

    # Keep the existing uppercase research grammar (including legacy artifacts).
    # Previously unrecognized company names now resolve like their paired forms.
    text = ALIAS_PATTERN.sub(lambda m: m[0] if m[0].isupper() else _issuer_symbol(m), text)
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
    if len(tickers) > 1 and len(years) > 1:
        text = re.sub(r"\bboth +(?=[@#])", "", text)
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


def parse_research(text: str, *, legacy=False) -> Composition:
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
    if not legacy:
        # Metric phrases such as "cash from operations" are already consumed.
        # Bind range words to a fiscal period or an explicit ranking direction.
        scope = re.sub(
            r"from (?:highest to lowest|lowest to highest|high to low|low to high)", "", text
        )
        if re.search(r"\b(?:between|from)\b(?! #)", scope):
            _unsupported("Specify independent issuers and a separate fiscal period")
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
