"""Tiny CPU reference policy. Learns action and metric, copies explicit entity and year slots."""

from __future__ import annotations

import copy
import json
import math
import random
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from statistics import fmean

from financial_evidence_engine.analysis import METRICS
from financial_evidence_engine.benchmark import load_cases
from financial_evidence_engine.datasets import load_partition
from financial_evidence_engine.environment import FinancialEnvironment
from financial_evidence_engine.evaluation import code_fingerprint
from financial_evidence_engine.evidence import AnalysisError, read_json, write_json
from financial_evidence_engine.optimization import METHODS, Objective, group_loss
from financial_evidence_engine.planning import (
    OPERATIONS,
    Plan,
    policy_plan,
)
from financial_evidence_engine.rewards import Reward
from financial_evidence_engine.traces import append_record, digest, seal


def _features(question: str) -> tuple[str, ...]:
    words = re.findall(r"[a-z]+", question.lower())
    return tuple(
        sorted({"_bias", *words, *(f"{a} {b}" for a, b in zip(words[:-1], words[1:], strict=True))})
    )


class Policy:
    """Sparse conditional softmax over a two-token financial action grammar."""

    kind = "cpu_policy"

    def __init__(self, weights: dict | None = None):
        self.weights = (
            weights if weights is not None else {name: {} for name in (*OPERATIONS, *METRICS)}
        )

    @property
    def name(self):
        return "linear-planner:" + digest(self.weights)[:12]

    @classmethod
    def load(cls, path: Path) -> Policy:
        try:
            data = read_json(path.read_bytes())
            # Non-financial model parameters intentionally use floating point.
            weights = {
                key: {k: float(v) for k, v in values.items()}
                for key, values in data["weights"].items()
            }
            if (
                set(weights) != set((*OPERATIONS, *METRICS))
                or data["version"] != 1
                or data["sha256"] != digest({"version": 1, "weights": weights})
                or not all(math.isfinite(v) for row in weights.values() for v in row.values())
            ):
                raise ValueError
            return cls(weights)
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
            raise AnalysisError("Invalid CPU policy checkpoint") from exc

    def distribution(self, features: tuple[str, ...], prefix: list[str]) -> dict[str, float]:
        choices = METRICS if prefix else OPERATIONS
        context = (*features, "op:" + prefix[0]) if prefix else features
        logits = {c: math.fsum(self.weights[c].get(f, 0.0) for f in context) for c in choices}
        peak = max(logits.values())
        shift = math.log(math.fsum(math.exp(v - peak) for v in logits.values()))
        return {c: v - peak - shift for c, v in logits.items()}

    def decide(self, text: str, rng: random.Random | None = None) -> list[str]:
        features = _features(text)
        tokens = []
        for _ in range(2):
            logs = self.distribution(features, tokens)
            token = (
                max(logs, key=logs.get)
                if rng is None
                else rng.choices(list(logs), [math.exp(x) for x in logs.values()])[0]
            )
            tokens.append(token)
            if token == "abstain":
                break
        return tokens

    def respond(self, messages: list[dict], tools: dict):
        text = messages[0]["content"]
        tokens = self.decide(text)
        response = policy_plan(text, tokens).response(text, messages[1]["content"])
        return replace(response, proposal={"action": tokens})

    def logps(self, text: str, tokens: list[str]) -> list[float]:
        features = _features(text)
        return [self.distribution(features, tokens[:i])[token] for i, token in enumerate(tokens)]

    def update(self, examples: list[tuple[str, list[str], list[float]]], rate: float):
        # Chain rule: d log softmax(z)_i / dz_j = 1[i=j] - p_j.
        gradients = defaultdict(float)
        for text, tokens, slopes in examples:
            features = _features(text)
            for i, (chosen, slope) in enumerate(zip(tokens, slopes, strict=True)):
                logs = self.distribution(features, tokens[:i])
                context = (*features, "op:" + tokens[0]) if i else features
                for label, logp in logs.items():
                    delta = slope * (int(chosen == label) - math.exp(logp))
                    for feature in context:
                        gradients[label, feature] += delta
        for (label, feature), delta in gradients.items():
            if delta:
                row = self.weights[label]
                row[feature] = row.get(feature, 0.0) - rate * delta


@dataclass(frozen=True)
class TrainConfig:
    method: str
    steps: int = 10
    seed: int = 17
    learning_rate: float = 0.2
    group_size: int = 12
    iterations: int = 2
    max_resamples: int = 6
    clip_low: float = 0.2
    clip_high: float | None = None
    beta: float = 0.0
    soft_buffer: int = 0

    def __post_init__(self):
        if self.method not in ("sft", *METHODS):
            raise AnalysisError("Unknown optimization method")
        for value, low, high in (
            (self.steps, 1, 200),
            (self.seed, 0, 2**32 - 1),
            (self.group_size, 2, 64),
            (self.iterations, 1, 8),
            (self.max_resamples, 0, 20),
        ):
            if type(value) is not int or not low <= value <= high:
                raise AnalysisError("Invalid training budget")
        if (
            type(self.learning_rate) not in (float, int)
            or not math.isfinite(self.learning_rate)
            or not 0 < self.learning_rate <= 2
        ):
            raise AnalysisError("Invalid learning rate")
        if self.method == "sft":
            if (
                self.soft_buffer != 0
                or self.beta != 0
                or self.clip_low != 0.2
                or self.clip_high is not None
            ):
                raise AnalysisError("Clipping, KL and length penalties require group training")
        else:
            # Validate common settings now. Check the backend's actual length at training.
            self.objective(max_length=8192)

    def objective(self, max_length: int = 2):
        return Objective(
            self.method, max_length, self.clip_low, self.clip_high, self.beta, self.soft_buffer
        )


def _sft(model: Policy, examples: list, cases: dict, config: TrainConfig) -> list:
    targets = []
    for row in examples:
        plan = Plan.parse(json.loads(row["completion"]))
        tokens = [plan.operation] if plan.operation == "abstain" else [plan.operation, plan.metric]
        targets.append((cases[row["id"]].question, tokens))
    total = sum(len(tokens) for _, tokens in targets)
    history = []
    for step in range(config.steps):
        loss = -math.fsum(sum(model.logps(text, tokens)) for text, tokens in targets) / total
        model.update(
            [(text, tokens, [-1 / total] * len(tokens)) for text, tokens in targets],
            config.learning_rate,
        )
        history.append({"step": step + 1, "loss": loss, "tokens": total})
    return history


def _rl(model: Policy, env: FinancialEnvironment, config: TrainConfig, directory: Path) -> list:
    rng = random.Random(config.seed)
    objective = config.objective()
    reference = copy.deepcopy(model)
    history = []
    case_ids = sorted(env.truths)
    for step in range(config.steps):
        for attempt in range(config.max_resamples + 1):
            case_id = rng.choice(case_ids)
            case = env.truths[case_id].case
            text = case.question
            draws = [model.decide(text, rng) for _ in range(config.group_size)]
            cache = {}
            rewards = []
            for tokens in draws:
                key = tuple(tokens)
                if key not in cache:
                    action = policy_plan(text, tokens).to_dict()
                    result = env.episode(case_id, action)
                    cache[key] = result
                    append_record(
                        directory / "episodes.jsonl",
                        {
                            "step": step + 1,
                            "attempt": attempt,
                            "id": case_id,
                            "action": action,
                            **result,
                        },
                    )
                rewards.append(objective.adjusted(float(cache[key]["reward"]), len(tokens)))
            if objective.informative(rewards):
                break
        else:
            history.append(
                {"step": step + 1, "skipped": "uniform rewards", "attempts": attempt + 1}
            )
            continue
        advantages = objective.advantages(rewards)
        old = [model.logps(text, tokens) for tokens in draws]
        ref = [reference.logps(text, tokens) for tokens in draws]
        for _ in range(config.iterations):
            current = [model.logps(text, tokens) for tokens in draws]
            loss = group_loss(objective, advantages, current, old, ref)
            model.update(
                [(text, tokens, grad) for tokens, grad in zip(draws, loss.gradients, strict=True)],
                config.learning_rate,
            )
        history.append(
            {
                "step": step + 1,
                "case": case_id,
                "loss": loss.value,
                "clipped": loss.clipped,
                "tokens": loss.tokens,
                "attempts": attempt + 1,
                "mean_reward": fmean(rewards),
                "informative": len(set(rewards)) > 1,
            }
        )
    return history


def train(
    db: Path,
    dataset: Path,
    output: Path,
    config: TrainConfig,
    initial: Path | None = None,
    reward: Reward | None = None,
) -> dict:
    version, examples = load_partition(dataset)
    cases = load_cases(version, split="train", ids=[row["id"] for row in examples])
    schedule = reward or Reward()
    env = FinancialEnvironment(db, cases, schedule)
    for example in examples:
        if list(env.truths[example["id"]].sources) != example["bundles"]:
            raise AnalysisError("Training data source mismatch")
    model = Policy.load(initial) if initial else Policy()
    before = digest(model.weights)
    if config.method != "sft":
        config.objective()
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    if config.method == "sft":
        history = _sft(model, examples, {c.id: c for c in cases}, config)
    else:
        history = _rl(model, env, config, output)
    after = digest(model.weights)
    write_json(output / "policy.json", seal({"version": 1, "weights": model.weights}))
    report = seal(
        {
            "kind": "cpu_policy",
            "version": 1,
            "dataset": version,
            "examples": len(cases),
            "train_hash": digest(examples),
            "code_hash": code_fingerprint(),
            "config": asdict(config),
            "reward": asdict(schedule),
            "before": before,
            "after": after,
            "changed": before != after,
            "history": history,
        }
    )
    write_json(output / "training.json", report)
    return report


def ablate(
    db: Path,
    dataset: Path,
    output: Path,
    initial: Path,
    *,
    reward: Reward | None = None,
    **settings,
) -> dict:
    """Hold checkpoint, data, RNG seed and optimization budget constant across variants."""
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    reports = {}
    for method in METHODS:
        report = train(
            db, dataset, output / method, TrainConfig(method, **settings), initial, reward
        )
        reports[method] = {
            k: report[k]
            for k in ("config", "reward", "changed", "train_hash", "before", "after", "history")
        }
    if len({(r["before"], r["train_hash"]) for r in reports.values()}) != 1:
        raise AnalysisError("Ablation initial conditions differ")
    write_json(output / "ablation.json", seal(reports))
    return reports
