"""Verify the fixed examples in fresh, isolated working directories with installed Filivra."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PRIMARY = ROOT / "research-v1/margin-trend.zip"
PIN = "36ebb271c764e4a2046b8a4a3e6b02f27bf37dc5f1b84be2e4bf3357194abc2f"

# Only this fixed test program is supplied on stdin. The financial artifact is data.
VERIFY = r"""
import contextlib, io, json, os, socket, subprocess, sys
from pathlib import Path
from zipfile import ZipFile

base, here, prefix = Path(sys.argv[1]), Path.cwd(), Path(sys.prefix).resolve()
archive = Path("transfer.zip")
assert list(Path(".").iterdir()) == [archive]
assert (prefix/"pyvenv.cfg").is_file(), "Use a clean venv and a non-editable install"
blocked = []

def guard(event, args):
    if event.startswith(("socket.", "subprocess.")) or event in (
        "os.exec", "os.posix_spawn", "os.system"
    ):
        blocked.append(event)
        raise PermissionError(event)
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = Path(os.fsdecode(args[0])).resolve()
        if path.is_relative_to(base) and not (
            path.is_relative_to(here) or path.is_relative_to(prefix)
        ):
            blocked.append("checkout")
            raise PermissionError("Checkout unavailable")

sys.addaudithook(guard)
for probe in (socket.socket, lambda: (base/"pyproject.toml").open("rb"),
              lambda: subprocess.run([sys.executable, "-V"])):
    try:
        probe()
    except PermissionError:
        pass
assert blocked == ["socket.__new__", "checkout", "subprocess.Popen"], blocked
blocked.clear()

from financial_evidence_engine import analyst, cli
assert Path(cli.__file__).resolve().is_relative_to(prefix), "Use a non-editable Filivra install"
def unavailable(*args, **kwargs):
    raise AssertionError("Model access during historical reproduction")

analyst.RunState.generate = analyst.load_model = cli.load_model = unavailable
with contextlib.redirect_stdout(io.StringIO()) as output:
    status = cli.main(["reproduce", str(archive), "--sha256", sys.argv[2], "--full"])
assert status == 0
record = json.loads(output.getvalue())
with ZipFile(archive) as z:
    assert json.loads(z.read("execution.json")) == record
assert list(Path(".").iterdir()) == [archive]
assert not blocked, blocked
print(json.dumps({"schema": record["format"], "observations": len(record["observations"]),
    "outcome": record["attribution"]["outcome"], "sha256": record["sha256"]}))
"""


def check(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 48 * 1024 * 1024:
        raise ValueError("Expected a bounded release example")
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if path == PRIMARY and sha != PIN:
        raise ValueError("Unexpected primary example")
    with tempfile.TemporaryDirectory(prefix="fee-transfer-") as tmp:
        (Path(tmp) / "transfer.zip").write_bytes(data)
        response = subprocess.run(
            [sys.executable, "-IB", "-", str(ROOT.parent), sha],
            input=VERIFY,
            env={"HOME": tmp, "TMPDIR": tmp, "PATH": os.defpath},
            cwd=tmp,
            text=True,
            stdout=subprocess.PIPE,
            timeout=120,
            check=True,
        )
        result = json.loads(response.stdout)
        return {"example": str(path.relative_to(ROOT)), **result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Include both older execution profiles")
    args = parser.parse_args()
    paths = [PRIMARY]
    if args.all:
        paths = sorted(ROOT.glob("*-v1/*.zip"))
        if PRIMARY not in paths or len(paths) != 10:
            raise ValueError("Expected all ten source examples")
        recorded = ROOT / "portable-v1/recorded-apple"
        if recorded.is_dir():
            paths.extend(
                [recorded / "apple-attribution.zip", recorded / "apple-attribution-native.zip"]
            )
    print(json.dumps([check(path) for path in paths], indent=2))
