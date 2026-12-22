"""Bounded, content-addressed transfer of a financial execution and its SEC inputs."""

from __future__ import annotations

import hashlib
import io
import json
import re
import stat
import struct
import tempfile
import zipfile
import zlib
from pathlib import Path

import duckdb

from financial_evidence_engine.analyst import Budget, run_agent
from financial_evidence_engine.evidence import AnalysisError, evidence_bytes, read_json
from financial_evidence_engine.execution import (
    COMPOSED_ENGINE,
    COMPOSED_FORMAT,
    ENGINE,
    FORMAT,
    GRAPH_FORMATS,
    INTENT_ENGINE,
    MAX_BUNDLES,
    PAIRED_FORMAT,
    RC2_ENGINE,
    RESEARCH_ENGINE,
    RESEARCH_FORMAT,
    _evaluate,
    _inventory,
    _proof,
    execution_record,
    rebuild_record,
)
from financial_evidence_engine.planning import (
    Model,
    Plan,
    intent_issue,
    requested_plan,
    trace_request,
)
from financial_evidence_engine.store import connect, ingest
from financial_evidence_engine.traces import canonical, digest, seal

MIB = 1024 * 1024
MAX_ARCHIVE = 48 * MIB
MAX_UNPACKED = 96 * MIB
MAX_LOGICAL = 192 * MIB
MAX_MEMBERS = 256
HASH = re.compile("[0-9a-f]{64}")
OBJECT = re.compile(r"objects/([0-9a-f]{64})\.json")
BUNDLE = re.compile(r"bundles/([0-9a-f]{64})/(manifest|result)\.json")
RECORD = "execution.json"


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _limit(name):
    if name == RECORD:
        return 8 * MIB
    if OBJECT.fullmatch(name):
        return 24 * MIB
    if BUNDLE.fullmatch(name):
        return MIB
    raise AnalysisError("Unsafe or unknown portable member path")


def _bounded_json(raw):
    # Byte limits alone permit millions of tiny nested containers before decoding.
    if raw.count(b"{") + raw.count(b"[") > 125_000 or raw.count(b",") + raw.count(b":") > 2_000_000:
        raise AnalysisError("Portable JSON exceeds structural limits")


def _sources(raw, key):
    if _sha(raw) != key:
        raise AnalysisError("Portable manifest digest mismatch")
    sources = read_json(raw)["sources"]
    if not isinstance(sources, list) or not 1 <= len(sources) <= 64:
        raise AnalysisError("Invalid portable source list")
    for entry in sources:
        sha = entry["sha256"]
        if not HASH.fullmatch(sha) or entry["raw_path"] != f"raw/{sha}.json":
            raise AnalysisError("Invalid portable source path")
        yield sha


def _check_size(total, count, logical):
    if total > MAX_UNPACKED or count > MAX_MEMBERS or logical > MAX_LOGICAL:
        raise AnalysisError("Portable evidence exceeds size or count limits")


def _pack(db, record: dict) -> bytes:
    """Call immediately after execution_record on the same connection."""
    stream = io.BytesIO()
    written = {}
    total = logical = 0

    def add(name, value):
        nonlocal total, logical
        size = len(value)
        if not 0 < size <= _limit(name):
            raise AnalysisError("Portable member exceeds size limit")
        _bounded_json(value)
        written[name] = size
        total += size
        logical += size
        _check_size(total, len(written), logical)
        # Fixed metadata excludes local paths, machine timestamps and file modes.
        archive.writestr(zipfile.ZipInfo(name), value, compress_type=zipfile.ZIP_DEFLATED)
        if stream.tell() > MAX_ARCHIVE:
            raise AnalysisError("Portable archive exceeds transfer limit")

    with zipfile.ZipFile(stream, "w", allowZip64=False) as archive:
        add(RECORD, canonical(record))
        for item in record["observations"]:
            key = item["bundle_id"]
            directory = Path(db.execute("SELECT path FROM bundles WHERE id=?", [key]).fetchone()[0])
            manifest = evidence_bytes(directory / "manifest.json", MIB)
            result = evidence_bytes(directory / "result.json", MIB)
            if _sha(result) != item["result_sha256"]:
                raise AnalysisError("Changed financial result during export")
            add(f"bundles/{key}/manifest.json", manifest)
            add(f"bundles/{key}/result.json", result)
            for sha in _sources(manifest, key):
                name = f"objects/{sha}.json"
                if name in written:
                    logical += written[name]
                    _check_size(total, len(written), logical)
                    continue
                data = evidence_bytes(directory / "raw" / f"{sha}.json", _limit(name))
                if _sha(data) != sha:
                    raise AnalysisError("Changed evidence during export")
                add(name, data)
    if stream.tell() > MAX_ARCHIVE:
        raise AnalysisError("Portable archive exceeds transfer limit")
    return stream.getvalue()


def _save(db, record: dict, output: Path) -> str:
    """Publish only complete bytes, never overwrite an existing file."""
    data = _pack(db, record)
    with output.open("xb") as target:
        target.write(data)
    return _sha(data)


def export_execution(db_path: Path, record: dict, output: Path) -> str:
    """Reject delayed exports when the recorded decision or evidence has drifted."""
    with connect(db_path, read_only=True) as db:
        if canonical(rebuild_record(db, record)) != canonical(record):
            raise AnalysisError("Execution or evidence changed before export")
        return _save(db, record, output)


def _preflight(data):
    # Bound central directory allocation before ZipFile builds its index. V1 permits
    # one disk, no archive comment, no appended data and no ZIP64 extensions.
    if not 22 <= len(data) <= MAX_ARCHIVE:
        raise AnalysisError("Invalid portable archive size")
    signature, disk, start, count, entries, size, offset, comment = struct.unpack_from(
        "<4s4H2LH", data, len(data) - 22
    )
    if (
        signature != b"PK\x05\x06"
        or disk
        or start
        or comment
        or count != entries
        or not 1 <= count <= MAX_MEMBERS
        or size > 256 * count
        or size + offset != len(data) - 22
        or data[-42:-38] == b"PK\x06\x07"
    ):
        raise AnalysisError("Malformed or oversized portable archive")
    return count, offset


def _members(data):
    count, directory_offset = _preflight(data)
    cursor = 0
    files = {}
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if len(archive.infolist()) != count:
            raise AnalysisError("Portable directory count mismatch")
        for info in archive.infolist():
            name = info.filename
            if (
                info.header_offset != cursor
                or name != info.orig_filename
                or name in files
                or info.extra
                or info.comment
                or info.flag_bits & ~0x800
                or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
                or not 0 < info.file_size <= _limit(name)
            ):
                raise AnalysisError("Unsafe, duplicate or oversized portable member")
            # ASCII member names, a fixed local header and no local extra fields.
            cursor += 30 + len(name) + info.compress_size
            total += info.file_size
            _check_size(total, count, total)
            raw = archive.read(info)
            if len(raw) != info.file_size:
                raise AnalysisError("Truncated portable member")
            if (match := OBJECT.fullmatch(name)) and _sha(raw) != match[1]:
                raise AnalysisError("Portable source digest mismatch")
            _bounded_json(raw)
            files[name] = raw
    if cursor != directory_offset:
        raise AnalysisError("Unexpected bytes in portable archive")
    return files


def _record(data):
    read_json(data)  # Reject duplicate keys and nonstandard constants.
    record = json.loads(data)  # Trajectory deadlines may be JSON floats.
    if (
        (record["format"], record["engine"])
        not in (
            (FORMAT, ENGINE),
            (FORMAT, RC2_ENGINE),
            (PAIRED_FORMAT, RC2_ENGINE),
            (FORMAT, INTENT_ENGINE),
            (PAIRED_FORMAT, INTENT_ENGINE),
            (COMPOSED_FORMAT, COMPOSED_ENGINE),
            (RESEARCH_FORMAT, RESEARCH_ENGINE),
        )
        or not isinstance(record["observations"], list)
        or len(record["observations"]) > MAX_BUNDLES
    ):
        raise AnalysisError("Unsupported portable execution schema, engine or scope")
    if record["sha256"] != digest({k: v for k, v in record.items() if k != "sha256"}):
        raise AnalysisError("Portable record digest mismatch")
    return record


def _restore(files, record, base, db):
    """Write only generated paths under a private temporary root. Never extract a ZIP."""
    used = set()
    logical = sum(map(len, files.values()))
    files.pop(RECORD)
    for item in record["observations"]:
        key = item["bundle_id"]
        if not HASH.fullmatch(key):
            raise AnalysisError("Invalid portable bundle identifier")
        manifest = files.pop(f"bundles/{key}/manifest.json")
        result = files.pop(f"bundles/{key}/result.json")
        if _sha(result) != item["result_sha256"]:
            raise AnalysisError("Portable result digest mismatch")
        directory = base / key
        (directory / "raw").mkdir(parents=True)
        (directory / "manifest.json").write_bytes(manifest)
        (directory / "result.json").write_bytes(result)
        for sha in _sources(manifest, key):
            name = f"objects/{sha}.json"
            content = files[name]
            if name in used:
                logical += len(content)
                _check_size(0, 0, logical)
            used.add(name)
            (directory / "raw" / f"{sha}.json").write_bytes(content)
        ingest(db, directory)  # Recompute the original analysis and validate its pointers.
    if set(files) != used:
        raise AnalysisError("Unexpected unreferenced portable member")


def _historical(artifact, expected_sha256, root, db_path):
    data = artifact if isinstance(artifact, bytes) else evidence_bytes(artifact, MAX_ARCHIVE)
    if expected_sha256 is not None and _sha(data) != expected_sha256:
        raise AnalysisError("Portable archive differs from expected SHA-256")
    try:
        files = _members(data)
        record = _record(files[RECORD])
        with connect(db_path) as db:
            _restore(files, record, Path(root), db)
            rebuilt = rebuild_record(db, record)
        if canonical(rebuilt) != canonical(record):
            raise AnalysisError("Portable request, evidence dependencies or verification diverged")
        return rebuilt
    except KeyError as exc:
        raise AnalysisError("Missing portable member or required field") from exc
    except (
        AttributeError,
        IndexError,
        TypeError,
        ValueError,
        RecursionError,
        ArithmeticError,
        StopIteration,
        OSError,
        duckdb.Error,
        zipfile.BadZipFile,
        EOFError,
        zlib.error,
        struct.error,
        NotImplementedError,
    ) as exc:
        raise AnalysisError("Malformed portable execution") from exc


def reproduce(artifact: Path | bytes, *, expected_sha256: str | None = None) -> dict:
    """Historical reproduction. No database, model, live URL or path from the sender."""
    with tempfile.TemporaryDirectory(prefix="fee-replay-") as root:
        return _historical(artifact, expected_sha256, root, Path(":memory:"))


def restore_workspace(
    artifact: Path | bytes, workspace: Path, *, expected_sha256: str | None = None
) -> Path:
    """Populate a new local store from one verified artifact. Never merge or overwrite."""
    if workspace.exists() or workspace.is_symlink():
        raise AnalysisError("Choose a new workspace directory")
    data = artifact if isinstance(artifact, bytes) else evidence_bytes(artifact, MAX_ARCHIVE)
    # Verify even semantic replay in isolation before persisting any sender-controlled bytes.
    reproduce(data, expected_sha256=expected_sha256)
    workspace.mkdir(mode=0o700, parents=True, exist_ok=False)
    database = workspace / "research.duckdb"
    _historical(data, expected_sha256, workspace, database)
    return database


def _values(proof):
    if not proof:
        return []
    return [
        {
            **{k: row[k] for k in ("ticker", "cik", "fiscal_year", "metric")},
            "value": row["result"]["value"],
            "unit": row["result"]["unit"],
        }
        for claim in proof["claims"]
        for row in (claim["measurement"],)
    ]


def revalidate(
    artifact: Path | bytes, db_path: Path, *, expected_sha256: str | None = None
) -> dict:
    """First reproduce, then assess the same approved operations against today's store."""
    record = reproduce(artifact, expected_sha256=expected_sha256)
    if record["format"] in GRAPH_FORMATS:
        return _revalidate_composition(record, db_path)
    trace = record["trajectory"]
    before = record["observations"]
    report = {
        "historical": "pass",
        "scope_check": "legacy_recorded_scope_only"
        if record["engine"] == RC2_ENGINE
        else record["verification"].get("scope_check", "legacy_recorded_scope_only"),
        "execution_sha256": record["sha256"],
        "original": _values(record["proof"]),
        "as_of": record["request"]["as_of"],
        "observed_only": trace["observed_only"],
    }
    if not record["validated_plan"]:
        return {**report, "status": "no_validated_plan"}
    plan = Plan.parse(record["validated_plan"])
    with connect(db_path, read_only=True) as db:
        try:
            now = _inventory(db, plan, trace)
            previous = {o["bundle_id"] for o in before}
            current = {o["bundle_id"] for o in now}
            report.update(added=sorted(current - previous), removed=sorted(previous - current))
            for ticker in plan.tickers:
                old_ids = {
                    o["cik"] for o in before if o["ticker"] == ticker and not o["exclusions"]
                }
                new_ids = {o["cik"] for o in now if o["ticker"] == ticker and not o["exclusions"]}
                if old_ids and new_ids and old_ids != new_ids:
                    return {**report, "status": "identity_conflict", "ticker": ticker}
            units = {o["currency"] for o in now if not o["exclusions"]}
            prior_units = set(record["request"]["input_units"])
            if prior_units and units and units != prior_units:
                return {
                    **report,
                    "status": "unit_conflict",
                    "current_units": sorted(units),
                    "original_units": sorted(prior_units),
                }
            answer, tools = _evaluate(db, plan, trace)
            errors = {v["error"]["category"] for v in tools.values() if not v["ok"]}
            if answer["status"] == "failure":
                status = "conflict" if "conflicting" in errors else "invalid_evidence"
                return {
                    **report,
                    "status": status,
                    "errors": sorted(errors),
                    "reason": answer["termination_reason"],
                }
            if errors:
                return {**report, "status": "unavailable", "errors": sorted(errors)}
            proof = _proof(db, plan, trace)
        except (AnalysisError, OSError, duckdb.Error):
            return {**report, "status": "invalid_evidence"}
    values = _values(proof)
    if report["original"] != values:
        status = "changed"
    elif previous != current or proof["sha256"] != record["proof"]["sha256"]:
        status = "evidence_changed"
    else:
        status = "unchanged"
    return {
        **report,
        "status": status,
        "current": values,
        "answer": answer,
        "current_proof_sha256": proof["sha256"],
    }


def rerun(
    artifact: Path | bytes,
    *,
    model: Model,
    output: Path,
    expected_sha256: str | None = None,
    budget: Budget | None = None,
) -> dict:
    """A new proposal on the historical inputs. The caller always chooses the provider."""
    if model is None or output.exists() or output.is_symlink():
        raise AnalysisError("Specify a model and a new output file for the rerun")
    with tempfile.TemporaryDirectory(prefix="fee-rerun-") as root:
        path = Path(root) / "isolated.duckdb"
        record = _historical(artifact, expected_sha256, root, path)
        if record["format"] in GRAPH_FORMATS:
            raise AnalysisError(
                "No model proposal in a composed request. Execute the graph explicitly."
            )
        prior = record["trajectory"]
        if "structured_request" in prior:
            # Only a new model run consumes prose. Do not offer an ambiguous
            # caption as a new question if that would change the typed request.
            plan = trace_request(prior)
            prompt = prior["question"]
            if (
                intent_issue(prompt)
                or requested_plan(prompt) != plan
                or not plan.matching_tickers(prompt)
            ):
                raise AnalysisError(
                    "Cannot represent these structured identifiers in a model prompt"
                )
        _, trace = run_agent(
            prior["question"],
            path,
            as_of=prior["as_of"],
            observed_only=prior["observed_only"],
            interactive=prior["interactive"],
            model=model,
            budget=budget or Budget(),
        )
        trace.pop("sha256")
        for field in ("requested_question", "bindings"):
            if field in prior:
                trace[field] = prior[field]
        trace = seal({**trace, "rerun_of": record["sha256"]})
        with connect(path, read_only=True) as db:
            fresh = execution_record(db, trace)
            _save(db, fresh, output)
        return fresh


def _revalidate_composition(record, db_path):
    previous = record["trajectory"]["final"]
    report = {
        **({"scope_check": "legacy_recorded_scope_only"} if record["engine"] == RC2_ENGINE else {}),
        "historical": "pass",
        "execution_sha256": record["sha256"],
        "as_of": record["request"]["as_of"],
        "observed_only": record["request"]["observed_only"],
        "original": previous,
    }
    try:
        with connect(db_path, read_only=True) as db:
            current = rebuild_record(db, record)
    except (AnalysisError, OSError, duckdb.Error):
        return {**report, "status": "invalid_evidence"}
    answer = current["trajectory"]["final"]
    before, after = ({o["bundle_id"] for o in r["observations"]} for r in (record, current))
    report.update(
        added=sorted(after - before),
        removed=sorted(before - after),
        current_proof_sha256=current["proof"]["sha256"],
    )
    for old, new in zip(record["request"]["issuers"], current["request"]["issuers"], strict=True):
        if old["ciks"] and new["ciks"] and old["ciks"] != new["ciks"]:
            return {**report, "status": "identity_conflict", "ticker": old["ticker"]}
    if answer["failures"]:
        codes = {f["code"] for f in answer["failures"]}
        status = "unavailable"
        for code in ("identity_conflict", "unit_conflict", "conflicting_observations"):
            if code in codes:
                status = "conflict" if code == "conflicting_observations" else code
                break
    elif previous != answer or _values(record["proof"]) != _values(current["proof"]):
        status = "changed"
    elif record["sha256"] != current["sha256"]:
        status = "evidence_changed"
    else:
        status = "unchanged"
    return {**report, "status": status, "current": answer}
