"""Structured symbols remain identifiers throughout validation, execution and replay."""

from copy import deepcopy

import pytest

from experiments.check_tickers import RESERVED, WHEN, graph, run_cli
from financial_evidence_engine import planning
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.execution import execute
from financial_evidence_engine.planning import Plan
from financial_evidence_engine.portable import export_execution, reproduce, rerun, revalidate
from financial_evidence_engine.store import connect
from financial_evidence_engine.traces import seal


def request(*symbols):
    return Plan("report", "revenue", symbols, (2024,))


def test_canonical_user_symbols_and_strict_model_proposals():
    for raw in (*RESERVED, "B", "bRk.b", "bf-b", "a1.B2-C3", "abcde1234567890", "USD"):
        user = request(raw)
        canonical = request(raw.upper())
        assert user.structured() == Plan.from_request(user.to_dict()) == canonical
        assert graph([raw]).tickers == canonical.tickers
        assert Plan.parse(canonical.to_dict()) == canonical
        if raw != raw.upper():
            with pytest.raises(AnalysisError):
                Plan.parse(user.to_dict())


def test_malformed_and_ambiguous_symbol_lists_fail_closed():
    invalid = (
        "",
        " A",
        "B ",
        "A\n",
        "$BY",
        "-A",
        "A-",
        ".A",
        "A.",
        "A..B",
        "A--B",
        "A.-B",
        "F.SK-A",
        "F-SK-A",
        "A-.B",
        "A_B",
        "A/B",
        "A B",
        "A" * 16,
        "SK-X",
        "sk-x",
        "ß",
        "ı",
        "ſ",
        "K",
        "ＮＯＶ",
        None,
        3,
        False,
        ["AAPL"],
    )
    for item in invalid:
        with pytest.raises(AnalysisError):
            request(item).structured()
        with pytest.raises(AnalysisError):
            Plan.parse(request(item).to_dict())
        with pytest.raises(AnalysisError):
            graph([item])
    with pytest.raises(AnalysisError):
        request("Jan", "JAN").structured()
    with pytest.raises(AnalysisError):
        graph(["aapl", "AAPL"])


def test_reserved_vocabulary_does_not_expand_natural_language_scope():
    for text in (
        "What was Apple FY2024 revenue in INR?",
        "What was Apple FY2024 revenue by NOV 1?",
        "What was OR FY2024 revenue?",
    ):
        assert not planning.requested_plan(text).response(text, WHEN).tool_calls
    question = "Compare AAPL VS MSFT FY2024 revenue."
    assert planning.tickers_in(question) == ["AAPL", "MSFT"]


def test_typed_identifiers_bypass_language_and_keep_order(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Typed issuer scope was interpreted as prose")

    for name in ("tickers_in", "metrics_in", "operation_in", "years_in"):
        monkeypatch.setattr(planning, name, unexpected)
    plan = request(*RESERVED).structured()
    (call,) = plan.response(plan, WHEN).tool_calls
    assert call.name == "compare_companies"
    assert call.arguments["tickers"] == list(RESERVED)
    assert plan.tickers == graph(list(RESERVED)).tickers
    reversed_plan = request(*reversed(RESERVED))
    assert not reversed_plan.response(plan, WHEN).tool_calls


def test_typed_replay_and_revalidation_preserve_missing_issuer(tmp_path, monkeypatch):
    db = tmp_path / "empty.duckdb"
    with connect(db):
        pass

    def unexpected(*args, **kwargs):
        pytest.fail("Structured execution consulted a language planner")

    monkeypatch.setattr(planning.ScriptedModel, "respond", unexpected)
    monkeypatch.setattr(planning, "metrics_in", unexpected)
    path = tmp_path / "missing.zip"
    result = run_cli(db, request("oR"), path)
    assert result["validated_plan"] == result["request"]["original"] == request("OR").to_dict()
    assert result["trajectory"]["final"]["termination_reason"] == "abstained_unavailable"
    assert reproduce(path) == result
    assert revalidate(path, db)["status"] == "unavailable"
    with pytest.raises(AnalysisError, match="model prompt"):
        rerun(path, model=planning.ScriptedModel(), output=tmp_path / "ambiguous.zip")
    assert execute(db, request("by"), as_of=WHEN)["validated_plan"] == request("BY").to_dict()

    # BY and OR both lack data. Matching outcomes cannot justify changing the issuer.
    altered = deepcopy(result)
    altered.pop("sha256")
    trace = altered["trajectory"]
    trace.pop("sha256")
    trace["structured_request"] = request("BY").to_dict()
    trace["question"] = request("BY").caption()
    altered["trajectory"] = seal(trace)
    with pytest.raises(AnalysisError):
        export_execution(db, seal(altered), tmp_path / "altered.zip")
