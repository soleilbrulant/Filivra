"""Guard the independent release scorer using previously shipped controls."""

import json
from zipfile import ZipFile

import pytest

from experiments.evaluate_release import (
    ISSUERS,
    ROOT,
    SOURCE,
    aligned,
    correct,
    inputs,
    paired_planners,
)


def test_ranking_requires_signed_points_and_full_universe():
    case = {
        "kind": "rank",
        "years": [2023, 2024],
        "metrics": ["net_profit_margin"],
        "tickers": ISSUERS,
        "direction": "desc",
        "order": ["GOOGL", "MSFT", "AAPL"],
    }
    _, anchors = inputs()
    with ZipFile(SOURCE) as z:
        record = json.loads(z.read("execution.json"))
    plan, proof, final = record["validated_plan"], record["proof"], record["trajectory"]["final"]
    assert aligned(case, plan)
    assert not aligned({**case, "tickers": ISSUERS[:-1]}, plan)
    assert not aligned({**case, "direction": "asc"}, plan)
    assert correct(case, proof, final, anchors)
    proof["nodes"]["change"]["type"]["unit"] = "percent"
    assert not correct(case, proof, final, anchors)
    proof["nodes"]["change"]["type"]["unit"] = "pp"
    # Even the right winner cannot excuse a wrong intermediate for another issuer.
    proof["nodes"]["change"]["rows"]["AAPL"]["value"] = "0"
    assert not correct(case, proof, final, anchors)
    next(n for n in plan["nodes"] if n["id"] == "change")["op"] = "relative_growth"
    assert not aligned(case, plan)


def test_screen_requires_thresholds_even_if_membership_would_match():
    case = {
        "kind": "filter",
        "years": [2024],
        "metrics": ["revenue_growth", "net_profit_margin"],
        "tickers": ISSUERS,
        "minimum_percent": ["10", "30"],
    }
    plan = json.loads((ROOT.parent / "composition-v1/growth-and-margin.json").read_bytes())
    assert aligned(case, plan)
    assert not aligned({**case, "minimum_percent": ["10", "30.01"]}, plan)
    next(n for n in plan["nodes"] if n["id"] == "fast")["operator"] = "gt"
    assert not aligned(case, plan)


def test_published_pairs_use_only_frozen_scores(monkeypatch):
    def forbidden(*args):
        pytest.fail("Public score check tried to open a private decision file")

    monkeypatch.setattr("experiments.evaluate_release.read_records", forbidden)
    result = paired_planners(published_scores=True)
    assert result["verified_pairs"] == {
        "both": 0,
        "scripted_only": 20,
        "frozen_only": 0,
        "neither": 0,
    }


@pytest.mark.skipif(
    not (ROOT.parent / "portable-v1/planning/decisions.jsonl").is_file(),
    reason="Private planner traces",
)
def test_archived_pairs_match_recorded_conditions():
    assert paired_planners() == paired_planners(published_scores=True)
