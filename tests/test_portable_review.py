"""Regression against preserved SEC bytes and optional private decisions, with no live services."""

from pathlib import Path

import pytest

from experiments.check_portable import check, check_recorded_runs
from experiments.planner_substitution import SOURCES
from financial_evidence_engine.analyst import RunState
from financial_evidence_engine.portable import reproduce

ROOT = Path(__file__).resolve().parents[1] / "experiments" / "portable-v1"


@pytest.fixture
def offline(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def forbidden(*args, **kwargs):
        pytest.fail("Replay must not consult a model or a network client")

    monkeypatch.setattr(RunState, "generate", forbidden)
    monkeypatch.setattr("socket.create_connection", forbidden)
    monkeypatch.setattr("financial_evidence_engine.sec_client.SECClient.get_json", forbidden)
    return ROOT / "profitability.zip"


def test_portable_comparison(offline):
    pair = offline
    summary = check(pair, SOURCES["profitability"])
    assert summary["margins_percent"] == {"AAPL": "23.97", "MSFT": "35.96"}
    assert summary["snapshots"] == 5 and summary["verified_operands"] == 4


@pytest.mark.skipif(not (ROOT / "apple-decisions.jsonl").is_file(), reason="Private native traces")
def test_provider_attribution(offline):
    failure, success = check_recorded_runs(
        offline, SOURCES["profitability"], ROOT / "apple-decisions.jsonl"
    )
    assert failure["attribution"]["outcome"] == "execution_failure"
    assert failure["proposal"] is None
    assert success["attribution"]["outcome"] == "host_assisted_success"
    assert success["attribution"]["host_interventions"] == ["issuer_scope_in_prompt"]
    assert success["proposal"]["tickers"] == ["AAPL", "MSFT"]


def test_review_controls():
    human = reproduce(ROOT / "alphabet.zip", expected_sha256=SOURCES["alphabet"])
    assert human["attribution"]["outcome"] == "reference_success"
    assert human["trajectory"]["final"]["answer"] == "GOOGL FY2024: 28.60%."
    rejected = reproduce(ROOT / "unsupported.zip")
    assert rejected["attribution"]["outcome"] == "safe_rejection"
    assert not rejected["proof"] and not rejected["observations"]
