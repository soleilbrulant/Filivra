"""Numerical checks of loss scaling, clipping direction and the full policy derivative."""

import math

import pytest

from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.optimization import METHODS, Objective, group_loss


def test_advantages_and_dynamic_sampling():
    assert Objective("grpo", 4).advantages([1, 5]) == [-1, 1]
    assert Objective("dr_grpo", 4).advantages([1, 5]) == [-2, 2]
    assert Objective("grpo", 4).advantages([1, 1]) == [0, 0]
    assert Objective("dapo", 4).informative([1, 0])
    assert not Objective("dapo", 4).informative([1, 1])
    assert Objective("grpo", 4).informative([1, 1])


@pytest.mark.parametrize("method,expected", [("grpo", 0), ("dr_grpo", 1 / 8), ("dapo", 1 / 3)])
def test_length_normalization(method, expected):
    batch = [[-1], [-1, -1]]
    loss = group_loss(Objective(method, 4), [1, -1], batch, batch)
    assert loss.value == pytest.approx(expected)
    assert loss.tokens == 3 and loss.clipped == 0


def test_asymmetric_clip_and_negative_advantages():
    old = [[-1], [-1]]
    current = [[-1 + math.log(1.25)], [-1 + math.log(0.7)]]
    grpo = group_loss(Objective("grpo", 1), [1, -1], current, old)
    assert grpo.gradients == [[0], [0]] and grpo.clipped == 2
    dapo = group_loss(Objective("dapo", 1), [1, -1], current, old)
    assert dapo.gradients[0][0] == pytest.approx(-1.25 / 2)
    assert dapo.gradients[1] == [0] and dapo.clipped == 1
    other = group_loss(Objective("grpo", 1), [-1, 1], current, old)
    assert other.clipped == 0


def test_soft_overlong():
    cfg = Objective("dapo", 8, soft_buffer=2)
    assert [cfg.adjusted(1, n) for n in (1, 6, 7, 8, 10)] == [1, 1, 0.5, 0, 0]


@pytest.mark.parametrize("method", METHODS)
def test_finite_difference_including_reference_kl(method):
    cfg = Objective(method, 4, beta=0.15)
    old = [[-1, -0.5], [-0.35]]
    new = [[-1.1, -0.4], [-0.8]]
    ref = [[-1.25, -0.65], [-0.55]]

    def loss():
        return group_loss(cfg, [0.7, -0.7], new, old, ref)

    grads = loss().gradients
    for row, values in enumerate(new):
        for col in range(len(values)):
            h = 1e-6
            values[col] += h
            plus = loss().value
            values[col] -= 2 * h
            minus = loss().value
            values[col] += h
            assert grads[row][col] == pytest.approx((plus - minus) / (2 * h), abs=1e-7)


@pytest.mark.parametrize("values", [[[]], [[1], [-1]], [[float("nan")], [-1]], [[-1], [-1, -1]]])
def test_invalid_probabilities_or_lengths(values):
    with pytest.raises(AnalysisError):
        group_loss(Objective("grpo", 1), [1, -1], values, values)
