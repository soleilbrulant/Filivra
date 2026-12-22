"""Intent, evidence and historical-policy regressions on the published annual filings."""

import json
from copy import deepcopy
from decimal import Decimal, localcontext
from pathlib import Path

import pytest

from experiments.evaluate_composition import tampered
from financial_evidence_engine.analyst import Budget, ask, replay_trajectory
from financial_evidence_engine.cli import main
from financial_evidence_engine.composition import Composition, GraphError, interpret
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.execution import execute, execution_record
from financial_evidence_engine.planning import Plan, requested_plan
from financial_evidence_engine.portable import (
    export_execution,
    reproduce,
    restore_workspace,
    revalidate,
)
from financial_evidence_engine.store import candidates, connect, ingest
from financial_evidence_engine.traces import digest, replay_record, seal
from financial_evidence_engine.workspace import Workspace

ARCHIVE = Path(__file__).resolve().parents[1] / "experiments/research-v1/annual-report.zip"
PIN = "28e5ab539df70cbdab959dd10ead265d459e09f95587403b86baf39e50d68c30"
AS_OF = "2025-06-01T00:00:00Z"
GAP = "How much higher was Apple FY2024 revenue compared to Microsoft?"
PAIR = "Compare Apple FY2023 revenue and Microsoft FY2024 revenue."
LOSS = "What was Apple FY2024 net loss?"


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    return restore_workspace(
        ARCHIVE, tmp_path_factory.mktemp("annual") / "restored", expected_sha256=PIN
    )


def output(record):
    return record["trajectory"]["final"]


def scope(items):
    return [(o["ticker"], o["fiscal_year"]) for o in items]


def test_directed_gap_is_a_quantity_with_both_accessions(database, tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected network or model execution")

    monkeypatch.setattr("socket.socket.connect", forbidden)
    monkeypatch.setattr("financial_evidence_engine.analyst.RunState.generate", forbidden)
    path = tmp_path / "gap.zip"
    with localcontext() as ctx:
        ctx.prec = 5
        record = execute(database, GAP, as_of=AS_OF, output=path)
    assert record["format"] == "fee-execution-v4"
    assert record["request"]["original"] == GAP
    assert record["request"]["intent"] == {
        "operation": "absolute_difference",
        "operands": [
            {"ticker": symbol, "year": 2024, "metric": "revenue"} for symbol in ("AAPL", "MSFT")
        ],
        "premise": "higher",
        "unit": "USD",
    }
    proof = record["proof"]
    assert proof["nodes"][proof["root"]]["inputs"] == ["first", "second"]
    measurements = [c["measurement"] for c in proof["claims"]]
    assert [(m["accession"], m["result"]["value"]) for m in measurements] == [
        ("0000320193-24-000123", "391035000000"),
        ("0000950170-24-087843", "245122000000"),
    ]
    final = output(record)
    assert final["result"]["unit"] == "USD"
    (row,) = final["result"]["rows"]
    assert row["value"] == "145913000000" and row["claims"] == [0, 1]
    assert [c["accession"] for c in final["citations"]] == [m["accession"] for m in measurements]
    assert record["verification"]["scope_check"] == "matched_grammar"
    assert record["verification"]["temporal"] == "pass"
    assert reproduce(path) == record
    assert revalidate(path, database)["status"] == "unchanged"


def test_paired_scope_and_explicit_rectangular_scope(database, tmp_path):
    path = tmp_path / "paired.zip"
    paired = execute(database, PAIR, as_of=AS_OF, output=path)
    assert reproduce(path) == paired
    ordered = [("AAPL", 2023), ("MSFT", 2024)]
    assert scope(paired["observations"]) == scope(output(paired)["result"]["rows"]) == ordered
    assert [c["exact_value"] for c in output(paired)["citations"]] == [
        "383285000000",
        "245122000000",
    ]
    for question in (
        "Compare FY2023 Apple revenue with FY2024 Microsoft revenue",
        "Compare Apple and Microsoft revenue in FY2023 and FY2024, respectively.",
        "Show $AAPL FY2023 vs $MSFT FY2024 sales",
    ):
        assert interpret(question).to_dict() == paired["validated_plan"]
    reverse = interpret("Show Microsoft FY2024 revenue versus Apple FY2023 revenue.")
    assert list(reverse.selections) == ordered[::-1]
    cartesian = execute(
        database,
        "Show Apple and Microsoft revenue for both FY2023 and FY2024",
        as_of=AS_OF,
    )
    assert set(scope(output(cartesian)["citations"])) == {
        (issuer, year) for issuer in ("AAPL", "MSFT") for year in (2023, 2024)
    }
    explicit = execute(
        database,
        "Compare Apple and Microsoft revenue for both FY2023 and FY2024 in USD",
        as_of=AS_OF,
        output=tmp_path / "cartesian.zip",
    )
    assert set(scope(explicit["observations"])) == set(scope(output(cartesian)["citations"]))
    assert reproduce(tmp_path / "cartesian.zip") == explicit


def test_false_net_loss_premise_does_not_report_positive_income_as_a_loss(database, tmp_path):
    path = tmp_path / "rejected.zip"
    rejected = execute(database, LOSS, as_of=AS_OF, output=path)
    assert reproduce(path) == rejected
    assert rejected["request"]["refusal"] == "unsupported_premise"
    assert "signed net income" in output(rejected)["answer"]
    assert not rejected["observations"] and not output(rejected)["citations"]
    assert rejected["verification"]["scope_check"] == "not_executed"
    assert not rejected["attribution"]["financial_answer_issued"]
    reported = execute(database, "What was Apple FY2024 net income?", as_of=AS_OF)
    assert output(reported)["citations"][0]["exact_value"] == "93736000000"
    with pytest.raises(GraphError, match="signed net income"):
        interpret("Show $AAPL FY2024 net loss in USD")


def test_paraphrases_and_swapping_operands(database):
    plan = interpret(GAP)
    for question in (
        "By how much did Apple FY2024 revenue exceed Microsoft?",
        "How much more revenue did Apple have than Microsoft for FY2024?",
        "How much greater was Apple's FY2024 revenue than that of Microsoft?",
    ):
        assert interpret(question) == plan
    amounts = []
    for a, b in (("Apple", "Microsoft"), ("Microsoft", "Apple")):
        question = f"What is {a} FY2024 revenue minus {b} FY2024 revenue?"
        graph = interpret(question)
        reverse_order = interpret(f"Subtract {b} FY2024 revenue from {a} FY2024 revenue")
        assert graph.selections == reverse_order.selections
        record = execute(database, graph, as_of=AS_OF)
        assert record["verification"]["scope_check"] == "structured_request"
        amounts.append(Decimal(output(record)["result"]["rows"][0]["value"]))
    assert amounts == [Decimal(145913000000), Decimal(-145913000000)]
    reversed_premise = execute(
        database, "How much higher was Microsoft FY2024 revenue than Apple?", as_of=AS_OF
    )
    assert output(reversed_premise)["termination_reason"] == "false_premise"
    assert output(reversed_premise)["result"] is None
    smaller = execute(
        database, "How much did Microsoft FY2024 revenue fall below Apple?", as_of=AS_OF
    )
    assert output(smaller)["result"]["rows"][0]["value"] == "145913000000"
    with pytest.raises(GraphError, match="active comparison"):
        interpret("By how much was Apple FY2024 revenue exceeded by Microsoft?")


def test_relative_base_and_point_change_are_not_interchangeable(database):
    relative = execute(
        database, "By what percentage was Apple FY2024 revenue higher than Microsoft?", as_of=AS_OF
    )
    points = execute(
        database,
        "How many percentage points lower was Apple FY2024 net margin than Microsoft?",
        as_of=AS_OF,
    )
    with localcontext() as ctx:
        ctx.prec = 45
        for record, unit, expected in (
            (relative, "percent", Decimal(145913) * 100 / 245122),
            (points, "pp", (Decimal(88136) / 245122 - Decimal(93736) / 391035) * 100),
        ):
            result = output(record)["result"]
            assert result["unit"] == unit
            assert abs(Decimal(result["rows"][0]["value"]) - expected) < Decimal("1e-30")
    assert Decimal(output(points)["result"]["rows"][0]["signed_value"]) < 0
    with pytest.raises(GraphError):
        interpret("How much lower was Apple FY2024 net margin than Microsoft?")
    with pytest.raises(GraphError):
        interpret("What is the relative difference between Apple and Microsoft FY2024 revenue?")


def test_qualifiers_do_not_disappear_from_a_one_metric_plan(database):
    for question, reason in (
        ("What was Apple's US revenue for FY2024?", "unsupported_question"),
        ("What was Apple's FY2024 revenue in the US?", "unsupported_question"),
        ("Show US revenue for Apple FY2024", "unsupported_question"),
        ("How much did Apple FY2024 revenue grow from FY2023?", "ambiguous_request"),
        ("Apple sales growth between FY2023 and FY2024", "ambiguous_request"),
        ("What was Apple's FY2024 profit margin?", "ambiguous_request"),
        ("What was Apple FY2024 revenue as of FY2023?", "unsupported_question"),
        ("Show Apple FY2024 net income excluding tax", "unsupported_question"),
        ("How much did Apple FY2024 revenue grow in US dollars?", "incompatible_unit"),
        ("What was Apple FY2024 net profit margin in dollars?", "incompatible_unit"),
        ("In FY2024 give me Apple's FY2023 revenue", "ambiguous_request"),
        ("How much of Apple's FY2024 revenue was from Microsoft?", "unsupported_question"),
        ("Does Apple FY2024 have net income?", "ambiguous_request"),
    ):
        record = execute(database, question, as_of=AS_OF)
        assert record["request"]["refusal"] == reason, question
        assert record["validated_plan"] is None
        assert not record["attribution"]["financial_answer_issued"]
    for question in ("Show us Apple FY2024 revenue", "Give Apple FY2024 sales in US dollars"):
        assert output(execute(database, question, as_of=AS_OF))["citations"][0]["unit"] == "USD"
    with pytest.raises(GraphError) as problem:
        interpret("Compare Apple FY2023 and Microsoft FY2024 net margin in dollars.")
    assert problem.value.code == "incompatible_unit"


def test_ticker_tokens_never_supply_an_operation_year_or_second_issuer():
    for question in (
        "What was Apple FY2024 revenue - Microsoft FY2024 revenue?",
        "What was $AAPL-$MSFT FY2024 revenue?",
        "Compare $MOST and Microsoft FY2024 revenue",
        "Compare Apple BY MSFT FY2024 revenue",
        "What was $AAPL- FY2024 revenue?",
        "What was $AAPL-B FY2024 revenue?",
        "What was $FY2023 FY2024 revenue?",
    ):
        assert not requested_plan(question).response(question, AS_OF).tool_calls, question
    assert requested_plan("Show $BRK-B FY2024 net income").tickers == ("BRK-B",)
    assert (
        requested_plan("What was Apple FY2024 year-over-year revenue growth?").metric
        == "revenue_growth"
    )


def test_wrong_provider_proposal_is_visible_and_never_executed(database, tmp_path):
    winner = Plan("highest", "revenue", ("AAPL", "MSFT"), (2024,))

    class Fixture:
        kind = name = "fixture"

        def respond(self, messages, tools):
            return winner.response(messages[0]["content"], messages[1]["content"])

    path = tmp_path / "proposal.zip"
    record = execute(database, GAP, as_of=AS_OF, model=Fixture(), output=path)
    first = record["trajectory"]["events"][0]
    assert first["response"]["proposal"] == winner.to_dict()
    assert first["review"]["semantic_scope"] == "rejected"
    assert record["attribution"]["outcome"] == "invalid_plan"
    assert record["validated_plan"] is None and record["proof"] is None
    assert reproduce(path) == record
    ranked = execute(database, "Which had higher FY2024 revenue, Apple or Microsoft?", as_of=AS_OF)
    assert ranked["validated_plan"] == winner.to_dict()


def test_cutoff_and_later_coverage_do_not_change_frozen_failure(database, tmp_path):
    early = execute(database, GAP, as_of="2024-11-02T03:59:59Z")
    assert output(early)["termination_reason"] == "filing_after_cutoff"
    assert output(early)["coverage"] == "partial" and output(early)["result"] is None
    assert output(execute(database, GAP, as_of="2024-11-02T04:00:00Z"))["status"] == "success"
    strict = execute(database, GAP, as_of=AS_OF, observed_only=True)
    assert output(strict)["termination_reason"] == "capture_after_cutoff"
    wrong_unit = execute(database, GAP[:-1] + " in EUR?", as_of=AS_OF)
    assert output(wrong_unit)["termination_reason"] == "unit_conflict"
    partial, archive = tmp_path / "store.duckdb", tmp_path / "partial.zip"
    with connect(database, read_only=True) as src, connect(partial) as dst:
        apple, microsoft = [Path(candidates(src, t, 2024)[0][1]) for t in ("AAPL", "MSFT")]
        ingest(dst, apple)
    saved = execute(partial, GAP, as_of=AS_OF, output=archive)
    assert output(saved)["coverage"] == "partial" and output(saved)["result"] is None
    with connect(partial) as db:
        ingest(db, microsoft)
    assert reproduce(archive) == saved
    assert revalidate(archive, partial)["status"] == "changed"


def test_tampered_operands_and_result_rejected_even_with_fresh_digests(database, tmp_path):
    path = tmp_path / "original.zip"
    record = execute(database, GAP, as_of=AS_OF, output=path)

    def forge(r):
        proof, trace = r["proof"], r["trajectory"]
        cell = next(iter(proof["nodes"]["comparison"]["rows"].values()))
        cell["value"] = trace["final"]["result"]["rows"][0]["value"] = "1"
        trace["final"]["answer"] = trace["final"]["answer"].replace("145913000000", "1")
        trace["proof_sha256"] = digest({k: v for k, v in proof.items() if k != "sha256"})
        trace["run_id"] = digest([r["request"], trace["proof_sha256"]])[:32]

    for mutate in (
        forge,
        lambda r: r["request"]["intent"]["operands"][1].update(year=2023),
        lambda r: r["validated_plan"]["nodes"][-1]["inputs"].reverse(),
        lambda r: r["request"].update(original=PAIR),
    ):
        with pytest.raises(AnalysisError, match="diverged"):
            reproduce(tampered(path, mutate))
    for index, change in (
        (0, {"ticker": "GOOGL"}),
        (1, {"metric": "net_income"}),
        (2, {"direction": "asc"}),
        (2, {"inputs": ["first", "first"]}),
    ):
        obj = deepcopy(record["validated_plan"])
        obj["nodes"][index].update(change)
        with pytest.raises(GraphError):
            Composition.parse(obj)


def test_historical_grammar_cannot_be_relabelled_as_current(database, tmp_path):
    # Reconstruct the rc1 field layout from a real winner decision. Only the
    # historical grammar treated the magnitude question as this winner request.
    winner = execute(database, "Which had higher FY2024 revenue, Apple or Microsoft?", as_of=AS_OF)
    trace = winner["trajectory"]
    trace.pop("sha256")
    policy = trace.pop("intent_policy")
    trace["question"] = GAP
    with connect(database, read_only=True) as db:
        legacy = execution_record(db, seal(trace))
        with pytest.raises(AnalysisError):
            execution_record(db, seal({**trace, "intent_policy": policy}))
    assert legacy["validated_plan"]["operation"] == "highest"
    path = tmp_path / "legacy.zip"
    export_execution(database, legacy, path)
    assert reproduce(path) == legacy
    assert revalidate(path, database)["scope_check"] == "legacy_recorded_scope_only"
    assert (
        replay_record(legacy["trajectory"], database)["scope_check"] == "legacy_recorded_scope_only"
    )


def test_cli_ask_and_workbench_share_execution_scope(database, tmp_path, capsys):
    path = tmp_path / "cli.zip"
    args = ["execute", GAP, "--as-of", AS_OF, "--db", str(database), "--output", str(path)]
    assert main(args) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["request"]["intent"]["operation"] == "absolute_difference"
    assert main(["reproduce", str(path), "--sha256", summary["archive_sha256"]]) == 0
    assert json.loads(capsys.readouterr().out)["final"] == summary["final"]
    trace = tmp_path / "ask.jsonl"
    answer = ask(GAP, database, as_of=AS_OF, trajectory_path=trace)
    assert answer["answer"] == summary["final"]["answer"]
    assert replay_trajectory(trace, database)[0]["answer_replay"] == "pass"
    with pytest.raises(AnalysisError, match="budget"):
        ask(GAP, database, as_of=AS_OF, budget=Budget(max_tool_calls=0))
    ui = Workspace(database, tmp_path / "ui")
    asked = ui.ask(GAP, AS_OF, False, "scripted", "", ["GOOGL", "MSFT"])
    assert reproduce(ui.portable(asked["run_id"])) == reproduce(path)
    assert ui.plan(PAIR) == interpret(PAIR).to_dict()
    with pytest.raises(AnalysisError, match="signed net income"):
        ui.research(LOSS, AS_OF, False)


def test_closed_annual_forms():
    for a, b in (("Apple", "Microsoft"), ("Microsoft", "Apple")):
        for metric in ("revenue", "net income", "total assets"):
            good = f"Compare {a} and {b} FY2024 {metric}"
            plan = requested_plan(good)
            assert plan.matching_tickers(good) and len(plan.tickers) == 2
            for suffix in (
                "in 2023 dollars",
                "in constant dollars",
                "at 2020 prices",
                "in real terms",
                "adjusted for inflation",
                "in purchasing power terms",
                "per employee",
                "before tax",
                "excluding acquisitions",
                "in Europe",
                "from digital services",
                "for the supplier",
                "excluding losses",
            ):
                bad = f"{good} {suffix}"
                assert requested_plan(bad).operation == "abstain", bad
                assert not plan.matching_tickers(bad)
                with pytest.raises(GraphError):
                    interpret(bad + " in USD")
            for link in (
                "generate for",
                "report from",
                "earn through",
                "attribute to",
                "receive as a supplier to",
                "recognize from sales to",
            ):
                request = f"How much {metric} did {a} {link} {b} in FY2024?"
                assert requested_plan(request).operation == "abstain"
                assert not plan.matching_tickers(request)
    for question in (
        "Show Apple FY2024 revenue and not Microsoft",
        "What was Apple's FY2024 operating profit?",
        "How fast was Apple FY2024 revenue?",
        "Compare Apple and Microsoft FY2024 revenue for FY2023",
        "Compare Apple's FY2024 revenue less Microsoft FY2024 revenue",
    ):
        assert requested_plan(question).operation == "abstain"


def test_refused_semantics_across_interfaces(database, tmp_path, capsys):
    ui = Workspace(database, tmp_path / "ui")
    for index, (question, reason, years) in enumerate(
        (
            (
                "Compare Apple and Microsoft FY2024 revenue in 2023 dollars.",
                "price index",
                (2024, 2023),
            ),
            (
                "How much revenue did Microsoft generate for Apple in FY2024?",
                "attribution",
                (2024,),
            ),
        )
    ):

        class Proposal:
            name = kind = "fixture"

            def respond(self, messages, tools, years=years):
                return Plan("report", "revenue", ("AAPL", "MSFT"), years).response(
                    messages[0]["content"], messages[1]["content"]
                )

        artifact = tmp_path / f"refusal-{index}.zip"
        assert (
            main(
                [
                    "execute",
                    question,
                    "--db",
                    str(database),
                    "--as-of",
                    AS_OF,
                    "--output",
                    str(artifact),
                    "--full",
                ]
            )
            == 0
        )
        saved = json.loads(capsys.readouterr().out)
        assert reproduce(artifact) == saved
        assert revalidate(artifact, database)["status"] == "no_validated_plan"
        asked = ui.ask(question, AS_OF, False, "scripted", "")
        # Independent invocations have independent measured wall-clock latency.
        cli_final = saved["trajectory"]["final"]
        assert all(
            type(f["elapsed_ms"]) is int and f["elapsed_ms"] >= 0
            for f in (cli_final, asked["final"])
        )
        assert {**asked["final"], "elapsed_ms": cli_final["elapsed_ms"]} == cli_final
        assert reason in asked["final"]["answer"]
        for result in (saved, execute(database, question, as_of=AS_OF, model=Proposal())):
            assert result["validated_plan"] is None
            assert not result["attribution"]["financial_answer_issued"]
            assert not any(e["kind"] == "tool" for e in result["trajectory"]["events"])
            assert result["verification"]["scope_check"] == "not_executed"


def test_intercompany_language_cannot_supply_a_comparison_bridge():
    for text in (
        "Show sales between Apple FY2024 and Microsoft FY2023",
        "Show sales between Apple and Microsoft in FY2024 using USD",
        "Show Apple FY2024 sales to Microsoft FY2023",
        "Show Microsoft FY2023 revenue with Apple FY2024",
        "How much more revenue did Microsoft generate for Apple in FY2024?",
    ):
        with pytest.raises(GraphError):
            interpret(text)
    assert interpret("Compare Apple FY2024 sales with Microsoft FY2023 sales").selections == (
        ("AAPL", 2024),
        ("MSFT", 2023),
    )
    assert (
        interpret("Absolute difference in revenue between Apple FY2024 and Microsoft FY2023")
        .nodes[-1]
        .op
        == "absolute_difference"
    )
