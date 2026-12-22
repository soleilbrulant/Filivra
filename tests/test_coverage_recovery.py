"""Statement enrichment in an offline workspace, including real retained Apple evidence."""

import socket
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from test_analysis import CIK, FACTS_URL, rows

from financial_evidence_engine.analysis import CONCEPTS, METRICS, analyze
from financial_evidence_engine.coverage import Selection
from financial_evidence_engine.evidence import AnalysisError, EvidenceSession, timestamp
from financial_evidence_engine.portable import restore_workspace
from financial_evidence_engine.store import annual, candidates, captured_at, connect, ingest
from financial_evidence_engine.workspace import Workspace

pytest_plugins = ["test_analysis"]
AS_OF = "2025-06-01T00:00:00Z"
JOB = {"ticker": "AAPL", "cik": CIK, "year": 2024, "as_of": AS_OF, "observed_only": False}


@pytest.fixture
def offline(tmp_path, monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("Recovery must not use the network")

    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(Workspace, "_client", blocked)
    return Workspace(tmp_path / "test.duckdb", tmp_path / "work")


def test_apple_offline_full_statement_recovery(offline, tmp_path):
    # Start each selection with only a narrow revenue materialization. The source
    # DB is separate, is never given to the workbench, and may not fill any gap.
    archive = Path(__file__).parents[1] / "experiments/research-v1/annual-report.zip"
    original_db = restore_workspace(
        archive,
        tmp_path / "original",
        expected_sha256="28e5ab539df70cbdab959dd10ead265d459e09f95587403b86baf39e50d68c30",
    )
    with connect(original_db, read_only=True) as db:
        source = EvidenceSession(Path(candidates(db, "AAPL", 2024)[0][1]))
    ids = {}
    for year in (2024, 2016):
        narrow = Selection(lambda _: source)
        item = analyze(narrow, ticker="AAPL", fiscal_year=year, as_of=AS_OF, metrics=["revenue"])
        target = tmp_path / str(year)
        narrow.save(target, item)
        with connect(offline.path) as db:
            inserted = ingest(db, target)
            ids[year] = inserted["bundle_id"]
            assert inserted["facts_added"] == 1
        if year == 2024:
            first_capture = captured_at(item)
            first_filing = timestamp(item["filing"]["available_from"])

    panel = offline.panel(["AAPL"], [2024], AS_OF, False)
    assert len(panel["rows"]) == 1 and len(panel["missing"]) == 7
    for observed, boundary in [(True, first_capture), (False, first_filing)]:
        before = (boundary - timedelta(microseconds=1)).isoformat()
        job = {**JOB, "as_of": before, "observed_only": observed}
        assert offline.dispatch("ensure", job)["status"] == "unavailable"
    assert offline.catalog()["bundles"] == 2
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: offline.dispatch("ensure", JOB), range(2)))
    assert sorted(r["status"] for r in results) == ["cached", "inserted"]
    recovered = next(r for r in results if r["status"] == "inserted")
    assert recovered["recovered_metrics"] == list(METRICS[1:])
    assert recovered["facts_added"] == 7 and recovered["missing"] == {}
    assert recovered["filing"]["accession"] == "0000320193-24-000123"
    assert all(check["status"] == "pass" for check in recovered["checks"].values())
    assert {result["bundle_id"] for result in results} == {recovered["bundle_id"]}
    assert (
        offline.dispatch("ensure", {**JOB, "as_of": first_filing.isoformat()})["status"] == "cached"
    )
    observed = {**JOB, "as_of": first_capture.isoformat(), "observed_only": True}
    assert offline.dispatch("ensure", observed)["status"] == "cached"
    with connect(offline.path, read_only=True) as db:
        selection = annual(db, "AAPL", 2024, AS_OF)
        assert set(selection.observations) == {ids[2024], recovered["bundle_id"]}
        prior = selection.observations[ids[2024]]
        enriched = selection.observations[recovered["bundle_id"]]
        assert list(prior["facts"]) == ["revenue"]
        for field in ("sources", "period", "filing", "selection_policy"):
            assert prior[field] == enriched[field]
        assert enriched["facts"]["net_income"]["value"] == "93736000000"
        assert enriched["calculations"]["net_profit_margin"]["display_value"] == "23.97"
    panel = offline.panel(["AAPL"], [2024], AS_OF, False)
    assert not panel["missing"] and {r["metric"] for r in panel["rows"]} == set(METRICS)

    # This older accession really lacks the mapped cash-flow observation in
    # the retained companyfacts. Keep that gap and derive the other six.
    for status in ("inserted", "cached"):
        older = offline.dispatch("ensure", {**JOB, "year": 2016})
        assert older["status"] == status
        assert older["filing"]["accession"] == "0001628280-16-020309"
        assert set(older["missing"]) == {"operating_cash_flow"}
    assert offline.catalog()["bundles"] == 4
    assert len(list((offline.root / "runs").iterdir())) == 2


@pytest.mark.parametrize(
    "command",
    [
        "UPDATE filings SET available_from='2027-01-01T00:00:00Z'",
        "UPDATE reporting_periods SET fiscal_year=2025",
        "UPDATE ticker_observations SET ticker='OTHER'",
        "DELETE FROM filings",
    ],
)
def test_corrupt_indexes_cannot_conceal_conflicting_evidence(offline, run, payloads, command):
    with connect(offline.path) as db:
        ingest(db, run(payloads, metrics=["revenue"])[1])
        db.execute(command)
        rows(payloads, "net_income")[0]["val"] += 1000
        ingest(db, run(payloads, metrics=["revenue"])[1])
    with pytest.raises(AnalysisError, match="disagrees with source bundle"):
        offline.dispatch("ensure", JOB)
    assert offline.catalog()["bundles"] == 2
    assert not (offline.root / "runs").exists()


def test_conflicting_unselected_facts_rejected_before_recovery(offline, run, payloads):
    # Both original queries agree on all materialized facts. Their unused net
    # income observations disagree. Neither may win by insertion order.
    with connect(offline.path) as db:
        for _ in range(2):
            ingest(db, run(payloads, metrics=["revenue"])[1])
            rows(payloads, "net_income")[0]["val"] += 1
    with pytest.raises(AnalysisError, match="Conflicting fact observations"):
        offline.dispatch("ensure", JOB)
    assert offline.catalog()["bundles"] == 2
    assert not (offline.root / "runs").exists()
    assert len(offline.panel(["AAPL"], [2024], AS_OF, False)["rows"]) == 1


def test_complementary_snapshots_recover_without_mixing_operands(offline, run, payloads):
    gaap = payloads[FACTS_URL]["facts"]["us-gaap"]
    with connect(offline.path) as db:
        for metric in ("net_income", "total_assets"):
            concept = CONCEPTS[metric][0]
            absent = gaap.pop(concept)
            ingest(db, run(payloads, metrics=["revenue"])[1])
            gaap[concept] = absent
    result = offline.dispatch("ensure", JOB)
    assert result["recovered_metrics"] == list(METRICS[1:]) and not result["missing"]
    assert offline.dispatch("ensure", JOB)["facts_added"] == 0
    assert offline.catalog()["bundles"] == 4
    with connect(offline.path, read_only=True) as db:
        selected = annual(db, "AAPL", 2024, AS_OF)
        margin = selected.metric("net_profit_margin")
        assets = selected.metric("total_assets")
        assert margin["bundle_ids"] != assets["bundle_ids"]
        assert len({fact["sha256"] for fact in margin["facts"].values()}) == 1


def test_ambiguous_new_fact_does_not_replace_good_revenue(offline, run, payloads):
    facts = rows(payloads, "net_income")
    facts.append({**facts[0], "val": 0})
    with connect(offline.path) as db:
        ingest(db, run(payloads, metrics=["revenue"])[1])
    with pytest.raises(AnalysisError, match="Ambiguous net_income"):
        offline.dispatch("ensure", JOB)
    assert offline.catalog()["bundles"] == 1
    assert offline.panel(["AAPL"], [2024], AS_OF, False)["rows"][0]["metric"] == "revenue"


@pytest.mark.parametrize("missing", [True, False])
def test_incomplete_or_corrupt_raw_capture_never_replaced(offline, run, payloads, missing):
    item, directory, _ = run(payloads, metrics=["revenue"])
    with connect(offline.path) as db:
        ingest(db, directory)
    ref = next(s for s in item["sources"] if s["source_url"] == FACTS_URL)
    raw = directory / ref["raw_path"]
    if missing:
        raw.rename(directory / "unavailable.json")
        with pytest.raises(FileNotFoundError):
            offline.dispatch("ensure", JOB)
    else:
        raw.write_bytes(raw.read_bytes() + b" ")
        with pytest.raises(AnalysisError, match="hash mismatch"):
            offline.dispatch("ensure", JOB)
    assert offline.catalog()["bundles"] == 1
    assert not (offline.root / "runs").exists()


def test_same_accession_and_currency_even_when_usd_is_present(offline, run, payloads):
    for concept in payloads[FACTS_URL]["facts"]["us-gaap"].values():
        concept["units"]["EUR"] = [
            {**row, "val": row["val"] + 1} for row in concept["units"]["USD"]
        ]
    with connect(offline.path) as db:
        ingest(db, run(payloads, currency="EUR", metrics=["revenue"])[1])
    with pytest.raises(AnalysisError, match="CIK"):
        offline.dispatch("ensure", {**JOB, "cik": "0000000001"})
    assert not offline.dispatch("ensure", JOB)["missing"]
    panel = offline.panel(["AAPL"], [2024], AS_OF, False)
    assert len(panel["rows"]) == len(METRICS)
    assert {f["unit"] for r in panel["rows"] for f in r["facts"].values()} == {"EUR"}


@pytest.mark.parametrize("complete_first", [True, False])
def test_complete_panel_cannot_hide_a_narrow_conflict(offline, run, payloads, complete_first):
    with connect(offline.path) as db:
        for complete in (complete_first, not complete_first):
            ingest(db, run(payloads, metrics=list(METRICS) if complete else ["revenue"])[1])
            rows(payloads, "net_income")[0]["val"] += 1000
    with pytest.raises(AnalysisError, match="Conflicting fact observations"):
        offline.dispatch("ensure", JOB)
    assert offline.catalog()["bundles"] == 2
    assert not (offline.root / "runs").exists()
