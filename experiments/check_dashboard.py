"""Loopback acceptance on the reference panel, optionally using the tiny SFT checkpoint."""

from __future__ import annotations

import argparse
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx

from financial_evidence_engine.dashboard import ASSETS, Handler
from financial_evidence_engine.evidence import AnalysisError, write_json
from financial_evidence_engine.traces import seal
from financial_evidence_engine.workspace import Workspace


def check(db: Path, output: Path, transformer: Path | None) -> dict:
    if not db.is_file():
        raise AnalysisError("Build the reference panel first")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.workspace = Workspace(db, output, transformer=transformer)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            with httpx.Client(
                base_url=origin,
                headers={"Origin": origin, "X-FEE-Client": "workbench"},
                trust_env=False,
                timeout=240,
            ) as client:
                report = exercise(client, "transformer" if transformer else "scripted")
        finally:
            server.shutdown()
            thread.join()
            server.workspace.close()
    write_json(output / "dashboard.json", report)
    return report


def exercise(client, provider):
    def require(condition, error):
        if not condition:
            raise AnalysisError(error)

    def post(route, **fields):
        return client.post("/api/" + route, json=fields).raise_for_status().json()

    for asset in ASSETS:
        response = client.get("/" if asset == "index.html" else "/" + asset)
        response.raise_for_status()
        require("Content-Security-Policy" in response.headers, "Missing content policy")
    catalog = post("catalog")
    require(catalog["providers"][provider]["enabled"], "Provider unavailable")
    bad = client.post("/api/catalog", json={}, headers={"Origin": "https://example.invalid"})
    require(bad.status_code == 403, "Foreign origin accepted")
    clock = {"as_of": "2026-03-01T00:00:00Z", "observed_only": False}
    names = ["AAPL", "GOOGL", "MSFT"]
    panel = post("panel", tickers=names, years=[2023, 2024, 2025], **clock)
    require(len(panel["rows"]) == 72 and not panel["missing"], "Unexpected panel coverage")
    item = post("evidence", ticker="AAPL", metric="net_profit_margin", year=2024, **clock)
    row = item["measurement"]
    require(
        item["graph"]["nodes"]["claim"]["data"]["value"] == row["result"]["value"],
        "Evidence graph disagrees with the margin",
    )
    history = {"ticker": "AAPL", "metric": "net_profit_margin", "years": [2024]}
    before = post("timeline", **history, show_events=False, as_of="2024-11-02T03:59:59Z")
    require(not before["filing"]["rows"] and "events" not in before, "Filing leaked before cutoff")
    at = post("timeline", **history, show_events=True, as_of="2024-11-02T04:00:00Z")
    require(
        at["filing"]["rows"][0]["result"] == row["result"] and not at["observed"]["rows"],
        "Filing availability and snapshot availability disagree",
    )
    capture = at["events"][0]["captured_at"]
    seen = post("timeline", **history, show_events=False, as_of=capture)
    observed = seen["observed"]["rows"][0]
    require(observed["result"] == row["result"], "Captured margin differs")
    packet = post(
        "export",
        tickers=["AAPL"],
        years=[2024],
        metrics=["net_profit_margin"],
        as_of=capture,
        observed_only=True,
    )
    require(packet["claims"][0]["measurement"] == observed, "Observed export mismatch")
    request = {"provider": provider, "model": ""}
    prompt = {"question": "What was Apple's net profit margin in FY2024?", **request, **clock}
    bad = client.post("/api/ask", json={**prompt, "model": "../alternate"})
    require(bad.status_code == 400, "Client override accepted")
    trace = post("ask", **prompt)
    replay = post("trajectory", id=trace["run_id"], experiment="", replay=True)["replay"]
    require(replay["answer_replay"] == replay["tool_replay"] == "pass", "Replay failed")
    citations = trace["final"]["citations"]
    require(
        len(citations) == 1 and citations[0]["value"] == row["result"]["display_value"],
        "Reference question not answered with the expected margin",
    )
    benchmark = post("benchmark", dataset="annual-v1", split="dev", call_cost="0", **request)
    saved = post("report", id=benchmark["id"])
    require(saved == benchmark and len(saved["results"]) == 4, "Stored report mismatch")
    case = saved["results"][0]
    replayed = post("trajectory", id=case["run_id"], experiment=saved["id"], replay=True)
    expected = "failed_run" if case["status"] == "failure" else "pass"
    require(
        replayed["record"]["sha256"] == case["trace_sha256"]
        and replayed["replay"]["tool_replay"] == "pass"
        and replayed["replay"]["answer_replay"] == expected,
        "Benchmark case replay mismatch",
    )
    return seal(
        {
            "kind": "loopback_dashboard_acceptance",
            "provider": trace["provider"],
            "measurements": len(panel["rows"]),
            "time_machine": {"boundaries": "pass", "capture": capture, "export": packet["sha256"]},
            "replay": replay,
            "trace_sha256": trace["sha256"],
            "evidence": row["bundle_ids"],
            "experiment": saved["id"],
            "case_replay": replayed["replay"],
            "dev": saved["summary"],
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("evidence/research.duckdb"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--transformer", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.db, args.output, args.transformer), indent=2))
