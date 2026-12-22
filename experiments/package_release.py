"""Assemble or verify the Filivra source and reviewer kits using only the standard library."""

import argparse
import base64
import csv
import hashlib
import io
import json
import re
import stat
import struct
import tomllib
import zipfile
from email.parser import BytesHeaderParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRAND = "Filivra"
PROJECT = "financial-evidence-engine"
PACKAGE = PROJECT.replace("-", "_")
RELEASE = "RELEASE-MANIFEST.json"
PAYLOAD = "PAYLOAD-MANIFEST.json"
LIMIT = 32 * 1024 * 1024
NOTICES = ("LICENSE", "THIRD_PARTY_NOTICES.md")
# Only byte-for-byte reviewed research data. Never promote a fresh trace by filename.
REVIEWED = {
    "experiments/analyst-cases.json": (
        "83082906ab32af1c9136af628b256e0a772d6429ff83f4909fc7c6df2fa037a1"
    ),
    "experiments/analyst-evaluation.json": (
        "e2a650103befebe2bcc4556efa8d4ac83640fe06fdcfd2ca0e8c6bdced8b3514"
    ),
    "experiments/apple-fy2024-live.json": (
        "0e359ef3401e61ee718fed7e1c3b1d0eb9239c9a782a5ed2999f2fc0e57453a6"
    ),
    "experiments/apple-fy2024-offline.json": (
        "2614e30df82154a0792e4723d3e924b205609b53be513c11170b2e59005de455"
    ),
    "experiments/composition-v1/benchmark.json": (
        "645a7ba36424670d955c7247612b03d5d019c1d08bdcaad9d563ed1bfb6e8838"
    ),
    "experiments/composition-v1/growth-and-margin.json": (
        "faa3767052a289f154a5380ecf299fe0fc95bf1a05b790e2fd600fe0f132e843"
    ),
    "experiments/composition-v1/growth-and-margin.zip": (
        "4f18e1af63a06b62e51bc4f2f57381cad2df20c1b73461fc39e567754347bf4a"
    ),
    "experiments/composition-v1/historical-cutoff.zip": (
        "50c59905f2b6c6ccf0b8183717df692ac564cc6e3981158485afae227f7af074"
    ),
    "experiments/composition-v1/profitability-change.json": (
        "3cc8be9136d22f3b6d939d0dd9994c219f6872dc35aa46af806e15323cd1e17d"
    ),
    "experiments/composition-v1/profitability-change.zip": (
        "3233f707eef7ac2c4dadc69e8f91197f3ba763c0a4ddf63e55c26d6bff04aa98"
    ),
    "experiments/composition-v1/results.json": (
        "502d2f6be7ce90346014c12feb5de48ae3dbe592ae85af223c43a660c5a9ceb1"
    ),
    "experiments/corrective-v1/SEMANTIC-PROTOCOL.md": (
        "2734cc7c7cdf7da85449776e62142fc27003069f696fb484a8de311552e4f7c4"
    ),
    "experiments/corrective-v1/semantic-v1.json": (
        "95aeae2ee9bc84c061d271f69f9d634f9c47af3afcb30f9eedab761f8a4df751"
    ),
    "experiments/corrective-v1/results.json": (
        "5c8d3ba815c409794aa9011b8ef1047538eee5ca4ba96659c9d5ffdacd22f69c"
    ),
    "experiments/milestone-2-live.json": (
        "a4b906f65a8508af5b4f0558f4ad2db0f87fa950b8ff0bb6795c615465fe5406"
    ),
    "experiments/portable-v1/alphabet.zip": (
        "eced39b760c0e80702afbd73b4c73ccb4108c1136623f398cbf4d706b6b2ab3c"
    ),
    "experiments/portable-v1/planning/results.json": (
        "95ac5a64783c1b34f21f78cc0f606343babf3a613fd7284d4d9990609d05e8b9"
    ),
    "experiments/portable-v1/profitability.zip": (
        "67151e858815f6b5f8bd4d1998c87219c13100bee9a4de5aed5d5e9921776955"
    ),
    "experiments/portable-v1/unsupported.zip": (
        "70cd3faf01ef6e42025be406273dd6f453867d0f09791d8a1c9578627ed0d1f7"
    ),
    "experiments/release-v1/questions.json": (
        "d4a4e99f80da5397c10b1b8f2e5c6185751cb2a4bf6135090553d2177fabc313"
    ),
    "experiments/release-v1/resources.json": (
        "13f5d0dab5cf5aa4d043ac37ce1b692e70be9dea9c545a8c6f0ce14c80b6447c"
    ),
    "experiments/release-v1/results.json": (
        "886dbf57bec9d9d3294bee9cacb80f57ae56f7ac5af1b9d68246768226cdd659"
    ),
    "experiments/research-v1/annual-report.json": (
        "d2d8f59f523aea56f17d6fef0138c797240d4d2c690a50bfdfeab67cb71718d7"
    ),
    "experiments/research-v1/annual-report.zip": (
        "28e5ab539df70cbdab959dd10ead265d459e09f95587403b86baf39e50d68c30"
    ),
    "experiments/research-v1/margin-trend.zip": (
        "36ebb271c764e4a2046b8a4a3e6b02f27bf37dc5f1b84be2e4bf3357194abc2f"
    ),
    "experiments/research-v1/missing-input.zip": (
        "eb13772b083b3428d4a656c1c7d42502d3393821316e65d6e8e0f9262cba689d"
    ),
    "experiments/research-v1/screen.zip": (
        "e1933ba6b0c69b92af6036b48e49f223645d0f07b51d80d56f748dd2efdffafc"
    ),
}
SOURCE = (
    *NOTICES,
    *REVIEWED,
    ".gitignore",
    "AGENTS.md",
    "Makefile",
    "PROGRESS.md",
    "README.md",
    "TASKS.md",
    "pyproject.toml",
    "docs/*.md",
    "study-notes/*.md",
    "native/*.swift",
    "tests/test_*.py",
    "tests/test_*.mjs",
    "experiments/*.py",
    "experiments/*.md",
    f"src/{PACKAGE}/*.py",
    f"src/{PACKAGE}/benchmarks/*.json",
    *(f"src/{PACKAGE}/static/*.{ext}" for ext in ("js", "html", "css", "svg")),
    "experiments/portable-v1/README.md",
    "experiments/composition-v1/README.md",
    "experiments/research-v1/README.md",
)
OPTIONAL = ("REVIEW.md", "CHANGELOG.md", "SECURITY.md", ".github/workflows/checks.yml")
PERSONAL = re.compile(
    r"/(?:users|home|private/var|var/folders)/|[a-z]:[\\/]+users[\\/]|file:/{3}"
    r"|://[^\s/]+@|[\w.+-]@[\w.-]+\.[a-z]{2,}",
    re.I,
)
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|Bearer\s+(?!credential in )[\w.+/-]{8,}"
    r"|authorization[\W_]+basic\s+[\w+/]{8,}"
    r"|\b(?:sk-|gh[oprsu]_|github_pat_|(?-i:hf_)|xox[baprs]-)[\w-]{10,}"
    r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}|\beyJ[\w-]{6,}\.[\w-]+\.[\w-]+"
    r"""|(?:api[_-]?key|secret|password|token|sec_user_agent)["']?\s*[:=]\s*["'][^\s"']{5,}"""
    r"""|(?:\btoken|api_key|password|secret|secret_access_key|sec_user_agent)=[\w+./-]{6,}""",
    re.I,
)


def require(ok, error):
    if not ok:
        raise ValueError(error)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_path(name):
    require(
        0 < len(name) <= 240
        and all(
            re.fullmatch(r"[A-Za-z0-9_.+-]+", segment)
            and not segment.endswith(".")
            and not re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", segment)
            for segment in name.split("/")
        ),
        "Unsafe release path",
    )


def scan(name, data):
    """Fail closed. Whitelist only existing negative-test literals in their own modules."""
    text = data.decode("utf8")
    require("\x00" not in text, "Unexpected binary payload")
    if "\\u" in text or "\\/" in text:
        text = re.sub(
            r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text.replace("\\/", "/")
        )
    if name == "tests/test_sec_client.py":
        for contact in ("research", "admin"):
            text = text.replace(contact + "@example.com", "")
        for user in ("user:pass", "user"):
            text = text.replace(user + "@data.sec.gov", "")
        text = text.replace("gov\\\\" + "@evil.com", "")
    if name == "tests/test_dashboard.py":
        text = text.replace("sk-" + "test-private-key", "")
    if name == "tests/test_providers.py":
        for test in (
            "Bearer " + "secret-test",
            "Bearer " + "abcdefgh",
            "token=" + "never-store",
            "sk-" + "abcdefghijk",
            "hf_" + "exampleValue",
            "ghs_" + "exampleValue",
            "xoxb-" + "exampleValue",
            "my" + "@example.com",
            "user:key" + "@example.org",
            "127.0.0.1\\\\" + "@example.org",
            '"api_key":' + '"private value"',
        ):
            text = text.replace(test, "")
    # No private path or credential contents in error messages.
    if PERSONAL.search(text) or SECRET.search(text):
        raise ValueError(f"Review possible contact, private path or credential in {name}")


def read_file(root, name):
    check_path(name)
    require(not root.is_symlink(), "Symlink in payload")
    path = root
    for part in name.split("/"):
        path /= part
        require(not path.is_symlink(), "Symlink in payload")
    require(path.is_file() and path.stat().st_size <= LIMIT, "Missing or oversized release file")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    require(len(data) <= LIMIT, "Oversized release file")
    return data


def select(root, patterns):
    files = {}
    total = 0
    for pattern in patterns:
        before = len(files)
        for path in root.glob(pattern):
            if path.name.startswith(".") and path.name != ".gitignore":
                continue
            name = path.relative_to(root).as_posix()
            files[name] = read_file(root, name)
            total += len(files[name])
            require(total <= LIMIT * 2 and len(files) <= 512, "Oversized inputs")
        require(before < len(files), f"Missing required source {pattern}")
    return files


def members(data):
    """Bound the ZIP directory before indexing. Accept only regular, contiguous files."""
    require(22 <= len(data) <= LIMIT, "Invalid ZIP length")
    sig, disk, start, count, entries, size, offset, end = struct.unpack_from("<4s4H2LH", data, -22)
    require(
        sig == b"PK\x05\x06"
        and not (disk or start or end)
        and 0 < count == entries <= 512
        and size <= count * 300
        and data[-42:-38] != b"PK\x06\x07"
        and offset + size == len(data) - 22,
        "Invalid ZIP directory",
    )
    files = {}
    seen = set()
    total = cursor = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        require(len(archive.filelist) == count, "ZIP member count")
        for info in archive.infolist():
            name = info.filename
            check_path(name)
            total += info.file_size
            require(
                name == info.orig_filename
                and name.lower() not in seen
                and not (info.comment or info.extra or info.flag_bits)
                and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                and info.header_offset == cursor
                and info.file_size <= LIMIT
                and total <= LIMIT * 2,
                "Unsafe, duplicate or oversized ZIP member",
            )
            seen.add(name.lower())
            cursor += 30 + len(name) + info.compress_size
            files[name] = archive.read(info)  # includes CRC
            require(len(files[name]) == info.file_size, "Truncated ZIP entry")
    require(cursor == offset, "Unexpected ZIP contents")
    return files


def seal(data):
    record = json.loads(data)
    message = {k: v for k, v in record.items() if k != "sha256"}
    raw = json.dumps(message, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    require(sha(raw) == record["sha256"], "Historical record digest")
    return record


def check_example(data, scanned):
    """Check closure and privacy. Use fee reproduce to check financial semantics."""
    parts = members(data)
    raw = parts.pop("execution.json")
    scan("execution.json", raw)
    required = set()
    for row in seal(raw)["observations"]:
        key = row["bundle_id"]
        require(re.fullmatch(r"[a-f0-9]{64}", key), "Invalid bundle ID")
        metadata = parts.pop(f"bundles/{key}/manifest.json")
        result = parts.pop(f"bundles/{key}/result.json")
        require(sha(metadata) == key and sha(result) == row["result_sha256"], "Bundle digest")
        scan("manifest.json", metadata)
        scan("result.json", result)
        for entry in json.loads(metadata)["sources"]:
            required.add("objects/" + entry["sha256"] + ".json")
    require(parts.keys() == required, "Unexpected or missing source objects")
    for name, content in parts.items():
        require(name == f"objects/{sha(content)}.json", "Source digest")
        if name not in scanned:
            scan(name, content)
            scanned.add(name)


def check_report(name, files):
    """For local audit of older, private report/trace pairs only."""
    report = seal(files[name])
    require(report["id"] == name.split("/")[-2], "Wrong historical report")
    traces = files[name.removesuffix("report.json") + "traces.jsonl"].splitlines()
    for result, raw in zip(report["results"], traces, strict=True):
        trace = seal(raw)
        require(
            result["trace_sha256"] == trace["sha256"] and result["run_id"] == trace["run_id"],
            "Wrong trace for historical report",
        )


def version(files):
    project = tomllib.loads(files["pyproject.toml"].decode())["project"]
    require(project["name"] == PROJECT, "Unexpected project")
    require(
        project.get("license") == "MIT" and project.get("license-files") == list(NOTICES),
        "Expected MIT package declaration and both notices",
    )
    require(re.fullmatch(r"[A-Za-z0-9_.+-]+", project["version"]), "Nonportable version")
    return project["version"]


def wheel_name(v):
    return f"wheelhouse/{PACKAGE}-{v}-py3-none-any.whl"


def check_wheel(files, v):
    wheel = members(files[wheel_name(v)])
    dist = f"{PACKAGE}-{v}.dist-info/"
    core = {
        name.removeprefix("src/"): data for name, data in files.items() if name.startswith("src/")
    }
    core.update({dist + "licenses/" + name: files[name] for name in NOTICES})
    meta = {
        dist + part for part in ("METADATA", "WHEEL", "entry_points.txt", "top_level.txt", "RECORD")
    }
    require(
        set(wheel) == core.keys() | meta and all(wheel[k] == data for k, data in core.items()),
        "Wheel and source package disagree",
    )
    for name, data in wheel.items():
        scan(name, data)
    metadata = wheel[dist + "METADATA"]
    headers = BytesHeaderParser().parsebytes(metadata)
    require(
        headers.get_all("License-Expression") == ["MIT"]
        and sorted(headers.get_all("License-File", [])) == sorted(NOTICES)
        and "License" not in headers,
        "Incorrect wheel licensing metadata",
    )
    require(
        f"\nName: {PROJECT}\nVersion: {v}\n".encode() in metadata
        and metadata.endswith(files["README.md"]),
        "Stale wheel metadata",
    )
    entry = f"[console_scripts]\nfee = {PACKAGE}.cli:main\n"
    require(wheel[dist + "entry_points.txt"] == entry.encode(), "Unexpected console entry")
    rec = dist + "RECORD"
    rows = list(csv.reader(io.StringIO(wheel[rec].decode())))
    expected = [[rec, "", ""]]
    for name, raw in wheel.items():
        if name != rec:
            digest = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
            expected.append([name, "sha256=" + digest, str(len(raw))])
    require(sorted(rows) == sorted(expected), "Invalid wheel RECORD")


def manifest(files, kind, v):
    entries = [
        {"path": name, "bytes": len(data), "sha256": sha(data)}
        for name, data in sorted(files.items())
    ]
    meta = {"schema": 1, "kind": kind, "version": v, "files": entries}
    return (json.dumps(meta, sort_keys=True, indent=2) + "\n").encode()


def pack(files, kind, v):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, data in sorted({**files, PAYLOAD: manifest(files, kind, v)}.items()):
            info = zipfile.ZipInfo(BRAND + "/" + name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            if not name.endswith((".zip", ".whl")):
                info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    return stream.getvalue()


def check_payload(files, kind):
    v = version(files)
    require(files.pop(PAYLOAD) == manifest(files, kind, v), "Payload manifest mismatch")
    allowed = set(OPTIONAL)
    for pattern in SOURCE:
        names = {
            name
            for name in files
            if Path(name).match(pattern)
            and name.count("/") == pattern.count("/")
            and (not Path(name).name.startswith(".") or name == ".gitignore")
        }
        require(names, f"Missing required source {pattern}")
        allowed.update(names)
    if kind == "review":
        allowed.add(wheel_name(v))
        check_wheel(files, v)
    require(files.keys() <= allowed, "Unexpected file in payload")
    scanned = set()
    for name, data in files.items():
        if name.endswith(".zip"):
            check_example(data, scanned)
        elif not name.endswith(".whl"):
            scan(name, data)
    for name, digest in REVIEWED.items():
        require(sha(files[name]) == digest, f"Unreviewed research material in {name}")
    return v


def sums(files):
    return "".join(f"{sha(data)}  {name}\n" for name, data in sorted(files.items())).encode()


def examples(files):
    return {
        "examples/" + k.removeprefix("experiments/"): data
        for k, data in files.items()
        if k.endswith(".zip")
    }


def verify(files):
    if PAYLOAD in files:
        kind = json.loads(files[PAYLOAD])["kind"]
        require(kind in ("source", "review"), "Unknown payload")
        v = check_payload(files, kind)
        return {"kind": kind, "files": len(files), "version": v}
    require(files.pop("SHA256SUMS") == sums(files), "Release checksums")
    v = json.loads(files[RELEASE])["version"]
    require(files.pop(RELEASE) == manifest(files, "release", v), "Release manifest")
    source = {}
    for kind in ("source", "review"):
        data = members(files.pop(f"{BRAND}-{v}-{kind}.zip"))
        require(all(name.startswith(BRAND + "/") for name in data), "Unexpected top-level path")
        payload = {name.removeprefix(BRAND + "/"): raw for name, raw in data.items()}
        require(check_payload(payload, kind) == v, "Release version mismatch")
        if kind == "source":
            source = payload
        else:
            require(
                files
                == examples(source)
                | {k: source[k] for k in NOTICES}
                | {wheel_name(v): payload.pop(wheel_name(v))},
                "Loose examples, notices or wheel differ",
            )
            require(source == payload, "Source and reviewer content differ")
    return {
        "kind": "release",
        "source_files": len(source),
        "examples": len(examples(source)),
        "version": v,
    }


def build(root, wheel, output):
    require(not output.exists(), "Choose a new output directory")
    source = select(root, SOURCE)
    source.update(select(root, [name for name in OPTIONAL if (root / name).exists()]))
    v = version(source)
    require("wheelhouse/" + wheel.name == wheel_name(v), "Expected matching universal wheel")
    binary = {wheel_name(v): read_file(wheel.parent, wheel.name)}
    review = source | binary
    files = (
        binary
        | {name: source[name] for name in NOTICES}
        | examples(source)
        | {
            f"{BRAND}-{v}-source.zip": pack(source, "source", v),
            f"{BRAND}-{v}-review.zip": pack(review, "review", v),
        }
    )
    files[RELEASE] = manifest(files, "release", v)
    files["SHA256SUMS"] = sums(files)
    result = verify(files.copy())
    output.mkdir(parents=True)
    for name, data in files.items():
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(data)
        require(read_file(output, name) == data, "Write verification failed")
    return result


def verify_directory(root):
    require(not root.is_symlink() and root.is_dir(), "Expected directory")
    require((root / PAYLOAD).exists() or (root / RELEASE).exists(), "Missing manifest")
    files = {}
    total = 0
    for path in root.rglob("*"):
        require(not path.is_symlink(), "Symlink in release")
        if not path.is_dir():
            name = path.relative_to(root).as_posix()
            data = read_file(root, name)
            total += len(data)
            require(total <= LIMIT * 3 and len(files) < 512, "Oversized release")
            files[name] = data
    return verify(files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--output", type=Path, help="New directory only")
    parser.add_argument("--verify", type=Path, help="Release directory or untouched extracted root")
    args = parser.parse_args()
    if args.verify and not (args.wheel or args.output):
        result = verify_directory(args.verify)
    elif args.wheel and args.output and not args.verify:
        result = build(ROOT, args.wheel, args.output)
    else:
        parser.error("use --wheel W --output DIR or --verify DIR")
    print(json.dumps(result, sort_keys=True))
