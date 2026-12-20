"""Read the pinned SEC samples against statement transcriptions using the standard library."""

import hashlib
import io
import json
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent / "composition-v1"
ANCHORS = ROOT.parents[1] / "src/financial_evidence_engine/benchmarks/anchors-v1.json"
ISSUERS = ("AAPL", "MSFT", "GOOGL")
ARCHIVES = {
    "profitability-change": "3233f707eef7ac2c4dadc69e8f91197f3ba763c0a4ddf63e55c26d6bff04aa98",
    "growth-and-margin": "4f18e1af63a06b62e51bc4f2f57381cad2df20c1b73461fc39e567754347bf4a",
    "historical-cutoff": "50c59905f2b6c6ccf0b8183717df692ac564cc6e3981158485afae227f7af074",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_decimal(actual, expected):
    # Tight error bound for the rounded 34-significant-digit intermediates in these samples.
    require(
        isinstance(actual, str) and abs(Fraction(Decimal(actual)) - expected) < Fraction(1, 10**30),
        "Calculation differs from rational reference",
    )


def measure(anchor, metric):
    amounts = {name: int(value) for name, value in anchor["amounts"].items()}
    if metric == "net_profit_margin":
        return Fraction(100 * amounts["net_income"], amounts["revenue"])
    if metric == "revenue_growth":
        old = amounts["previous_revenue"]
        return Fraction(100 * (amounts["revenue"] - old), old)
    return Fraction(amounts[metric])


def inspect_claims(z, record, anchors):
    documents, checked = {}, 0
    cutoff = datetime.fromisoformat(record["request"]["as_of"])
    for claim in record["proof"]["claims"]:
        row = claim["measurement"]
        anchor = anchors[f"{row['ticker']}-{row['fiscal_year']}"]
        require(
            all(row[key] == anchor[key] for key in ("filed", "cik", "accession", "available_from"))
            and row["period"] == {"start": anchor["start"], "end": anchor["end"]},
            "Issuer, filing or period mismatch",
        )
        require(
            datetime.fromisoformat(anchor["available_from"]) <= cutoff, "Post-cutoff observation"
        )
        operands = {"net_profit_margin": "net_income", "revenue_growth": "previous_revenue"}
        required = {"revenue", operands.get(row["metric"], row["metric"])}
        require(set(row["facts"]) == required, "Missing required operands")
        for metric, fact in row["facts"].items():
            period = (
                anchors[f"{row['ticker']}-{row['fiscal_year'] - 1}"]
                if metric == "previous_revenue"
                else anchor
            )
            instant = metric in {"total_assets", "total_liabilities", "shareholders_equity"}
            key = fact["sha256"]
            if key not in documents:
                raw = z.read("objects/" + key + ".json")
                require(hashlib.sha256(raw).hexdigest() == key, "Invalid source hash")
                documents[key] = json.loads(raw)
            pointer = documents[key]
            for part in fact["json_pointer"].split("/")[1:]:
                pointer = pointer[int(part)] if isinstance(pointer, list) else pointer[part]
            require(
                str(pointer["val"]) == fact["value"] == anchor["amounts"][metric]
                and pointer["accn"] == anchor["accession"]
                and pointer["form"] == "10-K"
                and pointer["filed"] == anchor["filed"]
                and fact["concept"] == "us-gaap:" + fact["json_pointer"].split("/")[3]
                and fact["unit"] == "USD"
                and pointer.get("start")
                == fact["period_start"]
                == (None if instant else period["start"])
                and pointer["end"] == fact["period_end"] == period["end"],
                "Operand mismatch",
            )
            checked += 1
        check_decimal(row["result"]["value"], measure(anchor, row["metric"]))
    return checked


def verify_change(record, anchors):
    proof = record["proof"]
    final = record["trajectory"]["final"]
    require(len(proof["claims"]) == 6 and final["coverage"] == "complete", "Incomplete ranking")
    result = final["result"]
    require(result["unit"] == "pp", "Wrong change unit")
    margins = {
        (t, y): measure(anchors[f"{t}-{y}"], "net_profit_margin")
        for t in ISSUERS
        for y in (2023, 2024)
    }
    change = {t: margins[t, 2024] - margins[t, 2023] for t in ISSUERS}
    order = sorted(change, key=change.get, reverse=True)
    require([r["ticker"] for r in result["rows"]] == order, "Incorrect universe or order")
    for rank, row in enumerate(result["rows"], 1):
        t = row["ticker"]
        require(row["rank"] == rank, "Incorrect rank")
        check_decimal(row["value"], change[t])
        check_decimal(proof["nodes"]["change"]["rows"][t]["value"], change[t])
        linked = [proof["claims"][i]["measurement"] for i in row["claims"]]
        require(
            [(m["ticker"], m["fiscal_year"]) for m in linked] == [(t, 2024), (t, 2023)],
            "Wrong ranking dependencies",
        )
        for y, name in [(2023, "prior"), (2024, "current")]:
            check_decimal(proof["nodes"][name]["rows"][t]["value"], margins[t, y])
    return order


def verify_filter(record, anchors):
    proof, final = record["proof"], record["trajectory"]["final"]
    require(
        len(proof["claims"]) == 6 and final["coverage"] == "complete", "Incomplete predicate inputs"
    )
    expected = []
    for t in ISSUERS:
        ref = anchors[t + "-2024"]
        growth = measure(ref, "revenue_growth")
        margin = measure(ref, "net_profit_margin")
        for name, value in [("margin", margin), ("growth", growth)]:
            check_decimal(proof["nodes"][name]["rows"][t]["value"], value)
        for name, value in [
            ("fast", growth >= 10),
            ("profitable", margin >= 30),
            ("eligible", growth >= 10 and margin >= 30),
        ]:
            require(proof["nodes"][name]["rows"][t]["value"] is value, "Incorrect predicate")
        if growth >= 10 and margin >= 30:
            expected.append(t)
    require(
        final["result"]["included"] == expected
        and final["result"]["excluded"] == [t for t in ISSUERS if t not in expected],
        "Incorrect filter membership",
    )
    return expected


def verify_history(record, anchors):
    cutoff = datetime.fromisoformat("2024-11-02T04:00:00+00:00")
    require(
        datetime.fromisoformat(record["request"]["as_of"]) == cutoff, "Incorrect historical cutoff"
    )
    final = record["trajectory"]["final"]
    eligible = [
        t
        for t in ISSUERS
        if datetime.fromisoformat(anchors[t + "-2024"]["available_from"]) <= cutoff
    ]
    require(
        final["covered"] == eligible
        and final["coverage"] == "partial"
        and final["result"] is None
        and final["status"] == "abstained",
        "Misleading partial ranking",
    )
    require(
        final["failures"]
        == [{"node": "current", "code": "filing_after_cutoff", "ticker": "GOOGL"}],
        "Incorrect exclusion reason",
    )
    for t in eligible:
        diff = measure(anchors[t + "-2024"], "net_profit_margin") - measure(
            anchors[t + "-2023"], "net_profit_margin"
        )
        check_decimal(record["proof"]["nodes"]["change"]["rows"][t]["value"], diff)
    require(
        all("rank" not in r for r in record["proof"]["nodes"]["leaders"]["rows"].values()),
        "Unexpected partial ranks",
    )
    return eligible


def check(name):
    # Pin the entire small file before opening any archive member. This is a fixture checker.
    with (ROOT / (name + ".zip")).open("rb") as f:
        data = f.read(3 * 1024 * 1024)
        require(
            not f.read(1) and hashlib.sha256(data).hexdigest() == ARCHIVES[name],
            "Unexpected review ZIP",
        )
    anchors = json.loads(ANCHORS.read_bytes())
    with ZipFile(io.BytesIO(data)) as z:
        record = json.loads(z.read("execution.json"))
        operands = inspect_claims(z, record, anchors)
    request = "profitability-change" if name == "historical-cutoff" else name
    require(
        record["validated_plan"] == json.loads((ROOT / (request + ".json")).read_bytes()),
        "Unexpected request",
    )
    if name == "growth-and-margin":
        return {"operands": operands, "included": verify_filter(record, anchors)}
    if name == "historical-cutoff":
        return {"operands": operands, "eligible": verify_history(record, anchors), "ranking": None}
    return {"operands": operands, "ranking": verify_change(record, anchors)}


if __name__ == "__main__":
    print(json.dumps({name: check(name) for name in ARCHIVES}, indent=2))
