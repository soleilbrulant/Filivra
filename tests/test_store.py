"""Persistent DuckDB integration tests use only mocked SEC responses."""

from __future__ import annotations

import copy
import json
import shutil

import duckdb
import pytest

from financial_evidence_engine.cli import main
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.store import connect, ingest, query, verify

pytest_plugins = ["test_analysis"]  # Reuse SEC-shaped mocked-response fixtures.


@pytest.mark.parametrize("read_only", [True, False])
def test_unknown_schema_is_rejected_without_rewriting_it(tmp_path, read_only):
    path = tmp_path / "other.duckdb"
    with duckdb.connect(str(path)) as db:
        db.execute("CREATE TABLE unrelated (v INTEGER)")
    with pytest.raises(AnalysisError, match="Missing Filivra"):
        connect(path, read_only=read_only)
    with duckdb.connect(str(path)) as db:
        assert db.execute("SHOW TABLES").fetchall() == [("unrelated",)]
        db.execute("CREATE TABLE schema_info AS SELECT 2 AS version")
    with pytest.raises(AnalysisError, match="Unsupported database"):
        connect(path, read_only=read_only)
    with duckdb.connect(str(path), read_only=True) as db:
        assert db.execute("SHOW TABLES").fetchall() == [("schema_info",), ("unrelated",)]


def test_dashboard_starts_during_read_only_research(tmp_path, payloads, run):
    from financial_evidence_engine.workspace import Workspace

    path = tmp_path / "research.duckdb"
    _, bundle, _ = run(payloads)
    with connect(path) as db:
        ingest(db, bundle)
    with connect(path, read_only=True) as db:
        assert db.execute("SELECT current_setting('enable_external_access')").fetchone() == (False,)
        workspace = Workspace(path, tmp_path / "ui")
        assert workspace.catalog()["bundles"] == 1
        assert workspace.panel(["AAPL"], [2024], "2025-01-01T00:00:00Z", False)["rows"]
        assert db.execute("SELECT count(*) FROM financial_facts").fetchone() == (7,)
        workspace.close()


def test_persists_across_connections_and_duplicate_is_idempotent(payloads, run, tmp_path):
    _, bundle, _ = run(payloads)
    path = tmp_path / "facts.duckdb"
    with connect(path) as db:
        first = ingest(db, bundle)
        assert first["status"] == "inserted" and first["facts_added"] == 7
        second = ingest(db, bundle)
        assert second == {"status": "duplicate", "bundle_id": first["bundle_id"], "facts_added": 0}
        assert db.execute("SELECT count(*) FROM financial_facts").fetchone()[0] == 7
    with connect(path) as db:
        result = query(db, "AAPL", 2024, "net_profit_margin", "2024-11-03T00:00:00Z")
        assert result["result"]["display_value"] == "23.97"
        assert (
            verify(db, "AAPL", 2024, "2024-11-03T00:00:00Z")["checks"]["balance_sheet_identity"][
                "status"
            ]
            == "pass"
        )


def test_cutoff_and_accession(payloads, run, tmp_path):
    _, bundle, _ = run(payloads)
    with connect(tmp_path / "db.duckdb") as db:
        ingest(db, bundle)
        with pytest.raises(AnalysisError, match="No available evidence"):
            query(db, "AAPL", 2024, "revenue", "2024-09-28T23:59:59Z")
        with pytest.raises(AnalysisError, match="No available evidence"):
            query(db, "AAPL", 2024, "revenue", "2024-11-03T00:00:00Z", "0000320193-24-000999")


def test_tampering_detected_during_query(payloads, run, tmp_path):
    _, bundle, _ = run(payloads)
    with connect(tmp_path / "db.duckdb") as db:
        ingest(db, bundle)
        source = db.execute(
            "SELECT raw_path FROM evidence_snapshots WHERE source_url LIKE '%companyfacts%'"
        ).fetchone()[0]
        target = bundle / source
        target.write_bytes(target.read_bytes() + b" ")
        with pytest.raises(AnalysisError, match="hash mismatch"):
            query(db, "AAPL", 2024, "revenue", "2024-11-03T00:00:00Z")


def test_transaction_rolls_back_on_write_failure(payloads, run, tmp_path):
    _, bundle, _ = run(payloads)
    with connect(tmp_path / "db.duckdb") as db:
        db.execute("DROP TABLE financial_facts")
        with pytest.raises(duckdb.Error):
            ingest(db, bundle)
        assert db.execute("SELECT count(*) FROM bundles").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM companies").fetchone()[0] == 0


def test_conflicting_observations_rejected(payloads, run, tmp_path):
    _, first, _ = run(payloads)
    # A second valid capture with different evidence bytes and value is a conflict.
    payloads["https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"]["facts"]["us-gaap"][
        "NetIncomeLoss"
    ]["units"]["USD"][0]["val"] += 1
    _, second, _ = run(payloads)
    with connect(tmp_path / "db.duckdb") as db:
        ingest(db, first)
        ingest(db, second)
        with pytest.raises(AnalysisError, match="Conflicting fact observations"):
            query(db, "AAPL", 2024, "net_profit_margin", "2024-11-03T00:00:00Z")


def test_incompatible_currency_observations_rejected(payloads, run, tmp_path):
    _, usd_bundle, _ = run(payloads)
    gaap = payloads["https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"]["facts"][
        "us-gaap"
    ]
    for concept in gaap.values():
        concept["units"]["EUR"] = concept["units"].pop("USD")
    _, eur_bundle, _ = run(payloads, currency="EUR")
    with connect(tmp_path / "db.duckdb") as db:
        ingest(db, usd_bundle)
        ingest(db, eur_bundle)
        with pytest.raises(AnalysisError, match="Conflicting fact observations"):
            query(db, "AAPL", 2024, "revenue", "2024-11-03T00:00:00Z")


def test_rebuild_from_bundle_without_original_database(payloads, run, tmp_path):
    _, bundle, _ = run(payloads)
    first = tmp_path / "first.duckdb"
    second = tmp_path / "second.duckdb"
    with connect(first) as db:
        ingest(db, bundle)
        a = query(db, "AAPL", 2024, "revenue_growth", "2024-11-03T00:00:00Z")
    with connect(second) as db:
        ingest(db, bundle)
        b = query(db, "AAPL", 2024, "revenue_growth", "2024-11-03T00:00:00Z")
    assert a == b


def test_missing_bundle_rejected(payloads, run, tmp_path):
    _, bundle, _ = run(payloads)
    destination = tmp_path / "copy"
    shutil.copytree(bundle, destination)
    with connect(tmp_path / "db.duckdb") as db:
        ingest(db, destination)
        shutil.rmtree(destination)
        with pytest.raises(FileNotFoundError):
            query(db, "AAPL", 2024, "revenue", "2024-11-03T00:00:00Z")


def test_modified_normalized_fact_detected(payloads, run, tmp_path):
    _, bundle, _ = run(payloads)
    with connect(tmp_path / "db.duckdb") as db:
        ingest(db, bundle)
        db.execute("UPDATE financial_facts SET value_text='1' WHERE metric='revenue'")
        with pytest.raises(AnalysisError, match="Normalized fact disagrees"):
            query(db, "AAPL", 2024, "revenue", "2024-11-03T00:00:00Z")


def test_compare_keeps_company_specific_fiscal_dates(payloads, run, tmp_path, capsys):
    _, apple, _ = run(payloads)
    other = copy.deepcopy(payloads)
    other["https://www.sec.gov/files/company_tickers.json"]["0"].update(
        cik_str=789019, ticker="MSFT", title="Microsoft Corporation"
    )
    facts = other.pop("https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json")
    facts["cik"] = 789019
    other["https://data.sec.gov/api/xbrl/companyfacts/CIK0000789019.json"] = facts
    submissions = other.pop("https://data.sec.gov/submissions/CIK0000320193.json")
    submissions["cik"] = 789019
    accession = "0000789019-24-000123"
    table = submissions["filings"]["recent"]
    table["accessionNumber"][0] = accession
    table["reportDate"][0] = "2024-06-30"
    other["https://data.sec.gov/submissions/CIK0000789019.json"] = submissions
    for concept in facts["facts"]["us-gaap"].values():
        for row in concept["units"]["USD"]:
            row["accn"] = accession
            row["end"] = "2024-06-30" if row["end"] == "2024-09-28" else "2023-06-30"
            if "start" in row:
                row["start"] = "2023-07-01" if row["start"] == "2023-10-01" else "2022-07-01"
    _, microsoft, _ = run(other, ticker="MSFT")
    db_path = tmp_path / "compare.duckdb"
    with connect(db_path) as db:
        ingest(db, apple)
        ingest(db, microsoft)
    assert (
        main(
            [
                "compare",
                "AAPL",
                "MSFT",
                "--fiscal-year",
                "2024",
                "--metric",
                "revenue",
                "--as-of",
                "2024-11-03T00:00:00Z",
                "--db",
                str(db_path),
            ]
        )
        == 0
    )
    compared = json.loads(capsys.readouterr().out)
    assert [item["period"]["end"] for item in compared["companies"]] == ["2024-09-28", "2024-06-30"]
    assert [item["accession"] for item in compared["companies"]] == [
        "0000320193-24-000123",
        "0000789019-24-000123",
    ]


def test_verification_reports_missing_identity_inputs(payloads, run, tmp_path):
    _, bundle, _ = run(payloads, metrics=["net_profit_margin"])
    with connect(tmp_path / "db.duckdb") as db:
        ingest(db, bundle)
        checks = verify(db, "AAPL", 2024, "2024-11-03T00:00:00Z")["checks"]
        assert checks["balance_sheet_identity"]["status"] == "unavailable"
        assert checks["pipeline_agreement"]["status"] == "pass"


def test_amended_fact_does_not_replace_original(payloads, run, tmp_path):
    revenue = payloads["https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"]["facts"][
        "us-gaap"
    ]["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"]["USD"]
    amended = copy.deepcopy(revenue[0])
    amended.update(form="10-K/A", val=1, accn="0000320193-24-000999")
    revenue.append(amended)
    _, bundle, _ = run(payloads)
    with connect(tmp_path / "db.duckdb") as db:
        ingest(db, bundle)
        assert (
            query(db, "AAPL", 2024, "revenue", "2024-11-03T00:00:00Z")["result"]["value"]
            == "391035000000"
        )
