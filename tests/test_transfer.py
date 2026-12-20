"""Fast checks for the diagnostics shared with the optional CPU transfer experiment."""

import json

import pytest

from experiments.diagnose_transfer import classify, compare_original, gold
from financial_evidence_engine.benchmark import load_cases
from financial_evidence_engine.evaluation import load_report
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.traces import canonical


def test_transfer_classification_keeps_only_mismatched_fields():
    case = load_cases(ids=["g-sales"])[0]
    output = classify(canonical(case.plan.to_dict()).decode(), True, case, {"AAPL"})
    assert output["mismatches"] == []
    assert not output["guard_refusal"] and not output["copied_train_ticker"]
    wrong = {**case.plan.to_dict(), "tickers": ["AAPL"], "metric": "net_income"}
    output = classify(json.dumps(wrong), True, case, {"AAPL"})
    assert output["mismatches"] == ["metric", "tickers"]
    assert output["copied_train_ticker"] and output["guard_refusal"]
    assert "AAPL" not in json.dumps(output)


def test_diagnostics_distinguish_explicit_abstention_from_guard():
    case = load_cases(ids=["g-quarter"])[0]
    plan = gold(case)
    assert not plan.tickers and not plan.years
    accepted = classify(json.dumps(plan.to_dict()), True, case, {"AAPL"})
    assert not accepted["guard_refusal"] and not accepted["mismatches"]
    rejected = classify(json.dumps(load_cases()[0].plan.to_dict()), True, case, {"AAPL"})
    assert rejected["guard_refusal"] and rejected["mismatches"]


@pytest.mark.parametrize(
    "content,ended,reason",
    [
        ("untrusted text", False, "truncated"),
        ("untrusted text", True, "invalid_json"),
        ('{"reasoning": "untrusted text"}', True, "invalid_schema"),
        ('{"metric": "a", "metric": "b"}', True, "invalid_json"),
    ],
)
def test_diagnostics_discard_invalid_model_content(content, ended, reason):
    assert classify(content, ended, load_cases()[0], set()) == {"format": reason}


def test_diagnostics_reject_case_replacement_or_modified_metrics(tmp_path):
    from financial_evidence_engine.analyst import load_model
    from financial_evidence_engine.evaluation import evaluate
    from financial_evidence_engine.store import connect

    db = tmp_path / "db.duckdb"
    with connect(db):
        pass
    run = evaluate(db, tmp_path, load_model("scripted"), split="test", ids=["g-quarter"])
    report = load_report(tmp_path / run["id"])
    sources = {"test": []}
    identities = {"test": [load_cases(ids=["g-quarter"])[0].identity()]}
    results = {"test": {"results": run["results"]}}
    compare_original(report, run["provider"], "annual-v1", results, sources, identities)
    with pytest.raises(AnalysisError, match="diverges"):
        compare_original(report, run["provider"], "annual-v1", results, sources, {"test": []})
    results["test"]["results"][0]["reward"] = "0"
    with pytest.raises(AnalysisError, match="diverges"):
        compare_original(report, run["provider"], "annual-v1", results, sources, identities)
