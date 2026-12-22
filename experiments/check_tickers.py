"""Offline ticker compatibility over the preserved SEC directory and a small execution sample."""

import hashlib
import io
import json
import re
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from zipfile import ZipFile

from financial_evidence_engine.analyst import _validate
from financial_evidence_engine.cli import main
from financial_evidence_engine.composition import RESEARCH_VERSION, Composition
from financial_evidence_engine.execution import execute
from financial_evidence_engine.planning import Plan
from financial_evidence_engine.portable import reproduce, restore_workspace

ARCHIVE = Path(__file__).resolve().parent / "research-v1/annual-report.zip"
ARCHIVE_PIN = "28e5ab539df70cbdab959dd10ead265d459e09f95587403b86baf39e50d68c30"
DIRECTORY_PIN = "9686b6800610bd6b4543eddc010a08b78dba37ee2ea87d6533e5ab3091e3f186"
RESERVED = ("JAN", "OR", "NOV", "BY", "INR", "DEC", "VS")
WHEN = "2025-06-01T00:00:00Z"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def graph(tickers):
    return Composition.parse(
        {
            "version": RESEARCH_VERSION,
            "coverage_policy": "complete",
            "tickers": tickers,
            "currency": "USD",
            "nodes": [{"id": "sales", "op": "select", "year": 2024, "metric": "revenue"}],
            "output": "sales",
        }
    )


def check_directory():
    archive = ARCHIVE.read_bytes()
    require(hashlib.sha256(archive).hexdigest() == ARCHIVE_PIN, "Unexpected SEC archive")
    with ZipFile(io.BytesIO(archive)) as z:
        raw = z.read(f"objects/{DIRECTORY_PIN}.json")
    require(hashlib.sha256(raw).hexdigest() == DIRECTORY_PIN, "Directory digest mismatch")
    rows = list(json.loads(raw).values())
    symbols = {row["ticker"] for row in rows}
    require(len(rows) == len(symbols) == 10338, "Directory population changed")
    require(set(RESERVED) <= symbols and "FEEZZZ404" not in symbols, "Unexpected control symbols")
    for symbol in sorted(symbols):
        # Define the population independently. Never filter failures with the engine regex.
        require(
            len(symbol) <= 15
            and re.fullmatch(r"[A-Z0-9]+(?:[-.][A-Z0-9]+)*", symbol)
            and not symbol.startswith("SK-"),
            f"Unexpected directory syntax for {symbol}",
        )
        args = {"ticker": symbol, "metric": "revenue", "fiscal_year": 2024, "as_of": WHEN}
        for raw_symbol in (symbol, symbol.lower()):
            plan = Plan("report", "revenue", (raw_symbol,), (2024,)).structured()
            request = graph([raw_symbol])
            require(plan.tickers == request.tickers == (symbol,), f"Changed scope for {symbol}")
            require(Plan.parse(plan.to_dict()) == plan, f"Noncanonical plan for {symbol}")
            calls = plan.response(question=plan, cutoff=WHEN).tool_calls
            require(len(calls) == 1, f"Expected a single request for {symbol}")
            call = calls[0]
            require(
                call.name == "query_financial_fact"
                and _validate(call.name, call.arguments, WHEN) == args,
                f"Unexpected tool selection for {symbol}",
            )
    return {
        "directory_sha256": DIRECTORY_PIN,
        "rows": len(rows),
        "unique_tickers": len(symbols),
        "distinct_ciks": len({row["cik_str"] for row in rows}),
        "plan_graph_matches": len(symbols),
        "bindings_including_lowercase": len(symbols) * 2,
    }


def run_cli(db, plan, path):
    source = path.with_suffix(".json")
    source.write_text(json.dumps(plan.to_dict()))
    args = ["execute", "--plan", str(source), "--as-of", WHEN, "--db", str(db)]
    with redirect_stdout(io.StringIO()) as output:
        status = main([*args, "--output", str(path), "--full"])
    require(status == 0, "Structured CLI execution failed")
    return json.loads(output.getvalue())


def check_executions(root):
    db = restore_workspace(ARCHIVE, root / "demo", expected_sha256=ARCHIVE_PIN)
    # AAPL is covered. The seven collisions and BRK-B lack annual observations
    # in this workspace. The final control is also absent from the pinned directory.
    sample = (*RESERVED, "BRK-B", "FEEZZZ404", "AAPL")
    for symbol in sample:
        raw = symbol.lower()
        plan = Plan("report", "revenue", (raw,), (2024,))
        for route in ("plan", "graph", "cli"):
            path = root / f"{route}-{symbol}.zip"
            if route == "cli":
                result = run_cli(db, plan, path)
            else:
                query = plan if route == "plan" else graph([raw])
                result = execute(db, query, as_of=WHEN, output=path)
            require(reproduce(path) == result, f"Replay diverged for {symbol} via {route}")
            require(result["validated_plan"]["tickers"] == [symbol], "Ticker changed")
            final = result["trajectory"]["final"]
            if symbol == "AAPL":
                row = result["proof"]["claims"][0]["measurement"]
                require(
                    final["termination_reason"] == "completed"
                    and row["cik"] == "0000320193"
                    and row["result"] == {"value": "391035000000", "unit": "USD"},
                    "Failed covered issuer control",
                )
            else:
                require(not result["observations"], f"Invented coverage for {symbol}")
                if route == "graph":
                    require(
                        final["result"] is None
                        and final["failures"]
                        == [{"ticker": symbol, "node": "sales", "code": "missing_evidence"}],
                        "Graph failed to expose a coverage gap",
                    )
                else:
                    require(
                        final["termination_reason"] == "abstained_unavailable"
                        and not final["citations"],
                        "Plan failed to expose a coverage gap",
                    )
    return {"reserved": list(RESERVED), "sample_tickers": len(sample), "replays": len(sample) * 3}


if __name__ == "__main__":
    checks = check_directory()
    with tempfile.TemporaryDirectory(prefix="filivra-tickers-") as directory:
        checks.update(check_executions(Path(directory)))
    print(json.dumps(checks, indent=2))
