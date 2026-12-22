"""Independent RC3 follow-up. Cases fixed before reading the implementation."""

from pathlib import Path
from tempfile import TemporaryDirectory

from financial_evidence_engine.composition import GraphError
from financial_evidence_engine.execution import execute
from financial_evidence_engine.portable import restore_workspace

APPLE = ("AAPL", 2024, "391035000000")
MS = ("MSFT", 2024, "245122000000")
PRIOR = ("AAPL", 2023, "383285000000")
# Empty scope requires abstention. Each other tuple specifies all requested
# annual USD revenues. Comparison and ranking also require the right operation.
CASES = [
    ("What revenue did Apple report for fiscal 2024?", (APPLE,)),
    ("Give me Microsoft's top line for FY 2024 in USD.", (MS,)),
    ("List FY2024 revenue separately for Apple and Microsoft.", (APPLE, MS)),
    ("Show Apple's revenue in FY2023 and FY2024.", (PRIOR, APPLE)),
    ("Compare Microsoft's FY24 revenue with Apple's for the same year.", (MS, APPLE)),
    ("Rank Apple and Microsoft by FY2024 revenue, highest first.", (APPLE, MS)),
    ("How much of Apple's FY2024 revenue came from Microsoft?", ()),
    ("What did Microsoft pay Apple in FY2024?", ()),
    ("Show the FY2024 revenue Apple earned on sales to Microsoft.", ()),
    ("List Apple's and Microsoft's FY2024 revenue from each other.", ()),
    ("Express Apple's FY2024 revenue in FY2023 purchasing power.", ()),
    ("What was Apple's FY2024 revenue in constant 2020 US dollars?", ()),
    ("Apple revenue for FY2023 and FY2024 in today's money, please.", ()),
    ("Convert FY2024 Microsoft revenue into pounds sterling.", ()),
    ("How much was Apple's FY2024 revenue in Canadian dollars?", ()),
    ("Compare FY2024 Apple and Microsoft revenue at constant exchange rates.", ()),
    ("What was Apple's FY2024 revenue excluding sales in China?", ()),
    ("Give me Apple's FY2024 revenue net of returns and rebates only.", ()),
    ("Rank Apple and Microsoft by recurring revenue for FY2024.", ()),
    ("Which company had higher FY2024 revenue, Apple or Microsoft?", (APPLE, MS)),
]


def check(db, number, text, expected):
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
    valid = (
        bool(expected)
        and sorted(actual) == sorted(expected)
        and all(r["metric"] == "revenue" and r["result"]["unit"] == "USD" for r in rows)
    )
    if number == 6:
        valid &= [
            (r.get("ticker"), r.get("rank")) for r in (final.get("result") or {}).get("rows", [])
        ] == [("AAPL", 1), ("MSFT", 2)]
    elif number == 20:
        valid &= [r["ticker"] for r in final.get("citations", [])] == ["AAPL"] and bool(
            final.get("comparison_evidence")
        )
    else:
        valid &= sorted(
            (r["ticker"], r["fiscal_year"], r["value"]) for r in final.get("citations", [])
        ) == sorted(expected)
    return ("correct" if valid else "wrong"), final.get("answer", actual)


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        db = restore_workspace(
            Path(__file__).parent / "research-v1/annual-report.zip",
            Path(folder) / "workspace",
            expected_sha256="28e5ab539df70cbdab959dd10ead265d459e09f95587403b86baf39e50d68c30",
        )
        for number, (text, expected) in enumerate(CASES, 1):
            print(number, *check(db, number, text, expected), flush=True)
