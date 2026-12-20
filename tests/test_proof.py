"""Replay must authenticate each dependency against the stored source observations."""

import json
from copy import deepcopy

import pytest

from financial_evidence_engine.cli import main
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.proof import analysis_export, replay_export
from financial_evidence_engine.store import connect, ingest
from financial_evidence_engine.traces import canonical, seal

pytest_plugins = ["test_analysis"]
REQUEST = {
    "tickers": ["AAPL"],
    "years": [2024, 2023],
    "metrics": ["revenue_growth", "net_profit_margin", "total_assets"],
    "as_of": "2025-01-01T00:00:00Z",
    "observed_only": False,
}


@pytest.fixture
def panel_db(tmp_path, payloads, run):
    _, source, _ = run(payloads)
    path = tmp_path / "proof.duckdb"
    with connect(path) as db:
        ingest(db, source)
    return path, source


def test_graph_edges_and_decimal_steps(panel_db, tmp_path, capsys):
    path, _ = panel_db
    output = tmp_path / "proof.json"
    with connect(path, read_only=True) as db:
        packet = analysis_export(db, **REQUEST)
        assert packet == analysis_export(db, **REQUEST)
        assert len(packet["claims"]) == 3 and packet["missing"][0]["fiscal_year"] == 2023
        growth, margin, assets = packet["claims"]
        for claim in packet["claims"]:
            nodes = claim["nodes"]
            seen = set()

            def follow(key, nodes=nodes, seen=seen):
                if key not in seen:
                    seen.add(key)
                    for dep in nodes[key]["inputs"]:
                        follow(dep)

            follow(claim["root"])
            assert seen == set(nodes)
            assert nodes["claim"]["data"]["value"] == claim["measurement"]["result"]["value"]
            assert len(nodes["eligibility"]["data"]["bundle_id"]) == 64
            assert all(
                v["status"] == "pass" for v in nodes["verification"]["data"]["checks"].values()
            )
            assert nodes["filing"]["data"]["accession"] == claim["measurement"]["accession"]
        assert growth["nodes"]["change"]["data"]["value"] == "7750000000"
        assert growth["nodes"]["ratio"]["inputs"] == ["change", "previous_revenue"]
        assert margin["nodes"]["percentage"]["data"]["value"].startswith("23.971255")
        assert margin["nodes"]["ratio"]["inputs"] == ["net_income", "revenue"]
        assert "ratio" not in assets["nodes"]
        assert assets["nodes"]["total_assets"]["data"]["references"][0]["json_pointer"].endswith(
            "/0"
        )
    args = ["--db", str(path)]
    assert (
        main(
            [
                "export-analysis",
                "aapl",
                "--years",
                "2024",
                "2023",
                "--as-of",
                REQUEST["as_of"],
                "--metrics",
                "revenue-growth",
                "net-profit-margin",
                "total-assets",
                "--output",
                str(output),
                *args,
            ]
        )
        == 0
    )
    assert output.read_bytes() == canonical(packet) + b"\n"
    capsys.readouterr()
    assert main(["verify-export", str(output), *args]) == 0
    assert json.loads(capsys.readouterr().out)["replay"] == "pass"


def test_reject_resealed_fabricated_graph_and_changed_source(panel_db, tmp_path):
    path, source = panel_db
    output = tmp_path / "tamper.json"
    with connect(path, read_only=True) as db:
        original = analysis_export(db, **REQUEST)
        for edit in ("operand", "edge", "clock", "source", "missing", "claim", "verification"):
            packet = deepcopy(original)
            packet.pop("sha256")
            graph = packet["claims"][0]["nodes"]
            if edit == "operand":
                graph["change"]["data"]["value"] = "1"
            elif edit == "edge":
                graph["ratio"]["inputs"] = ["revenue", "previous_revenue"]
            elif edit == "clock":
                packet["request"]["observed_only"] = True
            elif edit == "source":
                graph["source-0"]["data"]["sha256"] = "0" * 64
            elif edit == "missing":
                packet["missing"] = []
            elif edit == "claim":
                packet["claims"][0]["measurement"]["result"]["value"] = "99"
            else:
                graph["verification"]["data"]["checks"] = {}
            output.write_bytes(canonical(seal(packet)))
            with pytest.raises(AnalysisError, match="diverges|No eligible"):
                replay_export(db, output)
        output.write_bytes(canonical({**original, "sha256": "a" * 64}))
        with pytest.raises(AnalysisError, match="checksum"):
            replay_export(db, output)
        output.write_bytes(canonical(original))
        next((source / "raw").glob("*.json")).write_bytes(b"{}")
        with pytest.raises(AnalysisError, match="hash mismatch"):
            replay_export(db, output)


@pytest.mark.parametrize(
    "field,value",
    [
        ("years", [True]),
        ("years", [2024] * 11),
        ("metrics", ["sql"]),
        ("tickers", ["AAPL", "AAPL"]),
        ("observed_only", 1),
        ("as_of", "2025-01-01"),
    ],
)
def test_invalid_export_requests(field, value):
    with pytest.raises(AnalysisError):
        analysis_export(None, **{**REQUEST, field: value})
