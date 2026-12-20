"""Check new issuers and years against original 10-Ks.

--saved-history derives FY2022 offline from two preserved SEC API captures.

--live NEW_DIRECTORY retrieves via the dashboard service using SEC_USER_AGENT.
--db reads existing, independently captured bundles. --fixture and --serve-fixture
use a temporary test-only transport with transcribed figures. Never identify these
temporary response bodies, pointers or clocks as an authentic SEC API capture.
See experiments/dynamic-review.md for the underlying financial statements.
"""

import argparse
import json
import os
import tempfile
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx

from financial_evidence_engine.analysis import TICKERS_URL
from financial_evidence_engine.dashboard import Handler
from financial_evidence_engine.evidence import AnalysisError, write_json
from financial_evidence_engine.planning import bind_companies
from financial_evidence_engine.proof import replay_export
from financial_evidence_engine.sec_client import SECClient
from financial_evidence_engine.store import connect, ingest
from financial_evidence_engine.traces import canonical
from financial_evidence_engine.workspace import Workspace

# Values in USD millions. A missing standalone total is deliberately left out.
# Each row carries the report end, prior end, preceding start, filing index
# clock, accession, seven amounts, and independently rounded margin and growth.
ISSUERS = {"NVDA": ("0001045810", "NVIDIA CORP"), "NKE": ("0000320187", "NIKE, Inc.")}
ROWS = {
    ("NVDA", 2024): (
        "2024-01-28",
        "2023-01-29",
        "2022-01-31",
        "2024-02-21T16:36:57-05:00",
        "0001045810-24-000029",
        (60922, 26974, 29760, 65728, 22750, 42978, 28090),
        "48.85",
        "125.85",
    ),
    ("NVDA", 2025): (
        "2025-01-26",
        "2024-01-28",
        "2023-01-30",
        "2025-02-26T16:48:33-05:00",
        "0001045810-25-000023",
        (130497, 60922, 72880, 111601, 32274, 79327, 64089),
        "55.85",
        "114.20",
    ),
    ("NKE", 2024): (
        "2024-05-31",
        "2023-05-31",
        "2022-06-01",
        "2024-07-25T16:16:58-04:00",
        "0000320187-24-000044",
        (51362, 51217, 5700, 38110, None, 14430, 7429),
        "11.10",
        "0.28",
    ),
    ("NKE", 2025): (
        "2025-05-31",
        "2024-05-31",
        "2023-06-01",
        "2025-07-17T16:25:25-04:00",
        "0000320187-25-000047",
        (46309, 51362, 3219, 36579, None, 13213, 3698),
        "6.95",
        "-9.84",
    ),
}
FIELDS = (
    "revenue",
    "previous_revenue",
    "net_income",
    "total_assets",
    "total_liabilities",
    "shareholders_equity",
    "operating_cash_flow",
)
CLOCK = {"as_of": "2025-08-01T00:00:00Z", "observed_only": False}


def mock_client(calls):
    """Only test representations of the directory, filing index and XBRL envelope."""
    from datetime import date, timedelta

    tags = ("RevenueFromContractWithCustomerExcludingAssessedTax",) * 2 + (
        "NetIncomeLoss",
        "Assets",
        "Liabilities",
        "StockholdersEquity",
        "NetCashProvidedByUsedInOperatingActivities",
    )
    responses = {TICKERS_URL: {}}
    for i, (symbol, (cik, title)) in enumerate(ISSUERS.items()):
        responses[TICKERS_URL][str(i)] = {"cik_str": int(cik), "title": title, "ticker": symbol}
        facts, table = {}, {}
        for year in (2025, 2024):
            end, prior, opening, accepted, acc, values, _, _ = ROWS[symbol, year]
            start = (date.fromisoformat(prior) + timedelta(days=1)).isoformat()
            meta = {
                "accessionNumber": acc,
                "form": "10-K",
                "reportDate": end,
                "filingDate": accepted[:10],
                "acceptanceDateTime": accepted,
                "primaryDocument": symbol.lower() + "-" + end.replace("-", "") + ".htm",
            }
            for key, val in meta.items():
                table.setdefault(key, []).append(val)
            for j, (tag, amount) in enumerate(zip(tags, values, strict=True)):
                if amount is None:
                    continue
                row = {
                    "val": amount * 1000000,
                    "end": prior if j == 1 else end,
                    "accn": acc,
                    "form": "10-K",
                    "fy": year,
                    "fp": "FY",
                    "filed": accepted[:10],
                }
                if j in (0, 1, 2, 6):
                    row["start"] = opening if j == 1 else start
                facts.setdefault(tag, {"units": {"USD": []}})["units"]["USD"].append(row)
        responses[f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"] = {
            "cik": int(cik),
            "facts": {"us-gaap": facts},
        }
        responses[f"https://data.sec.gov/submissions/CIK{cik}.json"] = {
            "cik": cik,
            "filings": {"recent": table, "files": []},
        }

    def fetch(request):
        calls.append(str(request.url))
        if str(request.url) not in responses:
            return httpx.Response(404)
        return httpx.Response(200, json=responses[str(request.url)])

    return SECClient(
        "offline-mock-contact",
        transport=httpx.MockTransport(fetch),
        now=lambda: datetime(2026, 12, 16, tzinfo=UTC),
        sleep=lambda _: None,
    )


def require(condition, message):
    if not condition:
        raise AnalysisError(message)


def load_issuers(app):
    """Use the dashboard dispatch path, including input validation and write serialization."""
    for ticker, (cik, name) in ISSUERS.items():
        for query in (str(int(cik)), name, ticker):
            matches = app.dispatch("search", {"query": query, "refresh": False, **CLOCK})["matches"]
            require(
                any(m["ticker"] == ticker and m["cik"] == cik for m in matches),
                f"{ticker} directory mismatch",
            )
        request = {"ticker": ticker, "cik": cik, **CLOCK}
        coverage = app.dispatch("coverage", request)
        require(
            {2024, 2025} <= set(coverage["years"]),
            coverage.get("reason", f"{ticker} history missing"),
        )
        for year in (2025, 2024):
            job = {**request, "year": year}
            row = app.dispatch("ensure", job)
            require(row["status"] == "inserted", row.get("reason", f"{ticker} FY{year} failed"))
            again = app.dispatch("ensure", job)
            require(
                again["status"] == "cached" and again["bundle_id"] == row["bundle_id"],
                "Duplicate load",
            )


def checks(app, fixture, calls, provider="scripted"):
    if fixture:
        load_issuers(app)
        require(len(calls) == 5, "Repeated SEC requests")
    table = app.panel(list(ISSUERS), [2024, 2025], **CLOCK)
    index = {(r["ticker"], r["fiscal_year"], r["metric"]): r for r in table["rows"]}
    compared = 0
    for (ticker, year), (end, _, _, accepted, accession, values, margin, growth) in ROWS.items():
        require((ticker, year, "revenue") in index, f"{ticker} FY{year} has no eligible revenue")
        row = index[ticker, year, "revenue"]
        require(
            row["accession"] == accession
            and row["period"]["end"] == end
            and row["filed"] == accepted[:10]
            and row["cik"] == ISSUERS[ticker][0],
            "Filing mismatch",
        )
        for field, value in zip(FIELDS, values, strict=True):
            metric = "revenue_growth" if field == "previous_revenue" else field
            if value is None:
                if fixture:
                    require((ticker, year, metric) not in index, "An absent field was filled")
                continue
            require((ticker, year, metric) in index, f"{ticker} FY{year} missing {metric}")
            fact = index[ticker, year, metric]["facts"][field]
            require(
                fact["unit"] == "USD" and fact["value"] == str(value * 1000000),
                f"{ticker} FY{year} {field} mismatch",
            )
            compared += 1
        for name, expected in (("net_profit_margin", margin), ("revenue_growth", growth)):
            require((ticker, year, name) in index, f"{ticker} FY{year} missing {name}")
            result = index[ticker, year, name]["result"]
            require(
                result["display_value"] == expected and result["unit"] == "percent",
                "Ratio mismatch",
            )
        inspected = app.dispatch(
            "evidence", {"ticker": ticker, "year": year, "metric": "net_profit_margin", **CLOCK}
        )
        nodes = inspected["graph"]["nodes"]
        require(
            inspected["measurement"] == index[ticker, year, "net_profit_margin"]
            and nodes["filing"]["data"]["accession"] == accession
            and nodes["ratio"]["inputs"] == ["net_income", "revenue"]
            and nodes["verification"]["data"]["claim_agreement"] == "pass",
            "Inspected evidence diverged",
        )
        for field in ("net_income", "revenue"):
            operand = nodes[field]["data"]
            require(
                any(
                    d["pointer"] == operand["json_pointer"]
                    and str(d["row"]["val"]) == operand["value"]
                    for d in inspected["raw"][field]
                ),
                "Raw SEC row diverged",
            )
    query = app.ask(
        "Compare NVIDIA and Nike revenue in FY2024 and FY2025.",
        **CLOCK,
        provider=provider,
        model="",
    )
    require(query["final"]["status"] == "success", query["final"]["termination_reason"])
    citations = query["final"]["citations"]
    require(
        len(citations) == 4
        and {
            (r["ticker"], r["fiscal_year"], r["metric"], r["exact_value"], r["accession"])
            for r in citations
        }
        == {
            (t, y, m, r["result"]["value"], r["accession"])
            for (t, y, m), r in index.items()
            if m == "revenue"
        },
        "Question scope or citation mismatch",
    )
    played = app.trajectory(query["run_id"], "", True)["replay"]
    require(played["tool_replay"] == played["answer_replay"] == "pass", "Replay failure")

    def timeline(instant, show_events=False):
        return app.dispatch(
            "timeline",
            {
                "ticker": "NKE",
                "years": [2025],
                "metric": "revenue",
                "as_of": instant,
                "show_events": show_events,
            },
        )

    prior = timeline("2025-07-18T03:59:59Z")
    require(
        not prior["filing"]["rows"] and not prior["observed"]["rows"] and "events" not in prior,
        "Pre-filing access",
    )
    filed = timeline("2025-07-18T04:00:00Z", True)
    amount = index["NKE", 2025, "revenue"]["result"]
    require(filed["filing"]["rows"][0]["result"] == amount, "Filing boundary mismatch")
    captured = datetime.fromisoformat(filed["events"][0]["captured_at"])
    before_capture = (captured - timedelta(microseconds=1)).isoformat()
    require(not timeline(before_capture)["observed"]["rows"], "Pre-capture access")
    observed = timeline(captured.isoformat())["observed"]["rows"]
    require(observed and observed[0]["result"] == amount, "Capture boundary mismatch")
    packet = app.export(list(ISSUERS), [2024, 2025], list(app.catalog()["metrics"]), **CLOCK)
    output = app.root / "analysis.json"
    output.write_bytes(canonical(packet))
    with connect(app.path, read_only=True) as db:
        replay = replay_export(db, output)
    return {
        "mode": "transcribed_figures_mock_transport" if fixture else "existing_bundles",
        "matched_source_amounts": compared,
        "matched_percentages": 8,
        "provider": query["provider"],
        "inspected_margin_graphs": len(ROWS),
        "question_citations": len(citations),
        "trajectory_replay": "pass",
        "cutoff_boundary": "pass",
        "capture_boundary": "pass",
        "graph_replay": replay["replay"],
        "claims": replay["claims"],
        "missing": replay["missing"],
    }


def saved_history(app):
    """Start with only the two FY2024 bundles. No network or reconstructed snapshots."""
    expected = {
        "AAPL": (
            "apple-fy2024-live-network",
            "0000320193-22-000108",
            (394328, 365817, 99803, 352755, 302083, 50672, 122151),
            ("25.31", "7.79"),
        ),
        "MSFT": (
            "msft-fy2024-live",
            "0001564590-22-026876",
            (198270, 168088, 72738, 364840, 198298, 166542, 89035),
            ("36.69", "17.96"),
        ),
    }
    clock = {"as_of": datetime.now(UTC).isoformat(), "observed_only": True}
    with connect(app.path) as db:
        for folder, *_ in expected.values():
            ingest(db, Path("evidence") / folder)
    for ticker, (_, accession, inputs, percentages) in expected.items():
        identity = app.search(ticker, False)["matches"][0]
        request = {"ticker": ticker, "cik": identity["cik"], **clock}
        require(2022 in app.coverage(**request)["years"], "Missing 2022 candidate")
        for status in ("inserted", "cached"):
            selection = app.ensure(**request, year=2022)
            require(selection["status"] == status, "History idempotency failure")
            require(selection["filing"]["accession"] == accession, "Wrong FY2022 accession")
        rows = app.panel([ticker], [2022], **clock)["rows"]
        facts = {k: f["value"] for row in rows for k, f in row["facts"].items()}
        require(
            all(
                facts[key] == str(value * 1000000)
                for key, value in zip(FIELDS, inputs, strict=True)
            ),
            "FY2022 fact mismatch",
        )
        by_metric = {r["metric"]: r["result"] for r in rows}
        for name, number in zip(("net_profit_margin", "revenue_growth"), percentages, strict=True):
            require(by_metric[name]["display_value"] == number, "FY2022 percentage mismatch")
    packet = app.export(list(expected), [2022], app.catalog()["metrics"], **clock)
    path = app.root / "history.json"
    path.write_bytes(canonical(packet))
    with connect(app.path, read_only=True) as db:
        report = replay_export(db, path)
    return {
        "mode": "preserved_SEC_responses",
        "matched_source_amounts": 14,
        "matched_percentages": 4,
        **report,
    }


def check_plans(directory, root, provider):
    """Use real SEC directory names but an empty fact store. Never score these as answers."""
    cases = [
        ("NVIDIA", "Nike", "NVDA", "NKE", "revenue", 2025),
        ("Advanced Micro Devices", "Intel", "AMD", "INTC", "operating_cash_flow", 2024),
        ("Costco Wholesale", "Coca-Cola", "COST", "KO", "net_income", 2024),
        ("Home Depot", "Walt Disney", "HD", "DIS", "net_profit_margin", 2024),
    ]
    source = Workspace(directory, root / "directory")
    companies = []
    try:
        now = datetime.now(UTC).isoformat()
        for _, _, a, b, _, _ in cases:
            for symbol in (a, b):
                matches = source.search(symbol, False, now, True)["matches"]
                require(
                    matches and matches[0]["ticker"] == symbol, "Missing stored SEC directory entry"
                )
                companies.append((symbol, matches[0]["cik"], matches[0]["name"]))
    finally:
        source.close()

    app = Workspace(root / "empty.duckdb", root)
    try:
        results = []
        for left, right, a, b, metric, year in cases:
            question = f"Compare {left} and {right} {metric.replace('_', ' ')} in FY{year}."
            resolved = bind_companies(question, companies)
            trace = app.ask(resolved, **CLOCK, provider=provider, model="")
            calls = [e for e in trace["events"] if e["kind"] == "tool"]
            args = calls[0]["arguments"] if len(calls) == 1 else {}
            replay = app.trajectory(trace["run_id"], "", True)["replay"]
            final = trace["final"]
            ok = (
                len(calls) == 1
                and calls[0]["name"] == "compare_companies"
                and sorted(args.get("tickers", [])) == sorted([a, b])
                and args.get("fiscal_year") == year
                and args.get("metric") == metric
                and final["termination_reason"] == "abstained_unavailable"
                and not final.get("citations")
                and replay["tool_replay"] == replay["answer_replay"] == "pass"
            )
            results.append(
                {
                    "question": question,
                    "resolved": resolved,
                    "provider": trace["provider"],
                    "outcome": final["termination_reason"],
                    "plan_and_abstention": ok,
                }
            )
        return results
    finally:
        app.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--db", type=Path, help="Existing DuckDB with independently retrieved observations"
    )
    mode.add_argument(
        "--live",
        type=Path,
        metavar="NEW_DIRECTORY",
        help="Retrieve fresh SEC responses into an empty workspace",
    )
    mode.add_argument("--fixture", action="store_true")
    mode.add_argument("--saved-history", action="store_true")
    mode.add_argument(
        "--plans-from",
        type=Path,
        metavar="DB",
        help="Use a saved directory and deliberately absent facts",
    )
    mode.add_argument("--serve-fixture", type=int, metavar="LOOPBACK_PORT")
    parser.add_argument(
        "--apple", action="store_true", help="Use installed on-device inference for the comparison"
    )
    args = parser.parse_args()
    if args.live:
        if not os.environ.get("SEC_USER_AGENT", "").strip():
            parser.error("Live retrieval requires temporary SEC_USER_AGENT")
        args.live.mkdir(parents=True, exist_ok=False, mode=0o700)
        path = args.live / "financial.duckdb"
        capture = Workspace(path, args.live)
        try:
            load_issuers(capture)
        finally:
            capture.close()
            os.environ.pop("SEC_USER_AGENT", None)
        # Reopen without the live client or identity. Only the stored evidence is available.
        args.db = path
    if args.apple and not (args.fixture or args.db or args.plans_from):
        parser.error("--apple requires --fixture, --db or --plans-from")
    if (args.db or args.plans_from) and not (args.db or args.plans_from).is_file():
        parser.error("Expected an existing financial database")
    base = Path("evidence/validation")
    base.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=base, prefix="temporary-issuer-tests-") as work:
        root = Path(work)
        provider = "apple" if args.apple else "scripted"
        if args.plans_from:
            results = check_plans(args.plans_from, root, provider)
            print(json.dumps(results, indent=2))
            require(all(r["plan_and_abstention"] for r in results), "Plan or abstention failure")
            return
        calls = []
        client = mock_client(calls) if args.fixture or args.serve_fixture is not None else None
        app = Workspace(args.db or root / "fixture.duckdb", root, client=client)
        try:
            if args.saved_history:
                print(json.dumps(saved_history(app), indent=2))
            elif args.serve_fixture is not None:
                with ThreadingHTTPServer(("127.0.0.1", args.serve_fixture), Handler) as server:
                    server.workspace = app
                    print(
                        "Isolated fixture server · transcribed figures, simulated SEC responses",
                        flush=True,
                    )
                    with suppress(KeyboardInterrupt):
                        server.serve_forever()
            else:
                report = checks(app, client is not None, calls, provider)
                if args.live:
                    report["mode"] = "live_sec_then_offline_replay"
                    write_json(args.live / "acceptance.json", report)
                print(json.dumps(report, indent=2))
        finally:
            app.close()


if __name__ == "__main__":
    main()
