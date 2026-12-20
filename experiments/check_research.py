"""Check the four published v3 examples from statement anchors, without Filivra or DuckDB."""

import hashlib
import io
import json
from fractions import Fraction
from pathlib import Path
from zipfile import ZipFile

if __package__:
    from .check_composition import ANCHORS, ISSUERS, check_decimal, inspect_claims, measure, require
else:
    from check_composition import ANCHORS, ISSUERS, check_decimal, inspect_claims, measure, require

ROOT = Path(__file__).resolve().parent / "research-v1"
PINS = {
    "annual-report": "28e5ab539df70cbdab959dd10ead265d459e09f95587403b86baf39e50d68c30",
    "margin-trend": "36ebb271c764e4a2046b8a4a3e6b02f27bf37dc5f1b84be2e4bf3357194abc2f",
    "screen": "e1933ba6b0c69b92af6036b48e49f223645d0f07b51d80d56f748dd2efdffafc",
    "missing-input": "eb13772b083b3428d4a656c1c7d42502d3393821316e65d6e8e0f9262cba689d",
}
ANNUAL = [
    "revenue",
    "net_income",
    "net_profit_margin",
    "operating_cash_flow",
    "total_assets",
    "total_liabilities",
    "shareholders_equity",
]


def check_report(record, metrics, anchors):
    final, nodes = record["trajectory"]["final"], record["proof"]["nodes"]
    result = final["result"]
    require([r["ticker"] for r in result["rows"]] == list(ISSUERS), "Universe changed")
    require(len(result["columns"]) == (14 if metrics == ANNUAL else 6), "Wrong width")
    for row in result["rows"]:
        ticker = row["ticker"]
        expected = {}
        for index, metric in enumerate(metrics, 1):
            for year in (2023, 2024):
                key = f"m{index}_{year}"
                amount = measure(anchors[f"{ticker}-{year}"], metric)
                unit = "percent" if metric == "net_profit_margin" else "USD"
                expected[key] = (unit, amount)
            if metrics != ANNUAL:
                diff = amount - measure(anchors[f"{ticker}-2023"], metric)
                expected[f"change{index}_2024"] = ("pp" if unit == "percent" else "USD", diff)
        require(list(expected) == result["columns"], "Unexpected column order")
        require(row["value"].keys() == expected.keys(), "Wrong cells")
        for key, (unit, value) in expected.items():
            require(nodes[key]["type"]["unit"] == unit, "Incorrect column unit")
            stored = row["value"][key]
            require(stored == nodes[key]["rows"][ticker]["value"], "Different intermediate")
            if unit == "USD":
                require(Fraction(stored) == value, "Wrong monetary amount")
            else:
                check_decimal(stored, value)


def check(name):
    with (ROOT / (name + ".zip")).open("rb") as stream:
        data = stream.read(3 * 1024 * 1024)
        require(not stream.read(1) and hashlib.sha256(data).hexdigest() == PINS[name], "Wrong ZIP")
    anchors = json.loads(ANCHORS.read_bytes())
    with ZipFile(io.BytesIO(data)) as z:
        record = json.loads(z.read("execution.json"))
        operands = inspect_claims(z, record, anchors)
    require(record["request"]["as_of"] == "2025-06-01T00:00:00+00:00", "Wrong cutoff")
    final = record["trajectory"]["final"]
    if name in ("annual-report", "margin-trend"):
        metrics = ANNUAL if name == "annual-report" else ["revenue", "net_profit_margin"]
        check_report(record, metrics, anchors)
    elif name == "screen":
        expected = []
        for ticker in ISSUERS:
            anchor = anchors[ticker + "-2024"]
            if (
                measure(anchor, "net_profit_margin") > 28
                and measure(anchor, "revenue_growth") >= 10
            ):
                expected.append(ticker)
        require(final["result"]["included"] == expected, "Wrong screen membership")
        excluded = [t for t in ISSUERS if t not in expected]
        require(final["result"]["excluded"] == excluded, "Wrong exclusions")
    else:
        require(final["result"] is None and final["coverage"] == "partial", "Misleading answer")
        require(final["covered"] == list(ISSUERS), "Unexpected partial coverage")
        require(
            len(final["failures"]) == 2
            and all(
                e["ticker"] == "NVDA" and e["code"] == "missing_evidence" for e in final["failures"]
            ),
            "Missing issuer not reported",
        )
    return {
        "claims": len(record["proof"]["claims"]),
        "operands": operands,
        "coverage": final["coverage"],
    }


if __name__ == "__main__":
    print(json.dumps({name: check(name) for name in PINS}, indent=2))
