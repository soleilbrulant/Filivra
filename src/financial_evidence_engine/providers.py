"""Opt-in inference adapters. Only a sanitized question and the plan schema leave the host."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from financial_evidence_engine.analysis import METRICS
from financial_evidence_engine.evidence import AnalysisError, read_json
from financial_evidence_engine.planning import (
    PLAN_SCHEMA,
    InvalidGeneration,
    ModelResponse,
    RetryableError,
    parse_proposal,
    planner_instructions,
)

APPLE_BINARY = Path("evidence/bin/fee-apple")
BUILT_INS = ("scripted", "abstain", "apple", "ollama", "local", "remote", "policy", "transformer")
MAX_BODY = 128 * 1024


def _model_name(name: str) -> str:
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:+-]{0,127}", name):
        raise AnalysisError("Set a valid provider model ID")
    if re.search(r"(?:^sk-|^ghp_|^github_pat_|^hf_|api.?key|token=|:cloud|-cloud$)", name, re.I):
        raise AnalysisError("Invalid or cloud-routed model identifier")
    return name


def _endpoint(url: str, remote: bool) -> None:
    try:
        parts = urlsplit(url)
        parsed = httpx.URL(url)
        host = parts.hostname
        if (
            not host
            or parsed.host != host
            or parts.username is not None
            or parts.password is not None
            or parts.fragment
            or parts.query
            or not url.isascii()
            or "\\" in url
            or any(ord(c) < 33 for c in url)
            or parts.port == 0
        ):
            raise ValueError
        if remote:
            if parts.scheme != "https":
                raise ValueError
        elif host not in ("localhost", "127.0.0.1", "::1") or parts.scheme != "http":
            raise ValueError
    except (ValueError, httpx.InvalidURL) as exc:
        raise AnalysisError("Expected a credential-free loopback HTTP or remote HTTPS URL") from exc


class AppleModel:
    name = "apple:system-on-device"
    kind = "local_llm"

    def respond(
        self, messages: list[dict], tools: dict[str, dict], *, timeout: float = 30
    ) -> ModelResponse:
        question = messages[0]["content"]
        request = json.dumps(
            {
                "instructions": planner_instructions(messages),
                "question": question,
                "metrics": [*METRICS, "unsupported"],
            }
        ).encode()
        try:
            proc = subprocess.run(
                [str(APPLE_BINARY.resolve())],
                input=request,
                capture_output=True,
                timeout=timeout,
                check=False,
                env={
                    k: os.environ[k] for k in ("HOME", "TMPDIR", "LANG", "PATH") if k in os.environ
                },
            )
        except subprocess.TimeoutExpired as exc:
            raise AnalysisError("Execution deadline exceeded") from exc
        except OSError as exc:
            raise AnalysisError(
                "Apple adapter unavailable. Build it with make apple on macOS."
            ) from exc
        if proc.returncode == 2:
            raise AnalysisError("Apple on-device model unavailable")
        if proc.returncode == 3:
            raise AnalysisError("Apple on-device plan generation failed")
        if proc.returncode != 0 or len(proc.stdout) > MAX_BODY:
            raise AnalysisError("Apple adapter failed or exceeded its response limit")
        plan = parse_proposal(proc.stdout)
        return plan.response(question, messages[1]["content"])


@dataclass(frozen=True)
class HTTPModel:
    provider: str
    model: str
    endpoint: str = field(repr=False)
    key: str | None = field(default=None, repr=False)
    transport: httpx.BaseTransport | None = field(default=None, repr=False)

    def __post_init__(self):
        if self.provider not in ("local", "remote", "ollama"):
            raise AnalysisError("Unsupported HTTP provider")
        _model_name(self.model)
        _endpoint(self.endpoint, remote=self.provider == "remote")
        if self.key and (
            self.provider != "remote"
            or not re.fullmatch(r"[!-~]{1,4096}", self.key)
            or self.key == self.model
        ):
            raise AnalysisError("Invalid remote credential configuration")

    @property
    def name(self) -> str:
        return self.provider + ":" + self.model

    @property
    def kind(self) -> str:
        return "remote_llm" if self.provider == "remote" else "local_llm"

    @classmethod
    def configured(cls, provider: str, model_id: str | None = None) -> HTTPModel:
        prefix = "FEE_" + provider.upper()
        model = model_id or os.getenv(prefix + "_MODEL", "")
        default = {
            "ollama": "http://127.0.0.1:11434/api/chat",
            "local": "http://127.0.0.1:8080/v1/chat/completions",
        }
        endpoint = os.getenv(prefix + "_URL", default.get(provider, ""))
        key = os.getenv("FEE_REMOTE_API_KEY") if provider == "remote" else None
        if provider == "remote" and not key:
            raise AnalysisError("Remote inference requires FEE_REMOTE_API_KEY")
        return cls(provider, model, endpoint, key)

    def respond(
        self, messages: list[dict], tools: dict[str, dict], *, timeout: float = 30
    ) -> ModelResponse:
        question = messages[0]["content"]
        payload = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": planner_instructions(messages)},
                {"role": "user", "content": question},
            ],
        }
        if self.provider == "ollama":
            payload.update(
                format=PLAN_SCHEMA, think=False, options={"temperature": 0, "num_predict": 256}
            )
        else:
            payload.update(
                temperature=0,
                max_tokens=256,
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "financial_plan",
                        "schema": PLAN_SCHEMA,
                        "strict": True,
                    },
                },
            )
        headers = {"Accept-Encoding": "identity"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        try:
            with (
                httpx.Client(
                    trust_env=False,
                    follow_redirects=False,
                    timeout=timeout,
                    transport=self.transport,
                ) as client,
                client.stream("POST", self.endpoint, headers=headers, json=payload) as response,
            ):
                if response.status_code in (429, 502, 503, 504):
                    raise RetryableError
                if response.status_code != 200:
                    raise AnalysisError(f"Provider HTTP {response.status_code}")
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise AnalysisError("Unexpected provider encoding")
                data = bytearray()
                for chunk in response.iter_bytes():
                    if len(data) + len(chunk) > MAX_BODY:
                        raise AnalysisError("Provider response too large")
                    data.extend(chunk)
        except httpx.TransportError as exc:
            raise RetryableError from exc
        try:
            body = read_json(bytes(data))
            if self.provider == "ollama":
                usage = {
                    k: body[v]
                    for k, v in (
                        ("prompt_tokens", "prompt_eval_count"),
                        ("completion_tokens", "eval_count"),
                    )
                    if v in body
                }
                if body.get("done_reason") == "length":
                    raise InvalidGeneration(usage, truncated=True)
                if body.get("done") is not True or body.get("done_reason") not in (None, "stop"):
                    raise ValueError
                content = body["message"]["content"]
            else:
                usage = {
                    k: v
                    for k, v in (body.get("usage") or {}).items()
                    if k in ("prompt_tokens", "completion_tokens", "total_tokens")
                }
                if len(body["choices"]) != 1:
                    raise ValueError
                choice = body["choices"][0]
                if choice.get("finish_reason") == "length":
                    raise InvalidGeneration(usage, truncated=True)
                if choice.get("finish_reason") != "stop":
                    raise ValueError
                content = choice["message"]["content"]
        except (AnalysisError, KeyError, IndexError, AttributeError, TypeError, ValueError) as exc:
            raise AnalysisError("Invalid structured provider response") from exc
        try:
            plan = parse_proposal(content.encode("utf-8"), usage)
        except (AnalysisError, AttributeError, ValueError) as exc:
            raise InvalidGeneration(usage) from exc
        return plan.response(question, messages[1]["content"], usage or None)
