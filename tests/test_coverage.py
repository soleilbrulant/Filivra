"""Synthetic SEC-shaped responses only. No live identity or model required."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import httpx
import pytest
from test_analysis import FACTS_URL, REVENUE_TAG, SUBMISSIONS_URL, TICKERS_URL

from financial_evidence_engine.analysis import CONCEPTS
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.sec_client import SECClient
from financial_evidence_engine.workspace import Workspace

pytest_plugins = ["test_analysis"]
CLOCK = {"as_of": "2025-01-01T00:00:00Z", "observed_only": False}
ISSUER = {"ticker": "QZ-D", "cik": "0000320193"}
REQUEST = {**CLOCK, **ISSUER}


@pytest.fixture
def terminal(tmp_path, payloads):
    calls = []
    payloads[TICKERS_URL]["0"].update(ticker="QZ-D", title="Quartz & Dune Industries Inc.")

    def handler(request):
        url = str(request.url)
        calls.append(url)
        assert url in payloads
        return httpx.Response(200, json=payloads[url]) if payloads[url] else httpx.Response(404)

    client = SECClient(
        "offline-mock-contact",
        transport=httpx.MockTransport(handler),
        now=lambda: datetime(2026, 1, 2, tzinfo=UTC),
        sleep=lambda _: None,
    )
    app = Workspace(tmp_path / "panel.duckdb", tmp_path / "app", client=client)
    yield app, calls
    app.close()


def test_cold_discovery_restart_and_concurrent_selections(terminal, monkeypatch):
    app, calls = terminal
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    for query in ["qz-d", "Quartz Dune", "320193", "0000320193", "CIK: 320193"]:
        assert app.search(query, False)["matches"] == [
            {**ISSUER, "name": "Quartz & Dune Industries Inc."}
        ]
    assert not app.search("doesnotexist", False)["matches"]
    assert calls == [TICKERS_URL]
    assert app.dispatch("coverage", REQUEST)["years"] == [2024]
    assert calls == [TICKERS_URL, FACTS_URL]
    job = {**REQUEST, "year": 2024}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: app.dispatch("ensure", job), range(2)))
    assert sorted(r["status"] for r in results) == ["cached", "inserted"]
    assert all(c["status"] == "pass" for c in results[0]["checks"].values())
    assert calls == [TICKERS_URL, FACTS_URL, SUBMISSIONS_URL]
    restored = Workspace(app.path, app.root)
    assert restored.search("Quartz", False)["matches"][0]["cik"] == ISSUER["cik"]
    assert restored.coverage(**REQUEST)["years"] == [2024]
    assert restored.ensure(**job)["bundle_id"] == results[0]["bundle_id"]
    assert restored.catalog()["bundles"] == 1 and len(list((app.root / "runs").iterdir())) == 1
    assert restored.ensure(**{**job, "observed_only": True})["status"] == "unavailable"


def test_offline_empty_database_cache_and_integrity(terminal, monkeypatch):
    app, calls = terminal
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    assert app.coverage(**REQUEST)["years"]
    offline = Workspace(app.path, app.root)
    assert offline.search("320193", False)["matches"]
    assert offline.coverage(**REQUEST)["years"]
    assert "SEC_USER_AGENT" in offline.ensure(**REQUEST, year=2024)["reason"]
    source = app.cache.lookup(FACTS_URL)
    (source.directory / source.sources[0]["raw_path"]).write_text("{}")
    with pytest.raises(AnalysisError, match="hash mismatch"):
        offline.coverage(**REQUEST)
    assert len(calls) == 2 and app.catalog()["bundles"] == 0


def test_pre_filing_observation_and_ineligible_identity(terminal):
    app, calls = terminal
    observed = {**REQUEST, "observed_only": True}
    assert not app.coverage(**observed)["years"] and calls == []
    with pytest.raises(AnalysisError, match="CIK"):
        app.coverage(**{**REQUEST, "cik": "0000000001"})
    assert calls == [TICKERS_URL]
    early = {**REQUEST, "as_of": "2024-11-02T03:59:59Z"}
    assert not app.coverage(**early)["years"]
    assert app.ensure(**early, year=2024)["status"] == "unavailable"
    assert app.catalog()["bundles"] == 0
    assert (
        app.ensure(**{**REQUEST, "as_of": "2024-11-02T04:00:00Z"}, year=2024)["status"]
        == "inserted"
    )
    assert not app.coverage(**observed)["years"]
    assert (
        app.ensure(**{**observed, "as_of": "2026-01-02T00:00:00Z"}, year=2024)["status"] == "cached"
    )
    assert len(calls) == 3


def test_partial_filing_missing_and_conflicts(terminal, payloads):
    app, calls = terminal
    facts = payloads[FACTS_URL]["facts"]["us-gaap"]
    del facts[CONCEPTS["net_income"][0]]
    facts[REVENUE_TAG]["units"]["USD"].pop()
    result = app.ensure(**REQUEST, year=2024)
    assert set(result["missing"]) == {"net_income", "net_profit_margin", "revenue_growth"}
    panel = app.panel(["QZ-D"], [2024], **CLOCK)
    assert len(panel["rows"]) == 5 and len(panel["missing"]) == 3
    assert panel["verification"]["checks"]["pipeline_agreement"]["status"] == "unavailable"
    assert app.ensure(**REQUEST, year=2023)["status"] == "unavailable" and len(calls) == 3


@pytest.mark.parametrize("case", ["no-data", "foreign", "conflict", "wrong-cik"])
def test_unsupported_and_invalid_fail_closed(terminal, payloads, case):
    app, _ = terminal
    if case == "no-data":
        payloads[FACTS_URL] = None
    if case == "foreign":
        payloads[FACTS_URL]["facts"] = {"ifrs-full": {}}
    if case in ("no-data", "foreign"):
        assert app.coverage(**REQUEST)["reason"]
    else:
        if case == "wrong-cik":
            payloads[FACTS_URL]["cik"] = 2
        else:
            facts = payloads[FACTS_URL]["facts"]["us-gaap"][REVENUE_TAG]["units"]["USD"]
            facts.append({**facts[0], "val": 0})
        with pytest.raises(AnalysisError, match="CIK|Ambiguous"):
            app.ensure(**REQUEST, year=2024)
    assert app.catalog()["bundles"] == 0


def test_dynamic_names_replay_and_unknown_issuer(terminal):
    app, _ = terminal
    app.ensure(**REQUEST, year=2024)
    for name in ("Quartz & Dune Industries", "qz-d", "CIK 320193"):
        trace = app.ask(
            f"What was {name}'s net profit margin in FY2024?",
            **CLOCK,
            provider="scripted",
            model="",
        )
        assert trace["requested_question"].startswith("What was " + name)
        assert "$QZ-D" in trace["question"]
        assert trace["final"]["citations"][0]["value"] == "23.97"
        assert app.trajectory(trace["run_id"], "", True)["replay"]["answer_replay"] == "pass"
    trace = app.ask(
        "Compare Quartz & Dune Industries and unknown issuer revenue FY2024",
        **CLOCK,
        provider="scripted",
        model="",
    )
    assert trace["final"]["termination_reason"] == "abstained_unsupported"


def test_rank_only_selected_peers(tmp_path, payloads, run):
    from test_factors import bundle

    from financial_evidence_engine.store import connect, ingest

    db_path = tmp_path / "rank.duckdb"
    with connect(db_path) as db:
        for symbol in ["AAPL", "QZ-D"]:
            ingest(db, bundle(payloads, run, ticker=symbol))
    app = Workspace(db_path, tmp_path / "data")
    body = {
        **CLOCK,
        "provider": "scripted",
        "model": "",
        "question": "Which company had the highest operating cash flow in FY2024?",
    }
    trace = app.dispatch("ask", {**body, "peers": ["QZ-D", "AAPL"]})
    assert trace["final"]["citations"][0]["ticker"] == "QZ-D"
    assert {r["ticker"] for r in trace["final"]["comparison_evidence"]} == {"QZ-D", "AAPL"}
    assert "GOOGL" not in trace["question"]
    assert app.trajectory(trace["run_id"], "", True)["replay"]["answer_replay"] == "pass"
    for peers in (["QZ-D"], ["QZ-D", "QZ-D"], ["AAPL", "GOOGL"], ["../../private"]):
        with pytest.raises(AnalysisError):
            app.dispatch("ask", {**body, "peers": peers})


def test_ambiguous_and_reserved_names_require_explicit_symbol():
    from financial_evidence_engine.planning import bind_companies

    records = [
        ("QZ-A", "0123456789", "Quartz Inc."),
        ("QZ-B", "0123456789", "Quartz Inc."),
        ("ON", "0000123456", "On Semiconductor Corp"),
    ]
    with pytest.raises(AnalysisError, match="Ambiguous"):
        bind_companies("Quartz sales for FY2024?", records)
    assert bind_companies("On Semiconductor revenue FY2024?", records) == "$ON revenue FY2024?"
    assert bind_companies("$QZ-B revenue FY2024?", records) == "$QZ-B revenue FY2024?"


def test_recheck_history_and_suppress_repeated_not_found(terminal, payloads):
    app, calls = terminal
    saved = payloads[FACTS_URL]
    payloads[FACTS_URL] = None
    for _ in range(2):
        assert not app.dispatch("coverage", REQUEST)["years"]
    assert calls == [TICKERS_URL, FACTS_URL]
    payloads[FACTS_URL] = saved
    update = {**REQUEST, "refresh": True}
    with pytest.raises(AnalysisError, match="Snapshot-only"):
        app.dispatch("coverage", {**update, "observed_only": True})
    with pytest.raises(AnalysisError, match="CIK"):
        app.dispatch("coverage", {**update, "cik": "0000000011"})
    with pytest.raises(AnalysisError, match="boolean"):
        app.dispatch("coverage", {**update, "refresh": "true"})
    assert app.dispatch("coverage", update)["years"] == [2024]
    assert app.ensure(**REQUEST, year=2024)["status"] == "inserted"
    assert calls == [TICKERS_URL, FACTS_URL, SUBMISSIONS_URL, FACTS_URL]


def test_zero_revenue_preserves_amounts_and_omits_undefined_margin(terminal, payloads):
    app, _ = terminal
    payloads[FACTS_URL]["facts"]["us-gaap"][REVENUE_TAG]["units"]["USD"][0]["val"] = 0
    for status in ("inserted", "cached"):
        result = app.ensure(**REQUEST, year=2024)
        assert result["status"] == status and set(result["missing"]) == {"net_profit_margin"}
    panel = app.panel(["QZ-D"], [2024], **CLOCK)
    assert len(panel["rows"]) == 7 and panel["missing"][0]["metric"] == "net_profit_margin"
    assert "positive" in panel["missing"][0]["reason"]
    assert next(r for r in panel["rows"] if r["metric"] == "revenue")["result"]["value"] == "0"


def test_time_machine_unavailable_input_and_tamper(terminal, payloads):
    app, calls = terminal
    del payloads[FACTS_URL]["facts"]["us-gaap"][CONCEPTS["net_income"][0]]
    app.ensure(**REQUEST, year=2024)
    result = app.timeline("QZ-D", [2024], "net_profit_margin", CLOCK["as_of"], True)
    assert result["events"][0]["captured_at"] is None
    assert result["filing"]["missing"][0]["metric"] == "net_profit_margin"
    assert not result["observed"]["rows"]
    source = next((app.root / "runs").glob("*/raw/*.json"))
    source.write_bytes(b"{}")
    with pytest.raises(AnalysisError, match="hash mismatch"):
        app.timeline("QZ-D", [2024], "revenue", CLOCK["as_of"], False)
    assert len(calls) == 3


def test_interactive_provider_scope_has_no_reference_universe(terminal):
    import json

    from financial_evidence_engine.analyst import interactive_run
    from financial_evidence_engine.planning import INSTRUCTIONS
    from financial_evidence_engine.providers import HTTPModel

    app, _ = terminal
    app.ensure(**REQUEST, year=2024)
    prompts = []

    def handler(request):
        messages = json.loads(request.content)["messages"]
        prompts.append(messages[0]["content"])
        plan = {"operation": "report", "metric": "revenue", "tickers": ["QZ-D"], "years": [2024]}
        return httpx.Response(200, json={"message": {"content": json.dumps(plan)}, "done": True})

    model = HTTPModel("ollama", "mock", "http://127.0.0.1/chat", None, httpx.MockTransport(handler))
    result, _ = interactive_run(
        "Quartz & Dune Industries revenue FY2024?", app.path, model=model, **CLOCK
    )
    assert result["citations"][0]["ticker"] == "QZ-D"
    assert len(prompts) == 1 and "QZ-D" in prompts[0] and "AAPL" not in prompts[0]
    assert "AAPL, MSFT, GOOGL" in INSTRUCTIONS


def test_refresh_retains_earlier_directory_without_network(terminal, payloads, monkeypatch):
    app, calls = terminal
    strict = {"query": "Quartz", "refresh": False, "observed_only": True, "as_of": CLOCK["as_of"]}
    assert app.dispatch("search", strict)["matches"] == [] and not calls
    with pytest.raises(AnalysisError, match="Snapshot-only"):
        app.dispatch("search", {**strict, "refresh": True})
    assert app.search("Quartz", False)["matches"][0]["ticker"] == "QZ-D"
    monkeypatch.setattr(app.live, "_now", lambda: datetime(2026, 3, 1, tzinfo=UTC))
    payloads[TICKERS_URL]["0"]["title"] = "Replacement Company"
    assert app.search("Replacement", True)["matches"][0]["name"] == "Replacement Company"
    old = app.dispatch("search", {**strict, "as_of": "2026-02-01T00:00:00Z"})
    assert old["matches"][0]["name"] == "Quartz & Dune Industries Inc."
    assert app.dispatch("search", strict)["matches"] == []
    assert calls == [TICKERS_URL, TICKERS_URL]


@pytest.mark.parametrize("conflict", [False, True])
def test_recover_from_refreshed_snapshot_respects_both_clocks(
    terminal, payloads, monkeypatch, conflict
):
    app, calls = terminal
    facts = payloads[FACTS_URL]["facts"]["us-gaap"]
    concept = CONCEPTS["net_income"][0]
    income = facts.pop(concept)
    initial = app.ensure(**REQUEST, year=2024)
    assert set(initial["missing"]) == {"net_income", "net_profit_margin"}
    assert app.catalog()["bundles"] == 1

    # Only the explicit refresh may use the mock SEC transport.
    monkeypatch.setattr(app.live, "_now", lambda: datetime(2026, 3, 1, tzinfo=UTC))
    facts[concept] = income
    if conflict:
        facts[REVENUE_TAG]["units"]["USD"][0]["val"] += 1
    app.coverage(**REQUEST, refresh=True)
    count = len(calls)
    strict = {**ISSUER, "year": 2024, "observed_only": True}
    old = app.ensure(**strict, as_of="2026-02-28T23:59:59Z")
    assert old["status"] == "cached" and set(old["missing"]) == set(initial["missing"])
    at_capture = "2026-03-01T00:00:00Z"
    if conflict:
        with pytest.raises(AnalysisError, match="Conflicting fact observations"):
            app.ensure(**strict, as_of=at_capture)
        assert app.catalog()["bundles"] == 1
    else:
        recovered = app.ensure(**strict, as_of=at_capture)
        assert not recovered["missing"]
        assert recovered["recovered_metrics"] == ["net_income", "net_profit_margin"]
        assert app.ensure(**strict, as_of=at_capture)["status"] == "cached"
        assert app.catalog()["bundles"] == 2
        prior = app.ensure(**strict, as_of="2026-02-28T23:59:59Z")
        assert prior == old
    assert len(calls) == count


def test_sec_name_variants_keep_exact_tickers_and_refuse_collisions():
    from financial_evidence_engine.planning import bind_companies

    records = [
        ("QZ-A", "0000000011", "Quartz Basin Corp /NEW"),
        ("CNB", "0000000012", "Canyon Brook Co"),
    ]
    assert (
        bind_companies("Compare Quartz Basin and Canyon-Brook", records) == "Compare $QZ-A and $CNB"
    )
    assert bind_companies("Compare $QZ-A and $CNB", records) == "Compare $QZ-A and $CNB"
    records.append(("OTH", "0000000013", "Canyon-Brook Inc."))
    with pytest.raises(AnalysisError, match="Ambiguous"):
        bind_companies("Canyon Brook revenue FY2024?", records)
