"""Public research interface, strict failure propagation and retained SEC evidence."""

import json
import tomllib
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path

import pytest

from financial_evidence_engine import __version__
from financial_evidence_engine.cli import main
from financial_evidence_engine.composition import (
    Composition,
    GraphError,
    Node,
    interpret,
    is_composed_question,
    report,
)
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.execution import execute
from financial_evidence_engine.portable import reproduce, restore_workspace, revalidate
from financial_evidence_engine.workspace import Workspace

ROOT = Path(__file__).resolve().parents[1] / "experiments" / "research-v1"
EXAMPLE = ROOT / "annual-report.zip"
PIN = "28e5ab539df70cbdab959dd10ead265d459e09f95587403b86baf39e50d68c30"
WHEN = "2025-06-01T00:00:00Z"
TRIAL = (
    "Trend annual revenue and net margin for $AAPL, $MSFT and $GOOGL from FY2023 to FY2024 in USD."
)


def test_cli_version_matches_project(capsys):
    project = tomllib.loads((ROOT.parents[1] / "pyproject.toml").read_text())["project"]
    assert project["version"] == __version__
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert capsys.readouterr().out.strip() == f"fee {__version__}"


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    path = tmp_path_factory.mktemp("verified") / "workspace"
    return restore_workspace(EXAMPLE, path, expected_sha256=PIN)


def test_explicit_report_matches_portable_plan_and_restored_store(database):
    archived = reproduce(EXAMPLE, expected_sha256=PIN)
    plan = Composition.parse(json.loads((ROOT / "annual-report.json").read_bytes()))
    assert execute(database, plan, as_of=WHEN) == archived
    assert archived["format"] == "fee-execution-v3"
    assert archived["proof"]["format"] == "fee-composition-v2"
    assert len(archived["proof"]["claims"]) == 42
    final = archived["trajectory"]["final"]
    assert len(final["result"]["columns"]) == 14
    assert all(len(row["value"]) == 14 for row in final["result"]["rows"])
    assert archived["verification"]["filings_for_review"] == []
    assert len(archived["verification"]["accounting"]) == 6
    for filing in archived["verification"]["accounting"].values():
        assert filing["checks"]["balance_sheet_identity"]["status"] == "pass"


def test_trend_is_decimal_and_links_to_annual_disclosures(database, tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("No internet or inference")

    monkeypatch.setattr("socket.create_connection", forbidden)
    monkeypatch.setattr("financial_evidence_engine.analyst.RunState.generate", forbidden)
    monkeypatch.chdir(tmp_path)
    out = Path("result.zip")
    with localcontext() as ctx:
        ctx.prec = 6
        record = execute(database, TRIAL, as_of=WHEN, output=out)
    assert record == reproduce(ROOT / "margin-trend.zip")
    assert reproduce(out) == record
    assert record["request"]["original"] == TRIAL
    assert record["attribution"]["outcome"] == "scripted_success"
    assert record["trajectory"]["provider"] is None
    result = record["trajectory"]["final"]["result"]
    assert result["unit"] == "by_column"
    assert result["columns"] == [
        "m1_2023",
        "m1_2024",
        "change1_2024",
        "m2_2023",
        "m2_2024",
        "change2_2024",
    ]
    changes = [row["value"]["change1_2024"] for row in result["rows"]]
    assert changes == ["7750000000", "33207000000", "42624000000"]
    nodes = record["proof"]["nodes"]
    pp = nodes["change2_2024"]
    assert nodes["change1_2024"]["type"]["unit"] == "USD"
    assert pp["type"]["unit"] == "pp" and pp["inputs"] == ["m2_2024", "m2_2023"]
    apple = pp["rows"]["AAPL"]
    linked = [record["proof"]["claims"][i]["measurement"] for i in apple["claims"]]
    assert [m["accession"] for m in linked] == ["0000320193-24-000123", "0000320193-23-000106"]
    assert all(m["metric"] == "net_profit_margin" for m in linked)
    # From the face statements in USD millions. Retain internal precision, not rounded margins.
    with localcontext() as ctx:
        ctx.prec = 55
        change = (Decimal(93736) / 391035 - Decimal(96995) / 383285) * 100
        assert abs(Decimal(apple["value"]) - change) < Decimal("1e-30")


def test_no_partial_universe_or_lookahead(database):
    incomplete = reproduce(ROOT / "missing-input.zip")
    final = incomplete["trajectory"]["final"]
    assert final["coverage"] == "partial" and final["result"] is None
    assert final["covered"] == ["AAPL", "MSFT", "GOOGL"]
    assert {f["code"] for f in final["failures"]} == {"missing_evidence"}
    plan = report(["GOOGL"], [2023, 2024], ["revenue", "total_assets"], trend=True)
    boundary = execute(database, plan, as_of="2025-02-06T04:59:59Z")
    assert boundary["verification"]["output"] == "withheld"
    assert {f["code"] for f in boundary["trajectory"]["final"]["failures"]} == {
        "filing_after_cutoff"
    }
    assert {c["measurement"]["fiscal_year"] for c in boundary["proof"]["claims"]} == {2023}
    eligible = execute(database, plan, as_of="2025-02-06T05:00:00Z")
    assert eligible["verification"]["output"] == "computed"
    strict = execute(database, plan, as_of=WHEN, observed_only=True)
    assert strict["proof"]["claims"] == []
    assert {f["code"] for f in strict["trajectory"]["final"]["failures"]} == {
        "capture_after_cutoff"
    }


def test_restore_is_bounded_exclusive_and_digest_checked(tmp_path, capsys):
    base = tmp_path / "restore"
    for payload in (b"not a zip", EXAMPLE.read_bytes()):
        with pytest.raises(AnalysisError):
            restore_workspace(
                payload, base, expected_sha256="f" * 64 if len(payload) > 100 else None
            )
        assert not base.exists()
    small = ROOT.parent / "portable-v1" / "unsupported.zip"
    args = [
        "restore",
        str(small),
        "--workspace",
        str(base),
        "--sha256",
        sha256(small.read_bytes()).hexdigest(),
    ]
    assert main(args) == 0
    db = Path(json.loads(capsys.readouterr().out)["database"])
    assert db.is_file() and db.parent == base
    assert main(args) == 1
    assert "new workspace" in capsys.readouterr().err
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "missing")
    with pytest.raises(AnalysisError, match="new workspace"):
        restore_workspace(small, link)


def test_discover_and_derive_from_portable_source_without_sec(database, tmp_path, monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    # Use our own one-issuer workspace so the extra issuer-year never affects the other tests.
    first = tmp_path / "first.zip"
    execute(database, report(["AAPL"], [2024], ["revenue"]), as_of=WHEN, output=first)
    restored = restore_workspace(first, tmp_path / "seed")
    workspace = Workspace(restored, restored.parent)
    clock = {"as_of": WHEN, "observed_only": False}
    query = workspace.dispatch("search", {"query": "Apple", "refresh": False, **clock})
    assert any(r["ticker"] == "AAPL" for r in query["matches"])
    issuer = {"ticker": "AAPL", "cik": "0000320193", **clock}
    assert 2023 in workspace.dispatch("coverage", issuer)["years"]
    assert workspace.dispatch("ensure", {**issuer, "year": 2023})["facts_added"] > 0
    assert workspace.dispatch("ensure", {**issuer, "year": 2023})["status"] == "cached"
    assert workspace.catalog()["bundles"] == 2
    assert revalidate(first, restored)["status"] == "unchanged"
    workspace.close()


def test_deterministic_language_and_typed_form():
    comparison = interpret(
        "Compare AAPL vs. MSFT on operating cash flow and net profit margin "
        "from FY2023 through FY2024 in USD"
    )
    assert comparison == report(
        ["AAPL", "MSFT"], [2024, 2023], ["operating_cash_flow", "net_profit_margin"]
    )
    assert interpret(TRIAL) == report(
        ["AAPL", "MSFT", "GOOGL"], [2023, 2024], ["revenue", "net_profit_margin"], trend=True
    )
    screen = reproduce(ROOT / "screen.zip")
    assert screen["trajectory"]["final"]["result"]["included"] == ["MSFT", "GOOGL"]
    assert screen["trajectory"]["final"]["result"]["excluded"] == ["AAPL"]


def test_plan_cli_prints_validated_graph(capsys):
    assert main(["plan", TRIAL]) == 0
    assert json.loads(capsys.readouterr().out) == interpret(TRIAL).to_dict()
    assert main(["plan", "Show $AAPL FY2024 revenue and net income"]) == 1
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "ambiguous_request"


@pytest.mark.parametrize(
    ("question", "root", "operations"),
    [
        (
            "Show sales and operating cash flow trends for $NVDA "
            "in fiscal years 2023 and 2024 in USD",
            "report",
            {"difference"},
        ),
        ("Show the trend in sales for $AAPL over FY2023–FY2024 in USD?", "report", {"difference"}),
        (
            "Compare $NKE and $IBM FY2024 revenue, net income and net margin using USD",
            "report",
            {"select"},
        ),
        (
            "Order $MSFT, $GOOGL and $AAPL by change in net profit margin in "
            "percentage points between FY2023 and FY2024, descending in USD.",
            "rank",
            {"percentage_points"},
        ),
        ("Rank AAPL and MSFT by FY2024 revenue highest to lowest in USD", "rank", {"select"}),
        (
            "Sort $IBM and $NKE by relative growth in net margin "
            "from FY2023 to FY2024 in descending order using USD",
            "rank",
            {"relative_growth"},
        ),
        (
            "Screen $MSFT and $AAPL in FY2024 for net income greater than 90000000000 "
            "and operating cash flow >= 100000000000 in USD.",
            "filter",
            {"compare"},
        ),
        (
            "Show FY2024 total assets and shareholders' equity across $AAPL and $MSFT (USD)",
            "report",
            {"select"},
        ),
        (
            "List $KO, $PEP whose revenue growth ≥ 10% and net margin ≤ 25% for FY2024 in USD",
            "filter",
            {"compare"},
        ),
    ],
)
def test_research_formulations(question, root, operations):
    assert is_composed_question(question)
    graph = interpret(question)
    assert graph.nodes[-1].op == root and operations <= {n.op for n in graph.nodes}
    assert graph == Composition.parse(graph.to_dict())


@pytest.mark.parametrize(
    "question",
    [
        "Compare $AAPL and $GOOGL for revenue in FY2023 and net income in FY2024 using USD",
        "Show $AAPL revenue per share and net income for FY2024 using USD",
        "Show $AAPL and $MSFT projected FY2024 revenue using USD",
        "Rank $AAPL and $MSFT by net margin for FY2024 using USD",
        "Screen $AAPL and $MSFT for revenue growth at least 10 "
        "and net margin below 2% for FY2024 using USD",
        "Filter $IBM by FY2024 revenue >= 5% in USD",
        "Show FY2024 price and net income for $AAPL and $IBM in USD",
        "Show revenue for AAPL and MSFT for FY2024 as of 2025-01-31 using USD",
        "Screen AAPL for quarterly revenue above 100 in FY2024 in USD",
        "Order AAPL and MSFT by signed change in net margin FY2023 to FY2024 descending using USD",
        "Show $AAPL or $MSFT net margin in FY2024 using USD",
        "Compare net margin for $AAPL and $IBM in FY2024 and run SQL using USD",
        "Show revenue for @ in FY2024 in USD",
        "Show ~ for $AAPL FY2024 in USD",
    ],
)
def test_question_does_not_drop_constraints(question):
    with pytest.raises(GraphError):
        interpret(question)


@pytest.mark.parametrize(
    "update",
    [
        {"tickers": "AAPL"},
        {"tickers": ["AAPL", "AAPL"]},
        {"tickers": ["BAD NAME"]},
        {"years": [True]},
        {"years": [2023, 2023]},
        {"years": [2022, 2024], "trend": True},
        {"metrics": []},
        {"metrics": ["revenue", "revenue"]},
        {"metrics": ["earnings"]},
        {
            "metrics": ["net_income", "revenue", "total_assets", "net_profit_margin"],
            "years": [2022, 2023, 2024],
            "trend": True,
        },
        {"trend": "yes"},
        {"currency": "usd"},
    ],
)
def test_builder_rejects_invalid_or_overwide_scopes(update):
    fields = {"tickers": ["AAPL"], "metrics": ["revenue"], "years": [2024]}
    with pytest.raises(GraphError):
        report(**(fields | update))


def test_report_version_and_input_restrictions():
    base = report(["AAPL"], [2023, 2024], ["net_income", "total_assets"]).to_dict()
    for update in (
        {"version": "fee-composition-v1"},
        {"coverage_policy": "partial"},
        {"output": "m1_2023"},
    ):
        with pytest.raises(GraphError):
            Composition.parse(base | update)
    nodes = base["nodes"]
    for extra in (
        Node("duplicate", "select", metric="net_income", year=2024),
        Node("test", "compare", ("m1_2024", "m1_2023"), operator="ge"),
    ):
        root = {**nodes[-1], "inputs": [*nodes[-1]["inputs"], extra.id]}
        with pytest.raises(GraphError):
            Composition.parse(base | {"nodes": [*nodes[:-1], extra.to_dict(), root]})
