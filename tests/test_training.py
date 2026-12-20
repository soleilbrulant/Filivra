"""Verified training corpus, one-decision environment and actual parameter updates."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from financial_evidence_engine.analyst import load_model
from financial_evidence_engine.benchmark import load_cases
from financial_evidence_engine.cli import main
from financial_evidence_engine.datasets import check_partitions, export_verified, load_partition
from financial_evidence_engine.environment import FinancialEnvironment
from financial_evidence_engine.evaluation import evaluate
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.store import connect, ingest
from financial_evidence_engine.training import Policy, TrainConfig, ablate, train

pytest_plugins = ["test_analysis"]


@pytest.fixture
def data(payloads, run, tmp_path):
    _, bundle, _ = run(payloads)
    db = tmp_path / "train.duckdb"
    with connect(db) as conn:
        ingest(conn, bundle)
    return db


def export(db, tmp_path):
    report = evaluate(db, tmp_path, load_model("scripted"), ids=["a-margin", "a-early", "a-advice"])
    output = tmp_path / "sft"
    manifest = export_verified(db, tmp_path / report["id"], output)
    assert manifest["partitions"]["train"]["count"] == 3
    return output


def test_replay_filter_and_canonical_supervision(data, tmp_path):
    report = evaluate(data, tmp_path, load_model("scripted"), ids=["a-margin", "a-advice"])
    directory = tmp_path / report["id"]
    path = directory / "traces.jsonl"
    original = path.read_text()
    path.write_text(original.replace("23.97%", "22.97%"))
    result = export_verified(data, directory, tmp_path / "out")
    assert result["excluded"] == {"a-margin": "unverified"}
    _, rows = load_partition(tmp_path / "out")
    assert len(rows) == 1 and rows[0]["id"] == "a-advice"
    assert json.loads(rows[0]["completion"])["operation"] == "abstain"
    with pytest.raises(AnalysisError, match="Empty"):
        load_partition(tmp_path / "out", "test")


def test_export_integrity_and_scope(data, tmp_path):
    root = export(data, tmp_path)
    _, examples = load_partition(root)
    assert all("391035000000" not in e["prompt"] + e["completion"] for e in examples)
    early = next(e for e in examples if e["id"] == "a-early")
    assert json.loads(early["completion"])["metric"] == "revenue"
    train_path = root / "train.jsonl"
    train_path.write_bytes(train_path.read_bytes() + b" ")
    with pytest.raises(AnalysisError, match="integrity"):
        load_partition(root)


@pytest.mark.parametrize("field", ["dataset_hash", "source_ids"])
def test_export_requires_the_original_benchmark_inputs(data, tmp_path, field):
    from financial_evidence_engine.traces import seal

    report = evaluate(data, tmp_path, load_model("scripted"), ids=["a-margin"])
    run = tmp_path / report["id"]
    report.pop("sha256")
    report[field] = [] if field == "source_ids" else "0" * 64
    (run / "report.json").write_text(json.dumps(seal(report)))
    with pytest.raises(AnalysisError, match="observations changed"):
        export_verified(data, run, tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    "key", ["issuers", "bundles", "fact_sources", "accessions", "prompt", "trace_sha256"]
)
def test_cross_split_leakage(key):
    row = {
        "id": "a",
        "split": "train",
        "issuers": ["a"],
        "bundles": ["b"],
        "fact_sources": ["c"],
        "accessions": ["d"],
        "prompt": "prompt",
        "trace_sha256": "x",
    }
    other = {
        "id": "b",
        "split": "test",
        "issuers": ["w"],
        "bundles": ["e"],
        "fact_sources": ["j"],
        "accessions": ["p"],
        "prompt": "different",
        "trace_sha256": "other",
    }
    check_partitions([row, other])
    other[key] = deepcopy(row[key])
    with pytest.raises(AnalysisError, match="leakage"):
        check_partitions([row, other])


def test_environment_guards_and_episode_cli(data, capsys):
    cases = load_cases(ids=["a-margin", "a-advice"])
    env = FinancialEnvironment(data, cases)
    with pytest.raises(AnalysisError):
        env.step("{}")
    action = cases[0].plan.to_dict()
    assert env.episode("a-margin", action)["verified"]
    assert env.episode("a-advice", action)["reward"] == "-1"
    assert env.episode("a-advice", "garbage")["reward"] == "-1"
    assert env.episode(
        "a-advice", {"operation": "abstain", "metric": "unsupported", "tickers": [], "years": []}
    )["verified"]
    with pytest.raises(AnalysisError):
        env.step("{}")
    assert (
        main(["episode", "--case", "a-margin", "--action", json.dumps(action), "--db", str(data)])
        == 0
    )
    assert json.loads(capsys.readouterr().out)["reward"] == "1"


def test_sft_and_rl_train_real_checkpoints(data, tmp_path):
    directory = export(data, tmp_path)
    initial = tmp_path / "start"
    report = train(data, directory, initial, TrainConfig("sft", steps=6))
    assert report["changed"] and report["history"][0]["loss"] > report["history"][-1]["loss"]
    policy = Policy.load(initial / "policy.json")
    assert policy.weights != Policy().weights
    assert load_model("policy", str(initial / "policy.json")).name == policy.name
    results = ablate(
        data,
        directory,
        tmp_path / "ablation",
        initial / "policy.json",
        seed=6,
        steps=2,
        group_size=10,
    )
    for method in ("grpo", "dr_grpo", "dapo"):
        assert results[method]["before"] == report["after"]
        assert results[method]["changed"]
        assert (tmp_path / "ablation" / method / "episodes.jsonl").stat().st_size > 0
    replica = train(
        data,
        directory,
        tmp_path / "replica",
        TrainConfig("grpo", seed=6, steps=2, group_size=10),
        initial / "policy.json",
    )
    assert replica["after"] == results["grpo"]["after"]
    with pytest.raises(FileExistsError):
        train(data, directory, initial, TrainConfig("sft"))


def test_policy_step_increases_probability_of_selected_label():
    model = Policy()
    tokens = ["report", "revenue"]
    text = "revenue for ACME in FY2024?"
    before = model.logps(text, tokens)
    model.update([(text, tokens, [-1.0, -1.0])], 0.1)
    after = model.logps(text, tokens)
    assert all(a > b for a, b in zip(after, before, strict=True))


@pytest.mark.parametrize(
    "option",
    [
        {"steps": 0},
        {"group_size": 1},
        {"iterations": 9},
        {"learning_rate": float("nan")},
        {"seed": -1},
    ],
)
def test_training_limits(option):
    with pytest.raises(AnalysisError):
        TrainConfig("grpo", **option)


def test_bad_policy(tmp_path: Path):
    path = tmp_path / "bad"
    path.write_text('{"weights":{}}')
    with pytest.raises(AnalysisError):
        Policy.load(path)


@pytest.mark.parametrize(
    "method,settings",
    [
        ("sft", {"beta": 0.1}),
        ("sft", {"clip_high": 0.25}),
        ("sft", {"soft_buffer": 1}),
        ("grpo", {"clip_low": float("nan")}),
        ("dr_grpo", {"soft_buffer": 1}),
        ("dapo", {"max_resamples": 22}),
    ],
)
def test_reject_invalid_or_inapplicable_optimizer_options(method, settings):
    with pytest.raises(AnalysisError):
        TrainConfig(method, **settings)


def test_episode_cli_applies_explicit_reward(data, capsys):
    action = load_cases(ids=["a-margin"])[0].plan.to_dict()
    args = ["episode", "--case", "a-margin", "--action", json.dumps(action), "--db", str(data)]
    assert main([*args, "--call-cost", "0.125"]) == 0
    episode = json.loads(capsys.readouterr().out)
    assert episode["reward"] == "0.875" and episode["verified"]
    assert main([*args, "--call-cost", "-1"]) == 1


def test_same_size_checkpoints_have_distinct_fingerprints(tmp_path):
    from financial_evidence_engine.transformer import model_identity

    path = tmp_path / "model.safetensors"
    path.write_bytes(b"test-one")
    before = model_identity(tmp_path)
    path.write_bytes(b"test-two")
    after = model_identity(tmp_path)
    assert before["model"] != after["model"] and before["weights"] != after["weights"]
    (tmp_path / "training.json").write_text("{}")
    assert after == model_identity(tmp_path)
    (tmp_path / "tokenizer.json").write_text("{}")
    assert after["model"] != model_identity(tmp_path)["model"]
    assert after["weights"] == model_identity(tmp_path)["weights"]


def test_local_transformer_rejects_changed_artifacts_before_loading(tmp_path):
    from financial_evidence_engine.traces import seal
    from financial_evidence_engine.transformer import checkpoint_limit, model_identity

    with pytest.raises(AnalysisError, match="--model PATH"):
        load_model("transformer")
    with pytest.raises(AnalysisError, match="local model directory"):
        load_model("transformer", str(tmp_path))
    (tmp_path / "model.safetensors").write_bytes(b"test")
    identity = model_identity(tmp_path)
    assert checkpoint_limit(tmp_path, identity) == 96
    report = tmp_path / "training.json"
    metadata = seal({"kind": "transformer_cpu", "after": identity, "max_length": 48})
    report.write_text(json.dumps(metadata))
    assert checkpoint_limit(tmp_path, identity) == 48
    report.write_text(json.dumps({**metadata, "max_length": 47}))
    with pytest.raises(AnalysisError, match="Inconsistent"):
        load_model("transformer", str(tmp_path))
    report.write_text(json.dumps(metadata))
    (tmp_path / "tokenizer.json").write_text("{}")
    with pytest.raises(AnalysisError, match="Inconsistent"):
        load_model("transformer", str(tmp_path))


def test_dashboard_transformer_must_be_pinned_by_server(data, tmp_path, monkeypatch):
    from financial_evidence_engine.workspace import Workspace

    request = {
        "question": "What was Apple's net profit margin in FY2024?",
        "as_of": "2025-06-01T00:00:00Z",
        "observed_only": False,
        "provider": "transformer",
        "model": "",
    }
    workspace = Workspace(data, tmp_path / "ui")
    assert not workspace.dispatch("catalog", {})["providers"]["transformer"]["enabled"]
    with pytest.raises(AnalysisError, match="not configured"):
        workspace.dispatch("ask", request)
    paths = []

    def test_loader(path):
        paths.append(path)
        return load_model("scripted")

    monkeypatch.setattr("financial_evidence_engine.transformer.Transformer", test_loader)
    checkpoint = tmp_path / "private"
    workspace = Workspace(data, tmp_path / "ui", transformer=checkpoint)
    provider = workspace.dispatch("catalog", {})["providers"]["transformer"]
    assert provider["enabled"] and str(checkpoint) not in json.dumps(provider)
    with pytest.raises(AnalysisError, match="fixed by the server"):
        workspace.dispatch("ask", {**request, "model": "../other"})
    trace = workspace.dispatch("ask", request)
    assert paths == [checkpoint]
    assert trace["provider"] == provider["model"]
    assert trace["final"]["citations"][0]["value"] == "23.97"


def test_policy_checkpoint_to_dashboard_and_replay(data, tmp_path):
    from financial_evidence_engine.workspace import Workspace

    directory = export(data, tmp_path)
    fit = tmp_path / "trained"
    train(data, directory, fit, TrainConfig("sft", steps=10))
    path = fit / "policy.json"
    workspace = Workspace(data, tmp_path / "ui", policy=path)
    provider = workspace.dispatch("catalog", {})["providers"]["policy"]
    assert provider["enabled"] and provider["model"] == Policy.load(path).name
    assert str(path) not in json.dumps(provider)
    request = {
        "question": "What was Apple's net profit margin in FY2024?",
        "as_of": "2025-06-01T00:00:00Z",
        "observed_only": False,
        "provider": "policy",
        "model": "",
    }
    with pytest.raises(AnalysisError, match="fixed by the server"):
        workspace.dispatch("ask", {**request, "model": "../policy.json"})
    trace = workspace.dispatch("ask", request)
    assert trace["kind"] == "cpu_policy" and trace["final"]["status"] == "success"
    assert trace["final"]["citations"][0]["value"] == "23.97"
    assert workspace.trajectory(trace["run_id"], "", True)["replay"]["answer_replay"] == "pass"
    experiment = workspace.benchmark("annual-v1", "train", "policy", "", "0")
    assert experiment["provider"] == provider["model"]
    assert experiment["summary"]["cases"] == 11


def test_sft_can_exclude_host_substitutions_without_relabeling(data, tmp_path):
    class AlwaysMargin:
        name = "always-margin"

        def respond(self, messages, tools):
            plan = load_cases(ids=["a-margin"])[0].plan
            return plan.response(messages[0]["content"], messages[1]["content"])

    report = evaluate(data, tmp_path, AlwaysMargin(), ids=["a-margin", "a-advice"])
    run = tmp_path / report["id"]
    out = tmp_path / "strict"
    assert (
        main(["export-sft", str(run), "--db", str(data), "--output", str(out), "--exclude-guarded"])
        == 0
    )
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["excluded"] == {"a-advice": "guarded_or_unattributed"}
    assert [r["id"] for r in load_partition(out)[1]] == ["a-margin"]
    direct = evaluate(data, tmp_path, load_model("abstain"), ids=["a-advice"])
    export_verified(data, tmp_path / direct["id"], tmp_path / "direct", exclude_guarded=True)
    assert load_partition(tmp_path / "direct")[1][0]["scope_guard"] is False
