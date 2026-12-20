"""Compare the offline CPU trainer to native PyTorch losses on the tiny local fixture."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from financial_evidence_engine.datasets import load_partition
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.optimization import METHODS, Objective, group_loss
from financial_evidence_engine.transformer import Transformer


def check(model: Path, examples: Path) -> dict:
    _, rows = load_partition(examples)
    if sum(p.stat().st_size for p in model.glob("*.safetensors")) > 8 * 1024**2:
        raise AnalysisError("Use the tiny fixture for this multi-graph gradient check")
    adapter = Transformer(model, seed=17, max_length=48)
    torch = adapter.torch
    inputs = adapter.encode(rows[0]["prompt"])
    targets = [
        adapter.tokenizer.encode(row["completion"], add_special_tokens=False)
        + [adapter.tokenizer.eos_token_id]
        for row in rows
    ]
    completions = [min(targets, key=len), max(targets, key=len)]
    if len(completions[0]) == len(completions[1]) or len(completions[1]) > adapter.max_length:
        raise AnalysisError("Need unequal action lengths within the local fixture's token limit")
    parameters = tuple(adapter.model.parameters())

    def gradients(loss, upstream=None):
        grads = torch.autograd.grad(loss, parameters, upstream, retain_graph=True)
        return torch.cat([g.flatten() for g in grads])

    def compare(a, b):
        torch.testing.assert_close(a, b, atol=2e-6, rtol=1e-5)
        return (a.detach() - b.detach()).abs().max().item()

    # Independent causal shift and prompt masking through the model's own labels API.
    selected = [adapter.logps(adapter.model, inputs, action) for action in completions]
    ids = torch.cat([inputs, torch.tensor([completions[0]])], dim=1)
    labels = ids.clone()
    labels[:, : inputs.size(1)] = -100
    supervised = adapter.model(input_ids=ids, labels=labels, use_cache=False).loss
    manual = -selected[0].mean()
    results = {
        "sft": {
            "loss_difference": compare(supervised, manual),
            "max_gradient_difference": compare(gradients(supervised), gradients(manual)),
        }
    }
    # Deliberately offset the frozen log probabilities to exercise both clipping
    # directions and nonzero KL away from nondifferentiable clip boundaries.
    current = [v.double() for v in selected]
    old, reference = [], []
    for i, logp in enumerate(current):
        frozen = logp.detach()
        ratio = torch.full_like(frozen, 1.05)
        ratio[::2] = 1.25 if i == 0 else 0.7
        old.append(torch.minimum(frozen - ratio.log(), frozen.new_tensor(-0.001)))
        reference.append(frozen - 0.075)

    for method in METHODS:
        config = Objective(method, 48, beta=0.1)
        rewards = [2.0, -2.0]
        actual = group_loss(
            config,
            config.advantages(rewards),
            [x.detach().tolist() for x in current],
            [x.tolist() for x in old],
            [x.tolist() for x in reference],
        )
        native = []
        advantages = rewards if method == "dr_grpo" else [1.0, -1.0]
        for i, logp in enumerate(current):
            ratio = torch.exp(logp - old[i])
            clipped = torch.clamp(ratio, 0.8, 1.28 if method == "dapo" else 1.2)
            delta = reference[i] - logp
            value = torch.minimum(ratio * advantages[i], clipped * advantages[i])
            native.append(-value + 0.1 * (delta.exp() - 1 - delta))
        if method == "grpo":
            expected = sum(row.mean() for row in native) / 2
        elif method == "dr_grpo":
            expected = torch.cat(native).sum() / (2 * 48)
        else:
            expected = torch.cat(native).mean()
        if not math.isclose(actual.value, expected.item(), abs_tol=1e-12):
            raise AnalysisError(f"Native loss mismatch for {method}")
        upstream = [v.new_tensor(g) for v, g in zip(selected, actual.gradients, strict=True)]
        results[method] = {
            "loss_difference": abs(actual.value - expected.item()),
            "max_gradient_difference": compare(gradients(expected), gradients(selected, upstream)),
            "clipped_tokens": actual.clipped,
        }
    return {
        "model": adapter.name,
        "parameters": sum(p.numel() for p in parameters),
        "lengths": list(map(len, completions)),
        "checks": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(check(args.model, args.examples), indent=2))
