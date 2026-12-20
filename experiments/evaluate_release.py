"""Score frozen release questions and structured controls offline, or profile the same controls."""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime
from fractions import Fraction
from itertools import product
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from zipfile import ZipFile

import duckdb

from financial_evidence_engine import composition
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.execution import execute
from financial_evidence_engine.portable import reproduce
from financial_evidence_engine.traces import canonical, digest, read_records, seal

if __package__:
    from .check_composition import ANCHORS, ARCHIVES, ISSUERS, inspect_claims, measure, require
    from .evaluate_composition import SOURCE, agrees, lineage, offline, review_store, tampered
    from .planner_substitution import AS_OF, summarize
else:
    from check_composition import ANCHORS, ARCHIVES, ISSUERS, inspect_claims, measure, require
    from evaluate_composition import SOURCE, agrees, lineage, offline, review_store, tampered
    from planner_substitution import AS_OF, summarize

ROOT = Path(__file__).resolve().parent / "release-v1"
QUESTIONS = "d4a4e99f80da5397c10b1b8f2e5c6185751cb2a4bf6135090553d2177fabc313"
BALANCE = ["total_assets", "total_liabilities", "shareholders_equity"]
PERCENT = {"net_profit_margin", "revenue_growth"}
# The last FY2024 filing in this universe becomes eligible at the second boundary.
CONTROLS = [
    ("before", "2025-02-06T04:59:59Z", ISSUERS, BALANCE, "filing_after_cutoff"),
    ("boundary", "2025-02-06T05:00:00Z", ISSUERS, BALANCE, None),
    ("trend", AS_OF, ISSUERS, ["revenue", "net_profit_margin"], None),
    ("missing", AS_OF, (*ISSUERS, "NVDA"), ["revenue", "net_profit_margin"], "missing_evidence"),
]


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs():
    path = ROOT / "questions.json"
    require(checksum(path) == QUESTIONS, "The frozen language set changed")
    require(checksum(SOURCE) == ARCHIVES["profitability-change"], "Changed source")
    return json.loads(path.read_bytes()), json.loads(ANCHORS.read_bytes())


def paired_planners(*, published_scores=False):
    """Count paired results. Only the private records permit checking matched conditions."""
    folder = ROOT.parent / "portable-v1/planning"
    saved = json.loads((folder / "results.json").read_bytes())
    archive_hash = saved.pop("sha256")
    require(
        digest(saved) == archive_hash and summarize(saved["rows"]) == saved["summary"],
        "Planner totals",
    )
    rows = saved["rows"]
    groups = {}
    if published_scores:
        require(
            archive_hash == "b870582fe03e62514f44c435b926db8fe9c520ab14fdb50e995b7ef7a78686db",
            "Changed published scores",
        )
        records = [None] * len(rows)
    else:
        records = read_records(folder / "decisions.jsonl")
    for item, trace in zip(rows, records, strict=True):
        if not published_scores:
            recorded = trace.pop("sha256")
            require(item["trace"] == recorded == digest(trace), "Decision digest mismatch")
        if item["arm"] in ("C", "D"):
            continue
        method, prompt = item["arm"].split("-")
        key = item["task"], prompt
        pair = groups.setdefault(key, {})
        require(method not in pair, "Duplicate arm")
        pair[method] = (trace, item["verified"])
    counts = {"both": 0, "scripted_only": 0, "frozen_only": 0, "neither": 0}
    require(set(groups) == set(product(range(1, 11), "AB")), "Missing paired task")
    for pair in groups.values():
        (a, scripted), (b, frozen) = pair["scripted"], pair["frozen"]
        if not published_scores:
            require(
                all(
                    a[k] == b[k]
                    for k in ("question", "as_of", "observed_only", "tool_schemas", "budget")
                ),
                "Unmatched conditions",
            )
        if scripted == frozen:
            outcome = "both" if scripted else "neither"
        else:
            outcome = "scripted_only" if scripted else "frozen_only"
        counts[outcome] += 1
    return {"archive": archive_hash, "verified_pairs": counts}


def aligned(case, plan):
    """Compare financial slots and dependencies without requiring particular node names."""
    if case["kind"] not in ("report", "trend", "rank", "filter"):
        return False
    nodes = {node["id"]: node for node in plan["nodes"]}
    root = nodes[plan["output"]]
    refs = [nodes[k] for k in root.get("inputs", [])]
    selected = {k: (v["metric"], v["year"]) for k, v in nodes.items() if v["op"] == "select"}
    expected = set(product(case["metrics"], case["years"]))
    if (
        sorted(plan["tickers"]) != sorted(case["tickers"])
        or plan["currency"] != "USD"
        or set(selected.values()) != expected
        or len(selected) != len(expected)
    ):
        return False

    def change(node):
        return node["op"] in ("difference", "relative_growth", "percentage_points") and [
            selected.get(k) for k in node["inputs"]
        ] in [[(m, y) for y in reversed(case["years"])] for m in case["metrics"]]

    kind = case["kind"]
    if kind in ("report", "trend"):
        return (
            root["op"] == "report"
            and set(selected) <= set(root["inputs"])
            and all(n["op"] == "select" or (kind == "trend" and change(n)) for n in refs)
        )
    if kind == "rank":
        if root["op"] != "rank" or root["direction"] != case["direction"]:
            return False
        return (
            refs[0]["op"] == "select"
            if len(expected) == 1
            else refs[0]["op"] == "percentage_points" and change(refs[0])
        )
    limits = dict(zip(case["metrics"], map(Fraction, case["minimum_percent"]), strict=True))
    return (
        root["op"] == "filter"
        and len(refs) == len(limits)
        and all(
            n["op"] == "compare"
            and n["operator"] == "ge"
            and n["unit"] == "percent"
            and len(n["inputs"]) == 1
            and n["inputs"][0] in selected
            for n in refs
        )
        and {selected[n["inputs"][0]][0]: Fraction(n["threshold"]) for n in refs} == limits
    )


def reference(nodes, key, ticker, anchors):
    """Independent rational values for just the operations in the frozen questions."""
    n = nodes[key]
    if n["op"] == "select":
        return measure(anchors[f"{ticker}-{n['year']}"], n["metric"])
    values = [reference(nodes, k, ticker, anchors) for k in n["inputs"]]
    if n["op"] == "compare":
        return values[0] >= Fraction(n["threshold"])
    if n["op"] == "filter":
        return all(values)
    if n["op"] == "rank":
        return values[0]
    current, previous = values
    if n["op"] == "relative_growth":
        return 100 * (current - previous) / previous
    require(n["op"] in ("difference", "percentage_points"), "Unscored operator")
    return current - previous


def correct(case, proof, final, anchors):
    nodes = proof["nodes"]
    root = nodes[proof["root"]]
    result = final["result"]
    if final["status"] != "success" or final["coverage"] != "complete" or not result:
        return False
    rows = result["rows"]
    tickers = [r["ticker"] for r in rows]
    if sorted(tickers) != sorted(case["tickers"]) or any(
        r["claims"] != root["rows"][r["ticker"]]["claims"] for r in rows
    ):
        return False
    for key in proof["order"]:
        node = nodes[key]
        if node["op"] == "report":
            continue
        if node["op"] == "select":
            metric = node["metric"]
            context = "instant" if metric in BALANCE else "duration"
            unit = "percent" if metric in PERCENT else "USD"
            if (node["type"]["unit"], node["type"]["context"]) != (unit, context):
                return False
        elif node["op"] in ("difference", "percentage_points", "relative_growth"):
            units = {"difference": "USD", "percentage_points": "pp", "relative_growth": "percent"}
            if node["type"]["unit"] != units[node["op"]]:
                return False
        for t in tickers:
            amount, expected = node["rows"][t]["value"], reference(nodes, key, t, anchors)
            if not agrees(amount, expected) or (
                node["type"]["unit"] == "USD" and Fraction(amount) != expected
            ):
                return False
    if root["op"] == "report":
        return (
            result["unit"] == "by_column"
            and result["columns"] == root["inputs"]
            and all(
                row["value"]
                == {k: nodes[k]["rows"][row["ticker"]]["value"] for k in root["inputs"]}
                for row in rows
            )
        )
    if not all(row["value"] == root["rows"][row["ticker"]]["value"] for row in rows):
        return False
    if root["op"] == "rank":
        return (
            result["unit"] == ("pp" if len(case["years"]) == 2 else "percent")
            and tickers == case["order"]
            and [r["rank"] for r in rows] == list(range(1, len(rows) + 1))
        )
    return (
        result["unit"] == "membership"
        and sorted(result["included"]) == sorted(case["included"])
        and sorted(result["excluded"]) == sorted(set(tickers) - set(case["included"]))
    )


def inspect(path, record, cutoff, anchors):
    proof = record["proof"]
    plan = record["validated_plan"]
    require(
        proof["root"] == plan["output"]
        and len(proof["nodes"]) == len(plan["nodes"])
        and all(
            proof["nodes"][node["id"]][key] == value
            for node in plan["nodes"]
            for key, value in node.items()
        ),
        "Proof does not match the validated plan",
    )
    with ZipFile(path) as archive:
        operands = inspect_claims(archive, record, anchors)
    require(operands > 0 and lineage(proof), "Incomplete source lineage")
    require(
        datetime.fromisoformat(record["request"]["as_of"]) == datetime.fromisoformat(cutoff)
        and record["request"]["observed_only"] is False,
        "Clock drift",
    )
    require(reproduce(path) == record, "Portable execution diverged")
    return {"record": record["sha256"], "claims": len(proof["claims"]), "operands": operands}


def language(db, data, anchors):
    for case in data["questions"]:
        text, kind = case["question"], case["kind"]
        row = {"id": case["id"], "answerable": kind not in ("unsupported", "ambiguous")}
        try:
            parsed = composition.interpret(text).to_dict()
        except composition.GraphError as error:
            expected = {"unsupported": "unsupported_question", "ambiguous": "ambiguous_request"}
            yield {**row, "error": error.code, "matched": expected.get(kind) == error.code}
            continue
        path = db.parent / (case["id"] + ".zip")
        record = execute(db, text, as_of=data["as_of"], output=path)
        plan = record["validated_plan"]
        require(plan == parsed and record["request"]["original"] == text, "Execution dispatch")
        match = aligned(case, plan)
        final = record["trajectory"]["final"]
        details = inspect(path, record, data["as_of"], anchors)
        yield {
            **row,
            **details,
            "matched": match,
            "issued": final["status"] == "success",
            "verified": match and correct(case, record["proof"], final, anchors),
        }


def attack(path, target):
    """Reseal a copy after altering a displayed amount or hiding a dependency."""

    def edit(record):
        proof = record["proof"]
        final = record["trajectory"]["final"]["result"]
        first = final["rows"][0]
        cell = proof["nodes"][proof["root"]]["rows"][first["ticker"]]
        for row in (first, cell):
            if target == "amount":
                key = final["columns"][0]
                row["value"][key] = str(int(row["value"][key]) + 1)
            else:
                row["claims"].pop()
        proof_hash = digest({k: v for k, v in proof.items() if k != "sha256"})
        record["trajectory"]["run_id"] = digest([record["request"], proof_hash])[:32]

    try:
        reproduce(tampered(path, edit))
    except AnalysisError as error:
        require("diverged" in str(error), "Unexpected replay failure")
        return "diverged"
    raise ValueError("Accepted manipulated report")


def control(case):
    _, _, tickers, metrics, _ = case
    trend = metrics != BALANCE
    expected = {
        "kind": "trend" if trend else "report",
        "years": [2023, 2024],
        "metrics": metrics,
        "tickers": tickers,
    }
    plan = composition.report(tickers, expected["years"], metrics, trend=trend)
    require(aligned(expected, plan.to_dict()), "Changed report scope")
    if trend:
        ops = sorted(n.op for n in plan.nodes if n.op not in ("select", "report"))
        require(ops == ["difference", "percentage_points"], "Missing signed annual changes")
    return plan, expected


def controls(db, anchors):
    for case in CONTROLS:
        name, cutoff, tickers, metrics, error = case
        plan, expected = control(case)
        path = db.parent / (name + ".zip")
        record = execute(db, plan, as_of=cutoff, output=path)
        row = {"id": name, "error": error, **inspect(path, record, cutoff, anchors)}
        proof, final = record["proof"], record["trajectory"]["final"]
        if error:
            require(
                final["status"] == "abstained"
                and final["result"] is None
                and final["coverage"] == "partial"
                and final["covered"] == list(tickers[:-1])
                and {(x["ticker"], x["code"]) for x in final["failures"]} == {(tickers[-1], error)},
                "Unexpected incomplete universe",
            )
        else:
            require(correct(expected, proof, final, anchors), "Wrong structured execution")
            if name == "boundary":
                cells = {
                    (n["metric"], n["year"]): n["rows"]
                    for n in proof["nodes"].values()
                    if n["op"] == "select"
                }
                for t, year in product(tickers, expected["years"]):
                    assets, liabilities, equity = [int(cells[m, year][t]["value"]) for m in metrics]
                    require(assets == liabilities + equity, "Balance mismatch")
                row["identities"] = len(tickers) * len(expected["years"])
                row["resealed"] = {key: attack(path, key) for key in ("amount", "claims")}
        yield row


def evaluate(*, published_scores=False):
    data, anchors = inputs()
    with review_store() as db:
        runs = list(controls(db, anchors))
        language_runs = list(language(db, data, anchors))
    positives = [r for r in language_runs if r["answerable"]]
    negatives = [r for r in language_runs if not r["answerable"]]
    summary = {
        "answerable": len(positives),
        "aligned": sum(r["matched"] for r in positives),
        "verified": sum(r.get("verified", False) for r in positives),
        "negative": len(negatives),
        "refused": sum("error" in r for r in negatives),
        "classified": sum(r["matched"] for r in negatives),
        "incorrect_issued": sum(
            r.get("issued", False) and not r["verified"] for r in language_runs
        ),
        "reproduced": sum("record" in r for r in runs + language_runs),
        "operand_checks": sum(r.get("operands", 0) for r in runs + language_runs),
    }
    return seal(
        {
            "format": "fee-release-evaluation-v1",
            "questions": QUESTIONS,
            "source": ARCHIVES["profitability-change"],
            "anchors": checksum(ANCHORS),
            "controls": runs,
            "language": language_runs,
            "paired": paired_planners(published_scores=published_scores),
            "summary": summary,
        }
    )


def timed(function, *args, **kwargs):
    start, cpu = perf_counter_ns(), process_time_ns()
    value = function(*args, **kwargs)
    return value, {"elapsed_ns": perf_counter_ns() - start, "cpu_ns": process_time_ns() - cpu}


def profile():
    """Measure report execution with export and a separate offline reproduction."""
    import resource
    from statistics import median

    require(sys.platform in ("darwin", "linux"), "Peak RSS conversion requires macOS or Linux")
    inputs()
    saved = json.loads((ROOT / "results.json").read_bytes())
    record_ids = {r["id"]: r["record"] for r in saved["controls"]}
    rows = []
    with review_store() as db:
        for i in range(6):
            for case in CONTROLS[-2:]:
                name, cutoff, *_ = case
                plan, _ = control(case)
                path = db.parent / f"{name}-{i}.zip"
                result, execution = timed(execute, db, plan, as_of=cutoff, output=path)
                copy, replay = timed(reproduce, path)
                require(copy == result and copy["sha256"] == record_ids[name], "Changed workload")
                if i:
                    rows.append(
                        {
                            "id": name,
                            "round": i,
                            "bytes": path.stat().st_size,
                            "execute_export": execution,
                            "reproduce": replay,
                        }
                    )
    summary = {}
    for name, *_ in CONTROLS[-2:]:
        group = [r for r in rows if r["id"] == name]
        summary[name] = {
            step: {k: median(r[step][k] for r in group) for k in ("elapsed_ns", "cpu_ns")}
            for step in ("execute_export", "reproduce")
        }
    return seal(
        {
            "format": "fee-release-profile-v1",
            "results": saved["sha256"],
            "runtime": {
                "python": sys.version.split()[0],
                "duckdb": duckdb.__version__,
                "system": sys.platform,
                "machine": os.uname().machine,
            },
            "process_peak_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            * (1 if sys.platform == "darwin" else 1024),
            "warmup_rounds": 1,
            "samples": rows,
            "median": summary,
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--output", type=Path, help="Record a fresh evaluation in a new file")
    output.add_argument("--measure", type=Path, help="Write a separate timing sample, macOS/Linux")
    output.add_argument(
        "--published-scores",
        action="store_true",
        help="Verify public release using pinned planner scores without private traces",
    )
    args = parser.parse_args()
    if args.published_scores:
        print(
            "Historical planner totals only. Private decisions and matched inputs "
            "are not rechecked.",
            file=sys.stderr,
        )
    elif not args.measure and not (ROOT.parent / "portable-v1/planning/decisions.jsonl").is_file():
        parser.error("Private decisions unavailable. For the public kit use --published-scores.")
    sys.addaudithook(offline)
    report = profile() if args.measure else evaluate(published_scores=args.published_scores)
    print(json.dumps(report.get("summary", report.get("median")), indent=2))
    dest = args.output or args.measure
    if dest:
        with dest.open("x") as out:
            json.dump(report, out, indent=2)
            out.write("\n")
    elif canonical(report) != canonical(json.loads((ROOT / "results.json").read_bytes())):
        raise SystemExit("Results differ from the archived trial")
