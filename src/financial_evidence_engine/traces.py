"""Bounded JSONL records and independent replay of the public decision sequence."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator
from dataclasses import asdict, replace
from pathlib import Path

from financial_evidence_engine.analyst import (
    Budget,
    RunState,
    _finish,
    _tool_result,
    _validate,
)
from financial_evidence_engine.evidence import AnalysisError, read_json, timestamp
from financial_evidence_engine.planning import (
    RC2_POLICY,
    TOOL_SCHEMAS,
    ModelResponse,
    ToolCall,
    review_proposal,
    trace_request,
)
from financial_evidence_engine.store import connect

MAX_RECORD = 4 * 1024 * 1024


def canonical(data: object) -> bytes:
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def digest(data: object) -> str:
    return hashlib.sha256(canonical(data)).hexdigest()


def seal(data: dict) -> dict:
    """Local integrity only. The replay step checks against independent source bytes."""
    return json.loads(canonical({**data, "sha256": digest(data)}))


def append_record(path: Path, data: dict) -> None:
    line = canonical(data) + b"\n"
    if len(line) > MAX_RECORD:
        raise AnalysisError("Trajectory exceeds size limit")
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags, 0o600), "ab", buffering=0) as stream:
        if stream.write(line) != len(line):
            raise AnalysisError("Incomplete trajectory write")


def read_records(path: Path) -> Iterator[dict]:
    with path.open("rb") as stream:
        count = 0
        while raw := stream.readline(MAX_RECORD + 1):
            if len(raw) > MAX_RECORD:
                raise AnalysisError("Trajectory exceeds size limit")
            read_json(raw)  # Reject duplicate fields and nonstandard constants.
            item = json.loads(raw)
            if not isinstance(item, dict):
                raise AnalysisError("Invalid trajectory")
            count += 1
            yield item
        if not count:
            raise AnalysisError("Empty trajectory file")


def restore_response(value: dict) -> ModelResponse:
    return ModelResponse(
        tool_calls=tuple(ToolCall(**call) for call in value["tool_calls"]),
        answer=value["answer"],
        claims=tuple(value["claims"]),
        operation=value["operation"],
        usage=value["usage"],
        scope_guard=value.get("scope_guard"),
        proposal=value.get("proposal"),
    )


def _legacy(record: dict, db) -> dict:
    """Version 1 captured tools only. Never eligible for training or reward."""
    if "sha256" in record or "as_of" in record or "version" in record:
        raise AnalysisError("Unsupported trajectory version")
    for event in record["events"]:
        if event["kind"] != "tool":
            continue
        args = _validate(event["name"], event["arguments"])
        result = _tool_result(db, event["name"], args)
        if result["ok"]:
            data = result["data"]
            for row in data.get("companies", [data]):
                row.pop("time_basis", None)
                row.pop("acceptance_datetime_raw", None)
                for fact in row.get("facts", {}).values():
                    fact.pop("retrieved_at", None)
        else:
            result["error"]["message"] = event["result"]["error"]["message"]
        if result != event["result"]:
            raise AnalysisError("Legacy trajectory tool result diverged")
    return {"run_id": record["run_id"], "tool_replay": "pass", "answer_replay": "legacy_unverified"}


def _replay(record: dict, db) -> dict:
    if record.get("version") != 2:
        return _legacy(record, db)
    payload = {k: v for k, v in record.items() if k != "sha256"}
    if digest(payload) != record["sha256"] or record["tool_schemas"] != TOOL_SCHEMAS:
        raise AnalysisError("Trajectory digest or tool schema diverged")
    if (
        type(record.get("observed_only", False)) is not bool
        or not isinstance(record["question"], str)
        or not 1 <= len(record["question"]) <= 2000
    ):
        raise AnalysisError("Malformed trajectory request")
    timestamp(record["as_of"])
    question = trace_request(record)
    legacy = "intent_policy" not in record
    state = RunState(record["as_of"], Budget(**record["budget"]))
    state.budget.validate()
    events = iter(record["events"])
    turn = 0
    final = None
    failure = None
    for event in events:
        if final is not None or failure is not None:
            raise AnalysisError("Unexpected events after termination")
        if event["kind"] == "retry":
            state.retries += 1
            if event["attempt"] != state.retries or state.retries > state.budget.max_retries:
                raise AnalysisError("Trajectory retry budget diverged")
            continue
        if event["kind"] == "failure":
            failure = event["reason"]
            continue
        turn += 1
        if event["kind"] != "model" or event["turn"] != turn or turn > state.budget.max_model_turns:
            raise AnalysisError("Trajectory model turns diverged")
        response = restore_response(event["response"])
        packet = asdict(response)
        if "scope_guard" not in event["response"]:
            # Earlier v2 records have no attribution for unsupported decisions.
            packet.pop("scope_guard")
        if "proposal" not in event["response"]:
            packet.pop("proposal")  # Older v2 traces cannot attribute the original plan.
        if response.proposal is not None:
            checked = response
            if "scope_guard" not in event["response"] and response.operation == "abstain":
                checked = replace(
                    response, scope_guard=event["review"]["semantic_scope"] == "rejected"
                )
            review = review_proposal(
                checked,
                question,
                record["as_of"],
                legacy=legacy,
                rc2=record.get("intent_policy") == RC2_POLICY,
            )
            if canonical(review) != canonical(event.get("review")):
                raise AnalysisError("Trajectory proposal validation diverged")
        elif "review" in event:
            raise AnalysisError("Missing trajectory proposal")
        if canonical(packet) != canonical(event["response"]):
            raise AnalysisError("Trajectory model response schema diverged")
        state.validate(response)
        for call in response.tool_calls:
            validation = next(events)
            if validation != {"kind": "validation", "id": call.id, "status": "pass"}:
                raise AnalysisError("Trajectory validation diverged")
            tool = next(events)
            if tool["kind"] == "failure":
                failure = tool["reason"]
                break
            if (
                tool["kind"] != "tool"
                or tool["id"] != call.id
                or tool["name"] != call.name
                or canonical(tool["arguments"]) != canonical(call.arguments)
            ):
                raise AnalysisError("Trajectory tool sequence diverged")
            observed = _tool_result(
                db, call.name, call.arguments, record.get("observed_only", False)
            )
            if canonical(observed) != canonical(tool["result"]):
                raise AnalysisError("Trajectory tool result diverged")
            state.results[call.id] = observed
        if failure is None and (response.operation is not None or response.answer is not None):
            try:
                final = _finish(
                    response,
                    state.results,
                    question,
                    legacy=legacy,
                    rc2=record.get("intent_policy") == RC2_POLICY,
                )
            except AnalysisError as exc:
                recorded = next(events, {})
                if recorded.get("kind") != "failure" or recorded.get("reason") != str(exc):
                    raise AnalysisError("Trajectory failure diverged") from exc
                failure = str(exc)
    reported = record["final"]
    if failure is not None:
        if reported["status"] != "failure" or failure != reported["termination_reason"]:
            raise AnalysisError("Trajectory failure status diverged")
        answer_status = "failed_run"
    else:
        outcome = {k: v for k, v in reported.items() if k not in ("elapsed_ms", "usage")}
        if (
            final is None
            or canonical(final) != canonical(outcome)
            or (state.usage or None) != reported["usage"]
        ):
            raise AnalysisError("Trajectory answer or citations diverged")
        answer_status = "pass"
    return {"run_id": record["run_id"], "tool_replay": "pass", "answer_replay": answer_status}


def replay_record(record: dict, db_path: Path) -> dict:
    try:
        with connect(db_path, read_only=True) as db:
            if record.get("kind") == "composition":
                from financial_evidence_engine.execution import execution_record

                execution_record(db, record)
                result = {
                    "run_id": record["run_id"],
                    "tool_replay": "graph",
                    "answer_replay": "pass",
                }
            else:
                result = _replay(record, db)
            if "intent_policy" not in record or record["intent_policy"] == RC2_POLICY:
                result["scope_check"] = "legacy_recorded_scope_only"
            return result
    except (
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        IndexError,
        StopIteration,
        RecursionError,
        OverflowError,
    ) as exc:
        raise AnalysisError("Malformed trajectory") from exc
