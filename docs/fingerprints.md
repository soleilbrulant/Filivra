# Experiment fingerprints

New evaluation, training and transfer diagnostic reports store
`code_hash_policy = fee-package-python-v2` alongside `code_hash`.
[The implementation](../src/financial_evidence_engine/evaluation.py)
resolves the imported `financial_evidence_engine` package with
`importlib.resources.files`. It hashes the raw bytes of each top-level
`.py` module, including `__init__.py`. It then hashes the following
object using SHA-256, sorted keys, compact JSON separators, ASCII escaping
and UTF-8 encoding.

```json
{"policy":"fee-package-python-v2","sources":{"<module filename>":"<lowercase SHA-256 hex>"}}
```

Module names and bytes matter, including line endings. Absolute paths,
timestamps, caches, browser assets and the working directory are outside
the digest. The current engine is a flat package. Introducing nested
Python modules would require a new policy. Benchmark cases, reference
anchors and selected evidence have separate identities. A matching
code hash alone cannot establish equivalent experiments.

The optional Swift source and externally compiled Apple adapter never
contribute to v2, even for native runs. A nearby source file cannot
identify the binary used. Treat provider identity and runtime metadata as
separate information. Reproducing a native run also depends on the actual
adapter build, system model and host environment.

Historical reports omit the policy field. Their original digest covered
the package modules and conditionally included `native/Planner.swift`
from the launch directory. Comparisons label these entries
`legacy-cwd-v1` and expose policy differences in `changed_settings`.
The original records stay unchanged. Different policies can yield
different digests even for identical Python code.

## Verify a distribution

From a trusted checkout or extracted source kit with the matching
non-editable virtual environment active, run

```sh
python -IB experiments/check_fingerprints.py
```

The [checker](../experiments/check_fingerprints.py) compares six isolated
imports. It loads both the source and installation from the project root,
an empty directory and a directory containing an unrelated Swift file.
It also changes one Python source in a temporary copy. Expect six matching
digests and `source_change_detected` set to true. Compare the reported
policy and hash across kits from the same release.
