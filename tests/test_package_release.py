"""Release boundaries. All synthetic fixtures here exercise packaging only."""

import base64
import hashlib
import io
import json
import stat
import zipfile

import pytest

from experiments import package_release as release


def archive(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


def sealed(**parts):
    raw = json.dumps(parts, separators=(",", ":"), sort_keys=True).encode()
    return json.dumps({**parts, "sha256": hashlib.sha256(raw).hexdigest()}).encode()


def wheel(code=b"pass", *, metadata=b"", bad_record=False):
    pkg = release.PACKAGE
    prefix = f"{pkg}-1.dist-info/"
    files = {
        f"{pkg}/cli.py": code,
        prefix + "licenses/LICENSE": b"MIT License",
        prefix + "licenses/THIRD_PARTY_NOTICES.md": b"Third-party materials",
        prefix + "WHEEL": b"Wheel-Version: 1.0\n",
        prefix + "METADATA": b"Metadata-Version: 2.4\nName: financial-evidence-engine\n"
        b"Version: 1\nLicense-Expression: MIT\nLicense-File: LICENSE\n"
        b"License-File: THIRD_PARTY_NOTICES.md\n" + metadata + b"\nREADME",
        prefix + "entry_points.txt": f"[console_scripts]\nfee = {pkg}.cli:main\n".encode(),
        prefix + "top_level.txt": pkg.encode(),
    }
    lines = []
    for name, data in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
        lines.append(f"{name},sha256={digest},{len(data)}")
    lines.append(prefix + "RECORD,,")
    files[prefix + "RECORD"] = b"bad" if bad_record else "\n".join(lines).encode()
    return archive(files)


@pytest.fixture
def kit(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    source = {
        "pyproject.toml": b'[project]\nname="financial-evidence-engine"\nversion="1"\n'
        b'license="MIT"\nlicense-files=["LICENSE","THIRD_PARTY_NOTICES.md"]\n',
        "LICENSE": b"MIT License",
        "THIRD_PARTY_NOTICES.md": b"Third-party materials",
        "README.md": b"README",
        "src/financial_evidence_engine/cli.py": b"pass",
        "experiments/test/sample.zip": archive({"execution.json": sealed(observations=[])}),
    }
    monkeypatch.setattr(release, "SOURCE", tuple(source))
    example = "experiments/test/sample.zip"
    monkeypatch.setattr(release, "REVIEWED", {example: release.sha(source[example])})
    binary = tmp_path / release.wheel_name("1")
    binary.parent.mkdir()
    binary.write_bytes(wheel())
    for name, data in source.items():
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
    return root, binary, tmp_path / "dist"


def test_both_kits_and_separate_examples_are_repeatable(kit):
    root, binary, out = kit
    for extra in (".env", "experiments/raw-report.json", "experiments/test/unreviewed.zip"):
        (root / extra).write_bytes(b"excluded")
    for path in (
        "apple-decisions.jsonl",
        "planning/decisions.jsonl",
        "prior/id/traces.jsonl",
        "recorded-apple/apple-attribution.zip",
    ):
        target = root / "experiments/portable-v1" / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(b"excluded")
    result = release.build(*kit)
    for name in release.NOTICES:
        assert (out / name).read_bytes() == (root / name).read_bytes()
    another = out.with_name("repeat")
    release.build(root, binary, another)
    assert release.verify_directory(out) == result
    assert (out / "examples/test/sample.zip").read_bytes() == (
        root / "experiments/test/sample.zip"
    ).read_bytes()
    assert (out / "SHA256SUMS").read_bytes() == (another / "SHA256SUMS").read_bytes()
    with pytest.raises(ValueError, match="new output"):
        release.build(*kit)
    for kind in ("source", "review"):
        extracted = out.with_name(kind)
        contents = release.members((out / f"Filivra-1-{kind}.zip").read_bytes())
        for name, data in contents.items():
            assert data != b"excluded"
            path = extracted / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
        payload = extracted / release.BRAND
        assert (payload / release.wheel_name("1")).exists() == (kind == "review")
        assert release.verify_directory(payload)["kind"] == kind
        (payload / "README.md").write_bytes(b"changed")
        with pytest.raises(ValueError, match="manifest mismatch"):
            release.verify_directory(payload)
    (out / "examples/test/sample.zip").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksums"):
        release.verify_directory(out)


@pytest.mark.parametrize("location", ["source", "history", "wheel"])
def test_private_data_aborts_before_publishing(kit, location):
    root, binary, out = kit
    contact = b"review" + b"@" + b"example.invalid"
    if location == "source":
        (root / "README.md").write_bytes(contact)
    if location == "history":
        record = sealed(contact=contact.decode())
        (root / "experiments/test/sample.zip").write_bytes(archive({"execution.json": record}))
    if location == "wheel":
        binary.write_bytes(wheel(metadata=contact))
    with pytest.raises(ValueError, match="possible contact") as error:
        release.build(*kit)
    assert contact.decode() not in str(error.value)
    assert not out.exists()


@pytest.mark.parametrize(
    "data",
    [
        b"owner" + rb"\u0040" + b"example.invalid",
        b"/" + b"Users/" + b"example/work",
        b"Bearer " + b"exampletoken",
        b"sk-" + b"fake-regression-string",
        b"API_KEY=" + b"123456789",
        b'{"token":' + b'"123456789"}',
        b"-----BEGIN " + b"PRIVATE KEY-----",
        b"https:" + b"//user:password" + b"@server.example",
    ],
)
def test_sensitive_literals_are_rejected_even_in_tests(data):
    with pytest.raises(ValueError, match="possible contact"):
        release.scan("tests/test_providers.py", data)


def test_wheel_runtime_and_record_must_match(kit):
    _, binary, _ = kit
    binary.write_bytes(wheel(code=b"different"))
    with pytest.raises(ValueError, match="source package disagree"):
        release.build(*kit)
    binary.write_bytes(wheel(bad_record=True))
    with pytest.raises(ValueError, match="RECORD"):
        release.build(*kit)


def test_symlink_at_any_component_is_rejected(tmp_path):
    (tmp_path / "tree").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError, match="Symlink"):
        release.read_file(tmp_path, "tree/input")


def test_history_rows_must_match_the_sealed_traces():
    name = "run/report.json"
    trace = sealed(run_id="x")
    row = {"run_id": "x", "trace_sha256": json.loads(trace)["sha256"]}
    files = {name: sealed(id="run", results=[row]), "run/traces.jsonl": trace}
    release.check_report(name, files)
    files["run/traces.jsonl"] = sealed(run_id="y")
    with pytest.raises(ValueError, match="Wrong trace"):
        release.check_report(name, files)


def test_unknown_source_objects_are_not_packaged():
    data = b"{}"
    contents = {
        "execution.json": sealed(observations=[]),
        f"objects/{release.sha(data)}.json": data,
    }
    with pytest.raises(ValueError, match="Unexpected or missing"):
        release.check_example(archive(contents), set())


@pytest.mark.parametrize("path", ["../outside", "/absolute", r"a\b", "a/./x", "C:/file"])
def test_unsafe_names_in_archives(path):
    with pytest.raises(ValueError, match="Unsafe"):
        release.members(archive({path: b"value"}))


def test_unsafe_zip_contents():
    symlink = zipfile.ZipInfo("link")
    symlink.external_attr = stat.S_IFLNK << 16
    for data in (
        archive({symlink: b"link"}),
        archive({"path": b"a", "PATH": b"b"}),
        archive({"entry": b"value"}) + b"tail",
        b"bad",
    ):
        with pytest.raises(ValueError):
            release.members(data)
    with pytest.raises(zipfile.BadZipFile, match="CRC"):
        release.members(archive({"entry": b"value"}).replace(b"value", b"other"))


@pytest.mark.parametrize("name", release.NOTICES)
def test_licensing_files_must_match_wheel(kit, name):
    root, _, output = kit
    (root / name).write_bytes(b"Changed terms")
    with pytest.raises(ValueError, match="source package disagree"):
        release.build(*kit)
    assert not output.exists()


def test_other_license_declarations_rejected(kit):
    root, binary, _ = kit
    binary.write_bytes(wheel(metadata=b"License-Expression: Proprietary\n"))
    with pytest.raises(ValueError, match="licensing metadata"):
        release.build(*kit)
    project = root / "pyproject.toml"
    project.write_bytes(project.read_bytes().replace(b"MIT", b"Other"))
    with pytest.raises(ValueError, match="MIT package"):
        release.build(*kit)


def test_cannot_replace_example_with_other_sealed_execution(kit):
    root, _, output = kit
    (root / "experiments/test/sample.zip").write_bytes(
        archive({"execution.json": sealed(observations=[], provider="unreviewed")})
    )
    with pytest.raises(ValueError, match="Unreviewed research"):
        release.build(*kit)
    assert not output.exists()
