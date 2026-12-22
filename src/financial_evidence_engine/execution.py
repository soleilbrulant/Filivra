"""One annual financial execution contract for the package, CLI and workbench."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

from financial_evidence_engine.analysis import AVAILABILITY, POLICY, MissingInput
from financial_evidence_engine.analyst import (
    Budget,
    _finish,
    _redact,
    _tool_result,
    interactive_run,
    run_agent,
)
from financial_evidence_engine.composition import (
    PAIRED_VERSION,
    RESEARCH_VERSION,
    Composition,
    evaluate,
    interpret,
    is_composed_question,
    parse_question,
)
from financial_evidence_engine.evidence import AnalysisError, timestamp
from financial_evidence_engine.planning import (
    INTENT_POLICY,
    RC2_POLICY,
    TICKER,
    Model,
    Plan,
    ScriptedModel,
    bind_companies,
    intent_issue,
    paired_question,
    parsed_proposal,
    requested_plan,
    retained_fields,
    review_proposal,
    tickers_in,
    trace_request,
)
from financial_evidence_engine.proof import analysis_export, filings_for_review
from financial_evidence_engine.store import (
    _validated,
    calculate_metric,
    candidates,
    captured_at,
    connect,
    metric_inputs,
)
from financial_evidence_engine.traces import (
    MAX_RECORD,
    _replay,
    canonical,
    digest,
    restore_response,
    seal,
)

FORMAT = "fee-execution-v1"
ENGINE = "financial-evidence-engine/0.1.0+execution.1"
RC2_ENGINE = "financial-evidence-engine/intent.2"
INTENT_ENGINE = "financial-evidence-engine/intent.3"
MAX_BUNDLES = 32
COMPOSED_FORMAT = "fee-execution-v2"
COMPOSED_ENGINE = "financial-evidence-engine/0.1.0+composition.1"
RESEARCH_FORMAT = "fee-execution-v3"
RESEARCH_ENGINE = "financial-evidence-engine/1.0.0rc1"
PAIRED_FORMAT = "fee-execution-v4"
GRAPH_FORMATS = (COMPOSED_FORMAT, RESEARCH_FORMAT, PAIRED_FORMAT)


def execute(
    db_path: Path,
    request: str | Plan | Composition,
    *,
    as_of: str,
    observed_only: bool = False,
    model: Model | None = None,
    budget: Budget | None = None,
    peers=None,
    output: Path | None = None,
) -> dict:
    """Run once, validate the resulting public trace and optionally freeze its evidence."""
    if type(observed_only) is not bool:
        raise AnalysisError("Invalid execution clock")
    if output is not None and (output.exists() or output.is_symlink()):
        raise AnalysisError("Choose a new execution output file")
    use_agent = paired_question(request) and model is not None and type(model) is not ScriptedModel
    if isinstance(request, Composition) or is_composed_question(request) and not use_agent:
        if paired_question(request) and type(model) is ScriptedModel:
            model = None
        if model is not None or peers is not None or budget is not None:
            raise AnalysisError("Composed requests have fixed bounds and an explicit universe")
        original = request.to_dict() if isinstance(request, Composition) else request
        with connect(db_path, read_only=True) as db:
            record = _composed_record(db, original, as_of, observed_only)
            return _publish(db, record, output)
    options = dict(as_of=as_of, observed_only=observed_only, budget=budget or Budget())
    if isinstance(request, Plan):
        if model is not None or peers is not None:
            raise AnalysisError("A structured request already supplies the plan and peers")
        _, trace = run_agent(request, db_path, **options)
    else:
        _, trace = interactive_run(request, db_path, model=model, peers=peers, **options)
    with connect(db_path, read_only=True) as db:
        return _publish(db, execution_record(db, trace), output)


def _publish(db, record, output):
    if output is not None:
        from financial_evidence_engine.portable import _save

        _save(db, record, output)
    return record


def _scope(trace: dict) -> Plan | None:
    """Recheck name binding and grammar independently of the model's chosen operation."""
    text = trace_request(trace)
    if isinstance(text, Plan):
        return text
    legacy = "intent_policy" not in trace
    original = trace.get("requested_question", text)
    if (
        not isinstance(original, str)
        or not 1 <= len(original) <= 2000
        or _redact(original) != original
        or _redact(text) != text
    ):
        raise AnalysisError("Invalid execution question")
    if "requested_question" in trace:
        bindings = trace["bindings"]
        if not isinstance(bindings, list) or len(bindings) > 10:
            raise AnalysisError("Invalid issuer bindings")
        for symbol, cik, name in bindings:
            if (
                not TICKER.fullmatch(symbol)
                or not re.fullmatch(r"[0-9]{10}", cik)
                or not int(cik)
                or not isinstance(name, str)
                or not 1 <= len(name) <= 512
            ):
                raise AnalysisError("Invalid issuer binding")
        if (
            not trace["interactive"]
            or original == text
            or bind_companies(original, bindings, tickers_in(text)) != text
        ):
            raise AnalysisError("Original question and issuer resolution diverged")
    elif "bindings" in trace:
        raise AnalysisError("Unexpected issuer bindings")
    try:
        proposed = requested_plan(text, legacy=legacy, rc2=trace.get("intent_policy") == RC2_POLICY)
    except AnalysisError:
        return None
    matched = proposed.matching_tickers(
        text, legacy=legacy, rc2=trace.get("intent_policy") == RC2_POLICY
    )
    return replace(proposed, tickers=matched) if matched else None


def pin_evidence(db, trace: dict) -> dict:
    """Pin candidate membership when the workbench saves a question for later export."""
    if trace.get("kind") == "composition":
        return trace  # Already bound by the operation graph and its evidence digest.
    plan = _scope(trace)
    keys = [
        (key, checksum)
        for symbol in (plan.tickers if plan else ())
        for year in plan.years
        for key, _, _, checksum, _, _ in candidates(db, symbol, year)
    ]
    payload = {key: value for key, value in trace.items() if key != "sha256"}
    return seal({**payload, "evidence_set_sha256": digest(keys)})


def _inventory(db, plan: Plan | Composition | None, trace: dict) -> list[dict]:
    """Include exclusions for audit. No excluded value feeds a claim."""
    if plan is None:
        return []
    cutoff = timestamp(trace["as_of"])
    observations = []
    for ticker in plan.tickers:
        for year in plan.years:
            if isinstance(plan, Composition) and (ticker, year) not in plan.selections:
                continue
            for key, path, query, checksum, boundary, accession in candidates(db, ticker, year):
                if len(observations) >= MAX_BUNDLES:
                    raise AnalysisError("Reduce the evidence scope for a portable execution")
                item = _validated(db, key, Path(path), query, checksum)
                captured = captured_at(item)
                reasons = []
                if timestamp(boundary) > cutoff:
                    reasons.append("filing_after_cutoff")
                if trace["observed_only"] and captured > cutoff:
                    reasons.append("capture_after_cutoff")
                if (
                    isinstance(plan, Plan)
                    and not metric_inputs(plan.metric) <= item["facts"].keys()
                ):
                    reasons.append("missing_operands")
                if isinstance(plan, Plan) and not reasons:
                    try:
                        calculate_metric(plan.metric, item["facts"])
                    except MissingInput:
                        reasons.append("undefined_calculation")
                    except AnalysisError:
                        reasons.append("incompatible_calculation")
                observations.append(
                    {
                        "bundle_id": key,
                        "result_sha256": checksum,
                        "ticker": ticker,
                        "cik": item["company"]["cik"],
                        "name": item["company"]["name"],
                        "fiscal_year": year,
                        "accession": accession,
                        "filing_url": item["filing"]["source_url"],
                        "available_from": boundary,
                        "captured_at": captured.isoformat(),
                        "currency": item["facts"]["revenue"]["unit"],
                        "exclusions": reasons,
                    }
                )
    return observations


def _request(trace, scope, observations):
    identities = []
    for symbol in scope.tickers if scope else ():
        found = {
            (o["cik"], o["name"])
            for o in observations
            if o["ticker"] == symbol and not o["exclusions"]
        }
        declared = {(cik, name) for t, cik, name in trace.get("bindings", []) if t == symbol}
        if declared and found and found != declared:
            raise AnalysisError("Resolved identity disagrees with preserved evidence")
        identities.append(
            {
                "ticker": symbol,
                "ciks": sorted({cik for cik, _ in found}),
                "evidence": "resolved" if len(found) == 1 else "ambiguous" if found else "absent",
            }
        )
    original = trace.get("requested_question", trace["question"])
    if trace["kind"] == "reference":
        if not scope or scope.caption() != original or trace["interactive"]:
            raise AnalysisError("Structured request diverged")
        original = scope.to_dict()
    return {
        "original": original,
        "resolved_question": trace["question"],
        "scope": scope.to_dict() if scope else None,
        "issuers": identities,
        "as_of": timestamp(trace["as_of"]).isoformat(),
        "observed_only": trace["observed_only"],
        "filing_policy": POLICY,
        "availability": AVAILABILITY,
        "period": "issuer fiscal year, original 10-K, US-GAAP",
        "currency": "USD"
        if "structured_request" not in trace
        and re.search(r"\b(?:USD|dollars?)\b", trace["question"], re.I)
        else "single reported currency, no conversion",
        "input_units": sorted({o["currency"] for o in observations if not o["exclusions"]}),
        "data_basis": "retained SEC snapshots, no historical vintage reconstruction",
    }


def _validate_public_trace(trace):
    required = {
        "version",
        "interactive",
        "scope_supplied",
        "observed_only",
        "run_id",
        "question",
        "as_of",
        "provider",
        "kind",
        "budget",
        "tool_schemas",
        "events",
        "final",
        "sha256",
    }
    optional = {
        "requested_question",
        "bindings",
        "evidence_set_sha256",
        "rerun_of",
        "intent_policy",
        "structured_request",
    }
    request = trace_request(trace)
    legacy = "intent_policy" not in trace
    fields = {
        "retry": {"attempt", "elapsed_ms"},
        "model": {"turn", "response", "review", "elapsed_ms"},
        "validation": {"id", "status"},
        "tool": {"id", "name", "arguments", "result", "elapsed_ms"},
        "failure": {"reason", "elapsed_ms"},
    }
    if (
        not required <= trace.keys() <= required | optional
        or any(
            not isinstance(trace[k], str)
            or not 1 <= len(trace[k]) <= 160
            or _redact(trace[k]) != trace[k]
            for k in ("provider", "kind")
        )
        or any(
            not re.fullmatch("[a-f0-9]{64}", trace[k])
            for k in ("rerun_of", "evidence_set_sha256")
            if k in trace
        )
        or trace["scope_supplied"]
        and not trace["interactive"]
    ):
        raise AnalysisError("Invalid portable trajectory fields")
    elapsed = 0
    for event in [*trace["events"], trace["final"]]:
        if "elapsed_ms" in event:
            if type(event["elapsed_ms"]) is not int or event["elapsed_ms"] < elapsed:
                raise AnalysisError("Invalid trajectory timing")
            elapsed = event["elapsed_ms"]
    for event in trace["events"]:
        kind = event["kind"]
        extras = {"review"} if kind == "failure" and "review" in event else set()
        if kind not in fields or set(event) != {"kind"} | fields[kind] | extras:
            raise AnalysisError("Invalid portable event fields")
        if kind == "failure" and extras:
            review = event["review"]
            if "proposal" in review:
                plan = parsed_proposal(review["proposal"], trace["question"])
                proposed = replace(
                    plan.response(
                        request,
                        trace["as_of"],
                        legacy=legacy,
                        rc2=trace.get("intent_policy") == RC2_POLICY,
                    ),
                    proposal=review["proposal"],
                )
                expected = {
                    **review_proposal(
                        proposed,
                        request,
                        trace["as_of"],
                        legacy=legacy,
                        rc2=trace.get("intent_policy") == RC2_POLICY,
                    ),
                    "proposal": review["proposal"],
                }
            else:
                expected = {
                    "schema": "truncated" if review["schema"] == "truncated" else "invalid",
                    "retained_fields": retained_fields(review["retained_fields"]),
                    "parsed_plan": None,
                    "semantic_scope": "not_evaluated",
                }
            if canonical(expected) != canonical(review):
                raise AnalysisError("Invalid recorded proposal rejection")
    final = trace["final"]
    if "elapsed_ms" not in final or "usage" not in final:
        raise AnalysisError("Invalid portable outcome")
    usage = final["usage"]
    if usage is not None and (
        not isinstance(usage, dict)
        or set(usage) - {"prompt_tokens", "completion_tokens", "total_tokens"}
        or any(type(n) is not int or n < 0 for n in usage.values())
    ):
        raise AnalysisError("Invalid reported token usage")
    reason = final["termination_reason"]
    invalid = {"Invalid provider plan": "invalid", "Truncated provider output": "truncated"}
    if reason in invalid and trace["events"][-1].get("review", {}).get("schema") != invalid[reason]:
        raise AnalysisError("Missing invalid proposal attribution")


def _decision(trace):
    """Portable v1 accepts the built-in single structured decision, never arbitrary tools."""
    if (
        type(trace.get("version")) is not int
        or trace["version"] != 2
        or len(canonical(trace)) > MAX_RECORD
        or not re.fullmatch(r"[a-f0-9]{32}", trace["run_id"])
        or not isinstance(trace["events"], list)
        or not 1 <= len(trace["events"]) <= 16
        or any(
            type(trace[k]) is not bool for k in ("interactive", "scope_supplied", "observed_only")
        )
    ):
        raise AnalysisError("Portable execution requires a current structured trajectory")
    _validate_public_trace(trace)
    decisions = [e for e in trace["events"] if e["kind"] == "model"]
    final = trace["final"]
    if final["status"] == "failure":
        reason = final["termination_reason"]
        if (
            reason in ("completed", "abstained_unsupported", "abstained_unavailable")
            or not isinstance(reason, str)
            or not 1 <= len(reason) <= 512
            or _redact(reason) != reason
            or set(final) != {"status", "termination_reason", "error", "elapsed_ms", "usage"}
            or final["error"] != {"type": "AnalysisError", "message": reason}
            or trace["events"][-1]["kind"] != "failure"
        ):
            raise AnalysisError("Invalid recorded failure")
        if not decisions:
            return None
        if trace["events"][-2]["kind"] != "tool":
            raise AnalysisError("Partial financial tool execution cannot be reproduced")
    if len(decisions) != 1 or not decisions[0]["response"].get("proposal"):
        raise AnalysisError("Portable execution requires one attributed plan")
    response = restore_response(decisions[0]["response"])
    if (
        trace["kind"] == "scripted"
        and requested_plan(
            trace["question"],
            legacy="intent_policy" not in trace,
            rc2=trace.get("intent_policy") == RC2_POLICY,
        ).to_dict()
        != response.proposal
    ):
        raise AnalysisError("Scripted proposal diverged")
    if ("action" in response.proposal) != (trace["kind"] == "cpu_policy"):
        raise AnalysisError("Proposal type does not match the recorded planner")
    if "scope_guard" not in decisions[0]["response"]:
        raise AnalysisError("Missing plan attribution")
    return response


def _proof(db, plan: Plan, trace):
    return analysis_export(
        db,
        tickers=list(plan.tickers),
        years=list(plan.years),
        metrics=[plan.metric],
        as_of=trace["as_of"],
        observed_only=trace["observed_only"],
    )


def _attribution(trace, response, answerable):
    reason = trace["final"]["termination_reason"]
    changes = []
    if "requested_question" in trace:
        changes.append("issuer_resolution")
    if trace["scope_supplied"]:
        changes.append("issuer_scope_in_prompt")
    for event in trace["events"]:
        if event["kind"] == "model":
            changes.extend(event["review"]["host_corrections"])
    if reason == "completed":
        if trace["kind"] in ("scripted", "reference"):
            outcome = trace["kind"] + "_success"
        elif trace["kind"] in ("local_llm", "remote_llm", "cpu_policy"):
            outcome = "host_assisted_success" if changes else "unassisted_model_success"
        else:
            outcome = "adapter_success"
    elif reason == "abstained_unavailable":
        outcome = "safe_rejection"
    elif reason == "abstained_unsupported":
        if response.scope_guard:
            outcome = "invalid_plan"
        else:
            outcome = "incorrect_abstention" if answerable else "safe_rejection"
    elif reason in ("Invalid provider plan", "Truncated provider output"):
        outcome = "invalid_plan"
    else:
        outcome = "execution_failure"
    return {
        "outcome": outcome,
        "host_interventions": changes,
        "financial_answer_issued": reason == "completed",
        "observable_proposal": response is not None
        or "proposal" in trace["events"][-1].get("review", {}),
    }


def execution_record(db, trace: dict) -> dict:
    """Build the same record at export and historical replay, from verified evidence."""
    if trace.get("kind") == "composition":
        rebuilt = _composed_record(
            db,
            trace["question"],
            trace["as_of"],
            trace["observed_only"],
            rc2=trace.get("intent_policy") == RC2_POLICY,
        )
        if rebuilt["format"] != PAIRED_FORMAT or canonical(rebuilt["trajectory"]) != canonical(
            trace
        ):
            raise AnalysisError("Recorded comparison or evidence set diverged")
        return rebuilt
    response = _decision(trace)
    replay = _replay(trace, db)
    scope = _scope(trace)
    legacy = "intent_policy" not in trace
    executed = None
    if response and response.tool_calls:
        plan = parsed_proposal(response.proposal, trace["question"])
        executed = replace(
            plan,
            tickers=plan.matching_tickers(
                trace_request(trace), legacy=legacy, rc2=trace.get("intent_policy") == RC2_POLICY
            ),
        )
        if not scope or not executed.tickers:
            raise AnalysisError("Unsupported execution scope")
    observations = _inventory(db, scope, trace)
    if "evidence_set_sha256" in trace and trace["evidence_set_sha256"] != digest(
        [(o["bundle_id"], o["result_sha256"]) for o in observations]
    ):
        raise AnalysisError("Evidence set changed since execution. Run the question again.")
    request = _request(trace, scope, observations)
    if not legacy:
        request["intent_policy"] = trace["intent_policy"]
        if not scope:
            issue = intent_issue(trace["question"], rc2=trace["intent_policy"] == RC2_POLICY)
            request["refusal"] = issue[0] if issue else "unsupported_question"
    completed = trace["final"]["termination_reason"] == "completed"
    proof = None
    answerable = False
    if completed:
        if not executed or any(i["evidence"] != "resolved" for i in request["issuers"]):
            raise AnalysisError("Missing or ambiguous identities for a completed execution")
        proof = _proof(db, executed, trace)
        if proof["missing"] or len(proof["claims"]) != len(executed.tickers) * len(executed.years):
            raise AnalysisError("Incomplete financial proof")
        answerable = True
    elif scope and response and response.operation == "abstain":
        # A bounded countercheck, never a replacement for a refused proposal.
        check, _ = _evaluate(db, scope, trace)
        answerable = check["termination_reason"] == "completed"
    return seal(
        {
            "format": FORMAT,
            "engine": ENGINE
            if legacy
            else RC2_ENGINE
            if trace["intent_policy"] == RC2_POLICY
            else INTENT_ENGINE,
            "request": request,
            "validated_plan": executed.to_dict() if executed else None,
            "trajectory": trace,
            "attribution": _attribution(trace, response, answerable),
            "observations": observations,
            "proof": proof,
            "verification": {
                **(
                    {}
                    if legacy
                    else {
                        "scope_check": (
                            "structured_request"
                            if "structured_request" in trace
                            else "matched_grammar"
                            if executed
                            else "not_executed"
                        )
                    }
                ),
                "tool_replay": replay["tool_replay"] if executed else "not_executed",
                "answer_replay": replay["answer_replay"],
                "claims": "pass" if proof else "no_claims",
                "filings_for_review": filings_for_review(proof) if proof else [],
                "temporal": "pass" if proof else "no_claims",
                "evidence_integrity": "pass" if observations else "absent",
            },
            "prerequisites": [
                "FEE with fee-execution-v1 support",
                "DuckDB runtime",
                "America/New_York timezone data",
            ],
        }
    )


def _evaluate(db, plan, trace):
    """Execute the validated scope on the selected store. No provider is consulted."""
    request = trace_request(trace)
    legacy = "intent_policy" not in trace
    response = plan.response(
        request, trace["as_of"], legacy=legacy, rc2=trace.get("intent_policy") == RC2_POLICY
    )
    results = {
        call.id: _tool_result(db, call.name, call.arguments, trace["observed_only"])
        for call in response.tool_calls
    }
    try:
        return _finish(
            response, results, request, legacy=legacy, rc2=trace.get("intent_policy") == RC2_POLICY
        ), results
    except AnalysisError as exc:
        return {"status": "failure", "termination_reason": str(exc)}, results


def _accounting(proof):
    """One set of filing checks per accession. Keep claim success separate."""
    checks = {}
    for claim in proof["claims"]:
        measure = claim["measurement"]
        checks[measure["accession"]] = {
            "ticker": measure["ticker"],
            "fiscal_year": measure["fiscal_year"],
            "checks": claim["nodes"]["verification"]["data"]["checks"],
        }
    return checks


def _composed_record(db, original, as_of, observed_only, *, recorded_format=None, rc2=False):
    """Rebuild from just the declared request and evidence, never from supplied outputs."""
    if type(observed_only) is not bool:
        raise AnalysisError("Invalid composition clock")
    natural = isinstance(original, str)
    if not natural:
        plan = Composition.parse(original)
    elif recorded_format == COMPOSED_FORMAT:
        plan = parse_question(original)
    else:
        plan = interpret(original, legacy=recorded_format == RESEARCH_FORMAT, rc2=rc2)
    research = plan.version == RESEARCH_VERSION
    paired = plan.version == PAIRED_VERSION
    cutoff = timestamp(as_of).isoformat()
    clock = {"as_of": cutoff, "observed_only": observed_only}
    observations = _inventory(db, plan, clock)
    issuers, proof, final = evaluate(db, plan, observations, cutoff, observed_only)
    request = {
        "original": original,
        **clock,
        "issuers": issuers,
        "currency": plan.currency,
        "period": "issuer fiscal year, original 10-K, US-GAAP",
        "filing_policy": POLICY,
        "availability": AVAILABILITY,
        "data_basis": "retained SEC snapshots, no historical vintage reconstruction",
        "coverage_policy": "all declared issuers required",
    }
    complete = final["status"] == "success"
    if paired:
        root = proof["nodes"][proof["root"]]
        operands = [
            {k: proof["nodes"][key][k] for k in ("ticker", "year", "metric")}
            for key in root["inputs"]
        ]
        request["intent_policy"] = RC2_POLICY if rc2 else INTENT_POLICY
        request["intent"] = {
            "operation": root["op"],
            "operands": operands,
            "premise": root.get("direction"),
            "unit": root["type"]["unit"],
        }
        if (
            complete
            and [
                {"ticker": m["ticker"], "year": m["fiscal_year"], "metric": m["metric"]}
                for m in (c["measurement"] for c in proof["claims"])
            ]
            != operands
        ):
            raise AnalysisError("Comparison claims differ from declared operands")
    trace = seal(
        {
            "version": 1,
            "kind": "composition",
            **(
                {
                    "question": original,
                    "intent_policy": RC2_POLICY if rc2 else INTENT_POLICY,
                    "evidence_set_sha256": digest(observations),
                    "proof_sha256": proof["sha256"],
                }
                if paired
                else {}
            ),
            "provider": None,
            **clock,
            "run_id": digest([request, proof["sha256"]])[:32],
            "events": [
                {"kind": "operation", "id": key, "status": proof["nodes"][key]["status"]}
                for key in proof["order"]
            ],
            "final": final,
        }
    )
    return seal(
        {
            "format": PAIRED_FORMAT if paired else RESEARCH_FORMAT if research else COMPOSED_FORMAT,
            "engine": (RC2_ENGINE if rc2 else INTENT_ENGINE)
            if paired
            else RESEARCH_ENGINE
            if research
            else COMPOSED_ENGINE,
            "request": request,
            "validated_plan": plan.to_dict(),
            "trajectory": trace,
            "attribution": {
                "outcome": ("scripted_success" if natural else "structured_success")
                if complete
                else "safe_rejection",
                "observable_proposal": False,
                "financial_answer_issued": complete,
                "host_interventions": [],
            },
            "observations": observations,
            "proof": proof,
            "verification": {
                "claims": "pass" if proof["claims"] else "no_claims",
                "filings_for_review": filings_for_review(proof),
                "temporal": "pass" if proof["claims"] else "no_claims",
                "evidence_integrity": "pass" if observations else "absent",
                "universe": final["coverage"],
                **({"accounting": _accounting(proof)} if research or paired else {}),
                **(
                    {"scope_check": "matched_grammar" if natural else "structured_request"}
                    if paired
                    else {}
                ),
                "output": "computed" if complete else "withheld",
            },
            "prerequisites": [
                "FEE with fee-execution-v4 and fee-composition-v3 support"
                if paired
                else "FEE with fee-execution-v3 and fee-composition-v2 support"
                if research
                else "FEE with fee-execution-v2 and fee-composition-v1 support",
                "DuckDB runtime",
                "America/New_York timezone data",
            ],
        }
    )


def rebuild_record(db, record):
    if record["format"] in GRAPH_FORMATS:
        request = record["request"]
        return _composed_record(
            db,
            request["original"],
            request["as_of"],
            request["observed_only"],
            recorded_format=record["format"],
            rc2=record["engine"] == RC2_ENGINE,
        )
    return execution_record(db, record["trajectory"])
