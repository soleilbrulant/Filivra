"""Fingerprint boundaries for installed and checkout-based experiments."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from financial_evidence_engine import evaluation
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.planning import ScriptedModel
from financial_evidence_engine.store import connect
from financial_evidence_engine.traces import seal


def sources():
    return {
        file.name: hashlib.sha256(file.read_bytes()).hexdigest()
        for file in Path(evaluation.__file__).parent.glob("*.py")
        if file.is_file()
    }


def reference(data):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def test_python_fingerprint_excludes_cwd_and_swift(tmp_path, monkeypatch):
    policy = "fee-package-python-v2"
    expected = {
        "code_hash": reference({"policy": policy, "sources": sources()}),
        "code_hash_policy": policy,
    }
    assert evaluation.code_identity() == expected
    monkeypatch.chdir(tmp_path)
    assert evaluation.code_identity() == expected
    native = tmp_path / "native"
    native.mkdir()
    (native / "Planner.swift").write_text("// unrelated native code")
    assert evaluation.code_identity() == expected


def test_python_fingerprint_tracks_resource_bytes_and_names(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluation, "files", lambda name: tmp_path)
    with pytest.raises(AnalysisError, match="sources missing"):
        evaluation.code_fingerprint()
    for name in ("__init__.py", "evaluation.py", "analysis.py"):
        (tmp_path / name).write_bytes(b"# one\n")
    first = evaluation.code_fingerprint()
    (tmp_path / "analysis.py").write_bytes(b"# two\n")
    altered = evaluation.code_fingerprint()
    assert first != altered
    (tmp_path / "analysis.py").rename(tmp_path / "other.py")
    assert evaluation.code_fingerprint() not in {first, altered}


def test_legacy_report_comparison_keeps_hash_policy_explicit(tmp_path):
    database = tmp_path / "empty.duckdb"
    with connect(database):
        pass
    run = evaluation.evaluate(database, tmp_path, ScriptedModel(), ids=["a-advice"])
    current = evaluation.load_report(tmp_path / run["id"])
    assert evaluation.code_identity().items() <= current.items()
    # Simulate the old report schema with the v1 hash from a directory without Swift.
    payload = {k: v for k, v in current.items() if k not in {"sha256", "code_hash_policy"}}
    payload["code_hash"] = reference(sources())
    file = tmp_path / "legacy.json"
    file.write_text(json.dumps(seal(payload)))
    legacy = evaluation.load_report(file)
    assert evaluation.compare_reports(legacy, legacy)["changed_settings"] == []
    results = evaluation.compare_reports(legacy, current)
    assert results["code_hash_policies"] == {
        "before": "legacy-cwd-v1",
        "after": "fee-package-python-v2",
    }
    assert set(results["changed_settings"]) == {"code_hash", "code_hash_policy"}
    assert legacy == json.loads(file.read_bytes())
    file.write_text(json.dumps(seal({**payload, "code_hash_policy": "unknown"})))
    with pytest.raises(AnalysisError, match="fingerprint policy"):
        evaluation.load_report(file)


def test_check_fingerprints_script_handles_symlinked_tmpdir(tmp_path):
    real_tmp = tmp_path / "real-tmp"
    real_tmp.mkdir()
    link_tmp = tmp_path / "link-tmp"
    link_tmp.symlink_to(real_tmp)
    script = Path(__file__).resolve().parents[1] / "experiments" / "check_fingerprints.py"
    output = subprocess.check_output(
        [sys.executable, "-IB", str(script)],
        env={**os.environ, "TMPDIR": str(link_tmp)},
        timeout=60,
    )
    result = json.loads(output)
    assert result["matching_runs"] == 6
    assert result["source_change_detected"] is True
    assert result["code_hash"] == evaluation.code_identity()["code_hash"]
    assert result["code_hash_policy"] == evaluation.code_identity()["code_hash_policy"]
