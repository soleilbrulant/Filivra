"""HTTP requests through the real handler and DuckDB using in-memory sockets and mocked SEC."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest

from financial_evidence_engine.dashboard import ASSETS, Handler
from financial_evidence_engine.sec_client import SECClient
from financial_evidence_engine.workspace import Workspace

AS_OF = "2025-06-01T00:00:00Z"
HOST = "127.0.0.1:8765"
CLOCK = {"as_of": AS_OF, "observed_only": False}
PROVIDER = {"provider": "scripted", "model": ""}
pytest_plugins = ["test_analysis"]


class MemorySocket:
    def __init__(self, request):
        self.request = io.BytesIO(request)
        self.response = bytearray()

    def settimeout(self, value):
        pass

    def makefile(self, *args):
        return self.request

    def sendall(self, chunk):
        self.response.extend(chunk)


@pytest.fixture
def api(payloads, tmp_path):
    calls = []

    def sec(request):
        calls.append(str(request.url))
        assert request.headers["user-agent"] == "offline-mock-contact"
        return httpx.Response(200, json=payloads[str(request.url)])

    client = SECClient(
        "offline-mock-contact",
        transport=httpx.MockTransport(sec),
        now=lambda: datetime(2026, 12, 13, tzinfo=UTC),
        sleep=lambda _: None,
    )
    workspace = Workspace(tmp_path / "test.duckdb", tmp_path / "workspace", client=client)
    server = SimpleNamespace(workspace=workspace, server_port=8765)

    def request(route, body=None, *, status=200, headers=None, method="POST", raw=None):
        content = raw if raw is not None else json.dumps(body if body is not None else {}).encode()
        fields = {
            "Host": HOST,
            "Origin": "http://" + HOST,
            "X-FEE-Client": "workbench",
            "Content-Type": "application/json",
            "Content-Length": str(len(content)),
            **(headers or {}),
        }
        path = "/api/" + route if method == "POST" else route
        command = f"{method} {path} HTTP/1.1\r\n"
        command += "".join(f"{k}: {v}\r\n" for k, v in fields.items() if v is not None) + "\r\n"
        connection = MemorySocket(command.encode() + content)
        Handler(connection, ("127.0.0.1", 1234), server)
        head, output = connection.response.split(b"\r\n\r\n", 1)
        assert int(head.split()[1]) == status, output.decode()[:300]
        assert b"frame-ancestors 'none'" in head and b"Access-Control-Allow-Origin" not in head
        assert b"offline-mock-contact" not in output
        assert b"test-private-key" not in output
        if b"application/zip" in head:
            return bytes(output)
        return json.loads(output) if b"application/json" in head else output.decode()

    request.calls = calls
    yield request
    workspace.close()


def add(api):
    return api("ingest", {"ticker": "AAPL", "year": 2024, "as_of": AS_OF, "mode": "capture"})


def test_full_stack_capture_to_answer_and_replay(api, monkeypatch):
    monkeypatch.setenv("FEE_REMOTE_API_KEY", "test-private-key")
    assert api("catalog")["companies"] == []
    assert api("search", {"query": "apple", "refresh": True})["matches"][0]["ticker"] == "AAPL"
    assert add(api)["facts_added"] == 7
    assert len(api.calls) == 4
    assert api("catalog")["companies"][0]["years"] == [2024]
    assert api("search", {"query": "aapl", "refresh": False})["source"]["sha256"]
    assert (
        api("ingest", {"ticker": "AAPL", "year": 2024, "as_of": AS_OF, "mode": "derive"})["status"]
        == "duplicate"
    )
    results = api("panel", {"tickers": ["AAPL"], "years": [2023, 2024], **CLOCK})
    assert len(results["rows"]) == 8 and len(results["missing"]) == 1
    assert all(c["status"] == "pass" for c in results["verification"]["checks"].values())
    source = api(
        "evidence", {"ticker": "AAPL", "year": 2024, "metric": "net_profit_margin", **CLOCK}
    )
    assert source["measurement"]["result"]["display_value"] == "23.97"
    assert source["raw"]["net_income"][0]["row"]["val"] == 93736000000
    assert source["filing"]["source_url"].startswith("https://www.sec.gov/Archives/")
    factors = api(
        "factors", {"tickers": ["AAPL"], "year": 2024, "weights": {"revenue_growth": "1"}, **CLOCK}
    )
    assert factors["rows"][0]["factors"]["return_on_assets"]["value"] is None
    question = {"question": "Apple revenue in FY2024?", **CLOCK, **PROVIDER}
    trace = api("ask", question)
    assert trace["final"]["citations"][0]["value"] == "391035000000"
    assert api("runs")["questions"][0]["run_id"] == trace["run_id"]
    replay = api("trajectory", {"experiment": "", "id": trace["run_id"], "replay": True})
    assert replay["replay"]["answer_replay"] == "pass"
    for altered in ({"observed_only": True}, {"as_of": "2024-11-01T00:00:00Z"}):
        early = api("ask", {**question, **altered})
        assert early["final"]["termination_reason"] == "abstained_unavailable"
        assert (
            api("trajectory", {"experiment": "", "id": early["run_id"], "replay": True})["replay"][
                "answer_replay"
            ]
            == "pass"
        )
    assert len(api.calls) == 4


def test_experiment_api(api):
    add(api)
    config = {"dataset": "annual-v1", "split": "train", "call_cost": "0.01", **PROVIDER}
    report = api("benchmark", config)
    other = api("benchmark", {**config, "provider": "abstain"})
    assert len(api("runs")["reports"]) == 2
    assert api("report", {"id": report["id"]})["summary"]["verified"] == 11
    compared = api("compare", {"before": other["id"], "after": report["id"]})
    assert len(compared["improvements"]) == 10
    args = {"id": report["results"][0]["run_id"], "experiment": report["id"], "replay": True}
    assert api("trajectory", args)["replay"]["answer_replay"] == "pass"
    assert api("trajectory", {**args, "experiment": other["id"]}, status=400)["error"]


@pytest.mark.parametrize(
    "fields",
    [
        {"Origin": None},
        {"Origin": "https://example.org"},
        {"Content-Type": "text/plain"},
        {"X-FEE-Client": None},
        {"Host": "example.org:8765"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Origin": "http://localhost:8765"},
    ],
)
def test_origin_guards(api, fields):
    assert api("catalog", headers=fields, status=403)["error"]
    assert not api.calls


@pytest.mark.parametrize(
    "fields",
    [
        {"Content-Length": "-1"},
        {"Content-Length": "1000000"},
        {"Transfer-Encoding": "chunked"},
        {"Content-Length": None},
    ],
)
def test_size_guards(api, fields):
    assert api("catalog", headers=fields, status=413)["error"]


@pytest.mark.parametrize(
    "route,body",
    [
        ("catalog", {"path": "../"}),
        ("catalog", ["not an object"]),
        ("report", {"id": "../report.json"}),
        ("ask", {"question": "x", **CLOCK, "provider": "os:system", "model": ""}),
        ("ask", {"question": "x", **CLOCK, "provider": "policy", "model": "../test"}),
        ("ask", {"question": "x", **CLOCK, "provider": "scripted", "model": "unexpected"}),
        ("panel", {"tickers": [["AAPL"]], "years": [2024], **CLOCK}),
        ("panel", {"tickers": ["AAPL"], "years": [True], **CLOCK}),
        ("ingest", {"ticker": "../", "year": 2024, "mode": "derive", "as_of": AS_OF}),
        ("search", {"query": "a", "refresh": "true"}),
        ("benchmark", {"dataset": "../../private", "split": "train", "call_cost": "0", **PROVIDER}),
    ],
)
def test_invalid_requests_make_no_sec_calls(api, route, body):
    assert api(route, body, status=400)["error"]
    assert not api.calls


def test_static_allowlist_and_strict_json(api):
    assert "Filivra" in api("/", method="GET")
    for asset in ASSETS:
        content = api("/" + asset, method="GET")
        assert content and "innerHTML" not in content
    for path in ("/../pyproject.toml", "/evidence/fee.duckdb", "/api/catalog", "/app.js?x"):
        assert api(path, method="GET", status=404)["error"]
    assert api("missing", status=404)["error"]
    assert api("catalog", raw=b'{"x":1,"x":2}', status=400)["error"]
    assert api("catalog", raw=b'{"x":NaN}', status=400)["error"]


def test_invalid_provider_ids_never_reach_dashboard(api, monkeypatch):
    monkeypatch.setenv("FEE_REMOTE_API_KEY", "test-private-key")
    monkeypatch.setenv("FEE_REMOTE_URL", "https://example.org")
    monkeypatch.setenv("FEE_REMOTE_MODEL", "test-private-key")
    monkeypatch.setenv("FEE_LOCAL_MODEL", "test-private-key")
    monkeypatch.setenv("FEE_OLLAMA_MODEL", "sk-test-private-key")
    providers = api("catalog")["providers"]
    assert not providers["remote"]["enabled"]
    assert all(not providers[k]["model"] for k in ("remote", "ollama", "local"))


def test_decimal_comparison_and_large_fact_transport(tmp_path, payloads, run):
    from test_factors import bundle

    from financial_evidence_engine.store import connect, ingest

    database = tmp_path / "comparison.duckdb"
    # Adjacent integers which JavaScript Number rounds to the same double.
    with connect(database) as db:
        ingest(db, bundle(payloads, run, assets=2**53))
        ingest(db, bundle(payloads, run, ticker="MSFT", assets=2**53 + 1))
    workspace = Workspace(database, tmp_path)
    panel = workspace.panel(["AAPL", "MSFT"], [2024], **CLOCK)
    assets = [r for r in panel["rows"] if r["metric"] == "total_assets"]
    assert [r["ticker"] for r in assets] == ["MSFT", "AAPL"]
    data = workspace.evidence("MSFT", 2024, **CLOCK, metric="total_assets")
    assert data["raw"]["total_assets"][0]["row"]["val"] == str(2**53 + 1)


def test_discover_ingest_and_review_via_http(api):
    company = api("search", {"query": "CIK 320193", "refresh": False})["matches"][0]
    selection = {**CLOCK, "ticker": company["ticker"], "cik": company["cik"]}
    assert api("coverage", selection)["years"] == [2024]
    assert api("ensure", {**selection, "year": 2024})["status"] == "inserted"
    assert api("ensure", {**selection, "year": 2024})["status"] == "cached"
    assert len(api.calls) == 3
    result = api("evidence", {**CLOCK, "ticker": "AAPL", "metric": "revenue_growth", "year": 2024})
    packet = api(
        "export", {**CLOCK, "tickers": ["AAPL"], "years": [2024], "metrics": ["revenue_growth"]}
    )
    assert result["graph"]["nodes"] == packet["claims"][0]["nodes"]
    assert packet["claims"][0]["measurement"] == result["measurement"]
    assert api("ensure", {**selection, "cik": "1", "year": 2024}, status=400)["error"]
    assert api("export", {**selection, "path": "/tmp/bad"}, status=400)["error"]
    assert len(api.calls) == 3


def test_time_machine_both_clocks_and_opt_in_navigation(api):
    accession = add(api)["filing"]["accession"]
    request = {"ticker": "AAPL", "years": [2024, 2023], "metric": "revenue", "show_events": False}
    before = "2024-11-02T03:59:59Z"
    at = "2024-11-02T04:00:00Z"
    early = api("timeline", {**request, "as_of": before})
    assert "events" not in early
    assert not early["filing"]["rows"] and not early["observed"]["rows"]
    assert accession not in json.dumps(early) and "391035" not in json.dumps(early)
    assert '"filing_url"' not in json.dumps(early)
    archive = api("timeline", {**request, "as_of": before, "show_events": True})
    assert archive.pop("events") == [
        {
            "year": 2024,
            "available_from": "2024-11-02T04:00:00+00:00",
            "captured_at": "2026-12-13T00:00:00+00:00",
        }
    ]
    assert archive == early
    at_filing = api("timeline", {**request, "as_of": at})
    assert at_filing["filing"]["rows"][0]["result"]["value"] == "391035000000"
    assert at_filing["filing"]["rows"][0]["time_basis"] == "filing_availability"
    assert not at_filing["observed"]["rows"]
    just_before = api("timeline", {**request, "as_of": "2026-12-12T23:59:59.999999Z"})
    assert not just_before["observed"]["rows"]
    after = api("timeline", {**request, "as_of": "2026-12-13T00:00:00Z"})
    captured = after["observed"]["rows"][0]
    assert captured["time_basis"] == "observed_snapshots"
    assert captured["result"] == at_filing["filing"]["rows"][0]["result"]
    for changes in ({"years": [2024, 2024]}, {"show_events": 1}, {"metric": "forecast"}):
        assert api("timeline", {**request, "as_of": at, **changes}, status=400)["error"]
    assert len(api.calls) == 3


def test_portable_workbench_transfer_and_origin(api):
    add(api)
    trace = api("ask", {"question": "Apple FY2024 net profit margin?", **CLOCK, **PROVIDER})
    assert trace["evidence_set_sha256"]
    count = len(api.calls)
    raw = api("portable", {"id": trace["run_id"]})
    assert raw.startswith(b"PK")
    headers = {"Content-Type": "application/zip"}
    record = api("reproduce", raw=raw, headers=headers)
    assert record["trajectory"] == trace
    assert api("revalidate", raw=raw, headers=headers)["status"] == "unchanged"
    new = api("rerun", raw=raw, headers={**headers, "X-FEE-Provider": "scripted"})
    assert api("reproduce", raw=new, headers=headers)["trajectory"]["rerun_of"] == record["sha256"]
    api("rerun", raw=raw, headers={**headers, "X-FEE-Provider": "os:system"}, status=400)
    api("reproduce", raw=raw, headers={**headers, "Origin": "https://invalid.test"}, status=403)
    api("reproduce", raw=raw, status=403)
    api("reproduce", raw=raw[:-1], headers=headers, status=400)
    api("reproduce", raw=b"zip", headers={**headers, "Content-Length": "50331649"}, status=413)
    api("portable", {"id": "../path"}, status=400)
    api("ask", raw=raw, headers=headers, status=403)
    assert len(api.calls) == count


def test_composed_review_in_empty_workspace(api):
    from experiments.check_composition import ROOT

    headers = {"Content-Type": "application/zip"}
    raw = (ROOT / "profitability-change.zip").read_bytes()
    historical = api("reproduce", raw=raw, headers=headers)
    assert historical["format"] == "fee-execution-v2"
    assert historical["trajectory"]["final"]["result"]["rows"][0]["ticker"] == "GOOGL"
    assert len(historical["proof"]["claims"]) == 6
    report = api("revalidate", raw=raw, headers=headers)
    assert report["status"] == "unavailable" and report["current"]["result"] is None
    api("rerun", raw=raw, headers={**headers, "X-FEE-Provider": "scripted"}, status=400)
    assert not api.calls and api("catalog")["companies"] == []


def test_workbench_build_execute_reproduce_and_check_current(api, monkeypatch):
    from financial_evidence_engine.analyst import RunState

    def forbidden(*args, **kwargs):
        pytest.fail("Research mode cannot invoke a model")

    monkeypatch.setattr(RunState, "generate", forbidden)
    add(api)
    intake = api.calls.copy()
    assert len(intake) == 3
    form = dict(
        tickers=["AAPL"],
        years=[2024],
        metrics=["revenue", "net_income"],
        currency="USD",
        trend=False,
    )
    plan = api("plan", {"request": form})
    assert plan["coverage_policy"] == "complete"
    assert api("plan", {"request": json.dumps(plan)}) == plan
    question = "Compare revenue and net income for $AAPL in FY2024 using USD"
    assert api("plan", {"request": question}) == plan
    archive = api("research", {"request": question, **CLOCK})
    headers = {"Content-Type": "application/zip"}
    record = api("reproduce", raw=archive, headers=headers)
    assert record["request"]["original"] == question
    assert record["validated_plan"] == plan
    assert record["trajectory"]["final"]["result"]["rows"][0]["value"]["m1_2024"] == "391035000000"
    assert record["verification"]["output"] == "computed"
    assert api("revalidate", raw=archive, headers=headers)["status"] == "unchanged"
    text = api("research", {"request": json.dumps(plan), **CLOCK})
    typed = api("reproduce", raw=text, headers=headers)
    assert typed["proof"] == record["proof"]
    assert typed["attribution"]["outcome"] == "structured_success"
    incomplete = api("research", {"request": form, **CLOCK, "observed_only": True})
    withheld = api("reproduce", raw=incomplete, headers=headers)
    assert withheld["trajectory"]["final"]["result"] is None
    assert withheld["trajectory"]["final"]["failures"][0]["code"] == "capture_after_cutoff"
    assert api.calls == intake


@pytest.mark.parametrize(
    "body",
    [
        {"request": "Ask any other question"},
        {"request": {"version": "fee-composition-v2"}},
        {"request": "{}", "provider": "remote"},
        {"request": "{}", "output": "report.zip"},
        {"request": '{"nodes":[],"nodes":[]}'},
        {
            "request": {
                "metrics": ["revenue"],
                "years": [2024],
                "currency": "USD",
                "tickers": ["AAPL"],
                "trend": 1,
            }
        },
        {"request": "Show forecast FY2024 revenue for $AAPL using USD"},
    ],
)
def test_research_input_is_strict_and_local(api, body):
    assert api("research", {**body, **CLOCK}, status=400)["error"]
    assert not api.calls
