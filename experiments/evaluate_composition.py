"""Rebuild a temporary review store and score the public composition benchmark offline."""

import argparse
import hashlib
import io
import json
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from zipfile import ZipFile

from financial_evidence_engine.composition import (
    Composition,
    GraphError,
    _change,
    _rank,
    parse_question,
)
from financial_evidence_engine.evidence import AnalysisError
from financial_evidence_engine.execution import COMPOSED_ENGINE, execute
from financial_evidence_engine.portable import _historical, reproduce
from financial_evidence_engine.traces import canonical, seal

if __package__:
    from .check_composition import ANCHORS, ARCHIVES, ROOT, check_decimal, inspect_claims
else:
    from check_composition import ANCHORS, ARCHIVES, ROOT, check_decimal, inspect_claims

SOURCE = ROOT / "profitability-change.zip"
BENCHMARK = ROOT / "benchmark.json"


@contextmanager
def review_store():
    """The six annual bundles in A contain all observations for these cases."""
    with tempfile.TemporaryDirectory(prefix="fee-composition-") as folder:
        path = Path(folder) / "review.duckdb"
        _historical(SOURCE, ARCHIVES["profitability-change"], folder, path)
        yield path


def request(obj):
    if isinstance(obj, dict):
        return obj
    if obj not in ("profitability-change", "growth-and-margin"):
        raise ValueError("Unknown reference request")
    return json.loads((ROOT / (obj + ".json")).read_bytes())


def agrees(value, reference):
    if type(reference) is bool:
        return value is reference
    try:
        check_decimal(value, reference if isinstance(reference, int) else Fraction(reference))
        return True
    except (TypeError, ValueError, ArithmeticError):
        return False


def answer_matches(result, expected):
    if not result or result["unit"] != expected["unit"]:
        return False
    rows = result["rows"]
    tickers = [r["ticker"] for r in rows]
    values = expected["values"]
    if len(tickers) != len(values) or set(tickers) != set(values):
        return False
    if "order" in expected and (
        tickers != expected["order"] or [r.get("rank") for r in rows] != expected["ranks"]
    ):
        return False
    if "included" in expected and (
        result["included"] != expected["included"]
        or result["excluded"] != [t for t, v in values.items() if not v]
    ):
        return False
    if result["unit"] == "USD":
        return all(r["value"] == values[r["ticker"]] for r in rows)
    return all(agrees(r["value"], values[r["ticker"]]) for r in rows)


def lineage(proof):
    """Follow each successful cell to the correct issuer, metric, period and filing."""
    seen = set()
    for key in proof["order"]:
        node = proof["nodes"][key]
        for ticker, cell in node["rows"].items():
            if "error" in cell:
                continue
            if node["op"] == "select":
                (index,) = cell["claims"]
                claim = proof["claims"][index]
                row = claim["measurement"]
                if (ticker, node["metric"], node["year"], cell["value"]) != (
                    row["ticker"],
                    row["metric"],
                    row["fiscal_year"],
                    row["result"]["value"],
                ):
                    return False
                if (
                    claim["nodes"]["filing"]["data"]["accession"] != row["accession"]
                    or claim["nodes"]["eligibility"]["data"]["bundle_id"] not in row["bundle_ids"]
                ):
                    return False
                seen.add(index)
            else:
                inputs = [proof["nodes"][i]["rows"][ticker] for i in node["inputs"]]
                if set(cell["claims"]) != {k for part in inputs for k in part["claims"]}:
                    return False
    return seen == set(range(len(proof["claims"])))


def score(db, case, default_cutoff, anchors):
    plan = Composition.parse(request(case["request"]))
    cutoff = case.get("as_of", default_cutoff)
    when = datetime.fromisoformat(cutoff)
    observed = case.get("observed_only", False)
    with tempfile.TemporaryDirectory(dir=db.parent) as temp:
        path = Path(temp) / "case.zip"
        record = execute(db, plan, as_of=cutoff, observed_only=observed, output=path)
        proof = record["proof"]
        signals = {}
        try:
            signals["reproduced"] = reproduce(path) == record
        except AnalysisError:
            signals["reproduced"] = False
        checks = 0
        if proof["claims"]:
            try:
                with ZipFile(path) as z:
                    checks = inspect_claims(z, record, anchors)
                signals["provenance"] = lineage(proof) and checks > 0
            except (ValueError, KeyError, IndexError, TypeError, ArithmeticError):
                signals["provenance"] = False
    # Expectations are consumed only by the scorer, after the run.
    expected = case["expected"]
    final = record["trajectory"]["final"]
    errors = sorted({item["code"] for item in final["failures"]})
    intended = expected.get("covered", list(plan.tickers))
    signals["coverage"] = final["covered"] == intended and final["coverage"] == (
        "complete"
        if len(intended) == len(plan.tickers)
        else "partial"
        if intended
        else "unavailable"
    )
    if "code" in expected:
        signals["abstention"] = final["status"] == "abstained" and final["result"] is None
        signals["classification"] = errors == [expected["code"]]
    else:
        signals["financial"] = final["status"] == "success" and answer_matches(
            final["result"], expected
        )
    eligible = all(
        datetime.fromisoformat(anchors[f"{r['ticker']}-{r['fiscal_year']}"]["available_from"])
        <= when
        and (
            not observed
            or datetime.fromisoformat(c["nodes"]["eligibility"]["data"]["captured_at"]) <= when
        )
        for c in proof["claims"]
        for r in (c["measurement"],)
    )
    if proof["claims"] or expected.get("code") in ("capture_after_cutoff", "filing_after_cutoff"):
        signals["temporal"] = (
            eligible
            and datetime.fromisoformat(record["request"]["as_of"]) == when
            and record["request"]["observed_only"] == observed
            and signals["coverage"]
            and signals.get("classification", True)
        )
    return {
        "id": case["id"],
        "record": record["sha256"],
        "coverage": final["coverage"],
        "operand_checks": checks,
        "errors": errors,
        "result": final["result"],
        "signals": signals,
    }


def tampered(path, change):
    """Change only a copy of an execution. Recompute nested and outer digests."""
    with ZipFile(path) as z:
        members = {name: z.read(name) for name in z.namelist()}
    record = json.loads(members["execution.json"])
    change(record)
    for obj in [record["proof"], record["trajectory"], record]:
        obj.pop("sha256")
        obj.update(seal(obj))
    members["execution.json"] = canonical(record)
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        for k, v in members.items():
            z.writestr(k, v)
    return buf.getvalue()


def corruption(case):
    def edit(record):
        nodes = record["proof"]["nodes"]
        if case["target"] == "change":
            nodes["change"]["rows"]["AAPL"]["value"] = "999"
        elif case["target"] == "leaders":
            nodes["leaders"]["inputs"] = ["prior"]
        else:
            raise ValueError("Unknown mutation")

    try:
        reproduce(tampered(SOURCE, edit))
    except AnalysisError as exc:
        return "divergence" if "diverged" in str(exc) else "other_error"
    return "accepted"


def math_control(case):
    """Scalar controls only, with no claim about an issuer, date or filing."""
    if case["op"] == "rank":
        rows = {k: {"value": v} for k, v in case["values"].items()}
        return [[key, rows[key]["rank"]] for key in _rank(rows, "desc")]
    cell = _change(
        case["op"], Decimal(case["current"]), Decimal(case["previous"]), "percentage", "percent"
    )
    return cell.get("error") or cell["value"]


def evaluate():
    data = json.loads(BENCHMARK.read_bytes())
    if data["version"] != "fee-composition-benchmark-v1":
        raise ValueError("Unknown benchmark version")
    anchors = json.loads(ANCHORS.read_bytes())
    with review_store() as db:
        runs = [score(db, case, data["as_of"], anchors) for case in data["executions"]]
    controls = []
    for group in ("invalid", "arithmetic", "adversarial", "questions"):
        for case in data[group]:
            expected = case.get("expected", case.get("error"))
            try:
                if group == "invalid":
                    Composition.parse(request(case["request"]))
                    actual = "accepted"
                elif group == "arithmetic":
                    actual = math_control(case)
                elif group == "adversarial":
                    actual = corruption(case)
                else:
                    plan = parse_question(case["text"]).to_dict()
                    actual = (
                        expected
                        if expected in ARCHIVES and plan == request(expected)
                        else "wrong_plan"
                    )
            except GraphError as exc:
                actual = exc.code
            ok = actual == expected
            if group == "arithmetic" and isinstance(expected, str) and expected.isdigit():
                ok = agrees(actual, expected)
            controls.append({"id": case["id"], "actual": actual, "signals": {group: ok}})
    signals = {}
    for row in runs + controls:
        for key, ok in row["signals"].items():
            counts = signals.setdefault(key, {"passed": 0, "cases": 0})
            counts["passed"] += int(ok)
            counts["cases"] += 1
    return seal(
        {
            "version": data["version"],
            "engine": COMPOSED_ENGINE,
            "definitions": hashlib.sha256(BENCHMARK.read_bytes()).hexdigest(),
            "anchors": hashlib.sha256(ANCHORS.read_bytes()).hexdigest(),
            "source": ARCHIVES["profitability-change"],
            "summary": signals,
            "executions": runs,
            "controls": controls,
        }
    )


def offline(event, args):
    if event.startswith(("socket.", "subprocess.")) or event in ("os.system", "os.exec"):
        raise PermissionError("Offline evaluation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, help="Write a new report instead of checking the saved one"
    )
    args = parser.parse_args()
    sys.addaudithook(offline)
    report = evaluate()
    print(json.dumps(report["summary"], indent=2))
    if args.output:
        with args.output.open("x") as out:
            json.dump(report, out, indent=2)
            out.write("\n")
    elif canonical(report) != canonical(json.loads((ROOT / "results.json").read_bytes())):
        raise SystemExit("Results differ from the saved evaluation")
    if any(v["passed"] != v["cases"] for v in report["summary"].values()):
        raise SystemExit("One or more reference checks failed")
