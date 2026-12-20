"""Filing versus capture clocks, tamper resistance and panel semantics."""

import json
from decimal import localcontext

import pytest

from financial_evidence_engine.cli import main
from financial_evidence_engine.evidence import (
    AnalysisError,
    EvidenceSession,
    Unavailable,
    write_json,
)
from financial_evidence_engine.store import connect, derive, ingest, panel, query, verify

pytest_plugins = ["test_analysis"]
CUTOFF = "2024-11-02T04:00:00Z"


@pytest.mark.parametrize(
    "command",
    [
        "UPDATE filings SET available_from='2020-01-01T00:00:00Z'",
        "UPDATE filings SET source_url='https://example.org'",
        "UPDATE filings SET acceptance_raw='2020-01-01'",
        "UPDATE reporting_periods SET start_date='2020-01-01'",
        "UPDATE financial_facts SET accession='bogus'",
        "UPDATE evidence_snapshots SET retrieved_at='2020-01-01T00:00:00Z'",
        "UPDATE bundles SET result_sha256='other'",
        "UPDATE bundles SET query_json='{}'",
        "UPDATE companies SET name='fake'",
        "DELETE FROM financial_facts WHERE metric='net_income'",
    ],
)
def test_recheck_all_metadata(payloads, run, tmp_path, command):
    _, bundle, _ = run(payloads)
    with connect(tmp_path / "db") as db:
        ingest(db, bundle)
        db.execute(command)
        cutoff = "2020-01-02T00:00:00Z" if "available_from" in command else CUTOFF
        with pytest.raises(AnalysisError, match="disagrees|hash mismatch"):
            query(db, "AAPL", 2024, "revenue", cutoff)
        assert verify(db, "AAPL", 2024, cutoff)["checks"]["evidence_integrity"]["status"] == "fail"


def test_capture_is_not_vintage(payloads, run, tmp_path):
    _, bundle, _ = run(payloads)
    with connect(tmp_path / "db") as db:
        ingest(db, bundle)
        item = query(db, "AAPL", 2024, "revenue", CUTOFF)
        assert item["time_basis"] == "filing_availability"
        assert item["facts"]["revenue"]["retrieved_at"].startswith("2026")
        with pytest.raises(Unavailable):
            query(db, "AAPL", 2024, "revenue", CUTOFF, observed_only=True)
        assert (
            query(db, "AAPL", 2024, "revenue", "2026-12-14T00:00:00Z", observed_only=True)[
                "time_basis"
            ]
            == "observed_snapshots"
        )


def test_offline_selection_and_panel(payloads, run, tmp_path, capsys):
    _, bundle, _ = run(payloads, metrics=["revenue"])
    args = ["--db", str(tmp_path / "db"), "--as-of", CUTOFF]
    assert (
        main(
            [
                "derive",
                str(bundle),
                "--fiscal-year",
                "2024",
                "--evidence-dir",
                str(tmp_path / "derived"),
                *args,
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["facts_added"] == 7
    original, copy = EvidenceSession(bundle), EvidenceSession(tmp_path / "derived")
    assert original.sources == copy.sources and original.bundle_id != copy.bundle_id
    assert main(["panel", "AAPL", "--years", "2023", "2024", "--allow-missing", *args]) == 0
    result = json.loads(capsys.readouterr().out)
    assert len(result["rows"]) == 8 and result["missing"][0]["fiscal_year"] == 2023
    with pytest.raises(Unavailable), connect(tmp_path / "db") as db:
        panel(db, ["AAPL"], [2023, 2024], ["revenue"], CUTOFF)
    with pytest.raises(AnalysisError, match="No annual"):
        derive(bundle, tmp_path / "missing", 2023, CUTOFF)
    assert not (tmp_path / "missing").exists()


@pytest.mark.parametrize(
    "field,value",
    [
        ("raw_path", "../result.json"),
        ("source_url", "https://example.org/a"),
        ("retrieved_at", "2000-01-01"),
    ],
)
def test_manifest_paths_and_sources(payloads, run, field, value):
    _, bundle, _ = run(payloads)
    manifest = json.loads((bundle / "manifest.json").read_bytes())
    manifest["sources"][0][field] = value
    write_json(bundle / "manifest.json", manifest)
    with pytest.raises(AnalysisError):
        EvidenceSession(bundle)


def test_growth_and_identity_independent_of_context(payloads, run, tmp_path):
    original, bundle, _ = run(payloads)
    with connect(tmp_path / "db") as db, localcontext() as ctx:
        ctx.prec = 2
        ingest(db, bundle)
        assert (
            query(db, "AAPL", 2024, "revenue_growth", CUTOFF)["result"]
            == (original["calculations"]["revenue_growth"])
        )
        assert (
            verify(db, "AAPL", 2024, CUTOFF)["checks"]["balance_sheet_identity"]["status"] == "pass"
        )


@pytest.mark.parametrize("field", ["form", "reportDate", "acceptanceDateTime"])
def test_duplicate_accession_conflict_checked_before_selection(payloads, run, field):
    from test_analysis import SUBMISSIONS_URL

    table = payloads[SUBMISSIONS_URL]["filings"]["recent"]
    for values in table.values():
        values.append(values[0])
    table[field][1] = {
        "form": "10-K/A",
        "reportDate": "2023-09-30",
        "acceptanceDateTime": "2025-01-01T01:00:00Z",
    }[field]
    with pytest.raises(AnalysisError, match="Conflicting submissions"):
        run(payloads)


def test_comparison_checks_identity_and_source_currency(payloads, run, tmp_path):
    from financial_evidence_engine.store import comparable

    _, bundle, _ = run(payloads)
    with connect(tmp_path / "db") as db:
        ingest(db, bundle)
        row = query(db, "AAPL", 2024, "net_profit_margin", CUTOFF)
    for override in ({"ticker": "SECOND"}, {"cik": "0000000001"}):
        with pytest.raises(AnalysisError, match="Ambiguous ticker"):
            comparable([row, {**row, **override}])
    foreign = {k: {**f, "unit": "EUR"} for k, f in row["facts"].items()}
    with pytest.raises(AnalysisError, match="currencies"):
        comparable([row, {**row, "facts": foreign}])


def test_strict_bundle_replay_and_cli_failure_status(payloads, run, tmp_path, capsys):
    _, bundle, _ = run(payloads)
    db_path = tmp_path / "db"
    with connect(db_path) as db:
        ingest(db, bundle)
    args = ["--db", str(db_path), "--as-of", CUTOFF]
    assert main(["verify", "AAPL", "--fiscal-year", "2023", *args]) == 1
    assert main(["compare", "AAPL", "aapl", "--fiscal-year", "2024", *args]) == 1
    assert main(["ask", "AAPL revenue FY2024?", "--max-tools", "0", *args]) == 1
    manifest = json.loads((bundle / "manifest.json").read_text())
    write_json(bundle / "manifest.json", {**manifest, "schema_version": True})
    assert main(["replay", str(bundle)]) == 1
    assert "Unsupported evidence manifest" in capsys.readouterr().err


def test_rebuild_order_does_not_change_citations_or_replay(payloads, run, tmp_path):
    from test_analysis import FACTS_URL

    from financial_evidence_engine.analyst import run_agent
    from financial_evidence_engine.traces import replay_record

    _, one, _ = run(payloads)
    payloads[FACTS_URL]["entityName"] = "Apple Inc."
    _, two, _ = run(payloads)
    paths = (tmp_path / "first.duckdb", tmp_path / "rebuilt.duckdb")
    results = []
    for path, order in zip(paths, ((one, two), (two, one)), strict=True):
        with connect(path) as db:
            for bundle in order:
                ingest(db, bundle)
            results.append(query(db, "AAPL", 2024, "net_profit_margin", CUTOFF))
    assert results[0]["observation_count"] == 2
    assert results[0] == results[1]
    _, trace = run_agent("Apple net profit margin FY2024?", paths[0], as_of=CUTOFF)
    assert replay_record(trace, paths[1])["answer_replay"] == "pass"


def test_disjoint_partial_metrics_cannot_mask_currency_mismatch(payloads, run, tmp_path):
    from test_factors import bundle

    with connect(tmp_path / "db") as db:
        ingest(db, bundle(payloads, run, metrics=["net_income"]))
        ingest(db, bundle(payloads, run, ticker="MSFT", metrics=["total_assets"], currency="EUR"))
        with pytest.raises(AnalysisError, match="currencies"):
            panel(
                db,
                ["AAPL", "MSFT"],
                [2024],
                ["net_income", "total_assets"],
                CUTOFF,
                allow_missing=True,
            )
