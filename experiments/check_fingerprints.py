"""Compare a trusted source kit with its non-editable installation, without inference."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = """
import json, sys
from pathlib import Path
if sys.argv[1]:
    base = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(base))
else:
    base = Path(sys.prefix).resolve()
    if not (base / "pyvenv.cfg").is_file():
        raise RuntimeError("Use a virtual environment")
from financial_evidence_engine import evaluation
if not Path(evaluation.__file__).resolve().is_relative_to(base):
    raise RuntimeError("Unexpected package location. Use a non-editable installation.")
print(json.dumps(evaluation.code_identity()))
"""


def probe(directory, source=None):
    output = subprocess.check_output(
        [sys.executable, "-IB", "-c", PROBE, str(source) if source else ""],
        cwd=directory,
        env={"PATH": os.defpath},
        timeout=30,
    )
    return json.loads(output)


def check():
    with tempfile.TemporaryDirectory(prefix="filivra-fingerprint-") as tmp:
        root = Path(tmp)
        empty = root / "empty"
        empty.mkdir()
        other = root / "unrelated"
        (other / "native").mkdir(parents=True)
        (other / "native/Planner.swift").write_text("// unrelated native code")
        src = ROOT / "src"
        runs = [probe(cwd, source) for source in (src, None) for cwd in (ROOT, empty, other)]
        if any(identity != runs[0] for identity in runs):
            raise ValueError("Source and installation fingerprints diverged")

        package = root / "financial_evidence_engine"
        package.mkdir()
        for module in (src / package.name).glob("*.py"):
            (package / module.name).write_bytes(module.read_bytes())
        with (package / "analysis.py").open("ab") as module:
            module.write(b"\n# Fingerprint change control\n")
        if probe(empty, root)["code_hash"] == runs[0]["code_hash"]:
            raise ValueError("Changed package bytes did not affect the fingerprint")
        return {**runs[0], "matching_runs": len(runs), "source_change_detected": True}


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
