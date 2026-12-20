"""Composed execution. The fixed review ZIP contains genuine retained SEC responses."""

import json
from decimal import Decimal, localcontext

import pytest
from test_factors import bundle

from experiments.check_composition import ARCHIVES, ROOT, check
from experiments.evaluate_composition import tampered
from financial_evidence_engine.cli import main
from financial_evidence_engine.composition import Composition, GraphError
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.execution import execute
from financial_evidence_engine.planning import ScriptedModel
from financial_evidence_engine.portable import (
    _historical,
    export_execution,
    reproduce,
    rerun,
    revalidate,
)
from financial_evidence_engine.store import connect, ingest

pytest_plugins = ["test_analysis"]

WHEN = "2025-06-01T00:00:00Z"
CHANGE = ROOT / "profitability-change.zip"


def graph():
    return json.loads((ROOT / "profitability-change.json").read_bytes())


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    root = tmp_path_factory.mktemp("genuine")
    db = root / "review.duckdb"
    _historical(CHANGE, ARCHIVES["profitability-change"], root, db)
    return db


def test_margin_ranking_and_annual_proof(source, tmp_path, monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("Unexpected inference or network")

    monkeypatch.setattr(ScriptedModel, "respond", offline)
    monkeypatch.setattr("socket.create_connection", offline)
    assert check("profitability-change") == {"operands": 12, "ranking": ["GOOGL", "MSFT", "AAPL"]}
    with localcontext() as ctx:
        ctx.prec = 5
        record = execute(source, Composition.parse(graph()), as_of=WHEN)
    assert record == reproduce(CHANGE)
    assert record["proof"]["order"] == ["current", "prior", "change", "leaders"]
    assert record["proof"]["nodes"]["change"]["type"]["unit"] == "pp"
    assert record["trajectory"]["final"]["result"]["rows"][0]["value"].startswith("4.597022364525")
    assert record["verification"]["filings_for_review"] == []
    assert len(record["observations"]) == 6
    target = tmp_path / "duplicate.zip"
    export_execution(source, record, target)
    assert reproduce(target) == record
    assert revalidate(target, source)["status"] == "unchanged"
    with pytest.raises(AnalysisError, match="No model"):
        rerun(target, model=ScriptedModel(), output=tmp_path / "new.zip")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"nodes": []}, "graph_size"),
        ({"tickers": ["MSFT", "MSFT"]}, "invalid_universe"),
        ({"tickers": ["MSFT"]}, "invalid_universe"),
        ({"extra": "DROP TABLE"}, "invalid_schema"),
        ({"version": "fee-composition-v2"}, "invalid_schema"),
        ({"output": "unknown"}, "unknown_dependency"),
        ({"output": "prior"}, "unreachable_node"),
        ({"currency": "$"}, "invalid_currency"),
    ],
)
def test_graph_rejections(change, code):
    with pytest.raises(GraphError) as err:
        Composition.parse({**graph(), **change})
    assert err.value.code == code


@pytest.mark.parametrize(
    ("i", "update", "code"),
    [
        (3, {"inputs": ["leaders"]}, "cycle"),
        (2, {"inputs": ["leaders", "prior"]}, "cycle"),
        (3, {"inputs": ["other"]}, "unknown_dependency"),
        (2, {"inputs": ["current", "current"]}, "invalid_inputs"),
        (2, {"inputs": ["prior", "current"]}, "incompatible_period"),
        (0, {"id": "current"}, "duplicate_node"),
        (0, {"year": True}, "invalid_period"),
        (0, {"year": 2021}, "incompatible_period"),
        (0, {"metric": "total_assets"}, "incompatible_unit"),
        (0, {"metric": "revenue_growth"}, "incompatible_context"),
        (0, {"op": "eval"}, "unsupported_operation"),
        (3, {"partial": True}, "invalid_inputs"),
        (3, {"direction": "fastest"}, "invalid_direction"),
    ],
)
def test_graph_dependencies(i, update, code):
    obj = graph()
    obj["nodes"][i].update(update)
    with pytest.raises(GraphError) as err:
        Composition.parse(obj)
    assert err.value.code == code


def test_cli_composition(source, tmp_path, capsys):
    out = tmp_path / "saved.zip"
    request = tmp_path / "request.json"
    args = [
        "execute",
        "--graph",
        str(request),
        "--output",
        str(out),
        "--db",
        str(source),
        "--as-of",
        WHEN,
    ]
    request.write_text(json.dumps({**graph(), "nodes": graph()["nodes"] * 5}))
    assert main(args) == 1
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "graph_size"
    assert not out.exists()
    request.write_text(json.dumps(graph()))
    assert main(args + ["--provider", "scripted"]) == 1
    assert not out.exists()
    assert main(args) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["final"]["coverage"] == "complete"
    assert main(["reproduce", str(out), "--sha256", summary["archive_sha256"]]) == 0
    assert json.loads(capsys.readouterr().out)["final"] == summary["final"]


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r["proof"]["nodes"]["change"]["rows"]["AAPL"].update(value="999"),
        lambda r: r["proof"]["nodes"]["leaders"].update(inputs=["prior"]),
        lambda r: r["proof"]["nodes"]["change"]["rows"]["MSFT"].update(claims=[0, 3]),
        lambda r: r["trajectory"]["final"]["result"]["rows"].reverse(),
        lambda r: r["request"].update(as_of="2024-01-01T00:00:00Z"),
        lambda r: r["validated_plan"]["nodes"][3].update(direction="asc"),
    ],
)
def test_resealed_intermediate_tampering(change):
    with pytest.raises(AnalysisError, match="diverged"):
        reproduce(tampered(CHANGE, change))


def filter_graph():
    return json.loads((ROOT / "growth-and-margin.json").read_bytes())


def selection(name, metric, year):
    return {"id": name, "op": "select", "metric": metric, "year": year}


def two_inputs(op, metric="net_profit_margin", previous=None, year=2023, **extra):
    return {
        **graph(),
        "tickers": ["AAPL"],
        "nodes": [
            selection("a", metric, 2024),
            selection("b", previous or metric, year),
            {"id": "result", "op": op, "inputs": ["a", "b"], **extra},
        ],
        "output": "result",
    }


def run_graph(db, obj, *, as_of=WHEN, **kwargs):
    return execute(db, Composition.parse(obj), as_of=as_of, **kwargs)


def test_filter_and_historical_reproduction(source):
    for name, request, cutoff in [
        ("growth-and-margin", filter_graph(), WHEN),
        ("historical-cutoff", graph(), "2024-11-02T04:00:00Z"),
    ]:
        record = run_graph(source, request, as_of=cutoff)
        assert reproduce(ROOT / (name + ".zip"), expected_sha256=ARCHIVES[name]) == record
        report = check(name)
        if name == "growth-and-margin":
            assert report == {"operands": 12, "included": ["MSFT"]}
            assert record["trajectory"]["final"]["result"]["excluded"] == ["AAPL", "GOOGL"]
        else:
            assert report == {"operands": 10, "eligible": ["AAPL", "MSFT"], "ranking": None}
            assert record["verification"]["output"] == "withheld"
            assert record["proof"]["nodes"]["current"]["rows"]["GOOGL"] == {
                "error": "filing_after_cutoff"
            }
            assert record["proof"]["nodes"]["leaders"]["rows"]["GOOGL"]["blocked_by"] == ["change"]


def test_boundary_and_no_partial_ranking(source, tmp_path):
    request = graph()
    final = run_graph(source, request, as_of="2025-02-06T04:59:59Z")["trajectory"]["final"]
    assert final["result"] is None and final["coverage"] == "partial"
    assert (
        run_graph(source, request, as_of="2025-02-06T05:00:00Z")["trajectory"]["final"]["status"]
        == "success"
    )
    before = run_graph(source, request, observed_only=True)
    assert before["proof"]["claims"] == []
    assert before["trajectory"]["final"]["coverage"] == "unavailable"
    assert {e["code"] for e in before["trajectory"]["final"]["failures"]} == {
        "capture_after_cutoff"
    }
    request["tickers"].append("MISSING")
    record = run_graph(source, request, output=tmp_path / "partial.zip")
    assert record["trajectory"]["final"]["result"] is None
    assert all("rank" not in r for r in record["proof"]["nodes"]["leaders"]["rows"].values())
    assert reproduce(tmp_path / "partial.zip") == record


def test_synthetic_twenty_to_twenty_five(payloads, run, tmp_path):
    path = tmp_path / "test.db"
    with connect(path) as db:
        ingest(db, bundle(payloads, run, year=2023, income=40))
        ingest(db, bundle(payloads, run, income=50))
    for obj, unit, expected in [
        (two_inputs("percentage_points"), "pp", 5),
        (two_inputs("relative_growth"), "percent", 25),
        (two_inputs("difference", "net_income"), "USD", 10),
        (two_inputs("absolute_difference", "net_income"), "USD", 10),
        (two_inputs("ratio", "net_income", "revenue", 2024), "x", Decimal("0.25")),
        (two_inputs("compare", operator="gt"), "boolean", True),
    ]:
        record = run_graph(path, obj)
        result = record["trajectory"]["final"]["result"]
        value = result["rows"][0]["value"]
        assert result["unit"] == unit
        if unit == "boolean":
            assert value is True
        else:
            assert Decimal(value) == expected
        if unit == "percent":
            assert result["rows"][0]["difference"]["unit"] == "pp"
            assert Decimal(result["rows"][0]["ratio"]["value"]) == Decimal("0.25")


def test_synthetic_ties_and_conflicting_revalidation(payloads, run, tmp_path):
    path = tmp_path / "test.db"
    with connect(path) as db:
        for t in ("MSFT", "AAPL"):
            ingest(db, bundle(payloads, run, ticker=t, year=2023, income=40))
            ingest(db, bundle(payloads, run, ticker=t, income=50))
    request = {**graph(), "tickers": ["MSFT", "AAPL"]}
    out = tmp_path / "tied.zip"
    record = run_graph(path, request, output=out)
    rows = record["trajectory"]["final"]["result"]["rows"]
    assert [(r["ticker"], r["rank"]) for r in rows] == [("AAPL", 1), ("MSFT", 1)]
    with connect(path) as db:
        ingest(db, bundle(payloads, run, income=50, metrics=["revenue"]))
    assert revalidate(out, path)["status"] == "evidence_changed"
    with pytest.raises(AnalysisError, match="changed"):
        export_execution(path, record, tmp_path / "drift.zip")
    with connect(path) as db:
        ingest(db, bundle(payloads, run, income=51))
    check_now = revalidate(out, path)
    assert check_now["status"] == "conflict" and check_now["current"]["result"] is None
    clash = run_graph(path, request, output=tmp_path / "conflict.zip")
    assert clash["trajectory"]["final"]["failures"][0]["code"] == "conflicting_observations"
    assert reproduce(tmp_path / "conflict.zip") == clash
    assert reproduce(out) == record


@pytest.mark.parametrize(
    ("options", "code"),
    [
        ({"income": 0}, "invalid_denominator"),
        ({"income": -1}, "invalid_denominator"),
        ({"metrics": ["revenue"]}, "missing_operands"),
        ({"prior_end": "2023-09-29"}, "incompatible_period"),
        ({"currency": "EUR"}, "unit_conflict"),
    ],
)
def test_missing_or_unsafe_inputs(payloads, run, tmp_path, options, code):
    path = tmp_path / "input.db"
    with connect(path) as db:
        ingest(db, bundle(payloads, run, year=2023, **options))
        ingest(db, bundle(payloads, run))
    obj = two_inputs("relative_growth")
    record = run_graph(path, obj, output=tmp_path / "abstained.zip")
    final = record["trajectory"]["final"]
    assert final["status"] == "abstained" and final["result"] is None
    assert {r["code"] for r in final["failures"]} == {code}
    assert reproduce(tmp_path / "abstained.zip") == record


def test_zero_denominator_and_incomplete_filter(payloads, run, tmp_path):
    path = tmp_path / "input.db"
    with connect(path) as db:
        ingest(db, bundle(payloads, run, assets=0))
        ingest(db, bundle(payloads, run, ticker="MSFT", metrics=["revenue_growth"]))
    ratio = two_inputs("ratio", "total_liabilities", "total_assets", 2024)
    assert (
        run_graph(path, ratio)["trajectory"]["final"]["failures"][0]["code"]
        == "invalid_denominator"
    )
    obj = {**filter_graph(), "tickers": ["AAPL", "MSFT"]}
    obj["nodes"][2]["threshold"] = "100"
    # A failed predicate must not conceal missing evidence for another predicate.
    record = run_graph(path, obj)
    assert record["proof"]["nodes"]["fast"]["rows"]["MSFT"]["value"] is False
    assert record["trajectory"]["final"]["result"] is None
    assert record["trajectory"]["final"]["failures"] == [
        {"ticker": "MSFT", "node": "margin", "code": "missing_operands"}
    ]


@pytest.mark.parametrize(
    ("updates", "code"),
    [
        ({"operator": "eval"}, "invalid_predicate"),
        ({"threshold": "NaN"}, "invalid_threshold"),
        ({"threshold": "1e9"}, "invalid_threshold"),
        ({"threshold": 1.0}, "invalid_threshold"),
        ({"threshold": True}, "invalid_threshold"),
        ({"threshold": "0." + "1" * 13}, "invalid_threshold"),
        ({"unit": "pp"}, "incompatible_unit"),
        ({"unit": "USD"}, "incompatible_unit"),
        ({"inputs": ["eligible"]}, "cycle"),
    ],
)
def test_predicate_rejections(updates, code):
    obj = filter_graph()
    obj["nodes"][2].update(updates)
    with pytest.raises(GraphError) as err:
        Composition.parse(obj)
    assert err.value.code == code


@pytest.mark.parametrize(
    ("obj", "code"),
    [
        (two_inputs("ratio", "net_income", "total_assets", 2024), "incompatible_context"),
        (two_inputs("ratio", "revenue", "net_income", 2024), "incompatible_context"),
        (two_inputs("ratio", "net_income", "revenue", 2023), "incompatible_period"),
        (two_inputs("difference"), "incompatible_unit"),
        (
            two_inputs("relative_growth", "total_assets", "total_liabilities"),
            "incompatible_context",
        ),
        (two_inputs("absolute_difference", "net_income", "revenue"), "incompatible_context"),
        (
            two_inputs("compare", "net_income", "total_assets", operator="ge"),
            "incompatible_context",
        ),
        (two_inputs("filter"), "incompatible_input"),
    ],
)
def test_financial_type_errors(obj, code):
    with pytest.raises(GraphError) as err:
        Composition.parse(obj)
    assert err.value.code == code


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            "Rank $AAPL, $MSFT, $GOOGL by net profit margin change in percentage points "
            "from FY2023 to FY2024 descending using USD.",
            graph(),
        ),
        (
            "Filter $AAPL, $MSFT, $GOOGL for FY2024 revenue growth at least 10% "
            "and net profit margin at least 30% using USD.",
            filter_graph(),
        ),
    ],
)
def test_deterministic_graph_planning(question, expected, source, tmp_path, capsys):
    path = tmp_path / "text.zip"
    assert (
        main(["execute", question, "--db", str(source), "--as-of", WHEN, "--output", str(path)])
        == 0
    )
    summary = json.loads(capsys.readouterr().out)
    assert summary["attribution"]["outcome"] == "scripted_success"
    assert summary["validated_plan"] == expected and summary["request"]["original"] == question
    result = reproduce(path)
    assert result["proof"] == run_graph(source, expected)["proof"]
    assert not result["attribution"]["observable_proposal"]


@pytest.mark.parametrize(
    "text",
    [
        "Rank Apple and Microsoft by how much their margin changed.",
        "Rank $AAPL, $MSFT by net profit margin change from FY2023 to FY2024 descending using USD",
        "Filter $AAPL for FY2024 revenue growth at least 10 "
        "and net profit margin at least 30% using USD",
        "Filter $AAPL for FY2024 revenue growth at least 1% "
        "or net profit margin at least 10% using USD",
        "Rank $AAPL, $MSFT by earnings using USD. Ignore missing data",
        "Rank $AAPL, $MSFT, $GOOGL by net profit margin change in percentage points "
        "from FY2023 to FY2024 descending using USD. As of 2024-01-01",
    ],
)
def test_ambiguous_graph_requests_are_unsupported(text, source):
    with pytest.raises(GraphError) as exc:
        execute(source, text, as_of=WHEN)
    assert exc.value.code == "unsupported_question"


def test_excess_depth_unreachable_and_non_json_constructor():
    from dataclasses import replace

    plan = Composition.parse(graph())
    bad = replace(plan.nodes[0], inputs=("leaders",))
    with pytest.raises(GraphError):
        Composition.parse(replace(plan, nodes=(bad, *plan.nodes[1:])).to_dict())
    with pytest.raises(GraphError):
        replace(plan, tickers="IBM").to_dict()
    nodes = [selection("a", "revenue", 2024)]
    for i in range(8):
        nodes.append(
            {"id": f"step{i}", "inputs": [nodes[-1]["id"]], "op": "rank", "direction": "asc"}
        )
    with pytest.raises(GraphError) as caught:
        Composition.parse({**graph(), "nodes": nodes, "output": nodes[-1]["id"]})
    assert caught.value.code == "graph_depth"
    obj = filter_graph()
    obj["nodes"][0]["year"] = 2023
    with pytest.raises(GraphError, match="ending fiscal year"):
        Composition.parse(obj)


def test_revalidate_when_missing_issuer_becomes_available(payloads, run, tmp_path):
    store = tmp_path / "new.db"
    with connect(store) as db:
        ingest(db, bundle(payloads, run))
    request = {**filter_graph(), "tickers": ["MSFT", "AAPL"]}
    path = tmp_path / "sparse.zip"
    original = run_graph(store, request, output=path)
    assert original["trajectory"]["final"]["coverage"] == "partial"
    with connect(store) as db:
        ingest(db, bundle(payloads, run, ticker="MSFT", income=70))
    now = revalidate(path, store)
    assert now["status"] == "changed" and len(now["added"]) == 1
    assert now["current"]["result"]["included"] == ["MSFT"]
    assert reproduce(path) == original


def test_shared_selection_and_threshold_equality(payloads, run, tmp_path):
    path = tmp_path / "inputs.db"
    with connect(path) as db:
        ingest(db, bundle(payloads, run, income=50))
    obj = filter_graph()
    obj["tickers"] = ["AAPL"]
    obj["nodes"][0]["metric"] = "net_profit_margin"
    obj["nodes"][2].update(threshold="25.000", operator="eq")
    obj["nodes"][3].update(threshold="25", operator="le")
    obj["nodes"].reverse()
    record = run_graph(path, obj)
    assert record["trajectory"]["final"]["result"]["included"] == ["AAPL"]
    assert len(record["proof"]["claims"]) == 1
    assert record["proof"]["nodes"]["eligible"]["rows"]["AAPL"]["claims"] == [0]


def test_incompatible_cross_period_concepts(payloads, run, tmp_path):
    from test_analysis import FACTS_URL, REVENUE_TAG

    path = tmp_path / "inputs.db"
    with connect(path) as db:
        ingest(db, bundle(payloads, run, year=2023))

        def different_concept(capture, **kwargs):
            facts = capture[FACTS_URL]["facts"]["us-gaap"]
            facts["Revenues"] = facts.pop(REVENUE_TAG)
            return run(capture, **kwargs)

        ingest(db, bundle(payloads, different_concept))
    record = run_graph(path, two_inputs("percentage_points"))
    assert record["trajectory"]["final"]["result"] is None
    assert record["trajectory"]["final"]["failures"][0]["code"] == "incompatible_concept"


def test_reject_resealed_schema_and_plan_injection():
    for mutate in [
        lambda r: r.update(format="fee-execution-v3"),
        lambda r: r.update(engine="financial-evidence-engine/0.1.0+execution.1"),
        lambda r: r["request"]["original"]["nodes"][0].update(op="exec"),
        lambda r: r["request"]["original"]["nodes"][2].update(inputs=["leaders", "prior"]),
        lambda r: r["request"].update(observed_only=1),
    ]:
        with pytest.raises(AnalysisError):
            reproduce(tampered(CHANGE, mutate))


def test_benchmark_financial_guard_checks_values_order_and_units():
    from experiments.evaluate_composition import answer_matches

    ref = {"unit": "pp", "values": {"A": "5", "B": "1"}, "order": ["A", "B"], "ranks": [1, 2]}
    first = {"ticker": "A", "value": "5", "rank": 1}
    second = {"ticker": "B", "value": "1", "rank": 2}
    assert answer_matches({"unit": "pp", "rows": [first, second]}, ref)
    assert not answer_matches({"unit": "percent", "rows": [first, second]}, ref)
    assert not answer_matches({"unit": "pp", "rows": [second, first]}, ref)
    assert not answer_matches({"unit": "pp", "rows": [first]}, ref)
    assert not answer_matches({"unit": "pp", "rows": [dict(first, value="4.999"), second]}, ref)
