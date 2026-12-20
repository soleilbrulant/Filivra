"""End-to-end benchmark gates, negative controls and adversarial reward checks."""

from __future__ import annotations

import json
from copy import deepcopy

import pytest

from financial_evidence_engine.analyst import load_model, run_agent
from financial_evidence_engine.benchmark import DATASETS, load_cases, prepare
from financial_evidence_engine.cli import main
from financial_evidence_engine.evaluation import compare_reports, evaluate, load_report
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.rewards import Reward, score
from financial_evidence_engine.store import connect, ingest
from financial_evidence_engine.traces import read_records, seal

pytest_plugins = ["test_analysis"]


@pytest.fixture
def database(payloads, run, tmp_path):
    _, bundle, _ = run(payloads)
    path = tmp_path / "case.duckdb"
    with connect(path) as db:
        ingest(db, bundle)
    return path


def sample(db, case_id="a-margin"):
    case = load_cases(ids=[case_id])[0]
    truth = prepare(db, [case])[case.id]
    _, trace = run_agent(case.question, db, as_of=case.as_of)
    return truth, trace


def test_catalog_splits_and_runtime():
    for dataset in DATASETS:
        cases = load_cases(dataset)
        assert len(cases) == len({c.id for c in cases})
        assert len({c.question for c in cases}) == len(cases)
    with pytest.raises(AnalysisError):
        load_cases(ids=["does-not-exist"])
    with pytest.raises(AnalysisError):
        load_cases("../escape")


@pytest.mark.parametrize(
    "mutation",
    [
        "invented_fact",
        "wrong_period",
        "wrong_unit",
        "wrong_sign",
        "invented_number",
        "future_call",
        "wrong_year",
        "no_tool",
        "wrong_accession",
        "relabel",
        "extra_number",
        "wrong_question",
        "wrong_cutoff",
        "no_source",
        "tampered_amount",
        "fake_final",
    ],
)
def test_no_reward_hacking_even_when_hash_is_recalculated(database, mutation):
    truth, record = sample(database)
    record.pop("sha256")
    final = record["final"]
    cite = final["citations"][0]
    tool = next(e for e in record["events"] if e["kind"] == "tool")
    match mutation:
        case "invented_fact":
            cite["facts"]["net_income"]["sha256"] = "c" * 64
        case "wrong_period":
            cite["period"]["end"] = "2023-09-30"
        case "wrong_unit":
            cite["unit"] = "EUR"
        case "wrong_sign":
            final["answer"] = final["answer"].replace("23.97", "-23.97")
        case "invented_number":
            cite["value"] = "2397"
        case "future_call":
            tool["arguments"]["as_of"] = "2032-01-01T00:00:00Z"
        case "wrong_year":
            cite["fiscal_year"] = 2025
        case "no_tool":
            record["events"] = []
        case "wrong_accession":
            cite["accession"] = "0000320193-24-000999"
        case "relabel":
            cite["metric"] = "revenue"
        case "extra_number":
            final["answer"] += " Other assets 2027."
        case "wrong_question":
            record["question"] = "A different question"
        case "wrong_cutoff":
            record["as_of"] = "2024-01-01T00:00:00Z"
        case "no_source":
            final["citations"] = []
        case "tampered_amount":
            tool["result"]["data"]["facts"]["net_income"]["value"] = "1"
        case "fake_final":
            final["citations"].append(deepcopy(cite))
    verdict = score(seal(record), truth, database)
    assert verdict["verified"] is False and verdict["reward"] == "-1"


def test_no_reward_for_future_information_or_wrong_refusal(database):
    early, trace = sample(database, "a-early")
    assert score(trace, early, database)["verified"]
    _, late = sample(database, "a-sales")
    late.pop("sha256")
    late["question"] = early.case.question
    verdict = score(seal(late), early, database)
    assert verdict["signals"]["temporal"] is False and verdict["reward"] == "-1"
    _, unconditional = run_agent(
        early.case.question, database, as_of=early.case.as_of, model=load_model("abstain")
    )
    assert not score(unconditional, early, database)["verified"]


def test_independent_anchor_rejects_valid_but_changed_capture(payloads, run, tmp_path):
    from test_analysis import rows

    rows(payloads, "total_assets")[0]["val"] += 1
    _, bundle, _ = run(payloads)
    path = tmp_path / "changed.duckdb"
    with connect(path) as db:
        ingest(db, bundle)
    with pytest.raises(AnalysisError, match="anchor mismatch"):
        prepare(path, load_cases(ids=["a-margin"]))


@pytest.mark.parametrize(
    "bad",
    [
        {"correct": "NaN"},
        {"invalid": "1"},
        {"abstain": "-1"},
        {"call_cost": "-0.5"},
        {"correct": "1e99999999"},
        {"wrong": "1"},
    ],
)
def test_invalid_reward_settings(bad):
    with pytest.raises(AnalysisError):
        Reward(**bad)


def test_evaluate_cli_and_compare(database, tmp_path, capsys):
    runs = tmp_path / "runs"
    assert (
        main(
            [
                "benchmark",
                "--db",
                str(database),
                "--runs",
                str(runs),
                "--split",
                "train",
                "--call-cost",
                "0.05",
            ]
        )
        == 0
    )
    output = json.loads(capsys.readouterr().out)
    path = runs / output["id"]
    report = load_report(path)
    assert report["summary"]["verified"] == 11
    assert report["summary"]["tokens"] is None
    assert report["results"][0]["reward"] == "0.95"
    assert len(list(read_records(path / "traces.jsonl"))) == 11
    abstainer = evaluate(database, runs, load_model("abstain"), split="train")
    assert abstainer["summary"]["verified"] == 1
    assert len(compare_reports(abstainer, report)["improvements"]) == 10
    assert main(["compare-runs", str(runs / abstainer["id"]), str(path)]) == 0
    changed = deepcopy(report)
    changed["source_ids"] = []
    with pytest.raises(AnalysisError, match="same cases"):
        compare_reports(report, changed)
    (path / "report.json").write_text(json.dumps(changed))
    with pytest.raises(AnalysisError, match="integrity"):
        load_report(path)


def test_report_rejects_duplicate_fields(database, tmp_path):
    report = evaluate(database, tmp_path, load_model("scripted"), ids=["a-margin"])
    assert report["split"] == "selected" and report["summary"]["cases"] == 1
    path = tmp_path / report["id"] / "report.json"
    # A last-value-wins decoder would silently validate the original digest.
    path.write_text('{"provider":"other",' + path.read_text()[1:])
    with pytest.raises(AnalysisError, match="Duplicate JSON key"):
        load_report(path)


def test_host_refusal_attribution_does_not_change_the_benchmark_or_rl(database, tmp_path):
    from financial_evidence_engine.environment import FinancialEnvironment
    from financial_evidence_engine.planning import Plan

    wrong = Plan("report", "revenue", ("AAPL",), (2024,))
    case = load_cases(ids=["a-advice"])[0]

    class MistakenProvider:
        name = "test-policy"

        def respond(self, messages, tools):
            return wrong.response(messages[0]["content"], messages[1]["content"])

    guarded = evaluate(database, tmp_path, MistakenProvider(), ids=[case.id])
    direct = evaluate(database, tmp_path, load_model("abstain"), ids=[case.id])
    assert guarded["results"][0]["scope_guard"] is True
    assert direct["results"][0]["scope_guard"] is False
    assert guarded["summary"]["verified_guard_refusals"] == 1
    assert direct["summary"]["guard_refusals"] == 0
    assert guarded["summary"]["verified"] == direct["summary"]["verified"] == 1
    assert compare_reports(guarded, direct)["pass_rate_delta"] == 0
    # Scoring the submitted action, rather than the whole system, must reject it.
    episode = FinancialEnvironment(database, [case]).episode(case.id, wrong.to_dict())
    assert not episode["verified"] and episode["reward"] == "-1"


def test_origin_integrity_and_replay_of_prior_v2_records(database):
    from financial_evidence_engine.traces import replay_record

    truth, trace = sample(database, "a-advice")
    assert trace["final"]["scope_guard"] is False
    trace.pop("sha256")
    trace["final"]["scope_guard"] = True
    assert not score(seal(trace), truth, database)["verified"]
    trace["final"].pop("scope_guard")
    trace["events"][0]["response"].pop("scope_guard")
    assert replay_record(seal(trace), database)["answer_replay"] == "pass"
