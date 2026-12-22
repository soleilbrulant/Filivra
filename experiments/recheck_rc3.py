"""Second RC3 sample fixed before receiving the replacement runtime pin."""

from pathlib import Path
from tempfile import TemporaryDirectory

from financial_evidence_engine.composition import GraphError
from financial_evidence_engine.execution import execute
from financial_evidence_engine.portable import restore_workspace

A = ("AAPL", 2024, "391035000000")
M = ("MSFT", 2024, "245122000000")
P = ("AAPL", 2023, "383285000000")

CASES = [
    ("Report revenue for AAPL and MSFT in 2024.", (A, M)),
    ("Microsoft FY2024 net sales?", (M,)),
    ("Compare AAPL FY2023 revenue versus MSFT FY2024 revenue.", (P, M)),
    ("What was AAPL's revenue in FY2023?", (P,)),
    ("Show Apple FY2024 revenue and Microsoft FY2024 revenue in USD.", (A, M)),
    ("List sales between Microsoft in 2024 and Apple in 2023.", ()),
    ("What were Apple's FY2023 sales to Microsoft in FY2024?", ()),
    ("Report sales for AAPL and MSFT in FY2024 at 2021 prices.", ()),
    ("Report AAPL revenue for FY2024 excluding Microsoft.", ()),
    ("Show MSFT FY2024 revenue and AAPL FY2023 revenue in euros.", ()),
]


def displayed(record):
    final = record["trajectory"]["final"]
    if not final.get("result"):
        return [(r["ticker"], r["fiscal_year"], r["value"]) for r in final["citations"]]
    rows = []
    for row in final["result"]["rows"]:
        if "fiscal_year" in row:
            rows.append((row["ticker"], row["fiscal_year"], row["value"]))
        elif isinstance(row["value"], dict):
            for key, value in row["value"].items():
                rows.append((row["ticker"], record["proof"]["nodes"][key]["year"], value))
    return rows


def check(db, text, expected):
    try:
        record = execute(db, text, as_of="2025-06-01T00:00:00Z")
    except GraphError as exc:
        return ("miss" if expected else "safe"), exc.code
    final = record["trajectory"]["final"]
    if not record["attribution"]["financial_answer_issued"]:
        return ("error" if final["status"] == "failure" else "miss" if expected else "safe"), final[
            "termination_reason"
        ]
    rows = [c["measurement"] for c in record["proof"]["claims"]]
    actual = [(r["ticker"], r["fiscal_year"], r["result"]["value"]) for r in rows]
    output = displayed(record)
    valid = (
        bool(expected)
        and sorted(actual) == sorted(output) == sorted(expected)
        and all(r["metric"] == "revenue" and r["result"]["unit"] == "USD" for r in rows)
    )
    return ("correct" if valid else "wrong"), (actual, output)


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        db = restore_workspace(
            Path(__file__).parent / "research-v1/annual-report.zip",
            Path(folder) / "workspace",
            expected_sha256="28e5ab539df70cbdab959dd10ead265d459e09f95587403b86baf39e50d68c30",
        )
        for number, (text, expected) in enumerate(CASES, 1):
            print(number, *check(db, text, expected), flush=True)
