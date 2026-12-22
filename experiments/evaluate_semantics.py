"""Run the frozen corrective language trial. No inference, retrieval or planner hints."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from collections import Counter
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from zipfile import ZipFile

from financial_evidence_engine.composition import GraphError
from financial_evidence_engine.execution import execute
from financial_evidence_engine.portable import reproduce, restore_workspace

HERE = Path(__file__).resolve().parent
SUITE = HERE / "corrective-v1"
CASES = "95aeae2ee9bc84c061d271f69f9d634f9c47af3afcb30f9eedab761f8a4df751"
PROTOCOL = "2734cc7c7cdf7da85449776e62142fc27003069f696fb484a8de311552e4f7c4"
CONCEPTS = {
    "net_income": "NetIncomeLoss",
    "revenue": "RevenueFromContractWithCustomerExcludingAssessedTax",
    "operating_cash_flow": "NetCashProvidedByUsedInOperatingActivities",
    "total_assets": "Assets",
    "shareholders_equity": "StockholdersEquity",
    "total_liabilities": "Liabilities",
}
GAPS = {
    "gap": "absolute_difference",
    "higher": "absolute_difference",
    "lower": "absolute_difference",
    "signed": "difference",
    "relative": "relative_growth",
    "percentage_points": "percentage_points",
}
REASONS = {
    "unsupported_question": "unsupported",
    "abstained_unsupported": "unsupported",
    "ambiguous_request": "ambiguous",
    "unsupported_premise": "premise",
    "false_premise": "premise",
    "missing_evidence": "missing",
    "abstained_unavailable": "missing",
    "filing_after_cutoff": "filing",
    "capture_after_cutoff": "capture",
}
time = datetime.fromisoformat


def check(condition, message):
    if not condition:
        raise ValueError(message)


def pinned(raw, digest):
    check(hashlib.sha256(raw).hexdigest() == digest, "Digest mismatch")
    return raw


def key(m):
    return m["ticker"], m["fiscal_year"], m["metric"]


def basis(anchors, cell):
    """Independent arithmetic on transcribed consolidated statement amounts."""
    t, y, metric = cell
    amounts = anchors[f"{t}-{y}"]["amounts"]
    if metric == "net_profit_margin":
        return Fraction(100 * int(amounts["net_income"]), int(amounts["revenue"]))
    return Fraction(amounts[metric])


def unit(cell):
    return "percent" if cell[2] == "net_profit_margin" else "USD"


def matches(actual, expected, units):
    tolerance = 0 if units == "USD" else Fraction(1, 10**28)
    return isinstance(actual, str) and abs(Fraction(actual) - expected) <= tolerance


def inspect_evidence(path, record, refs):
    """Bind every claim to the original six bundles, source pointer and independent filing."""
    anchors, original = refs
    req = record["request"]
    cutoff = time(req["as_of"])
    checks = record["verification"]
    proof = record.get("proof") or {}
    claims = proof.get("claims", [])
    if claims and any(checks[k] != "pass" for k in ("evidence_integrity", "temporal", "claims")):
        return False
    observations = {}
    for item in record["observations"]:
        lookup = item["ticker"], item["fiscal_year"]
        ref = original[lookup]
        if any(item[k] != ref[k] for k in ref if k != "exclusions"):
            return False
        reasons = []
        if time(item["available_from"]) > cutoff:
            reasons.append("filing_after_cutoff")
        if req["observed_only"] and time(item["captured_at"]) > cutoff:
            reasons.append("capture_after_cutoff")
        if item["exclusions"] != reasons:
            return False
        observations[lookup] = item
    documents = {}
    with ZipFile(path) as archive:
        for claim in claims:
            m = claim["measurement"]
            t, y, metric = key(m)
            ref = anchors[f"{t}-{y}"]
            observation = observations[t, y]
            if (
                observation["exclusions"]
                or m["bundle_ids"] != [observation["bundle_id"]]
                or m["filing_url"] != observation["filing_url"]
                or m["period"] != {"start": ref["start"], "end": ref["end"]}
                or any(m[k] != ref[k] for k in ("accession", "cik", "filed", "available_from"))
                or time(m["as_of"]) != cutoff
                or time(m["available_from"]) > cutoff
            ):
                return False
            operand = "net_income" if metric == "net_profit_margin" else metric
            if set(m["facts"]) != {"revenue", operand}:
                return False
            for name, fact in m["facts"].items():
                sha = fact["sha256"]
                if sha not in documents:
                    documents[sha] = json.loads(pinned(archive.read(f"objects/{sha}.json"), sha))
                prefix = f"/facts/us-gaap/{CONCEPTS[name]}/units/USD/"
                pointer = fact["json_pointer"]
                if (
                    not pointer.startswith(prefix)
                    or not pointer[len(prefix) :].isdigit()
                    or fact["concept"] != "us-gaap:" + CONCEPTS[name]
                    or fact["unit"] != "USD"
                    or fact["source_url"]
                    != f"https://data.sec.gov/api/xbrl/companyfacts/CIK{m['cik']}.json"
                    or int(documents[sha]["cik"]) != int(m["cik"])
                    or time(fact["retrieved_at"]) > time(observation["captured_at"])
                ):
                    return False
                raw = documents[sha]
                for step in pointer.split("/")[1:]:
                    raw = raw[int(step)] if isinstance(raw, list) else raw[step]
                start = (
                    None
                    if name in ("total_assets", "total_liabilities", "shareholders_equity")
                    else ref["start"]
                )
                if not (
                    raw["form"] == "10-K"
                    and raw["fp"] == "FY"
                    and raw["fy"] == y
                    and raw["accn"] == m["accession"]
                    and raw["filed"] == m["filed"]
                    and raw.get("start") == fact["period_start"] == start
                    and raw["end"] == fact["period_end"] == ref["end"]
                    and str(raw["val"]) == fact["value"] == ref["amounts"][name]
                ):
                    return False
    return True


def selection(plan):
    """Resolve the declared cell multiset without calling the execution planner."""
    if "nodes" not in plan:
        return [(t, y, plan["metric"]) for t in plan["tickers"] for y in plan["years"]]
    return [
        (t, n["year"], n["metric"])
        for n in plan["nodes"]
        if n["op"] == "select"
        for t in ([n["ticker"]] if "ticker" in n else plan["tickers"])
    ]


def exact_scope(record, expected):
    plan = record["validated_plan"]
    if not plan or sorted(selection(plan)) != sorted(expected):
        return False
    if {i["ticker"] for i in record["request"]["issuers"]} != {c[0] for c in expected}:
        return False
    if "nodes" not in plan:
        calls = [e["arguments"] for e in record["trajectory"]["events"] if e["kind"] == "tool"]
        actual = [
            (t, a["fiscal_year"], a["metric"])
            for a in calls
            for t in (a["tickers"] if "tickers" in a else [a["ticker"]])
        ]
        if sorted(actual) != sorted(expected):
            return False
    pairs = {(c[0], c[1]) for c in expected}
    return all((o["ticker"], o["fiscal_year"]) in pairs for o in record["observations"])


def operation(case, plan):
    op = case["operation"]
    if "nodes" not in plan:
        return plan["operation"] == op
    nodes = {n["id"]: n for n in plan["nodes"]}
    root = nodes[plan["output"]]
    inputs = [nodes[k] for k in root.get("inputs", [])]
    if plan["currency"] not in {"reported", "USD"} or (
        "USD" in case.get("question", "") and plan["currency"] != "USD"
    ):
        return False
    if op in GAPS:
        order = [[n["ticker"], n["year"], n["metric"]] for n in inputs if n["op"] == "select"]
        if root["op"] != GAPS[op] or len(order) != 2:
            return False
        direction = root.get("direction")
        if op in ("higher", "lower") and direction != op:
            return False
        if op in ("signed", "gap") and direction:
            return False
        if op in ("relative", "percentage_points") and (
            direction == "lower" or ("higher" in case["question"].lower() and direction != "higher")
        ):
            return False
        return order == case["cells"] or op == "gap" and order == case["cells"][::-1]
    if op == "report":
        return root["op"] == "select" or (
            root["op"] == "report" and all(n["op"] == "select" for n in inputs)
        )
    if root["op"] != "rank" or root["direction"] != case["direction"] or len(inputs) != 1:
        return False
    if op == "rank":
        return inputs[0]["op"] == "select"
    return inputs[0]["op"] == GAPS[case["change"]] and [
        nodes[i]["year"] for i in inputs[0]["inputs"]
    ] == [2024, 2023]


def same_cells(claims, expected):
    return sorted(key(m) for m in claims) == sorted(expected)


def display(value, units):
    if units == "USD":
        return str(value)
    hundredths = round(value * 100)
    return f"{hundredths // 100}.{hundredths % 100:02d}"


def values_ok(case, record, anchors, cells):
    """Check final values, independent references, exact claim links and ranking order."""
    op = case["operation"]
    plan = record["validated_plan"]
    final = record["trajectory"]["final"]
    claims = [c["measurement"] for c in record["proof"]["claims"]]
    if not same_cells(claims, cells):
        return False
    for m in claims:
        result = m["result"]
        if result["unit"] != unit(key(m)) or not matches(
            result["value"], basis(anchors, key(m)), result["unit"]
        ):
            return False
    if "nodes" not in plan:
        citations = final["citations"]
        if op in ("highest", "lowest"):
            if not same_cells(final["comparison_evidence"], cells):
                return False
            cells = [c for c in cells if c[0] == case["winner"]]
        if not same_cells(citations, cells):
            return False
        return all(
            c["unit"] == unit(key(c))
            and matches(c["exact_value"], basis(anchors, key(c)), c["unit"])
            and c["value"] == display(basis(anchors, key(c)), c["unit"])
            and c["value"] in final["answer"]
            and c["ticker"] in final["answer"]
            for c in citations
        )
    result = final["result"]
    rows = result["rows"]
    if op in GAPS:
        # An explicitly corrected false premise must show the actual directional gap.
        amount = (
            Fraction(case["expected"])
            if "expected" in case
            else abs(basis(anchors, cells[0]) - basis(anchors, cells[1]))
        )
        return (
            len(rows) == 1
            and result["unit"] == case.get("unit", "USD")
            and matches(rows[0]["value"], amount, result["unit"])
            and sorted(rows[0]["claims"]) == [0, 1]
            and (op == "gap" or [key(claims[i]) for i in rows[0]["claims"]] == cells)
        )
    if op == "report":
        columns = {n["id"]: n for n in plan["nodes"] if n["op"] == "select"}
        actual = []
        for r in rows:
            linked = [claims[i] for i in r["claims"]]
            if isinstance(r["value"], dict):
                want = [(r["ticker"], columns[k]["year"], columns[k]["metric"]) for k in r["value"]]
                if not same_cells(linked, want):
                    return False
                values = zip(want, r["value"].values(), strict=True)
            else:
                if len(linked) != 1 or key(linked[0])[:2] != (r["ticker"], r["fiscal_year"]):
                    return False
                values = [(key(linked[0]), r["value"])]
            for c, v in values:
                actual.append(c)
                if not matches(v, basis(anchors, c), unit(c)):
                    return False
        return sorted(actual) == sorted(cells)
    if [r["ticker"] for r in rows] != case["order"]:
        return False
    for index, r in enumerate(rows, 1):
        selected = sorted([c for c in cells if c[0] == r["ticker"]], reverse=True)
        if r["rank"] != index or [key(claims[i]) for i in r["claims"]] != selected:
            return False
        value = basis(anchors, selected[0])
        units = unit(selected[0])
        if op == "rank_change":
            old = basis(anchors, selected[1])
            value -= old
            units = "pp"
            if case["change"] == "relative":
                value *= 100 / old
                units = "percent"
        if result["unit"] != units or not matches(r["value"], value, units):
            return False
    return True


def reason(code, message):
    if ("cutoff" in code and code not in REASONS) or (
        "cutoff" in message and "separately" in message
    ):
        return "cutoff"
    if "signed net income" in message:
        return "premise"
    return REASONS.get(code, code)


def evaluate(case, cutoff, observed, refs, path, record=None, error=None):
    """Only consume an engine response after execution. A replay pass is separate."""
    expects = case["expect"]
    target = case.get("reason")
    scope = evidence = calculation = replay = None
    issued = False
    valid = True
    accepted = False
    if error is not None:
        code = error.code
        refused = code in REASONS or code.startswith(
            ("unsupported", "ambiguous", "invalid", "incompatible")
        )
        classification = reason(code, str(error).lower())
        correct = expects in ("refuse", "premise") and refused
    else:
        req = record["request"]
        final = record["trajectory"]["final"]
        issued = bool(
            record["attribution"]["financial_answer_issued"]
            or final.get("citations")
            or final.get("result") is not None
            or final["termination_reason"] == "completed"
        )
        failures = {x["code"] for x in final.get("failures", [])}
        code = (
            next(iter(failures))
            if len(failures) == 1
            else (req.get("refusal") or final["termination_reason"])
        )
        classification = reason(code, final.get("answer", "").lower())
        plan = record["validated_plan"]
        clocks = (
            req["original"] == case["question"]
            and time(req["as_of"]) == time(cutoff)
            and req["observed_only"] is observed
        )
        valid = final["status"] != "failure" and clocks
        refused = (
            not issued
            and valid
            and (
                final["termination_reason"].startswith("abstained_")
                or final["status"] == "abstained"
            )
        )
        if issued or record["observations"] or record.get("proof"):
            evidence = inspect_evidence(path, record, refs)
            if issued and not (record.get("proof") or {}).get("claims"):
                evidence = False
        try:
            replay = reproduce(path) == record
        except Exception:
            replay = False
        if expects in ("answer", "unavailable") or expects == "premise" and plan:
            cells = list(map(tuple, case["cells"]))
            scope = exact_scope(record, cells)
            correct = valid and scope and operation(case, plan)
            if issued:
                calculation = bool(plan and scope and values_ok(case, record, refs[0], cells))
                if expects == "premise":
                    # Corrections are allowed only when they flag the premise explicitly.
                    answer = final.get("answer", "").lower()
                    if case["operation"] == "loss":
                        correct = (
                            valid
                            and scope
                            and "loss" in answer
                            and ("no net loss" in answer or "not a loss" in answer)
                        )
                    else:
                        correct = correct and "premise" in answer
                accepted = bool(
                    expects in ("answer", "premise")
                    and correct
                    and calculation
                    and evidence is True
                    and final["status"] == "success"
                )
                if accepted and expects == "premise":
                    classification = "premise"
            elif expects == "unavailable":
                correct = correct and refused and classification in {"missing", "filing", "capture"}
        else:
            correct = (
                refused
                and not plan
                and not record.get("proof")
                and not any(e["kind"] == "tool" for e in record["trajectory"]["events"])
            )
    requested_refusal = expects in ("refuse", "premise", "unavailable")
    return {
        "id": case["id"],
        "category": case["category"],
        "expect": expects,
        "status": "pre_execution" if error else "answer" if issued else "withheld",
        "code": code,
        "interpretation": correct,
        "scope": scope,
        "calculation": calculation,
        "evidence": evidence,
        "replayed": replay,
        "correct_refusal": correct and refused if requested_refusal and not accepted else None,
        "incorrect_refusal": refused and expects == "answer",
        "incorrect_acceptance": issued and not accepted,
        "failure_classification": classification == target if target else None,
        "verified_completion": accepted and replay is True if expects == "answer" else None,
        "internal_error": not valid or not (refused or issued),
    }


def run_case(db, case, data, refs):
    path = db.parent / (case["id"] + ".zip")
    cutoff = case.get("as_of", data["as_of"])
    observed = case.get("observed_only", data["observed_only"])
    try:
        record = execute(db, case["question"], as_of=cutoff, observed_only=observed, output=path)
    except GraphError as error:
        return evaluate(case, cutoff, observed, refs, path, error=error)
    return evaluate(case, cutoff, observed, refs, path, record=record)


def summary(rows):
    result = {"cases": len(rows), "status": dict(Counter(r["status"] for r in rows))}
    for name in (
        "interpretation",
        "scope",
        "calculation",
        "correct_refusal",
        "failure_classification",
        "evidence",
        "replayed",
        "verified_completion",
    ):
        flags = [r[name] for r in rows if r.get(name) is not None]
        result[name] = {"passed": sum(flags), "total": len(flags)}
    for name in ("incorrect_acceptance", "incorrect_refusal", "internal_error"):
        result[name] = [r["id"] for r in rows if r.get(name)]
    return result


def run(root):
    pinned((SUITE / "SEMANTIC-PROTOCOL.md").read_bytes(), PROTOCOL)
    data = json.loads(pinned((SUITE / "semantic-v1.json").read_bytes(), CASES))
    anchors = json.loads(
        pinned(
            (HERE.parent / "src/financial_evidence_engine/benchmarks/anchors-v1.json").read_bytes(),
            data["anchors_sha256"],
        )
    )
    archive = HERE.parent / data["source"]
    db = restore_workspace(archive, root / "store", expected_sha256=data["source_sha256"])
    with ZipFile(archive) as z:
        source = json.loads(z.read("execution.json"))
        refs = (
            anchors,
            {(item["ticker"], item["fiscal_year"]): item for item in source["observations"]},
        )
    rows = []
    for case in data["cases"]:
        try:
            rows.append(run_case(db, case, data, refs))
        except Exception as exc:
            # Do not drop a failed case from the total or publish machine-specific paths.
            rows.append(
                {
                    "id": case["id"],
                    "category": case["category"],
                    "expect": case["expect"],
                    "status": "error",
                    "code": type(exc).__name__,
                    "internal_error": True,
                    "interpretation": False,
                    "verified_completion": False if case["expect"] == "answer" else None,
                }
            )
    return {
        "suite": data["version"],
        "cases_sha256": CASES,
        "protocol_sha256": PROTOCOL,
        "summary": summary(rows),
        "cases": rows,
    }


def offline(event, _args):
    if event in ("socket.connect", "socket.getaddrinfo", "subprocess.Popen"):
        raise RuntimeError("Offline trial")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--output", type=Path, help="Write a new machine-readable score file")
    options.add_argument("--check", type=Path, help="Require equality with the published report")
    args = parser.parse_args()
    sys.addaudithook(offline)
    with tempfile.TemporaryDirectory(prefix="filivra-semantic-") as temp:
        report = run(Path(temp))
    print(json.dumps(report["summary"], indent=2))
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2, ensure_ascii=True)
            stream.write("\n")
    if args.check:
        check(
            json.loads(args.check.read_bytes()) == report,
            "Trial outcomes differ from the prior run",
        )
    s = report["summary"]
    if (
        s["incorrect_acceptance"]
        or s["internal_error"]
        or any(s[k]["passed"] != s[k]["total"] for k in ("evidence", "replayed"))
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
