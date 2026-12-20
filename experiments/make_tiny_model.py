"""Create a random, very small CPU model for exercising the offline trainer.

The tokenizer sees only the verified training partition. This fixture has no
pretrained knowledge and its predictions are not evidence of analyst quality.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from financial_evidence_engine.datasets import load_partition
from financial_evidence_engine.evidence import AnalysisError


def create(examples: Path, output: Path, seed: int = 17, width: int = 48) -> dict:
    if width not in (48, 96):
        raise AnalysisError("Use width 48 or 96 for the CPU fixture")
    _, rows = load_partition(examples)
    os.environ.update(
        HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false"
    )
    try:
        import torch
        from tokenizers import Tokenizer, decoders, models, pre_tokenizers, trainers
        from transformers import GPT2Config, GPT2LMHeadModel, PreTrainedTokenizerFast
    except ImportError as exc:
        raise AnalysisError("Install the optional transformer dependencies") from exc
    torch.manual_seed(seed)
    torch.set_num_threads(2)
    bos, eos = "<|bos|>", "<|eos|>"
    tokenizer = Tokenizer(models.BPE())
    tokenizer.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tokenizer.decoder = decoders.ByteLevel()
    trainer = trainers.BpeTrainer(
        vocab_size=512,
        initial_alphabet=pre_tokenizers.ByteLevel.alphabet(),
        special_tokens=[bos, eos],
        show_progress=False,
    )
    text = [r[field] for r in rows for field in ("prompt", "completion")]
    tokenizer.train_from_iterator(text, trainer=trainer)
    fast = PreTrainedTokenizerFast(tokenizer_object=tokenizer, bos_token=bos, eos_token=eos)
    if any(fast.decode(fast.encode(s, add_special_tokens=False)) != s for s in text):
        raise AnalysisError("Training text did not round-trip through tokenizer")
    model = GPT2LMHeadModel(
        GPT2Config(
            vocab_size=len(fast),
            bos_token_id=fast.bos_token_id,
            eos_token_id=fast.eos_token_id,
            n_positions=1024,
            n_embd=width,
            n_layer=2,
            n_head=2,
            attn_pdrop=0.0,
            embd_pdrop=0.0,
            resid_pdrop=0.0,
        )
    ).cpu()
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    fast.save_pretrained(output)
    model.save_pretrained(output, safe_serialization=True)
    return {
        "kind": "random_cpu_fixture",
        "seed": seed,
        "width": width,
        "examples": len(rows),
        "parameters": sum(p.numel() for p in model.parameters()),
        "max_target_tokens": max(len(fast.encode(r["completion"])) + 1 for r in rows),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--width", type=int, choices=(48, 96), default=48)
    args = parser.parse_args()
    try:
        print(create(args.examples, args.output, args.seed, args.width))
    except AnalysisError as exc:
        raise SystemExit(str(exc)) from exc
