"""Optional local-only causal model shared by training, evaluation and the analyst."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from financial_evidence_engine.datasets import prompt
from financial_evidence_engine.evidence import AnalysisError, evidence_bytes, read_json
from financial_evidence_engine.planning import InvalidGeneration, ModelResponse, parse_proposal
from financial_evidence_engine.traces import digest


def model_identity(path: Path) -> dict:
    """Fingerprint model and tokenizer contents without loading weight files into RAM."""
    files = {}
    for source in sorted(path.iterdir()):
        if source.name == "training.json" or source.suffix not in {
            ".safetensors",
            ".model",
            ".json",
            ".txt",
            ".tiktoken",
        }:
            continue
        if source.is_file():
            with source.open("rb") as stream:
                files[source.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    weights = {k: v for k, v in files.items() if k.endswith(".safetensors")}
    if not weights:
        raise AnalysisError("Missing model weights")
    return {"model": digest(files), "weights": digest(weights)}


def checkpoint_limit(path: Path, identity: dict) -> int:
    """Recheck Filivra training metadata when present. External local models use 96."""
    report = path / "training.json"
    if not report.exists():
        return 96
    try:
        raw = evidence_bytes(report, 4 * 1024 * 1024)
        read_json(raw)  # Reject duplicate keys before reconstructing float training metrics.
        metadata = json.loads(raw)
        if (
            metadata.pop("sha256") != digest(metadata)
            or metadata["kind"] != "transformer_cpu"
            or metadata["after"] != identity
            or type(metadata["max_length"]) is not int
            or not 8 <= metadata["max_length"] <= 512
        ):
            raise ValueError
        return metadata["max_length"]
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        raise AnalysisError("Inconsistent transformer checkpoint or training report") from exc


class Transformer:
    kind = "local_llm"

    def __init__(self, path: Path, seed: int = 17, max_length: int | None = None):
        if not path.is_dir() or not any(path.glob("*.safetensors")):
            raise AnalysisError("Supply a local model directory with safetensors weights")
        self.identity = model_identity(path)
        limit = checkpoint_limit(path, self.identity)
        if max_length is None:
            max_length = limit
        if type(max_length) is not int or not 8 <= max_length <= 512:
            raise AnalysisError("Set --max-length between 8 and 512")
        os.environ.update(
            HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false"
        )
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer
        except ImportError as exc:
            raise AnalysisError(
                "Install the optional transformer dependencies in an isolated environment"
            ) from exc
        torch.manual_seed(seed)
        torch.set_num_threads(2)
        self.torch = torch
        try:
            self.tokenizer = AutoTokenizer.from_pretrained(
                path, local_files_only=True, trust_remote_code=False
            )
            if self.tokenizer.eos_token_id is None:
                raise AnalysisError("An EOS token is required")
            self.model = (
                AutoModelForCausalLM.from_pretrained(
                    path,
                    local_files_only=True,
                    trust_remote_code=False,
                    use_safetensors=True,
                    dtype=torch.float32,
                )
                .cpu()
                .eval()
            )
        except (OSError, ValueError, RuntimeError, TypeError, KeyError, ImportError) as exc:
            raise AnalysisError("Could not load local causal model and tokenizer") from exc
        self.max_length = max_length
        self.name = "hf-local:" + self.identity["model"][:16]

    def encode(self, text: str):
        ids = self.tokenizer.encode(text, add_special_tokens=False)
        if self.tokenizer.bos_token_id is not None:
            ids.insert(0, self.tokenizer.bos_token_id)
        if len(ids) + self.max_length > getattr(self.model.config, "max_position_embeddings", 4096):
            raise AnalysisError("Prompt and action exceed the model context window")
        return self.torch.tensor([ids], device="cpu", dtype=self.torch.long)

    def sample(self, inputs, greedy=False):
        # Sample from the actual policy, with no inherited top-p or other generation filters.
        torch = self.torch
        tokens = []
        ids = inputs
        with torch.no_grad():
            for _ in range(self.max_length):
                logits = self.model(input_ids=ids, use_cache=False).logits[0, -1, :]
                token = logits.argmax() if greedy else torch.multinomial(logits.softmax(0), 1)[0]
                tokens.append(token.item())
                if tokens[-1] == self.tokenizer.eos_token_id:
                    break
                ids = torch.cat((ids, token.reshape(1, 1)), dim=1)
        return tokens

    def decode(self, tokens: list[int]):
        if tokens[-1] != self.tokenizer.eos_token_id:
            return ""  # Truncation never earns correctness.
        return self.tokenizer.decode(tokens[:-1], skip_special_tokens=False)

    def logps(self, model, inputs, tokens):
        torch = self.torch
        target = torch.tensor([tokens], device="cpu", dtype=torch.long)
        ids = torch.cat([inputs, target], dim=1)
        logits = model(input_ids=ids[:, :-1], use_cache=False).logits[:, inputs.size(1) - 1 :, :]
        return logits.log_softmax(-1).gather(2, target.unsqueeze(2))[0, :, 0]

    def respond(self, messages, tools) -> ModelResponse:
        text = messages[0]["content"]
        inputs = self.encode(prompt(text))
        tokens = self.sample(inputs, greedy=True)
        usage = {"prompt_tokens": inputs.size(1), "completion_tokens": len(tokens)}
        if tokens[-1] != self.tokenizer.eos_token_id:
            raise InvalidGeneration(usage, truncated=True)
        plan = parse_proposal(self.decode(tokens).encode(), usage)
        return plan.response(text, messages[1]["content"], usage)
