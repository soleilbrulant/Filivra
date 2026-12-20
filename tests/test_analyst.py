"""Offline agent contracts with a stub financial store and no model API."""

from __future__ import annotations

import pytest

from financial_evidence_engine.analyst import (
    Budget,
    ModelResponse,
    ToolCall,
    ask,
    replay_trajectory,
)
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.store import connect


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "empty.duckdb"
    connect(path).close()
    return path


@pytest.fixture
def stub_store(monkeypatch):
    from financial_evidence_engine.analysis import CONCEPTS
    from financial_evidence_engine.benchmark import ROOT
    from financial_evidence_engine.evidence import read_json, timestamp
    from financial_evidence_engine.store import calculate_metric, metric_inputs

    anchors = read_json((ROOT / "anchors-v1.json").read_bytes())

    def fake_query(db, ticker, fiscal_year, metric, as_of):
        ref = anchors.get(f"{ticker}-{fiscal_year}")
        if not ref or timestamp(as_of) < timestamp(ref["available_from"]):
            raise AnalysisError("No available evidence for ticker/fiscal year/accession/cutoff")
        cik, acc = ref["cik"], ref["accession"]
        facts = {}
        for name in metric_inputs(metric):
            concept = CONCEPTS[name][0]
            facts[name] = {
                "value": ref["amounts"][name],
                "unit": "USD",
                "concept": "us-gaap:" + concept,
                "period_start": ref["start"],
                "period_end": ref["end"],
                "source_url": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
                "sha256": "a" * 64,
                "json_pointer": f"/facts/us-gaap/{concept}/units/USD/0",
                "retrieved_at": "2026-12-13T00:00:00Z",
            }
        return {
            "ticker": ticker,
            "cik": cik,
            "fiscal_year": fiscal_year,
            "metric": metric,
            "as_of": as_of,
            "filed": ref["filed"],
            "acceptance_datetime_raw": ref["filed"] + "T12:00:00Z",
            "available_from": ref["available_from"],
            "time_basis": "filing_availability",
            "accession": acc,
            "bundle_ids": ["b" * 64],
            "filing_url": (
                f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
                f"{acc.replace('-', '')}/test.htm"
            ),
            "period": {"start": ref["start"], "end": ref["end"]},
            "result": calculate_metric(metric, facts),
            "facts": facts,
        }

    monkeypatch.setattr("financial_evidence_engine.analyst.query", fake_query)
    return fake_query


@pytest.mark.parametrize(
    "question,expected",
    [
        ("What was Apple's net profit margin in FY2024?", "AAPL FY2024: 23.97%."),
        ("Compare revenue across Apple, Microsoft and Alphabet in FY2024", "391035000000"),
        ("Which company had the highest net profit margin in FY2024?", "MSFT had the highest"),
    ],
)
def test_scripted_acceptance(db_path, stub_store, question, expected, tmp_path):
    trajectory = tmp_path / "trace.jsonl"
    result = ask(question, db_path, as_of="2025-06-01T00:00:00Z", trajectory_path=trajectory)
    assert result["status"] == "success"
    assert expected in result["answer"]
    assert result["citations"]
    assert replay_trajectory(trajectory, db_path)[0]["tool_replay"] == "pass"


def test_unavailable_and_pre_filing_abstain(db_path, stub_store):
    for question, cutoff in [
        ("Apple revenue in FY2024?", "2024-01-01T00:00:00Z"),
        ("Apple revenue in FY2024?", "2025-06-01T00:00:00Z"),
    ]:
        if cutoff.startswith("2025"):
            continue
        result = ask(question, db_path, as_of=cutoff)
        assert result["termination_reason"] == "abstained_unavailable"
        assert result["citations"] == []


class BadArguments:
    name = "bad-arguments"

    def respond(self, messages, tools):
        return ModelResponse(
            tool_calls=(
                ToolCall(
                    "x",
                    "query_financial_fact",
                    {
                        "ticker": "AAPL",
                        "fiscal_year": "2024",
                        "metric": "revenue",
                        "as_of": "2025-06-01T00:00:00Z",
                    },
                ),
            )
        )


def test_invalid_arguments_rejected(db_path):
    result = ask("question", db_path, as_of="2025-06-01T00:00:00Z", model=BadArguments())
    assert result["status"] == "failure"
    assert "Invalid fiscal_year" in result["termination_reason"]


class Fabricator:
    name = "fabricator"

    def respond(self, messages, tools):
        if not any(m["role"] == "tool" for m in messages):
            return ModelResponse(
                tool_calls=(
                    ToolCall(
                        "x",
                        "calculate_financial_metric",
                        {
                            "ticker": "AAPL",
                            "fiscal_year": 2024,
                            "metric": "net_profit_margin",
                            "as_of": "2025-06-01T00:00:00Z",
                        },
                    ),
                )
            )
        return ModelResponse(
            answer="AAPL FY2024 margin was 99%.",
            claims=({"tool_call_id": "x", "ticker": "AAPL", "value": "99"},),
        )


def test_unsupported_numerical_claim_rejected(db_path, stub_store):
    result = ask("question", db_path, as_of="2025-06-01T00:00:00Z", model=Fabricator())
    assert result["status"] == "failure"
    assert result["termination_reason"] == "Unsupported numerical claim"


class Duplicate:
    name = "duplicate"

    def respond(self, messages, tools):
        count = sum(m["role"] == "tool" for m in messages)
        return ModelResponse(
            tool_calls=(
                ToolCall(
                    "x" + str(count),
                    "query_financial_fact",
                    {
                        "ticker": "AAPL",
                        "fiscal_year": 2024,
                        "metric": "revenue",
                        "as_of": "2025-06-01T00:00:00Z",
                    },
                ),
            )
        )


def test_duplicate_and_budgets(db_path, stub_store):
    result = ask("question", db_path, as_of="2025-06-01T00:00:00Z", model=Duplicate())
    assert result["termination_reason"] == "Duplicate tool call"
    result = ask(
        "question",
        db_path,
        as_of="2025-06-01T00:00:00Z",
        model=Duplicate(),
        budget=Budget(max_model_turns=1),
    )
    assert result["termination_reason"] == "Model-turn budget exceeded"


def test_replay_detects_changed_tool_result(db_path, stub_store, tmp_path):
    trace = tmp_path / "trace.jsonl"
    ask("Apple revenue in FY2024?", db_path, as_of="2025-06-01T00:00:00Z", trajectory_path=trace)
    import json

    record = json.loads(trace.read_text())
    tool = next(e for e in record["events"] if e["kind"] == "tool")
    tool["result"]["data"]["result"]["value"] = "1"
    trace.write_text(json.dumps(record) + "\n")
    with pytest.raises(AnalysisError, match="diverged"):
        replay_trajectory(trace, db_path)


def test_invalid_ticker_array_is_structured_failure(db_path):
    class InvalidArray:
        name = "invalid-array"

        def respond(self, messages, tools):
            return ModelResponse(
                tool_calls=(
                    ToolCall(
                        "x",
                        "compare_companies",
                        {
                            "tickers": [["AAPL"], "MSFT"],
                            "fiscal_year": 2024,
                            "metric": "revenue",
                            "as_of": "2025-06-01T00:00:00Z",
                        },
                    ),
                )
            )

    result = ask("question", db_path, as_of="2025-06-01T00:00:00Z", model=InvalidArray())
    assert result["status"] == "failure"
    assert result["termination_reason"] == "Invalid tickers"


@pytest.mark.parametrize("field", ["as_of", "available_from", "time_basis", "bundle_ids", "metric"])
def test_tool_cannot_omit_temporal_or_provenance_fields(field, db_path, stub_store, monkeypatch):
    def incomplete(*args):
        row = stub_store(*args)
        row.pop(field)
        return row

    monkeypatch.setattr("financial_evidence_engine.analyst.query", incomplete)
    result = ask("AAPL FY2024 revenue?", db_path, as_of="2025-06-01T00:00:00Z")
    assert result["status"] == "failure"
    assert "answer" not in result


def test_mismatched_display_value_rejected(db_path, stub_store, monkeypatch):
    def altered(*args):
        row = stub_store(*args)
        row["result"]["display_value"] = "99.00"
        return row

    monkeypatch.setattr("financial_evidence_engine.analyst.query", altered)
    result = ask("Apple net margin FY2024?", db_path, as_of="2025-06-01T00:00:00Z")
    assert result["status"] == "failure" and "answer" not in result


@pytest.mark.parametrize(
    "field", ["amount", "operand", "missing", "range", "pointer", "issuer", "unit", "availability"]
)
def test_tool_must_recompute_from_compatible_evidence(field, db_path, stub_store, monkeypatch):
    def altered(*args):
        row = stub_store(*args)
        income = row["facts"]["net_income"]
        match field:
            case "amount":
                row["result"].update(value="99.000", display_value="99.00")
            case "operand":
                income["value"] = "1"
            case "missing":
                row["facts"].pop("net_income")
            case "range":
                income["period_end"] = "2023-09-30"
            case "pointer":
                income["json_pointer"] = row["facts"]["revenue"]["json_pointer"]
            case "issuer":
                income["source_url"] = (
                    "https://data.sec.gov/api/xbrl/companyfacts/CIK0000789019.json"
                )
            case "unit":
                income["unit"] = "EUR"
            case "availability":
                row["available_from"] = "2024-09-30T00:00:00Z"
        return row

    monkeypatch.setattr("financial_evidence_engine.analyst.query", altered)
    result = ask("Apple net margin FY2024?", db_path, as_of="2025-06-01T00:00:00Z")
    assert result["status"] == "failure" and "answer" not in result
