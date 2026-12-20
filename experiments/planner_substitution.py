"""Small paired planning experiment. Default mode re-scores locally retained decisions offline."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from collections import defaultdict
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path

from financial_evidence_engine.analysis import METRICS
from financial_evidence_engine.datasets import prompt
from financial_evidence_engine.evidence import AnalysisError, write_json
from financial_evidence_engine.execution import execute, execution_record
from financial_evidence_engine.planning import (
    Plan,
    ScriptedModel,
    parse_proposal,
    tickers_in,
    years_in,
)
from financial_evidence_engine.portable import _historical
from financial_evidence_engine.store import connect
from financial_evidence_engine.traces import append_record, canonical, read_records, seal
from financial_evidence_engine.transformer import Transformer

ROOT = Path(__file__).parent / "portable-v1"
SOURCES = {
    "profitability": "67151e858815f6b5f8bd4d1998c87219c13100bee9a4de5aed5d5e9921776955",
    "alphabet": "eced39b760c0e80702afbd73b4c73ccb4108c1136623f398cbf4d706b6b2ab3c",
}
CHECKPOINT = "6c5105fae9bea61bcdf4a9e9a6f79d7dad750630cd6bb6f90cbe02e24bbb6a38"
AS_OF = "2025-06-01T00:00:00Z"
ISSUERS = {"AAPL": "Apple", "MSFT": "Microsoft", "GOOGL": "Alphabet"}
TEMPLATES = {
    "net_profit_margin": "For FY2024, give the net margin disclosed by {}.",
    "net_income": "Show the bottom line reported by {} for fiscal year 2024.",
    "revenue_growth": "Report {}'s year over year sales growth for the year 2024.",
}


def tasks():
    for metric, template in TEMPLATES.items():
        for symbol, name in ISSUERS.items():
            yield (
                template.format(name),
                template.format("$" + symbol),
                Plan("report", metric, (symbol,), (2024,)),
            )
    template = "Which had the higher net profit margin during FY2024, {} or {}?"
    yield (
        template.format("Apple", "Microsoft"),
        template.format("$AAPL", "$MSFT"),
        Plan("highest", "net_profit_margin", ("AAPL", "MSFT"), (2024,)),
    )


class Constrained:
    """Greedy prefix mask over the entire action grammar, without gold actions or amounts."""

    kind = "constrained"

    def __init__(self, model):
        self.model = model
        self.name = model.name + "-prefix"

    def respond(self, messages, tools):
        question = messages[0]["content"]
        symbols = tuple(tickers_in(question))
        years = tuple(years_in(question))
        grammar = [
            Plan(op, m, symbols, years) for op in ("report", "highest", "lowest") for m in METRICS
        ]
        grammar.append(Plan("abstain", "unsupported", (), ()))
        model = self.model
        tok = model.tokenizer
        candidates = []
        for plan in grammar:
            raw = canonical(plan.to_dict()).decode()
            ids = tok.encode(raw, add_special_tokens=False) + [tok.eos_token_id]
            if model.decode(ids) != raw or len(ids) > model.max_length:
                raise AnalysisError("Tokenizer or length limit cannot express the complete grammar")
            candidates.append(ids)
        inputs = model.encode(prompt(question))
        prefix = []
        with model.torch.inference_mode():
            ids = inputs
            while len(prefix) < model.max_length:
                possible = sorted({seq[len(prefix)] for seq in candidates})
                logits = model.model(input_ids=ids, use_cache=False).logits[0, -1, :]
                token = possible[logits[possible].argmax().item()]
                prefix.append(token)
                if token == tok.eos_token_id:
                    break
                candidates = [seq for seq in candidates if seq[: len(prefix)] == prefix]
                ids = model.torch.cat((ids, ids.new_tensor([[token]])), dim=1)
        usage = {"prompt_tokens": inputs.size(1), "completion_tokens": len(prefix)}
        return parse_proposal(model.decode(prefix).encode(), usage).response(
            question, messages[1]["content"], usage
        )


def expected(anchor, metric):
    amounts = {k: Decimal(v) for k, v in anchor["amounts"].items()}
    with localcontext(Context(prec=34, rounding=ROUND_HALF_EVEN)):
        if metric == "net_income":
            return amounts[metric]
        if metric == "net_profit_margin":
            return amounts["net_income"] / amounts["revenue"] * 100
        return (
            (amounts["revenue"] - amounts["previous_revenue"]) / amounts["previous_revenue"] * 100
        )


def score(record, target, anchors, arm):
    trace = record["trajectory"]
    decision = next((e for e in trace["events"] if e["kind"] == "model"), None)
    review = (decision or trace["events"][-1]).get("review", {})
    submitted = review.get("parsed_plan") or review.get("retained_fields") or {}
    schema = review.get("schema") == "pass"
    entity = set(submitted.get("tickers", [])) == set(target.tickers)
    op = submitted.get("operation") == target.operation
    metric = submitted.get("metric") == target.metric
    period = submitted.get("years") == [2024]
    accepted = trace["final"]["termination_reason"] == "completed"
    refs = {s: anchors[s + "-2024"] for s in target.tickers}
    amounts = {s: expected(ref, target.metric) for s, ref in refs.items()}
    claims = [c["measurement"] for c in (record["proof"] or {}).get("claims", [])]
    winners = set(target.tickers)
    if target.operation == "highest":
        winners = {s for s, v in amounts.items() if v == max(amounts.values())}
    numeric = (
        len(claims) == len(refs)
        and {c["ticker"]: Decimal(c["result"]["value"]) for c in claims} == amounts
        and {c["ticker"] for c in trace["final"].get("citations", [])} == winners
    )
    evidence = bool(claims) and all(
        c["ticker"] in refs
        and all(
            c[k] == refs[c["ticker"]][k] for k in ("accession", "cik", "filed", "available_from")
        )
        and c["fiscal_year"] == 2024
        for c in claims
    )
    aligned = bool(schema and entity and metric and op and period)
    verified = bool(
        accepted
        and aligned
        and numeric
        and evidence
        and record["verification"]["temporal"] == "pass"
        and trace["as_of"] == AS_OF
        and not trace["observed_only"]
    )
    return {
        "schema": schema,
        "entities": entity,
        "operation": op,
        "metric": metric,
        "period": period,
        "plan": aligned,
        "verified": verified,
        "incorrect_accepted": accepted and not verified,
        "guarded": bool(decision and decision["response"]["scope_guard"]),
        "assisted": arm == "C" or bool(record["attribution"]["host_interventions"]),
        "reason": trace["final"]["termination_reason"],
        "proof": record["proof"]["sha256"] if record["proof"] else None,
        "latency_ms": trace["final"]["elapsed_ms"],
        "usage": trace["final"]["usage"],
    }


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["arm"]].append(row)
    return {
        arm: {
            "cases": len(group),
            **{
                key: sum(r[key] for r in group)
                for key in (
                    "schema",
                    "entities",
                    "operation",
                    "metric",
                    "period",
                    "plan",
                    "verified",
                    "incorrect_accepted",
                    "guarded",
                    "assisted",
                    "latency_ms",
                )
            },
            "tokens": sum(sum(r["usage"].values()) for r in group)
            if all(r["usage"] and "total_tokens" not in r["usage"] for r in group)
            else None,
        }
        for arm, group in groups.items()
    }


def experiment(directory, model_path=None):
    live = model_path is not None
    traces = directory / "decisions.jsonl"
    report = directory / "results.json"
    if live:
        model = Transformer(model_path)
        if model.identity["model"] != CHECKPOINT:
            raise AnalysisError("Unexpected frozen model")
        directory.mkdir(parents=True, exist_ok=False)
        runtime = {p: version(p) for p in ("torch", "transformers", "tokenizers", "duckdb")}
        saved = None
    else:
        saved = json.loads(report.read_bytes())
        runtime = saved["runtime"]
        decisions = read_records(traces)
    anchor_bytes = (
        files("financial_evidence_engine") / "benchmarks" / "anchors-v1.json"
    ).read_bytes()
    anchors = json.loads(anchor_bytes)
    rows = []
    with tempfile.TemporaryDirectory(prefix="fee-planning-") as temp:
        stores = {}
        for name, checksum in SOURCES.items():
            folder = Path(temp) / name
            folder.mkdir()
            stores[name] = folder / "scope.duckdb"
            _historical(ROOT / (name + ".zip"), checksum, folder, stores[name])
        for index, (natural, explicit, target) in enumerate(tasks(), 1):
            db = stores["alphabet" if "GOOGL" in target.tickers else "profitability"]
            for arm, request in (
                ("scripted-A", natural),
                ("frozen-A", natural),
                ("scripted-B", explicit),
                ("frozen-B", explicit),
                ("C", explicit),
                ("D", target),
            ):
                if live:
                    provider = (
                        ScriptedModel()
                        if arm.startswith("scripted")
                        else Constrained(model)
                        if arm == "C"
                        else None
                        if arm == "D"
                        else model
                    )
                    record = execute(db, request, as_of=AS_OF, model=provider)
                    append_record(traces, record["trajectory"])
                else:
                    trace = next(decisions)
                    with connect(db, read_only=True) as connection:
                        record = execution_record(connection, trace)
                trace = record["trajectory"]
                original = target.to_dict() if arm == "D" else request
                if record["request"]["original"] != original:
                    raise AnalysisError("Changed input or decision order")
                rows.append(
                    {
                        "task": index,
                        "arm": arm,
                        "trace": trace["sha256"],
                        **score(record, target, anchors, arm),
                    }
                )
        if not live and next(decisions, None) is not None:
            raise AnalysisError("Unexpected additional decisions")
    packet = seal(
        {
            "format": "fee-planner-substitution-v1",
            "checkpoint": CHECKPOINT,
            "sources": SOURCES,
            "anchors_sha256": hashlib.sha256(anchor_bytes).hexdigest(),
            "runtime": runtime,
            "rows": rows,
            "summary": summarize(rows),
        }
    )
    if live:
        write_json(report, packet)
    elif canonical(packet) != canonical(saved):
        raise AnalysisError("Re-scored report diverged")
    return packet["summary"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model", type=Path, help="Opt in to new CPU inference with the saved SFT checkpoint"
    )
    parser.add_argument("--directory", type=Path, default=ROOT / "planning")
    options = parser.parse_args()
    if not options.model and not (options.directory / "decisions.jsonl").is_file():
        parser.error("Raw decisions are private. See portable-v1/planning/results.json for scores.")
    print(json.dumps(experiment(options.directory, options.model), indent=2))
