"""Group-relative objectives and exact derivatives with respect to chosen log probabilities."""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import fmean, pstdev

from financial_evidence_engine.evidence import AnalysisError

METHODS = ("grpo", "dr_grpo", "dapo")


@dataclass(frozen=True)
class Objective:
    method: str
    max_length: int
    clip_low: float = 0.2
    clip_high: float | None = None
    beta: float = 0.0
    soft_buffer: int = 0

    def __post_init__(self):
        if (
            self.method not in METHODS
            or type(self.max_length) is not int
            or not 1 <= self.max_length <= 8192
            or type(self.soft_buffer) is not int
            or not 0 <= self.soft_buffer <= self.max_length
            or self.soft_buffer
            and self.method != "dapo"
        ):
            raise AnalysisError("Invalid group objective or completion length")
        if self.clip_high is None:
            object.__setattr__(self, "clip_high", 0.28 if self.method == "dapo" else self.clip_low)
        if any(
            type(x) not in (float, int) or not math.isfinite(x) or not 0 <= x <= 1
            for x in (self.beta, self.clip_low, self.clip_high)
        ):
            raise AnalysisError("Invalid clipping or KL coefficient")

    def adjusted(self, reward: float, length: int) -> float:
        """DAPO soft overlong penalty, saturating at -1 at the length limit."""
        if not self.soft_buffer:
            return reward
        excess = length - (self.max_length - self.soft_buffer)
        return reward - min(1.0, max(0.0, excess / self.soft_buffer))

    def advantages(self, rewards: list[float]) -> list[float]:
        if len(rewards) < 2 or not all(math.isfinite(r) for r in rewards):
            raise AnalysisError("Expected at least two finite group rewards")
        center = fmean(rewards)
        scale = 1.0 if self.method == "dr_grpo" else max(1e-8, pstdev(rewards, mu=center))
        return [(r - center) / scale for r in rewards]

    def informative(self, rewards: list[float]) -> bool:
        return self.method != "dapo" or len(set(rewards)) > 1


@dataclass(frozen=True)
class Loss:
    value: float
    gradients: list[list[float]]
    clipped: int
    tokens: int


def group_loss(
    config: Objective,
    advantages: list[float],
    current: list[list[float]],
    old: list[list[float]],
    reference: list[list[float]] | None = None,
) -> Loss:
    """Negative clipped objective. Old policy, advantages and reference are stop-gradient.

    Each inner list includes only sampled completion tokens. For a multi-prompt batch
    concatenate groups after computing each prompt's advantages independently.
    """
    size = len(advantages)
    if (
        size < 2
        or not all(math.isfinite(a) for a in advantages)
        or len(current) != size
        or len(old) != size
        or (config.beta and reference is None)
    ):
        raise AnalysisError("Invalid optimization batch")
    refs = old if reference is None else reference
    if len(refs) != size:
        raise AnalysisError("Invalid reference batch")
    tokens = sum(map(len, current))
    losses, gradients, clipped = [], [], 0
    for advantage, sequence, previous, ref in zip(advantages, current, old, refs, strict=True):
        length = len(sequence)
        if not 1 <= length <= config.max_length or len(previous) != length or len(ref) != length:
            raise AnalysisError("Misaligned or empty completion")
        denominator = {"grpo": size * length, "dr_grpo": size * config.max_length, "dapo": tokens}[
            config.method
        ]
        grads = []
        for logp, prior, base in zip(sequence, previous, ref, strict=True):
            if any(not math.isfinite(v) or v > 1e-6 for v in (logp, prior, base)):
                raise AnalysisError("Expected finite log probabilities")
            try:
                ratio = math.exp(logp - prior)
                clipped_ratio = min(1 + config.clip_high, max(1 - config.clip_low, ratio))
                unclipped = advantage * ratio
                limited = advantage * clipped_ratio
                active = unclipped <= limited
                clipped += int(not active)
                # k3 estimate for reverse KL, evaluated on sampled actions.
                diff = base - logp if config.beta else 0.0
                kl = math.expm1(diff) - diff
                kl_derivative = -math.expm1(diff)
            except OverflowError as exc:
                raise AnalysisError("Non-finite importance weight") from exc
            losses.append((-min(unclipped, limited) + config.beta * kl) / denominator)
            grads.append(
                (-(unclipped if active else 0.0) + config.beta * kl_derivative) / denominator
            )
        gradients.append(grads)
    if not all(math.isfinite(x) for x in losses) or not all(
        math.isfinite(v) for row in gradients for v in row
    ):
        raise AnalysisError("Non-finite optimization batch")
    return Loss(math.fsum(losses), gradients, clipped, tokens)
