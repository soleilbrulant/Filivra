"""Offline synthetic statements and explicit formation-clock tests."""

from __future__ import annotations

import copy
import json
from decimal import Decimal, localcontext

import pytest

from financial_evidence_engine.analysis import CONCEPTS, TICKERS_URL
from financial_evidence_engine.cli import main
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.factors import _standardize, formation_panel, screen
from financial_evidence_engine.store import connect, ingest

pytest_plugins = ["test_analysis"]
CUTOFF = "2024-11-03T00:00:00Z"


def bundle(
    payloads,
    run,
    *,
    ticker="AAPL",
    year=2024,
    assets=300,
    equity=100,
    income=30,
    prior_end="2023-09-30",
    currency="USD",
    metrics=None,
):
    other = copy.deepcopy(payloads)
    cik = 320193 if ticker == "AAPL" else 789019
    accession = f"{cik:010d}-{year % 100:02d}-000123"
    other[TICKERS_URL]["0"].update(cik_str=cik, ticker=ticker, title=ticker)
    cash = 60 if ticker == "AAPL" else 80
    amounts = {
        "revenue": 200,
        "net_income": income,
        "total_assets": assets,
        "total_liabilities": assets - equity,
        "shareholders_equity": equity,
        "operating_cash_flow": cash,
    }
    facts = other.pop("https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json")
    facts["cik"] = cik
    other[f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"] = facts
    subs = other.pop("https://data.sec.gov/submissions/CIK0000320193.json")
    subs["cik"] = cik
    other[f"https://data.sec.gov/submissions/CIK{cik:010d}.json"] = subs
    table = subs["filings"]["recent"]
    end = "2024-09-28" if year == 2024 else prior_end
    filed = f"{year}-11-01"
    table.update(
        accessionNumber=[accession],
        filingDate=[filed],
        reportDate=[end],
        acceptanceDateTime=[filed + "T14:00:00Z"],
    )
    for metric, concepts in CONCEPTS.items():
        units = facts["facts"]["us-gaap"][concepts[0]]["units"]
        values = units.pop("USD")
        units[currency] = values
        for i, row in enumerate(values):
            row.update(accn=accession, fy=year, filed=filed, val=amounts[metric] if i == 0 else 160)
            if year == 2023:
                row["end"] = prior_end if i == 0 else "2022-09-24"
                if "start" in row:
                    row["start"] = "2022-09-25" if i == 0 else "2021-09-26"
    return run(other, ticker=ticker, fiscal_year=year, currency=currency, metrics=metrics)[1]


def test_factor_math_and_audit(payloads, run, tmp_path):
    with connect(tmp_path / "db") as db:
        ingest(db, bundle(payloads, run))
        ingest(db, bundle(payloads, run, year=2023, assets=200, equity=50))
        with localcontext() as ctx:
            ctx.prec = 3
            item = screen(db, ["AAPL"], 2024, CUTOFF)["rows"][0]
    expected = {
        "net_profit_margin": 15,
        "revenue_growth": 25,
        "operating_cash_flow": 60,
        "cash_flow_margin": 30,
        "return_on_assets": 12,
        "return_on_equity": 40,
        "cash_conversion": 2,
    }
    for name, value in expected.items():
        assert Decimal(item["factors"][name]["value"]) == value
    assert item["factors"]["financial_leverage"]["value"].startswith("3.333333333333333")
    assert item["factors"]["liabilities_to_assets"]["value"].startswith("66.666666666")
    assert item["composite"]["value"] is None
    assert item["prior"]["accession"] != item["accession"]
    assert item["facts"]["prior.total_assets"]["accession"] == item["prior"]["accession"]
    assert item["facts"]["previous_revenue"]["accession"] == item["accession"]
    assert all(item["facts"][key]["evidence"][0]["sha256"] for key in item["facts"])


def test_cross_section_missing_and_combinations(payloads, run, tmp_path):
    with connect(tmp_path / "db") as db:
        ingest(db, bundle(payloads, run))
        ingest(db, bundle(payloads, run, ticker="MSFT", equity=200, income=60))
        data = screen(db, ["MSFT", "AAPL", "NONE"], 2024, CUTOFF)
        assert data["complete_count"] == 2 and data["missing"][0]["ticker"] == "NONE"
        first, last = data["rows"]
        assert first["composite"]["rank"] == 1 and last["composite"]["rank"] == 2
        assert first["factors"]["liabilities_to_assets"]["z"] == "1"
        assert (
            first["factors"]["revenue_growth"]["rank"] == last["factors"]["revenue_growth"]["rank"]
        )
        assert first["factors"]["return_on_equity"]["value"] is None
        assert Decimal(first["composite"]["value"]) == Decimal(".75")
        alt = screen(db, ["MSFT", "AAPL"], 2024, CUTOFF, weights={"return_on_assets": "1"})
        assert alt["complete_count"] == 0
        assert all(r["composite"]["rank"] is None for r in alt["rows"])


def test_missing_incompatible_and_negative_denominator(payloads, run, tmp_path):
    with connect(tmp_path / "db") as db:
        ingest(db, bundle(payloads, run, income=-5, equity=-1))
        ingest(db, bundle(payloads, run, year=2023, prior_end="2023-09-29"))
        row = screen(db, ["AAPL"], 2024, CUTOFF)["rows"][0]
        assert row["factors"]["cash_conversion"]["reason"] == "Nonpositive denominator"
        assert row["factors"]["net_profit_margin"]["value"].startswith("-2.5")
        assert "adjacent" in row["factors"]["return_on_assets"]["reason"]
        ingest(db, bundle(payloads, run, ticker="MSFT", currency="EUR"))
        with pytest.raises(AnalysisError, match="currencies"):
            screen(db, ["AAPL", "MSFT"], 2024, CUTOFF)


def test_no_lookahead_formation_dates(payloads, run, tmp_path):
    first = {
        "tickers": ["AAPL"],
        "as_of": "2024-11-02T03:59:59Z",
        "fiscal_year": 2024,
        "membership_as_of": None,
    }
    second = {**first, "as_of": CUTOFF}
    db_path = tmp_path / "db"
    with connect(db_path) as db:
        ingest(db, bundle(payloads, run))
        history = formation_panel(db, [first, second])["formations"]
        assert not history[0]["rows"] and len(history[1]["rows"]) == 1
        assert not screen(db, ["AAPL"], 2024, CUTOFF, observed_only=True)["rows"]
        with pytest.raises(AnalysisError, match="Future universe"):
            formation_panel(db, [{**first, "membership_as_of": CUTOFF}])
        with pytest.raises(AnalysisError, match="increase"):
            formation_panel(db, [second, first])
    path = tmp_path / "schedule.json"
    path.write_text(json.dumps([first, second]))
    assert main(["formations", str(path), "--db", str(db_path)]) == 0
    assert (
        main(
            [
                "factors",
                "AAPL",
                "--fiscal-year",
                "2024",
                "--as-of",
                CUTOFF,
                "--db",
                str(db_path),
                "--weights",
                "revenue-growth=2",
            ]
        )
        == 0
    )


@pytest.mark.parametrize(
    "weights",
    [
        {"bad": "1"},
        {},
        {"cash_flow_margin": "NaN"},
        {"revenue_growth": "-1"},
        {"financial_leverage": "0"},
    ],
)
def test_bad_weights(weights):
    with pytest.raises(AnalysisError):
        screen(None, ["A"], 2024, CUTOFF, weights=weights)


def test_population_normalization_zero_variance_and_ties():
    _, rows = _standardize({"a": Decimal(2), "b": Decimal(2)})
    assert rows["a"] == rows["b"] == {"z": "0", "rank": 1}
    _, rows = _standardize({"a": Decimal(2), "b": Decimal(2), "c": Decimal(1)})
    assert rows["c"]["rank"] == 3


def test_normalization_preserves_constants_and_small_spreads():
    value = Decimal("1.234567890123456789012345678901234")
    stats, rows = _standardize({str(i): value for i in range(12)})
    assert Decimal(stats["stddev"]) == 0 and Decimal(stats["mean"]) == value
    assert all(Decimal(r["z"]) == 0 and r["rank"] == 1 for r in rows.values())
    almost = Decimal("1.234567890123456789012345678901235")
    _, pair = _standardize({"a": value, "b": almost})
    assert Decimal(pair["a"]["z"]) == -1 and Decimal(pair["b"]["z"]) == 1


def test_reordering_issuers_and_weights_preserves_scores():
    from itertools import permutations

    from financial_evidence_engine.factors import CONTEXT, _weights

    values = {
        "A": Decimal("2.476962762096586318301742828547536"),
        "B": Decimal("-0.1234567890123456789012345678901234"),
        "C": Decimal("2.477769562096586318301742828547536"),
    }
    weights = {"return_on_assets": "1", "net_profit_margin": "2", "revenue_growth": "3"}
    with localcontext(CONTEXT):
        baseline = _standardize(values)
        for order in permutations(values):
            assert _standardize({k: values[k] for k in order}) == baseline
        for order in permutations(weights):
            assert list(_weights({k: weights[k] for k in order})) == sorted(weights)


def test_factor_clock_uses_entire_capture_in_strict_mode(payloads, run, tmp_path):
    with connect(tmp_path / "db") as db:
        ingest(db, bundle(payloads, run))
        ingest(db, bundle(payloads, run, year=2023))
        default = screen(db, ["AAPL"], 2024, CUTOFF)["rows"][0]["factors"]["return_on_assets"]
        assert default["eligible_from"] == default["available_from"]
        assert default["captured_at"] > default["eligible_from"]
        now = screen(db, ["AAPL"], 2024, default["captured_at"], observed_only=True)
        observed = now["rows"][0]["factors"]["return_on_assets"]
        assert observed["eligible_from"] == default["captured_at"]
        assert observed["value"] == default["value"]


def test_formation_rejects_ticker_reassignment(monkeypatch):
    def changed(db, tickers, fiscal_year, as_of, **kwargs):
        return {"rows": [{"ticker": tickers[0], "cik": str(fiscal_year)}]}

    monkeypatch.setattr("financial_evidence_engine.factors.screen", changed)
    schedule = [
        {
            "tickers": ["TEST"],
            "fiscal_year": year,
            "as_of": f"{year + 1}-03-24T00:00:00Z",
            "membership_as_of": None,
        }
        for year in [2023, 2024]
    ]
    with pytest.raises(AnalysisError, match="different issuers"):
        formation_panel(None, schedule)
