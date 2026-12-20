"""Optional offline CPU transformer SFT and RLVR using the same verified actions and objectives.

Requires an existing local Hugging Face causal language model with safetensors weights.
No downloading, remote code, telemetry, GPU execution or automatic publication.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

from financial_evidence_engine.analyst import Budget
from financial_evidence_engine.benchmark import load_cases
from financial_evidence_engine.datasets import load_partition
from financial_evidence_engine.environment import FinancialEnvironment
from financial_evidence_engine.evaluation import code_fingerprint, evaluate
from financial_evidence_engine.evidence import AnalysisError, write_json
from financial_evidence_engine.optimization import METHODS, group_loss
from financial_evidence_engine.rewards import Reward
from financial_evidence_engine.traces import digest, seal
from financial_evidence_engine.training import TrainConfig
from financial_evidence_engine.transformer import Transformer, model_identity


def optimize(
    adapter: Transformer, env: FinancialEnvironment, rows: list, cfg: TrainConfig
) -> list[dict]:
    torch = adapter.torch
    model = adapter.model
    rng = random.Random(cfg.seed)
    optimizer = torch.optim.AdamW(model.parameters(), lr=cfg.learning_rate, weight_decay=0.0)
    objective = cfg.objective(adapter.max_length) if cfg.method != "sft" else None
    reference = copy.deepcopy(model).requires_grad_(False) if objective and cfg.beta else None
    history = []
    for step in range(cfg.steps):
        if cfg.method == "sft":
            row = rng.choice(rows)
            inputs = adapter.encode(row["prompt"])
            tokens = adapter.tokenizer.encode(row["completion"], add_special_tokens=False)
            tokens.append(adapter.tokenizer.eos_token_id)
            if len(tokens) > adapter.max_length:
                raise AnalysisError("Supervised target exceeds maximum completion length")
            optimizer.zero_grad(set_to_none=True)
            loss = -adapter.logps(model, inputs, tokens).mean()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
            optimizer.step()
            history.append({"step": step + 1, "loss": loss.item(), "case": row["id"], "updates": 1})
            continue
        for _attempt in range(cfg.max_resamples + 1):
            row = rng.choice(rows)
            inputs = adapter.encode(row["prompt"])
            group = [adapter.sample(inputs) for _ in range(cfg.group_size)]
            results = [env.episode(row["id"], adapter.decode(tokens)) for tokens in group]
            rewards = [
                objective.adjusted(float(r["reward"]), len(tokens))
                for r, tokens in zip(results, group, strict=True)
            ]
            if objective.informative(rewards):
                break
        else:
            history.append(
                {
                    "step": step + 1,
                    "skipped": "uniform rewards",
                    "updates": 0,
                    "attempts": _attempt + 1,
                }
            )
            continue
        advantages = objective.advantages(rewards)

        def values(policy, x=inputs, draws=group):
            with torch.no_grad():
                return [adapter.logps(policy, x, tokens).tolist() for tokens in draws]

        old = values(model)
        ref = values(reference) if reference is not None else None
        updates = 0
        for _ in range(cfg.iterations):
            current = values(model)
            result = group_loss(objective, advantages, current, old, ref)
            if not any(g for sequence in result.gradients for g in sequence):
                continue
            optimizer.zero_grad(set_to_none=True)
            # Backpropagate known dL/d(log p) one completion at a time to bound memory.
            for tokens, grads in zip(group, result.gradients, strict=True):
                logps = adapter.logps(model, inputs, tokens)
                logps.backward(logps.new_tensor(grads))
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
            optimizer.step()
            updates += 1
        history.append(
            {
                "step": step + 1,
                "case": row["id"],
                "loss": result.value,
                "attempts": _attempt + 1,
                "updates": updates,
                "clipped": result.clipped,
                "tokens": result.tokens,
                "verified": sum(r["verified"] for r in results),
                "rewards": rewards,
            }
        )
    return history


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--examples", type=Path, required=True)
    parser.add_argument("--method", choices=("sft", *METHODS, "evaluate"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--db", type=Path, default=Path("evidence/research.duckdb"))
    parser.add_argument("--steps", type=int, default=1)
    parser.add_argument(
        "--max-length", type=int, help="Completion limit. Defaults to the checkpoint limit or 96."
    )
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--group-size", type=int, default=4)
    parser.add_argument("--iterations", type=int, default=2)
    parser.add_argument("--max-resamples", type=int, default=6)
    parser.add_argument("--clip-low", type=float, default=0.2)
    parser.add_argument("--clip-high", type=float)
    parser.add_argument("--deadline", type=float, default=20)
    parser.add_argument("--call-cost", default="0")
    parser.add_argument("--abstain-reward", default="1")
    parser.add_argument("--learning-rate", type=float, default=1e-5)
    parser.add_argument("--soft-buffer", type=int, default=0)
    parser.add_argument("--beta", type=float, default=0)
    parser.add_argument("--split", choices=("dev", "test", "challenge"), default="dev")
    args = parser.parse_args()
    dataset, rows = load_partition(args.examples)
    reward = Reward(call_cost=args.call_cost, abstain=args.abstain_reward)
    adapter = Transformer(args.model, args.seed, args.max_length)
    if args.method == "evaluate":
        report = evaluate(
            args.db,
            args.output,
            adapter,
            dataset=dataset,
            split=args.split,
            budget=Budget(deadline_seconds=args.deadline),
            reward=reward,
        )
        print(json.dumps({"id": report["id"], "summary": report["summary"]}))
        return
    cfg = TrainConfig(
        args.method,
        steps=args.steps,
        seed=args.seed,
        group_size=args.group_size,
        iterations=args.iterations,
        max_resamples=args.max_resamples,
        clip_low=args.clip_low,
        clip_high=args.clip_high,
        learning_rate=args.learning_rate,
        soft_buffer=args.soft_buffer,
        beta=args.beta,
    )
    env = FinancialEnvironment(
        args.db, load_cases(dataset, split="train", ids=[r["id"] for r in rows]), reward
    )
    if any(list(env.truths[r["id"]].sources) != r["bundles"] for r in rows):
        raise AnalysisError("Training source mismatch")
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    history = optimize(adapter, env, rows, cfg)
    adapter.model.save_pretrained(args.output, safe_serialization=True)
    adapter.tokenizer.save_pretrained(args.output)
    identity = model_identity(args.output)
    report = seal(
        {
            "config": asdict(cfg),
            "reward": asdict(reward),
            "source_model": adapter.name,
            "before": adapter.identity,
            "after": identity,
            "optimizer_updates": sum(row["updates"] for row in history),
            "code_hash": code_fingerprint(),
            "trainer_hash": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "runtime": {k: version(k) for k in ("torch", "transformers", "safetensors")},
            "max_length": adapter.max_length,
            "dataset": dataset,
            "examples_hash": digest(rows),
            "history": history,
            "kind": "transformer_cpu",
        }
    )
    write_json(args.output / "training.json", report)
    print(json.dumps(report))


if __name__ == "__main__":
    try:
        main()
    except AnalysisError as exc:
        raise SystemExit(str(exc)) from exc
