"""Offline contracts with synthetic SEC-shaped data, not live integration evidence."""

from __future__ import annotations

import copy
import hashlib
import json
import runpy
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from pathlib import Path

import httpx
import pytest

from financial_evidence_engine.analysis import CONCEPTS, TICKERS_URL, analyze
from financial_evidence_engine.cli import main
from financial_evidence_engine.evidence import AnalysisError, EvidenceSession, write_json
from financial_evidence_engine.sec_client import SECClient

CIK = "0000320193"
ACCESSION = "0000320193-24-000123"
FACTS_URL = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK}.json"
SUBMISSIONS_URL = f"https://data.sec.gov/submissions/CIK{CIK}.json"
ACCEPTED = "2024-11-01T10:00:00Z"  # Synthetic timestamp, not a source assertion.
REVENUE_TAG = CONCEPTS["revenue"][0]


def fact(value, *, start="2023-10-01", end="2024-09-28", **kwargs):
    row = {
        "end": end,
        "val": value,
        "accn": ACCESSION,
        "fy": 2024,
        "fp": "FY",
        "form": "10-K",
        "filed": "2024-11-01",
        **kwargs,
    }
    if start is not None:
        row["start"] = start
    return row


@pytest.fixture
def payloads():
    # Expected acceptance values live only in tests. The implementation has no issuer constants.
    values = {
        "revenue": 391_035_000_000,
        "net_income": 93_736_000_000,
        "total_assets": 364_980_000_000,
        "total_liabilities": 308_030_000_000,
        "shareholders_equity": 56_950_000_000,
        "operating_cash_flow": 118_254_000_000,
    }
    facts = {}
    for metric, value in values.items():
        start = (
            None
            if metric in {"total_assets", "total_liabilities", "shareholders_equity"}
            else "2023-10-01"
        )
        facts[CONCEPTS[metric][0]] = {"units": {"USD": [fact(value, start=start)]}}
    facts[REVENUE_TAG]["units"]["USD"].append(
        fact(383_285_000_000, start="2022-09-25", end="2023-09-30")
    )
    table = {
        "accessionNumber": [ACCESSION],
        "filingDate": ["2024-11-01"],
        "reportDate": ["2024-09-28"],
        "acceptanceDateTime": [ACCEPTED],
        "form": ["10-K"],
        "primaryDocument": ["aapl-20240928.htm"],
    }
    return {
        TICKERS_URL: {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}},
        FACTS_URL: {"cik": 320193, "facts": {"us-gaap": facts}},
        SUBMISSIONS_URL: {"cik": "0000320193", "filings": {"recent": table, "files": []}},
    }


@pytest.fixture
def run(tmp_path):
    def execute(payloads, **kwargs):
        requests = []

        def handler(request):
            requests.append(str(request.url))
            assert str(request.url) in payloads, "Unexpected network request"
            value = payloads[str(request.url)]
            if isinstance(value, bytes):
                return httpx.Response(200, content=value)
            return httpx.Response(200, json=value)

        with SECClient(
            "OfflineTest",
            transport=httpx.MockTransport(handler),
            sleep=lambda _: None,
            now=lambda: datetime(2026, 12, 13, tzinfo=UTC),
        ) as client:
            directory = tmp_path / f"run-{len(list(tmp_path.iterdir()))}"
            session = EvidenceSession(directory, client)
            query = {
                "ticker": "aapl",
                "fiscal_year": 2024,
                "as_of": "2024-11-02T04:00:00Z",
                **kwargs,
            }
            result = analyze(session, **query)
            write_json(directory / "result.json", result)
        return result, directory, requests

    return execute


def rows(payloads, metric="revenue"):
    return payloads[FACTS_URL]["facts"]["us-gaap"][CONCEPTS[metric][0]]["units"]["USD"]


def test_apple_acceptance_all_metrics_and_evidence(payloads, run):
    result, directory, requests = run(payloads)
    assert result["facts"]["revenue"]["value"] == "391035000000"
    assert result["facts"]["net_income"]["value"] == "93736000000"
    assert result["calculations"]["net_profit_margin"]["display_value"] == "23.97"
    assert result["calculations"]["net_profit_margin"]["value"] == (
        "23.97125576994386691728361911337860"
    )
    assert result["calculations"]["revenue_growth"]["display_value"] == "2.02"
    assert result["period"] == {
        "fiscal_year": 2024,
        "start": "2023-10-01",
        "end": "2024-09-28",
        "days": 364,
    }
    assert result["facts"]["total_assets"]["period_start"] is None
    assert result["facts"]["previous_revenue"]["period_end"] == "2023-09-30"
    assert len(requests) == 3
    assert result["filing"]["accession"] == ACCESSION
    assert result["filing"]["source_url"].endswith("/000032019324000123/aapl-20240928.htm")
    for source in result["sources"]:
        raw = (directory / source["raw_path"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == source["sha256"]
    for selected in result["facts"].values():
        for evidence in selected["evidence"]:
            node = json.loads((directory / evidence["raw_path"]).read_bytes())
            for part in evidence["json_pointer"].split("/")[1:]:
                node = node[int(part)] if isinstance(node, list) else node[part]
            assert Decimal(node["val"]) == Decimal(selected["value"])


def test_altered_inputs_are_used_not_acceptance_constants(payloads, run):
    rows(payloads)[0]["val"] = 200
    rows(payloads, "net_income")[0]["val"] = -25
    result, _, _ = run(payloads, metrics=["net_profit_margin"])
    assert result["calculations"]["net_profit_margin"]["value"] == "-12.500"


@pytest.mark.parametrize(
    "cutoff",
    [
        "2024-09-28T23:59:59Z",
        "2024-11-01T09:59:59Z",
        "2024-11-02T03:59:59Z",
    ],
)
def test_rejects_future_filing(payloads, run, cutoff):
    with pytest.raises(AnalysisError, match="No annual|one available"):
        run(payloads, as_of=cutoff)


def test_daily_availability_boundary_is_inclusive(payloads, run):
    result, _, _ = run(payloads, as_of="2024-11-02T04:00:00Z")
    assert result["filing"]["available_from"] == "2024-11-02T04:00:00+00:00"
    assert result["filing"]["acceptance_datetime_raw"] == ACCEPTED


def test_timezone_offset_cutoff(payloads, run):
    assert run(payloads, as_of="2024-11-02T09:30:00+05:30")[0]["filing"]


def test_later_comparatives_and_amendments_cannot_replace_original(payloads, run):
    for metric in CONCEPTS:
        original = copy.deepcopy(rows(payloads, metric)[0])
        rows(payloads, metric).extend(
            [
                {
                    **original,
                    "accn": "0000320193-25-000999",
                    "fy": 2025,
                    "filed": "2025-11-01",
                    "val": 999,
                },
                {**original, "form": "10-K/A", "accn": "0000320193-24-000999", "val": 777},
            ]
        )
    assert run(payloads)[0]["facts"]["revenue"]["value"] == "391035000000"


def test_quarterly_and_prior_year_facts_with_same_fy_are_not_current_annual(payloads, run):
    rows(payloads).append(fact(123, start="2024-06-30"))
    result, _, _ = run(payloads)
    assert result["facts"]["revenue"]["value"] == "391035000000"


def test_conflicting_duplicate_rejected_but_identical_frames_retained(payloads, run):
    rows(payloads).append({**rows(payloads)[0], "frame": "CY2024"})
    assert len(run(payloads)[0]["facts"]["revenue"]["evidence"]) == 2
    rows(payloads)[-1]["val"] = 42
    with pytest.raises(AnalysisError, match="Ambiguous revenue"):
        run(payloads)


def test_multiple_revenue_concepts_are_ambiguous_even_with_equal_values(payloads, run):
    payloads[FACTS_URL]["facts"]["us-gaap"]["Revenues"] = {
        "units": {"USD": [copy.deepcopy(rows(payloads)[0])]}
    }
    with pytest.raises(AnalysisError, match="multiple accounting concepts"):
        run(payloads)


@pytest.mark.parametrize("mutation", ["currency", "period", "accession", "missing", "filed"])
def test_incompatible_or_missing_net_income_rejected(payloads, run, mutation):
    if mutation == "currency":
        units = payloads[FACTS_URL]["facts"]["us-gaap"]["NetIncomeLoss"]["units"]
        units["EUR"] = units.pop("USD")
    elif mutation == "period":
        rows(payloads, "net_income")[0]["start"] = "2024-01-01"
    elif mutation == "accession":
        rows(payloads, "net_income")[0]["accn"] = "0000320193-25-000999"
    elif mutation == "missing":
        rows(payloads, "net_income").clear()
    else:
        rows(payloads, "net_income")[0]["filed"] = "2024-11-02"
    with pytest.raises(AnalysisError, match="Missing net_income|Inconsistent filing date"):
        run(payloads)


@pytest.mark.parametrize("value", [0, -1])
def test_nonpositive_denominator_rejected(payloads, run, value):
    rows(payloads)[0]["val"] = value
    with pytest.raises(AnalysisError, match="denominator"):
        run(payloads)


@pytest.mark.parametrize("value", [True, "100", None])
def test_invalid_numeric_fact_rejected(payloads, run, value):
    rows(payloads, "net_income")[0]["val"] = value
    with pytest.raises(AnalysisError, match="Non-numeric"):
        run(payloads)


def test_decimal_lexeme_and_arithmetic_ignore_ambient_precision(payloads, run):
    raw = json.dumps(payloads[FACTS_URL]).replace("93736000000", "0.1234567890123456789012345")
    payloads[FACTS_URL] = raw.encode()
    with localcontext() as context:
        context.prec = 3
        result, _, _ = run(payloads)
    assert result["facts"]["net_income"]["value"] == "0.1234567890123456789012345"
    assert len(result["calculations"]["net_profit_margin"]["value"]) > 30


def test_growth_requires_adjacent_period_and_same_concept(payloads, run):
    rows(payloads)[1]["end"] = "2023-09-29"
    with pytest.raises(AnalysisError, match="immediately preceding"):
        run(payloads)
    rows(payloads)[1]["end"] = "2023-09-30"
    previous = rows(payloads).pop()
    payloads[FACTS_URL]["facts"]["us-gaap"]["Revenues"] = {"units": {"USD": [previous]}}
    with pytest.raises(AnalysisError, match="same accounting concept"):
        run(payloads)


def test_specific_metric_does_not_require_unrelated_facts(payloads, run):
    rows(payloads, "operating_cash_flow").clear()
    result, _, _ = run(payloads, metrics=["net_profit_margin"])
    assert set(result["facts"]) == {"revenue", "net_income"}


def test_fetches_older_submissions_when_needed(payloads, run):
    filings = payloads[SUBMISSIONS_URL]["filings"]
    historical_url = f"https://data.sec.gov/submissions/CIK{CIK}-submissions-001.json"
    payloads[historical_url] = filings["recent"]
    filings["recent"] = {key: [] for key in filings["recent"]}
    filings["files"] = [
        {
            "name": f"CIK{CIK}-submissions-001.json",
            "filingFrom": "2020-01-01",
            "filingTo": "2024-12-31",
        }
    ]
    result, _, requests = run(payloads)
    assert requests[-1] == historical_url
    assert result["filing"]["evidence"]["json_pointer"] == "/accessionNumber/0"


def test_missing_historical_metadata_fails(payloads, run):
    table = payloads[SUBMISSIONS_URL]["filings"]["recent"]
    table["accessionNumber"][0] = "0000320193-25-000999"
    with pytest.raises(AnalysisError, match="Cannot verify filing metadata"):
        run(payloads)


@pytest.mark.parametrize("url", [FACTS_URL, SUBMISSIONS_URL])
def test_wrong_company_fails(payloads, run, url):
    payloads[url]["cik"] = 123
    with pytest.raises(AnalysisError, match="CIK does not match"):
        run(payloads)


def test_ambiguous_ticker_fails(payloads, run):
    payloads[TICKERS_URL]["1"] = payloads[TICKERS_URL]["0"]
    with pytest.raises(AnalysisError, match="expected one match"):
        run(payloads)


def test_unknown_ticker_fails(payloads, run):
    with pytest.raises(AnalysisError, match="found 0"):
        run(payloads, ticker="UNKNOWN")


def test_naive_asof_fails_before_network(payloads, run):
    with pytest.raises(AnalysisError, match="timezone"):
        run(payloads, as_of="2024-11-02")


def test_cli_offline_replay_and_tampering(payloads, run, capsys):
    result, directory, _ = run(payloads)
    assert main(["replay", str(directory)]) == 0
    assert json.loads(capsys.readouterr().out) == result
    raw = directory / result["sources"][0]["raw_path"]
    raw.write_bytes(raw.read_bytes() + b" ")
    assert main(["replay", str(directory)]) == 1
    assert "hash mismatch" in capsys.readouterr().err


def test_replay_detects_changed_saved_result(payloads, run, capsys):
    result, directory, _ = run(payloads)
    result["facts"]["revenue"]["value"] = "1"
    write_json(directory / "result.json", result)
    assert main(["replay", str(directory)]) == 1
    assert "differs from saved result" in capsys.readouterr().err


def test_cli_requires_identity(monkeypatch, capsys):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    assert main(["analyze", "AAPL", "--fiscal-year", "2024"]) == 1
    assert "SEC_USER_AGENT" in capsys.readouterr().err


def test_cli_live_path_with_mock_transport(payloads, tmp_path, monkeypatch, capsys):
    def client_factory(**kwargs):
        return SECClient(
            **kwargs,
            sleep=lambda _: None,
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=payloads[str(request.url)])
            ),
        )

    monkeypatch.setenv("SEC_USER_AGENT", "OfflineTest")
    monkeypatch.setattr("financial_evidence_engine.cli.SECClient", client_factory)
    directory = tmp_path / "cli"
    assert (
        main(
            [
                "analyze",
                "AAPL",
                "--fiscal-year",
                "2024",
                "--evidence-dir",
                str(directory),
                "--as-of",
                "2024-11-02T04:00:00Z",
                "--metrics",
                "net-profit-margin",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["calculations"]["net_profit_margin"]["display_value"] == "23.97"
    assert main(["replay", str(directory)]) == 0


def test_fiscal_label_is_not_inferred_from_end_calendar_year(payloads, run):
    for metric in CONCEPTS:
        for row in rows(payloads, metric):
            row["fy"] = 2023
    result, _, _ = run(payloads, fiscal_year=2023)
    assert result["period"]["fiscal_year"] == 2023
    assert result["period"]["end"] == "2024-09-28"


def test_ambiguous_current_start_date_rejected(payloads, run):
    rows(payloads).append({**rows(payloads)[0], "start": "2023-09-30"})
    with pytest.raises(AnalysisError, match="Ambiguous annual reporting period start"):
        run(payloads)


def test_competing_original_filings_rejected(payloads, run):
    alternate = "0000320193-24-000124"
    rows(payloads).append({**rows(payloads)[0], "accn": alternate})
    table = payloads[SUBMISSIONS_URL]["filings"]["recent"]
    for column in table:
        table[column].append(alternate if column == "accessionNumber" else table[column][0])
    with pytest.raises(AnalysisError, match="found 2"):
        run(payloads)


def test_nonpositive_prior_revenue_rejected(payloads, run):
    rows(payloads)[1]["val"] = 0
    with pytest.raises(AnalysisError, match="denominator"):
        run(payloads, metrics=["revenue_growth"])


def test_wrong_balance_sheet_instant_rejected(payloads, run):
    rows(payloads, "total_assets")[0]["end"] = "2023-09-30"
    with pytest.raises(AnalysisError, match="Missing total_assets"):
        run(payloads)


def test_bad_submissions_shape_rejected(payloads, run):
    payloads[SUBMISSIONS_URL]["filings"]["recent"]["primaryDocument"] = []
    with pytest.raises(AnalysisError, match="inconsistent lengths"):
        run(payloads)


def test_after_hours_next_filing_date_and_dst_are_conservative(payloads, run):
    table = payloads[SUBMISSIONS_URL]["filings"]["recent"]
    table["filingDate"][0] = "2024-11-04"
    table["acceptanceDateTime"][0] = "2024-11-01T21:00:00Z"
    for metric in CONCEPTS:
        for row in rows(payloads, metric):
            row["filed"] = "2024-11-04"
    with pytest.raises(AnalysisError, match="one available"):
        run(payloads, as_of="2024-11-05T04:59:59Z")
    result, _, _ = run(payloads, as_of="2024-11-05T05:00:00Z")
    assert result["filing"]["available_from"] == "2024-11-05T05:00:00+00:00"


def test_replay_missing_response_fails_without_network(payloads, run, capsys):
    _, directory, _ = run(payloads)
    manifest = json.loads((directory / "manifest.json").read_bytes())
    manifest["sources"].pop()
    write_json(directory / "manifest.json", manifest)
    assert main(["replay", str(directory)]) == 1
    assert "Required source absent" in capsys.readouterr().err


@pytest.mark.parametrize(
    "field,value",
    [
        ("ticker", 123),
        ("fiscal_year", True),
        ("currency", None),
        ("metrics", "revenue"),
    ],
)
def test_invalid_query_types_rejected(payloads, run, field, value):
    with pytest.raises(AnalysisError):
        run(payloads, **{field: value})


def test_decimal_display_overflow_is_explicit(payloads, run):
    rows(payloads, "net_income")[0]["val"] = 10**100
    with pytest.raises(AnalysisError, match="Decimal precision/range"):
        run(payloads)


def test_acceptance_experiment_checks_synthetic_bundle(payloads, run):
    _, directory, _ = run(payloads)
    experiment = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "experiments/apple_fy2024.py")
    )
    report = experiment["check"](directory, "synthetic_mock")
    assert all(report["checks"].values())
    assert report["evidence_kind"] == "synthetic_mock"
    assert report["replay"]["exit_code"] == 0
    assert report["tampered_replay"]["exit_code"] == 1


def test_acceptance_experiment_does_not_accept_unrelated_negative_failure(
    payloads, run, monkeypatch
):
    _, directory, _ = run(payloads)
    experiment = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "experiments/apple_fy2024.py")
    )
    check = experiment["check"]
    original_analyze = check.__globals__["analyze"]

    def fail_unrelated(session, **query):
        if query["as_of"] == "2024-09-28T23:59:59Z":
            raise AnalysisError("Unrelated failure must not count as cutoff verification")
        return original_analyze(session, **query)

    monkeypatch.setitem(check.__globals__, "analyze", fail_unrelated)
    with pytest.raises(AnalysisError, match="rejects_pre_filing_cutoff"):
        check(directory, "synthetic_mock")
