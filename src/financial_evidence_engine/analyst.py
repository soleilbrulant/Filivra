"""Bounded read-only execution, numerical verification and observable decisions."""

from __future__ import annotations

import copy
import importlib
import json
import math
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from decimal import Decimal, DecimalException
from pathlib import Path
from queue import Empty, Queue
from threading import BoundedSemaphore, Thread
from typing import Any
from uuid import uuid4

import duckdb

from financial_evidence_engine.analysis import CONCEPTS, DURATION_METRICS, METRICS, _available_from
from financial_evidence_engine.evidence import AnalysisError, Unavailable, timestamp
from financial_evidence_engine.planning import (
    CALCULATED,
    FACT_METRICS,
    INLINE_CUTOFF,
    INTENT_POLICY,
    OPERATIONS,
    TICKER,
    TOOL_SCHEMAS,
    AbstainModel,
    InvalidGeneration,
    Model,
    ModelResponse,
    Plan,
    RetryableError,
    ScriptedModel,
    ToolCall,
    bind_companies,
    intent_issue,
    paired_question,
    retained_fields,
    review_proposal,
    tickers_in,
)
from financial_evidence_engine.providers import AppleModel, HTTPModel
from financial_evidence_engine.store import (
    calculate_metric,
    comparable,
    connect,
    metric_inputs,
    query,
    verify,
)

__all__ = [
    "TOOL_SCHEMAS",
    "Budget",
    "Model",
    "ModelResponse",
    "ScriptedModel",
    "ToolCall",
    "ask",
    "load_model",
    "replay_trajectory",
    "run_agent",
]


def load_model(spec: str, model_id: str | None = None) -> Model:
    """Factory loading is restricted to the trusted CLI, never the HTTP or model interface."""
    if spec == "transformer":
        from financial_evidence_engine.transformer import Transformer

        if not model_id:
            raise AnalysisError("Use --model PATH to supply a local transformer directory")
        return Transformer(Path(model_id))
    if spec == "policy":
        from financial_evidence_engine.training import Policy

        if not model_id:
            raise AnalysisError("Use --model PATH to specify a CPU policy checkpoint")
        return Policy.load(Path(model_id))
    if spec in ("local", "ollama", "remote"):
        return HTTPModel.configured(spec, model_id)
    if model_id is not None:
        raise AnalysisError("This provider has a fixed model")
    if spec == "scripted":
        return ScriptedModel()
    if spec == "abstain":
        return AbstainModel()
    if spec == "apple":
        return AppleModel()
    if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*", spec):
        raise AnalysisError("Unknown provider or trusted module:factory")
    module, factory = spec.split(":")
    try:
        model = getattr(importlib.import_module(module), factory)()
    except Exception as exc:
        raise AnalysisError("Could not load trusted model adapter") from exc
    if not callable(getattr(model, "respond", None)) or not isinstance(
        getattr(model, "name", None), str
    ):
        raise AnalysisError("Model adapter must implement name and respond")
    return model


def _validate(name: str, args: Any, cutoff: str | None = None) -> dict:
    schema = TOOL_SCHEMAS.get(name) if isinstance(name, str) else None
    if schema is None or not isinstance(args, dict) or set(args) != set(schema):
        raise AnalysisError("Invalid tool name or argument fields")
    for key, kind in schema.items():
        value = args[key]
        if kind == "str" and (not isinstance(value, str) or not TICKER.fullmatch(value)):
            raise AnalysisError(f"Invalid {key}")
        if kind == "list[str]":
            if (
                not isinstance(value, list)
                or not 2 <= len(value) <= 10
                or any(not isinstance(v, str) or not TICKER.fullmatch(v) for v in value)
            ):
                raise AnalysisError("Invalid tickers")
            if len(set(value)) != len(value):
                raise AnalysisError("Duplicate tickers")
        if kind == "int" and (type(value) is not int or not 1900 <= value <= 9998):
            raise AnalysisError(f"Invalid {key}")
        if kind == "timestamp":
            when = timestamp(value)
            if cutoff and when != timestamp(cutoff):
                raise AnalysisError("Tool cutoff differs from run cutoff")
        if kind.endswith("metric"):
            choices = {
                "metric": METRICS,
                "fact_metric": FACT_METRICS,
                "calculated_metric": CALCULATED,
            }
            if not isinstance(value, str) or value not in choices[kind]:
                raise AnalysisError("Invalid metric")
    return args


def _check_measurement(row, ticker, year, metric, cutoff, observed_only):
    """Bind the returned fields to one filing and recompute every numerical claim."""
    start, end = (date.fromisoformat(row["period"][k]) for k in ("start", "end"))
    facts = row["facts"]
    cik, acc = row["cik"], row["accession"]
    boundary = _available_from(
        {"filingDate": row["filed"], "acceptanceDateTime": row["acceptance_datetime_raw"]}
    )
    if (
        row["ticker"] != ticker
        or not re.fullmatch(r"[0-9]{10}", cik)
        or row["fiscal_year"] != year
        or row["metric"] != metric
        or set(facts) != metric_inputs(metric)
        or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", acc)
        or not isinstance(row["bundle_ids"], list)
        or not row["bundle_ids"]
        or any(not re.fullmatch("[a-f0-9]{64}", key) for key in row["bundle_ids"])
        or not 350 <= (end - start).days + 1 <= 380
        or end > date.fromisoformat(row["filed"])
        or not row["filing_url"].startswith(
            f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/"
        )
        or timestamp(row["as_of"]) != cutoff
        or timestamp(row["available_from"]) != timestamp(boundary)
        or timestamp(boundary) > cutoff
        or row["time_basis"] != ("observed_snapshots" if observed_only else "filing_availability")
    ):
        raise ValueError
    currency = facts["revenue"]["unit"]
    if not re.fullmatch("[A-Z]{3}", currency):
        raise ValueError
    for name, fact in facts.items():
        target = "revenue" if name == "previous_revenue" else name
        concept = fact["concept"].removeprefix("us-gaap:")
        prefix = f"/facts/us-gaap/{concept}/units/{currency}/"
        captured = timestamp(fact["retrieved_at"])
        if (
            fact["concept"] != "us-gaap:" + concept
            or concept not in CONCEPTS[target]
            or fact["unit"] != currency
            or not re.fullmatch("[a-f0-9]{64}", fact["sha256"])
            or fact["sha256"] != facts["revenue"]["sha256"]
            or not re.fullmatch(re.escape(prefix) + "[0-9]+", fact["json_pointer"])
            or fact["source_url"] != f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
            or not isinstance(fact["value"], str)
            or not Decimal(fact["value"]).is_finite()
            or (observed_only and captured > cutoff)
        ):
            raise ValueError
        if name == "previous_revenue":
            previous_start, previous_end = (
                date.fromisoformat(fact[k]) for k in ("period_start", "period_end")
            )
            if (
                previous_end != start - timedelta(days=1)
                or not 350 <= (previous_end - previous_start).days + 1 <= 380
            ):
                raise ValueError
        elif (
            fact["period_start"] != (start.isoformat() if name in DURATION_METRICS else None)
            or fact["period_end"] != end.isoformat()
        ):
            raise ValueError
    if row["result"] != calculate_metric(metric, facts):
        raise ValueError


def _execute(db, name: str, args: dict, observed_only: bool = False) -> dict:
    def lookup(ticker: str, metric: str) -> dict:
        options = {"observed_only": True} if observed_only else {}
        row = query(db, ticker, args["fiscal_year"], metric, args["as_of"], **options)
        try:
            _check_measurement(
                row, ticker, args["fiscal_year"], metric, timestamp(args["as_of"]), observed_only
            )
        except (
            KeyError,
            TypeError,
            ValueError,
            DecimalException,
            AttributeError,
            OverflowError,
        ) as exc:
            raise AnalysisError("Invalid tool result") from exc
        return {"metric": metric, **row}

    if name == "compare_companies":
        return {"companies": comparable([lookup(t, args["metric"]) for t in args["tickers"]])}
    if name == "verify_financial_result":
        checks = verify(
            db, args["ticker"], args["fiscal_year"], args["as_of"], observed_only=observed_only
        )
        checks["evidence"] = {
            m: lookup(args["ticker"], m)
            for m in ("total_assets", "total_liabilities", "shareholders_equity")
        }
        return checks
    result = lookup(args["ticker"], args["metric"])
    if name == "retrieve_evidence":
        return {
            k: result[k] for k in ("ticker", "metric", "accession", "filing_url", "period", "facts")
        }
    return result


def _tool_result(db, name: str, args: dict, observed_only: bool = False) -> dict:
    try:
        return {"ok": True, "data": _execute(db, name, args, observed_only)}
    except (AnalysisError, OSError, duckdb.Error) as exc:
        if isinstance(exc, Unavailable) or str(exc).startswith("No available evidence"):
            category = "unavailable"
        elif isinstance(exc, AnalysisError) and str(exc).startswith(("Conflicting", "Ambiguous")):
            category = "conflicting"
        else:
            category = "invalid_evidence"
        return {"ok": False, "error": {"category": category}}


def _redact(value: str) -> str:
    value = re.sub(r"(?i)\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b", "[REDACTED]", value)
    value = re.sub(
        r"(?i)\b(?:bearer|basic)\s+\S+|\b(?:sk-|gh[pousr]_|github_pat_|hf_|xox[baprs]-)\S+"
        r"|\beyJ[\w-]+\.[\w-]+\.[\w-]+",
        "[REDACTED]",
        value,
    )
    value = re.sub(
        r"""(?is)(?:api[_ -]?key|token|password|secret|authorization)["']?\s*[:=].*""",
        "[REDACTED]",
        value,
    )
    return re.sub(r"https?://\S+", "[REDACTED]", value, flags=re.I)


def _value(row: dict) -> str:
    return row["result"].get("display_value", row["result"]["value"])


def _citation(row: dict, call_id: str) -> dict:
    keys = (
        "ticker",
        "cik",
        "metric",
        "fiscal_year",
        "period",
        "accession",
        "filing_url",
        "facts",
        "bundle_ids",
        "available_from",
        "filed",
        "as_of",
        "time_basis",
    )
    return {
        **{k: row[k] for k in keys if k in row},
        "tool_call_id": call_id,
        "value": _value(row),
        "unit": row["result"]["unit"],
        "exact_value": row["result"]["value"],
    }


def _render(rows: list[tuple[str, dict]], operation: str) -> dict:
    """Use the signed decimal and the original unit. No model prose is a verified answer."""
    if not rows:
        raise AnalysisError("Missing tool results")
    if len({(r["ticker"], r["fiscal_year"], r["metric"]) for _, r in rows}) != len(rows):
        raise AnalysisError("Duplicate numerical claim")
    comparable([r for _, r in rows])
    if len({r["metric"] for _, r in rows}) != 1:
        raise AnalysisError("Mixed metrics in answer")
    peers = []
    if operation in ("highest", "lowest"):
        if len(rows) < 2 or len({r["fiscal_year"] for _, r in rows}) != 1:
            raise AnalysisError("Ranking requires a common fiscal year and multiple companies")
        extreme = max if operation == "highest" else min
        best = extreme(Decimal(row["result"]["value"]) for _, row in rows)
        peers = [_citation(r, key) for key, r in rows]
        rows = [(key, r) for key, r in rows if Decimal(r["result"]["value"]) == best]
    parts, citations = [], []
    for key, row in rows:
        cite = _citation(row, key)
        value, unit = cite["value"], cite["unit"]
        amount = value + ("%" if unit == "percent" else " " + unit)
        ticker, year, metric = cite["ticker"], cite["fiscal_year"], cite["metric"].replace("_", " ")
        if peers:
            phrase = f"{ticker} had the {operation} FY{year} {metric}"
        else:
            # Preserve the original short single-company margin answer.
            phrase = f"{ticker} FY{year}" + ("" if metric == "net profit margin" else " " + metric)
        parts.append(f"{phrase}: {amount}.")
        citations.append(cite)
    return {
        "status": "success",
        "termination_reason": "completed",
        "answer": " ".join(parts),
        "citations": citations,
        "comparison_evidence": peers,
    }


def _finish(
    response: ModelResponse, results: dict, question: str | Plan, *, legacy=False, rc2=False
) -> dict:
    successful, failed = [], []
    for key, content in results.items():
        if not content["ok"]:
            failed.append(content["error"]["category"])
            continue
        data = content["data"]
        for item in data.get("companies", [data]):
            if "result" in item:
                successful.append((key, item))
    if set(failed) - {"unavailable"}:
        raise AnalysisError("Conflicting or invalid financial evidence")
    if response.operation == "abstain" or failed:
        if response.claims or response.answer is not None:
            raise AnalysisError("Unsupported numerical claim")
        message = (
            "Unsupported question. Specify one annual metric, explicit "
            "tickers and fiscal years. Forecasts and advice are outside scope."
        )
        if failed:
            message = "Evidence unavailable for the requested companies, years and cutoff."
        elif (
            not legacy and isinstance(question, str) and (issue := intent_issue(question, rc2=rc2))
        ):
            message = issue[1]
        elif isinstance(question, str) and INLINE_CUTOFF.search(question):
            message = (
                "Set the information cutoff separately in the dashboard or with --as-of. "
                "Use only fiscal years in the question."
            )
        return {
            "status": "success",
            "termination_reason": "abstained_unavailable" if failed else "abstained_unsupported",
            **(
                {"scope_guard": response.scope_guard}
                if not failed and response.scope_guard is not None
                else {}
            ),
            "answer": message,
            "citations": [],
            "comparison_evidence": [],
        }
    if not successful or not (response.operation or response.claims):
        raise AnalysisError("Unsupported numerical claim")
    operation = response.operation or "report"
    if (
        isinstance(question, str)
        and re.search(r"\b(?:USD|dollars?)\b", question, re.I)
        and any(f["unit"] != "USD" for _, row in successful for f in row["facts"].values())
    ):
        raise AnalysisError("Requested currency differs from the evidence")
    expected = _render(successful, operation)
    if response.answer is not None:
        # Trusted extensions may submit only the exact canonical text and claims.
        claims = tuple(
            {"tool_call_id": key, "ticker": r["ticker"], "value": _value(r)}
            for key, r in successful
        )
        if response.claims != claims or response.answer != expected["answer"]:
            raise AnalysisError("Unsupported numerical claim")
    # Check scope again for multi-turn adapters and during offline replay.
    plan = Plan(
        operation,
        successful[0][1]["metric"],
        tuple(dict.fromkeys(row["ticker"] for _, row in successful)),
        tuple(dict.fromkeys(row["fiscal_year"] for _, row in successful)),
    )
    if len(successful) != len(plan.tickers) * len(plan.years) or not plan.matching_tickers(
        question, legacy=legacy, rc2=rc2
    ):
        raise AnalysisError("Financial result does not match question scope")
    return expected


@dataclass(frozen=True)
class Budget:
    max_model_turns: int = 4
    max_tool_calls: int = 5
    deadline_seconds: float = 20.0
    max_retries: int = 0
    max_tokens: int = 8192

    def validate(self):
        for value, low, high in (
            (self.max_model_turns, 1, 16),
            (self.max_tool_calls, 1, 32),
            (self.max_retries, 0, 2),
            (self.max_tokens, 1, 1000000),
        ):
            if type(value) is not int or not low <= value <= high:
                raise AnalysisError("Invalid execution budget")
        if (
            type(self.deadline_seconds) not in (int, float)
            or not math.isfinite(self.deadline_seconds)
            or not 0 < self.deadline_seconds <= 300
        ):
            raise AnalysisError("Invalid execution deadline")


# A timed-out third-party adapter cannot be force-killed safely in Python. Bound lingering
# workers too. Built-ins additionally have transport or subprocess timeouts.
_WORKERS = BoundedSemaphore(4)


def _bounded(action, seconds: float):
    if seconds <= 0:
        raise AnalysisError("Execution deadline exceeded")
    if not _WORKERS.acquire(blocking=False):
        raise AnalysisError("Execution worker limit reached")
    result = Queue(maxsize=1)

    def work():
        try:
            item = (True, action())
        except Exception as exc:
            item = (False, exc)
        finally:
            _WORKERS.release()
        result.put(item)

    Thread(target=work, daemon=True).start()
    try:
        ok, value = result.get(timeout=seconds)
    except Empty as exc:
        raise AnalysisError("Execution deadline exceeded") from exc
    if not ok:
        raise value
    return value


def _read_tool(path: Path, call: ToolCall, observed_only: bool) -> dict:
    with connect(path, read_only=True) as db:
        return _tool_result(db, call.name, call.arguments, observed_only)


@dataclass
class RunState:
    cutoff: str
    budget: Budget
    start: float = field(default_factory=time.monotonic)
    events: list[dict] = field(default_factory=list)
    seen: set[str] = field(default_factory=set)
    results: dict[str, dict] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)
    retries: int = 0
    rejected: dict | None = None

    def remaining(self) -> float:
        remaining = self.budget.deadline_seconds - (time.monotonic() - self.start)
        if remaining <= 0:
            raise AnalysisError("Execution deadline exceeded")
        return remaining

    def elapsed(self) -> int:
        return int((time.monotonic() - self.start) * 1000)

    def account(self, usage: dict | None):
        if usage is not None:
            if (
                not isinstance(usage, dict)
                or set(usage) - {"prompt_tokens", "completion_tokens", "total_tokens"}
                or any(type(v) is not int or v < 0 for v in usage.values())
            ):
                raise AnalysisError("Invalid model token usage")
            for k, v in usage.items():
                self.usage[k] = self.usage.get(k, 0) + v
            if (
                max(
                    self.usage.get("total_tokens", 0),
                    self.usage.get("prompt_tokens", 0) + self.usage.get("completion_tokens", 0),
                )
                > self.budget.max_tokens
            ):
                raise AnalysisError("Token budget exceeded")

    def validate(self, response: ModelResponse):
        if (
            not isinstance(response, ModelResponse)
            or not isinstance(response.tool_calls, tuple)
            or not isinstance(response.claims, tuple)
            or response.operation not in (*OPERATIONS, None)
            or response.scope_guard is not None
            and (type(response.scope_guard) is not bool or response.operation != "abstain")
        ):
            raise AnalysisError("Invalid model response")
        self.account(response.usage)
        if response.answer is not None:
            if (
                response.tool_calls
                or response.operation is not None
                or not isinstance(response.answer, str)
                or len(response.answer) > 2000
            ):
                raise AnalysisError("Invalid final answer")
        elif response.claims or response.operation == "abstain" and response.tool_calls:
            raise AnalysisError("Invalid model response fields")
        elif not response.tool_calls and response.operation is None:
            raise AnalysisError("Model returned neither tool calls nor answer")
        if len(self.seen) + len(response.tool_calls) > self.budget.max_tool_calls:
            raise AnalysisError("Tool-call budget exceeded")
        ids = set(self.results)
        for call in response.tool_calls:
            if (
                not isinstance(call, ToolCall)
                or not isinstance(call.id, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", call.id)
                or _redact(call.id) != call.id
                or call.id in ids
            ):
                raise AnalysisError("Invalid or repeated tool-call identifier")
            ids.add(call.id)
            args = _validate(call.name, call.arguments, self.cutoff)
            canonical = {**args, "as_of": timestamp(self.cutoff).isoformat()}
            if "tickers" in canonical:
                canonical["tickers"] = sorted(canonical["tickers"])
            signature = json.dumps([call.name, canonical], sort_keys=True)
            if signature in self.seen:
                raise AnalysisError("Duplicate tool call")
            self.seen.add(signature)

    def generate(self, model: Model, messages: list[dict]) -> ModelResponse:
        while True:
            remaining = self.remaining()

            def invoke(timeout=remaining):
                args = (copy.deepcopy(messages), copy.deepcopy(TOOL_SCHEMAS))
                if isinstance(model, AppleModel | HTTPModel):
                    return model.respond(*args, timeout=timeout)
                return model.respond(*args)

            try:
                response = _bounded(invoke, remaining)
            except InvalidGeneration as exc:
                self.rejected = {
                    "schema": "truncated" if exc.truncated else "invalid",
                    "retained_fields": retained_fields(exc.fields),
                    "parsed_plan": None,
                    "semantic_scope": "not_evaluated",
                }
                self.account(exc.usage)
                reason = "Truncated provider output" if exc.truncated else "Invalid provider plan"
                raise AnalysisError(reason) from exc
            except RetryableError as exc:
                if self.retries >= self.budget.max_retries:
                    raise AnalysisError("Provider unreachable or retry budget exhausted") from exc
                self.retries += 1
                self.events.append(
                    {"kind": "retry", "attempt": self.retries, "elapsed_ms": self.elapsed()}
                )
                time.sleep(min(0.2 * self.retries, self.remaining()))
                continue
            except AnalysisError as exc:
                if isinstance(model, (AppleModel, HTTPModel, ScriptedModel)) or str(exc) in {
                    "Execution deadline exceeded",
                    "Execution worker limit reached",
                }:
                    raise
                raise AnalysisError("Provider execution failed") from exc
            except Exception as exc:
                raise AnalysisError("Provider execution failed") from exc
            self.remaining()
            if isinstance(response, ModelResponse) and response.proposal is not None:
                # Never write an unvalidated proposal supplied by an extension.
                reviewed = review_proposal(response, messages[0]["content"], self.cutoff)
                self.rejected = {**reviewed, "proposal": response.proposal}
            self.validate(response)
            self.rejected = None
            return response


def run_agent(
    question: str | Plan,
    db_path: Path,
    *,
    as_of: str,
    model: Model | None = None,
    budget: Budget = Budget(),
    observed_only: bool = False,
    interactive: bool = False,
) -> tuple[dict, dict]:
    """Return a public result and a sealed trace. Record structured decisions only."""
    from financial_evidence_engine.traces import seal

    timestamp(as_of)
    budget.validate()
    structured = isinstance(question, Plan)
    if structured:
        if model is not None or interactive:
            raise AnalysisError("A structured request already supplies its operation")
        question = question.structured()
    label = question.caption() if structured else question
    if not isinstance(label, str) or not label.strip() or len(label) > 2000:
        raise AnalysisError("Invalid question")
    if not structured:
        question = label = _redact(question)
    model = model or ScriptedModel()
    state = RunState(as_of, budget)
    messages = [{"role": "user", "content": label}, {"role": "config", "content": as_of}]
    if interactive:
        messages[1]["interactive"] = True
    run_id = uuid4().hex
    try:
        for turn in range(1, budget.max_model_turns + 1):
            if structured:
                response = question.response(question, as_of)
                state.validate(response)
            else:
                response = state.generate(model, messages)
            if response.answer is not None:
                _finish(response, state.results, question)  # Do not log invalid free-form text.
            state.events.append(
                {
                    "kind": "model",
                    "turn": turn,
                    "response": asdict(response),
                    **(
                        {"review": review_proposal(response, question, as_of)}
                        if response.proposal is not None
                        else {}
                    ),
                    "elapsed_ms": state.elapsed(),
                }
            )
            for call in response.tool_calls:
                state.events.append({"kind": "validation", "id": call.id, "status": "pass"})
                content = _bounded(
                    lambda c=call: _read_tool(db_path, c, observed_only), state.remaining()
                )
                state.remaining()
                state.results[call.id] = content
                messages.append(
                    {"role": "tool", "tool_call_id": call.id, "name": call.name, "content": content}
                )
                state.events.append(
                    {
                        "kind": "tool",
                        "id": call.id,
                        "name": call.name,
                        "arguments": call.arguments,
                        "result": content,
                        "elapsed_ms": state.elapsed(),
                    }
                )
            if response.operation is not None or response.answer is not None:
                outcome = _finish(response, state.results, question)
                state.remaining()
                break
        else:
            raise AnalysisError("Model-turn budget exceeded")
    except (AnalysisError, OSError, duckdb.Error) as exc:
        reason = str(exc) if isinstance(exc, AnalysisError) else "Financial database unavailable"
        outcome = {
            "status": "failure",
            "termination_reason": reason,
            "error": {"type": type(exc).__name__, "message": reason},
        }
        state.events.append(
            {
                "kind": "failure",
                "reason": reason,
                "elapsed_ms": state.elapsed(),
                **({"review": state.rejected} if state.rejected else {}),
            }
        )
    outcome.update(run_id=run_id, elapsed_ms=state.elapsed(), usage=state.usage or None)
    name = _redact(str(model.name))[:160]
    trace = seal(
        {
            "version": 2,
            "intent_policy": INTENT_POLICY,
            **({"structured_request": question.to_dict()} if structured else {}),
            "interactive": interactive,
            "scope_supplied": interactive and isinstance(model, (AppleModel, HTTPModel)),
            "observed_only": observed_only,
            "run_id": run_id,
            "question": label,
            "as_of": as_of,
            "provider": "structured-request" if structured else name,
            "kind": "reference" if structured else getattr(model, "kind", "custom"),
            "budget": asdict(budget),
            "tool_schemas": TOOL_SCHEMAS,
            "events": state.events,
            "final": {k: v for k, v in outcome.items() if k != "run_id"},
        }
    )
    return outcome, trace


def interactive_run(question: str, db_path: Path, *, peers=None, **options):
    """Resolve interactive requests separately from immutable benchmark inputs."""
    from financial_evidence_engine.traces import seal

    if not isinstance(question, str) or not question.strip() or len(question) > 2000:
        raise AnalysisError("Invalid question")
    original = _redact(question)
    if paired_question(original) and (
        options.get("model") is None or type(options["model"]) is ScriptedModel
    ):
        from financial_evidence_engine.execution import _composed_record

        options.get("budget", Budget()).validate()
        # Workspace peers are defaults for implicit rankings. A pair is self-contained.
        with connect(db_path, read_only=True) as db:
            record = _composed_record(
                db, original, options["as_of"], options.get("observed_only", False)
            )
        trace = record["trajectory"]
        return {**trace["final"], "run_id": trace["run_id"]}, trace
    with connect(db_path, read_only=True) as db:
        companies = db.execute("""SELECT DISTINCT t.ticker,t.cik,c.name
        FROM ticker_observations t JOIN companies c USING(cik) ORDER BY t.ticker""").fetchall()
    resolved = (
        bind_companies(original, companies, peers) if companies or peers is not None else original
    )
    outcome, trace = run_agent(resolved, db_path, interactive=True, **options)
    if resolved != original:
        trace.pop("sha256")
        symbols = set(tickers_in(resolved))
        # Preserve the subset of the resolver catalog used to interpret the input.
        bindings = [row for row in companies if row[0] in symbols]
        trace = seal({**trace, "requested_question": original, "bindings": bindings})
    return outcome, trace


def ask(
    question: str,
    db_path: Path,
    *,
    as_of: str,
    model: Model | None = None,
    budget: Budget = Budget(),
    observed_only: bool = False,
    trajectory_path: Path | None = None,
) -> dict:
    from financial_evidence_engine.traces import append_record

    output, trace = interactive_run(
        question, db_path, as_of=as_of, model=model, budget=budget, observed_only=observed_only
    )
    if trajectory_path is not None:
        append_record(trajectory_path, trace)
    return output


def replay_trajectory(path: Path, db_path: Path) -> list[dict]:
    from financial_evidence_engine.traces import read_records, replay_record

    return [replay_record(record, db_path) for record in read_records(path)]
