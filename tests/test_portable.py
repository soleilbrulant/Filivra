"""Offline adversarial tests. The HTTP fixtures are simulated, never live acceptance."""

import io
import json
import stat
import zipfile
from hashlib import sha256

import pytest

from financial_evidence_engine.analyst import ScriptedModel
from financial_evidence_engine.cli import main
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.execution import execute
from financial_evidence_engine.planning import AbstainModel, Plan, parse_proposal
from financial_evidence_engine.portable import (
    export_execution,
    reproduce,
    rerun,
    revalidate,
)
from financial_evidence_engine.store import connect, ingest
from financial_evidence_engine.traces import canonical, replay_record, seal

pytest_plugins = ["test_analysis"]
WHEN = "2024-11-02T04:00:00Z"
Q = "What was Apple's FY2024 net profit margin?"
PLAN = Plan("report", "net_profit_margin", ("AAPL",), (2024,))
FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"


@pytest.fixture
def db(tmp_path, payloads, run):
    path = tmp_path / "source.duckdb"
    with connect(path) as db:
        ingest(db, run(payloads)[1])
    return path


@pytest.fixture
def artifact(db, tmp_path):
    path = tmp_path / "answer.zip"
    record = execute(db, Q, as_of=WHEN, output=path)
    return record, path


def unpack(path):
    with zipfile.ZipFile(path) as z:
        return {name: z.read(name) for name in z.namelist()}


def pack(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return out.getvalue()


def reseal(packet):
    return seal({k: v for k, v in packet.items() if k != "sha256"})


def test_standalone_roundtrip(artifact, db, tmp_path, monkeypatch):
    record, path = artifact
    assert record["trajectory"]["final"]["answer"] == "AAPL FY2024: 23.97%."
    assert record["validated_plan"] == PLAN.to_dict()
    assert record["verification"]["temporal"] == "pass"
    assert record["proof"]["claims"][0]["nodes"]["ratio"]["inputs"] == ["net_income", "revenue"]
    assert record["attribution"]["outcome"] == "scripted_success"
    assert str(tmp_path).encode() not in b"".join(unpack(path).values())
    assert revalidate(path, db)["status"] == "unchanged"
    copy = tmp_path / "second.zip"
    digest = export_execution(db, record, copy)
    assert copy.read_bytes() == path.read_bytes()
    with pytest.raises(FileExistsError):
        export_execution(db, record, copy)
    with pytest.raises(AnalysisError, match="expected SHA"):
        reproduce(path, expected_sha256="0" * 64)
    db.rename(tmp_path / "relocated.duckdb")
    monkeypatch.setattr(ScriptedModel, "respond", lambda *_: pytest.fail("unexpected model"))
    monkeypatch.setattr("socket.create_connection", lambda *_: pytest.fail("unexpected network"))
    assert reproduce(copy.read_bytes(), expected_sha256=digest) == record


def test_reference_plan_and_fresh_decision(db, tmp_path):
    path = tmp_path / "structured.zip"
    record = execute(db, PLAN, as_of=WHEN, output=path)
    assert record["request"]["original"] == PLAN.to_dict()
    assert record["attribution"]["outcome"] == "reference_success"
    assert reproduce(path) == record
    fresh = tmp_path / "separate.zip"
    new = rerun(path, model=AbstainModel(), output=fresh)
    assert new["trajectory"]["rerun_of"] == record["sha256"]
    assert new["trajectory"]["run_id"] != record["trajectory"]["run_id"]
    assert new["attribution"]["outcome"] == "incorrect_abstention"
    assert new["proof"] is None and new["validated_plan"] is None
    assert reproduce(fresh) == new
    assert revalidate(fresh, db)["status"] == "no_validated_plan"
    with pytest.raises(AnalysisError):
        execute(db, Plan("report", "forecast", ("AAPL",), (2024,)), as_of=WHEN)


@pytest.mark.parametrize(
    "question,cutoff,observed,reason",
    [
        (Q, "2024-11-02T03:59:59Z", False, "filing_after_cutoff"),
        (Q, WHEN, True, "capture_after_cutoff"),
        ("$MSFT revenue FY2024", WHEN, False, None),
        ("$AAPL revenue FY2000", WHEN, False, None),
        ("What will Apple's FY2024 share price be?", WHEN, False, None),
    ],
)
def test_failed_or_excluded_observations(db, tmp_path, question, cutoff, observed, reason):
    path = tmp_path / "failed.zip"
    r = execute(db, question, as_of=cutoff, observed_only=observed, output=path)
    assert r["proof"] is None and not r["trajectory"]["final"]["citations"]
    assert r["attribution"]["outcome"] == "safe_rejection"
    if reason:
        assert r["observations"][0]["exclusions"] == [reason]
    else:
        assert not r["observations"]
    assert reproduce(path) == r


def test_cik_and_exact_growth(db, tmp_path):
    path = tmp_path / "growth.zip"
    r = execute(db, "CIK 320193 revenue growth FY2024", as_of=WHEN, output=path)
    assert r["request"]["issuers"][0]["ciks"] == ["0000320193"]
    assert r["attribution"]["host_interventions"] == ["issuer_resolution"]
    assert r["proof"]["claims"][0]["nodes"]["change"]["data"]["value"] == "7750000000"
    assert reproduce(path) == r


def test_current_store_can_drift_without_altering_history(artifact, db, run, payloads, tmp_path):
    original, path = artifact
    # A differently scoped capture with identical source bytes is a compatible observation.
    second = run(payloads, metrics=["net_profit_margin"])[1]
    with connect(db) as c:
        ingest(c, second)
    report = revalidate(path, db)
    assert report["status"] == "evidence_changed" and len(report["added"]) == 1
    assert report["original"] == report["current"]
    with pytest.raises(AnalysisError, match="diverged"):
        replay_record(original["trajectory"], db)
    with pytest.raises(AnalysisError, match="diverged"):
        export_execution(db, original, tmp_path / "late.zip")
    new = tmp_path / "same.zip"
    execute(db, Q, as_of=WHEN, output=new)
    files = unpack(new)
    assert len([f for f in files if f.startswith("objects/")]) == 3
    assert len(reproduce(new)["observations"]) == 2
    payloads[FACTS]["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"][0]["val"] += 1
    with connect(db) as c:
        ingest(c, run(payloads)[1])
    assert revalidate(path, db)["status"] == "conflict"
    with pytest.raises(AnalysisError, match="diverged"):
        replay_record(original["trajectory"], db)
    assert reproduce(path) == original
    failure = tmp_path / "conflict.zip"
    r = execute(db, Q, as_of=WHEN, output=failure)
    assert r["attribution"]["outcome"] == "execution_failure"
    assert r["verification"]["answer_replay"] == "failed_run"
    assert r["trajectory"]["events"][2]["result"]["error"]["category"] == "conflicting"
    assert reproduce(failure) == r


@pytest.mark.parametrize(
    "change",
    [
        "amount",
        "edge",
        "cutoff",
        "observation",
        "issuer",
        "check",
        "schema",
        "engine",
        "plan",
        "question",
        "claim",
        "policy",
        "guard",
    ],
)
def test_semantic_replay_after_resealing(artifact, change):
    r, path = artifact
    files = unpack(path)
    nodes = r["proof"]["claims"][0]["nodes"]
    trace = r["trajectory"]
    if change == "amount":
        nodes["net_income"]["data"]["value"] = "1"
    elif change == "edge":
        nodes["ratio"]["inputs"] = ["revenue", "invented"]
    elif change == "cutoff":
        trace["as_of"] = r["request"]["as_of"] = "2024-11-02T03:59:59Z"
    elif change == "observation":
        r["observations"][0]["exclusions"] = ["filing_after_cutoff"]
    elif change == "issuer":
        r["request"]["issuers"][0]["ciks"] = ["0000000001"]
    elif change == "check":
        nodes["verification"]["data"]["checks"]["pipeline_agreement"]["status"] = "fail"
    elif change == "schema":
        r["format"] = "fee-execution-v9"
    elif change == "engine":
        r["engine"] = "unknown"
    elif change == "plan":
        trace["events"][0]["response"]["proposal"]["tickers"] = ["MSFT"]
    elif change == "question":
        trace["question"] = "What was Microsoft's FY2024 revenue?"
    elif change == "claim":
        trace["events"][2]["result"]["data"]["result"]["value"] = "99"
    elif change == "policy":
        r["request"]["filing_policy"] = "latest"
    elif change == "guard":
        trace["events"][0]["review"]["semantic_scope"] = "rejected"
    r["trajectory"] = reseal(trace)
    r["proof"] = reseal(r["proof"])
    files["execution.json"] = canonical(reseal(r))
    with pytest.raises(AnalysisError):
        reproduce(pack(files))


@pytest.mark.parametrize(
    "attack",
    [
        "missing",
        "mutated",
        "result",
        "digest",
        "unused",
        "truncated",
        "symlink",
        "traversal",
        "absolute",
        "backslash",
        "duplicate",
        "json",
    ],
)
def test_archive_boundary(artifact, attack):
    _, path = artifact
    files = unpack(path)
    source = next(n for n in files if n.startswith("objects/"))
    if attack == "missing":
        del files[source]
    elif attack == "mutated":
        files[source] += b" "
    elif attack == "result":
        files[next(n for n in files if n.endswith("result.json"))] += b" "
    elif attack == "digest":
        files["execution.json"] = files["execution.json"].replace(b"scripted_success", b"forged")
    elif attack == "json":
        files["execution.json"] = b'{"format":"bad",' + files["execution.json"][1:]
    elif attack == "unused":
        files["objects/" + sha256(b"{}").hexdigest() + ".json"] = b"{}"
    elif attack == "symlink":
        info = zipfile.ZipInfo(source)
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        files[info] = files.pop(source)
    elif attack in ("traversal", "absolute", "backslash"):
        files[{"traversal": "../write", "absolute": "/bad", "backslash": "..\\write"}[attack]] = (
            b"{}"
        )
    if attack == "duplicate":
        files[zipfile.ZipInfo(source)] = files[source]
        with pytest.warns(UserWarning):
            raw = pack(files)
    else:
        raw = pack(files)
    with pytest.raises(AnalysisError):
        reproduce(raw[:-1] if attack == "truncated" else raw)


def test_provider_attribution_before_transformation(db, tmp_path):
    class Provider:
        name = "structured-test"
        kind = "fixture"
        proposal = {
            "operation": "report",
            "metric": "net_profit_margin",
            "years": [2024],
            "tickers": ["MSFT"],
        }

        def respond(self, messages, tools):
            return parse_proposal(canonical(self.proposal)).response(
                messages[0]["content"], messages[1]["content"]
            )

    model = Provider()
    path = tmp_path / "wrong.zip"
    r = execute(db, Q, as_of=WHEN, model=model, output=path)
    event = r["trajectory"]["events"][0]
    assert event["response"]["proposal"] == model.proposal
    assert not event["response"]["tool_calls"] and event["response"]["scope_guard"]
    assert event["review"]["entity_match"] is False
    assert r["attribution"]["outcome"] == "invalid_plan"
    assert reproduce(path) == r
    model.proposal.update(years=["bad"], private="never-write-this")
    path = tmp_path / "invalid.zip"
    r = execute(db, Q, as_of=WHEN, model=model, output=path)
    failure = r["trajectory"]["events"][0]
    assert failure["review"]["schema"] == "invalid"
    assert failure["review"]["retained_fields"]["tickers"] == ["MSFT"]
    assert b"never-write-this" not in canonical(r)
    assert reproduce(path) == r


def test_cli_transfer(db, tmp_path, capsys):
    dest = str(tmp_path / "test.zip")
    assert main(["execute", Q, "--db", str(db), "--as-of", WHEN, "--output", dest]) == 0
    result = json.loads(capsys.readouterr().out)
    assert main(["reproduce", dest, "--sha256", result["archive_sha256"], "--full"]) == 0
    assert json.loads(capsys.readouterr().out)["sha256"] == result["sha256"]
    assert main(["revalidate", dest, "--db", str(db)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "unchanged"
    assert main(["rerun", dest, "--provider", "scripted", "--output", dest + ".second"]) == 0
    assert json.loads(capsys.readouterr().out)["rerun_of"] == result["sha256"]


def test_policy_action_is_distinct_from_copied_entities(db, tmp_path, monkeypatch):
    from financial_evidence_engine.training import Policy

    model = Policy()
    monkeypatch.setattr(model, "decide", lambda text: ["report", "net_profit_margin"])
    path = tmp_path / "action.zip"
    record = execute(db, Q, as_of=WHEN, model=model, output=path)
    event = record["trajectory"]["events"][0]
    assert event["response"]["proposal"] == {"action": ["report", "net_profit_margin"]}
    assert event["review"]["parsed_plan"] == PLAN.to_dict()
    assert record["attribution"]["outcome"] == "host_assisted_success"
    assert "host_supplied_entities_and_periods" in record["attribution"]["host_interventions"]
    assert reproduce(path) == record


def test_bounded_archive_and_nested_raw_path(artifact, monkeypatch):
    import financial_evidence_engine.portable as portable

    record, path = artifact
    with monkeypatch.context() as scoped:
        scoped.setattr(portable, "MAX_LOGICAL", 100)
        with pytest.raises(AnalysisError, match="limits"):
            reproduce(path)
    with monkeypatch.context() as scoped:
        scoped.setattr(portable, "MAX_MEMBERS", 1)
        with pytest.raises(AnalysisError, match="oversized"):
            reproduce(path)
    files = unpack(path)
    observation = record["observations"][0]
    old = observation["bundle_id"]
    manifest = json.loads(files.pop(f"bundles/{old}/manifest.json"))
    manifest["sources"][0]["raw_path"] = "../../outside"
    new = sha256(canonical(manifest)).hexdigest()
    files[f"bundles/{new}/manifest.json"] = canonical(manifest)
    files[f"bundles/{new}/result.json"] = files.pop(f"bundles/{old}/result.json")
    observation["bundle_id"] = new
    files["execution.json"] = canonical(reseal(record))
    with pytest.raises(AnalysisError, match="source path"):
        reproduce(pack(files))


def test_resealed_forged_operand_in_original_bundle(artifact):
    record, path = artifact
    files = unpack(path)
    observation = record["observations"][0]
    name = "bundles/" + observation["bundle_id"] + "/result.json"
    result = json.loads(files[name])
    result["facts"]["net_income"]["value"] = "1"
    files[name] = canonical(result)
    observation["result_sha256"] = sha256(files[name]).hexdigest()
    files["execution.json"] = canonical(reseal(record))
    with pytest.raises(AnalysisError, match="Recomputed result"):
        reproduce(pack(files))


def test_current_store_incompatible_or_changed(artifact, payloads, run, tmp_path):
    _, path = artifact
    p = tmp_path / "revised.duckdb"
    with connect(p) as c:
        pass
    assert revalidate(path, p)["status"] == "unavailable"
    gaap = payloads[FACTS]["facts"]["us-gaap"]
    gaap["NetIncomeLoss"]["units"]["USD"][0]["val"] += 1
    with connect(p) as c:
        ingest(c, run(payloads)[1])
    changed = revalidate(path, p)
    assert changed["status"] == "changed" and changed["current"] != changed["original"]
    for concept in gaap.values():
        concept["units"]["EUR"] = concept["units"].pop("USD")
    new = tmp_path / "currency.duckdb"
    with connect(new) as c:
        ingest(c, run(payloads, currency="EUR")[1])
    assert revalidate(path, new)["status"] == "unit_conflict"


def test_pinned_question_refuses_later_excluded_observation(db, run, payloads, tmp_path):
    from financial_evidence_engine.workspace import Workspace

    workspace = Workspace(db, tmp_path / "workspace")
    try:
        trace = workspace.ask(Q, WHEN, True, "scripted", "")
        frozen = workspace.portable(trace["run_id"])
        assert reproduce(frozen)["trajectory"] == trace
        with connect(db) as c:
            ingest(c, run(payloads, metrics=["revenue"])[1])
        # Ordinary tool replay would still abstain. A delayed export must detect the change.
        assert replay_record(trace, db)["answer_replay"] == "pass"
        with pytest.raises(AnalysisError, match="Evidence set changed"):
            workspace.portable(trace["run_id"])
    finally:
        workspace.close()


def test_zero_denominator_and_missing_operands_are_never_results(payloads, run, tmp_path):
    from financial_evidence_engine.analysis import CONCEPTS

    gaap = payloads[FACTS]["facts"]["us-gaap"]
    gaap[CONCEPTS["revenue"][0]]["units"]["USD"][0]["val"] = 0
    for i, metrics in enumerate((["revenue"], ["revenue", "net_income"])):
        store = tmp_path / f"store-{i}.duckdb"
        with connect(store) as c:
            ingest(c, run(payloads, metrics=metrics)[1])
        path = tmp_path / f"rejected-{i}.zip"
        record = execute(store, Q, as_of=WHEN, output=path)
        assert record["attribution"]["outcome"] == "safe_rejection"
        assert record["observations"][0]["exclusions"] == (
            ["missing_operands"] if not i else ["undefined_calculation"]
        )
        assert record["proof"] is None
        assert reproduce(path) == record


def test_prompt_assistance_and_unassisted_attribution(db):
    """Simulated local HTTP adapter, no claim about real model accuracy."""
    import httpx

    from financial_evidence_engine.analyst import run_agent
    from financial_evidence_engine.execution import execution_record
    from financial_evidence_engine.providers import HTTPModel

    def handler(request):
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(PLAN.to_dict()),
                            "reasoning": "private-note",
                        },
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    model = HTTPModel(
        "local", "test", "http://127.0.0.1/chat", transport=httpx.MockTransport(handler)
    )
    _, trace = run_agent(Q, db, as_of=WHEN, model=model)
    with connect(db, read_only=True) as conn:
        direct = execution_record(conn, trace)
    interactive = execute(db, Q, as_of=WHEN, model=model)
    assert direct["attribution"]["outcome"] == "unassisted_model_success"
    assert interactive["attribution"]["outcome"] == "host_assisted_success"
    assert interactive["attribution"]["host_interventions"] == ["issuer_scope_in_prompt"]
    assert direct["proof"] == interactive["proof"]
    assert b"private-note" not in canonical([direct, interactive])


def test_forged_unsupported_request_cannot_be_replayed_as_completed(artifact):
    record, path = artifact
    files = unpack(path)
    trace = record["trajectory"]
    trace["question"] = "Forecast Apple FY2024 net profit margin"
    record["request"]["original"] = trace["question"]
    record["request"]["resolved_question"] = trace["question"]
    record["trajectory"] = reseal(trace)
    files["execution.json"] = canonical(reseal(record))
    with pytest.raises(AnalysisError):
        reproduce(pack(files))
