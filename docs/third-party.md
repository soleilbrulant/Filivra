# Dependencies and redistribution boundary

This is an inventory of the local release environments, based on installed
distribution metadata and the files selected by
[`package_release.py`](../experiments/package_release.py). Version ranges in
[`pyproject.toml`](../pyproject.toml) govern installation. A fresh resolution
can differ from this snapshot.

## What ships

Copyright (c) 2026 Shashwat Verma

The [MIT License](../LICENSE) covers original Filivra code and project
documentation within the holder's rights. The
[third-party notices](../THIRD_PARTY_NOTICES.md) accompany both kits,
the loose examples and the wheel. They identify the reviewed SEC responses,
source digests, filer accessions, attribution and scope of reuse.

The universal Filivra wheel contains the Python package, benchmark definitions,
workbench assets and wheel metadata. The source kit adds tests, experiment
code, selected results and financial records. The reviewer kit adds that wheel.
Both kits omit raw inference records. Neither kit vendors
a Python runtime, dependency wheels, Node packages, a Swift binary, a model
or a provider credential. An offline reviewer needs the runtime dependencies
installed or obtained separately for the target platform.

The portable ZIPs deliberately embed selected public SEC directory, submissions
and Companyfacts responses. Source URLs and filing accessions remain inside.
These are preserved observations for reproducibility. They do not imply SEC,
issuer or provider endorsement. The Apple financial fixtures are SEC data. The native model captures stay private.

## Local distribution metadata

The default and development environment used CPython 3.12.5 on macOS.
Labels below come from the installed license expression or license file,
with classifier-only identifications marked separately.

| Use | Installed distributions | Declared license |
| --- | --- | --- |
| Runtime, database | duckdb 1.5.6 | MIT classifier, no License-File entry |
| Runtime, HTTP | httpx 0.29.0, httpcore 1.0.9, idna 3.21 | BSD-3-Clause |
| HTTP dependencies | anyio 4.16.0, h11 0.16.0 | MIT |
| Certificate bundle | certifi 2026.11.20 | MPL-2.0 |
| Conditional dependency on this Python | typing_extensions 4.16.0 | PSF-2.0 |
| Checks | pytest 9.2.0, ruff 0.17.7, pluggy 1.7.0, iniconfig 2.3.1 | MIT |
| Test dependencies | packaging 26.4 | Apache-2.0 OR BSD-2-Clause |
| Test dependencies | Pygments 2.21.0 | BSD-2-Clause |
| Installer | pip 26.3.1 | MIT with separate vendored notices |

The separate CPython 3.13.2 environment had setuptools 84.0.0 and pip 24.3.1
(MIT, with separate notices). Optional training and local inference packages
were inspected there.

| Distribution | Metadata or bundled notice |
| --- | --- |
| torch 2.14.0 | Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND MIT. The distribution lists 100 license files. |
| transformers 5.18.0 | Apache 2.0 |
| safetensors 0.8.0 | Apache 2.0 in bundled LICENSE |
| tokenizers 0.23.2 | Apache Software License classifier only, no License-File entry |

The optional stack table covers principal dependencies only. Native libraries,
platform-specific packages and user-supplied models can have additional terms.
The browser uses project assets, and UI tests use the Node built-in runner
(local Node 24.3.0). [Planner.swift](../native/Planner.swift) imports Foundation
and FoundationModels. Apple tooling, system model availability and access to
any configured local or remote service are separate operator prerequisites.

## Repeat the inventory

Run the following separately in each selected environment. Inspect any
classifier-only entries against the exact upstream distributions before
redistributing dependency files.

```sh
python -m pip check
python -I - <<'PY'
from importlib.metadata import distributions
for d in sorted(distributions(), key=lambda item: item.name.casefold()):
    m = d.metadata
    license_label = m.get("License-Expression") or m.get("License") or [
        line for line in m.get_all("Classifier", []) if line.startswith("License ::")
    ]
    print(d.name, d.version, license_label, len(m.get_all("License-File", [])))
PY
```

## Publication decision

The release script checks the MIT expression and identical license and
notice bytes in both kits and the wheel. It pins 24 reviewed experiment
files, including the ten execution ZIPs. New data needs a new review.
Retain both notices with any handoff of the examples. Do not republish
the old reviewer archives. They contain material excluded from this release.

The [historical training log](../experiments/workbench.md) identifies
the source run. [Dataset generation](../src/financial_evidence_engine/datasets.py)
constructs canonical plans from recorded actions and omits provider prose.
That transformation alone cannot resolve provider terms. The public files
retain numerical evaluations and digest references only for the affected
runs. Further use of the private materials needs a separate rights review.
This inventory covers the named environments. It does not clear other
dependency builds, all optional transitive packages or external services.
No vulnerability database audit was performed.
