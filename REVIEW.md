# Independent review guide · Filivra 1.0.0rc3

The shortest review starts with one question and one transferred ZIP.
The longer path checks the original source observations, all four execution
profiles, the held-out language results and the effect of a filing cutoff.
No paid service, API key, SEC contact identity, live retrieval or model
weights are required for any check below.

## What you received

| Distribution | Contents |
| --- | --- |
| `Filivra-1.0.0rc3-source.zip` | GitHub source tree, tests, documentation, reference calculations, research summaries, published planner scores and ten portable executions |
| `Filivra-1.0.0rc3-review.zip` | Same public source plus the MIT-declared application wheel |
| Release directory | Both ZIPs, `wheelhouse/`, ten standalone `examples/`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, `RELEASE-MANIFEST.json` and `SHA256SUMS` |

The [MIT license](LICENSE) carries the credit `Copyright (c) 2026 Shashwat Verma`.
Check the [third-party notices and source attribution](THIRD_PARTY_NOTICES.md)
before sharing the examples. Earlier builds used the same version number.
Use only the final distribution identified by the published digests.

Check a separately supplied digest before running any received code. If
you have the entire release directory, run `shasum -a 256 -c SHA256SUMS`
there, or `sha256sum -c SHA256SUMS` on Linux. If you received one ZIP,
compare `shasum -a 256 Filivra-1.0.0rc3-review.zip` with its expected value.
A checksum alongside an untrusted download cannot establish who supplied it.

Extract one verified kit into an unused directory. The following commands
use a POSIX shell and the reviewer kit. Stop if a command fails, including creation of the new
sibling directory. Substitute the source ZIP for a
source-only review. Verify the untouched contents **before** creating any
environment, cache, database or extra files there.

```sh
mkdir ../fee-review && python3.12 -m zipfile -e Filivra-1.0.0rc3-review.zip ../fee-review
cd ../fee-review/Filivra
python3.12 -ISB experiments/package_release.py --verify .
```

The last command checks exact inventory and file digests, scans for
unexpected credentials and personal paths, and checks the archive and
wheel structures where present. Read [security and trust limits](SECURITY.md).

## Install

Use Python 3.12 or newer, with IANA time zone data. The tested combination
was CPython 3.12.5, DuckDB 1.5.6 and HTTPX 0.29.0 on macOS arm64. The
[dependency inventory](docs/third-party.md) lists the rest of that environment.
From the extracted reviewer root, with package-index access for dependencies,

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install wheelhouse/financial_evidence_engine-1.0.0rc3-py3-none-any.whl
python -m pip check
fee --version
```

For a source kit, substitute `python -m pip install .` for the wheel
installation. Use a normal non-editable install for isolation checks.
If local time zone data are missing, also install `tzdata`.

## Offline installation

Prepare dependencies on a **matching platform** with authorized package
access. From the reviewer root on that machine, create a new wheel directory.

```sh
python3.12 -m pip wheel --wheel-dir offline-wheels \
  wheelhouse/financial_evidence_engine-1.0.0rc3-py3-none-any.whl \
  duckdb==1.5.6 httpx==0.29.0 tzdata
```

Review the licenses of those exact dependencies before any transfer.
They are separate from Filivra's MIT grant. Transfer that directory separately. On the disconnected machine, after
verifying the kit, create and activate the environment as above. Adjust
the path to the transferred dependency directory.

```sh
python -m pip install --no-index --find-links ../offline-wheels \
  financial-evidence-engine==1.0.0rc3 duckdb==1.5.6 httpx==0.29.0 tzdata
python -m pip check
```

The supplied universal wheel is the application. Its dependency wheels
are platform-specific or separately distributed. Transfer a compatible
cache or use a provisioned runtime before going offline.

## First check · one financial claim

```sh
fee reproduce experiments/research-v1/margin-trend.zip \
  --sha256 36ebb271c764e4a2046b8a4a3e6b02f27bf37dc5f1b84be2e4bf3357194abc2f
python -IB experiments/check_transfer.py
```

Expect `fee-execution-v3`, six observations, complete coverage and record
digest `a1090036e86d84fe342856795dd094b79433eba7c0c44ea9410c45890591ef0c`.
GOOGL's `change2_2024` starts with `4.597022364525` percentage points.
Inspect the [full calculation](experiments/research-v1/README.md) and
the [filing comparison](experiments/reference-review.md). `--full` returns
every intermediate, filing URL, source digest and verification outcome.

The transfer harness starts a fresh isolated Python process with only
the example ZIP in its working directory. It checks the virtual environment,
blocks Python socket and subprocess attempts, denies reads of the checkout
outside the environment and scratch directory, disables model generation,
and compares the full CLI result with `execution.json`. These are audit
controls for this run. They are not operating-system sandboxing.

## Manual financial review without DuckDB

The following fixture checkers need only the Python standard library.
They pin saved files, compare recorded inputs with statement transcriptions,
follow source JSON pointers and recompute selected financial results.

```sh
python3.12 -ISB experiments/check_composition.py
python3.12 -SB experiments/check_research.py
```

Expect 12, 12 and 10 operand visits for the three earlier graphs. The
four new examples contain 42, 12, 6 and 6 claims and 120 operand visits
in total. These checks cannot establish DuckDB ingestion or agent replay.
Use the installed checks for those operations.

## Complete installed review

```sh
python -IB experiments/check_transfer.py --all
python -B experiments/evaluate_composition.py
python -B experiments/evaluate_release.py --published-scores
python -IB experiments/check_portable.py experiments/portable-v1/profitability.zip
```

- The transfer check runs ten examples in either kit. A reproduced
  refusal counts as successful reproduction only.
- The 16 financial benchmark outcomes should match the saved answers
  and abstentions. The separate release trial should retain 6/8 verified
  answerable questions and 4/4 negative refusals with two classification
  errors. Timing measurements are intentionally excluded from equality.
- The release evaluator recounts [60 published scores](experiments/portable-v1/planning/results.json)
  and compares the deterministic trial to its saved report. Matching private
  trace contents, re-scoring the model and rechecking the two Apple attempts
  require excluded material. The last command checks the four financial
  operands and the two scripted margins. No new inference occurs.

For profiling only, `python -B experiments/evaluate_release.py --measure
timing.json` writes a new local sample on macOS or Linux. Results depend
on hardware and cache state. See the [research methodology](docs/research-report.md).

### Corrective checks

```sh
python -IB experiments/check_tickers.py
python -IB experiments/check_fingerprints.py
python -IB experiments/recheck_rc3.py
```

The last command repeats the final [RC3 follow-up](experiments/review-rc3.md). Reproduce the earlier 76-case trial only on the RC2 checkout at `072adc90fac1f7fcfd105bda0346cba3c3ec9a9f` with its original wheel and instructions.
See the [protocol](experiments/corrective-v1/SEMANTIC-PROTOCOL.md) and
[corrective results](docs/corrective-acceptance.md). Generate a fourth-profile
record with the README's gap example. The ten archived examples retain their original profiles.

## Exercise the interfaces

With the installed wheel, start at `fee restore` in the
[CLI and Python examples](README.md#quickstart). Then follow [the workbench steps](README.md#local-deployment).
Try changing the cutoff to `2025-02-06T04:59:59Z`. GOOGL FY2024 should
prevent publication of a complete report. One second later it becomes
filing-eligible. With the capture requirement on, the 2026 captures are
still unavailable at that 2025 date.

An optional integration test uses an already-installed Chromium executable.
No browser package is installed by Filivra. Provide its absolute path in
`CHROME`, leave SEC credentials unset and run

```sh
python -IB experiments/check_browser.py --chrome "$CHROME"
```

It starts an ephemeral loopback server and browser profile, drives the real
workbench DOM, intercepts the ZIP download and reselects those bytes
programmatically. The native download prompt and file picker are outside
the test.

## Developer checks

For a separate checkout or a disposable test environment, install the
development dependencies with `python -m pip install '.[dev]'` and run
`make check` and `make check-ui`. The Makefile expects `.venv` and a
Node runtime with built-in module and test support, tested with Node 24.
The base suite needs no optional training packages. Two private-trace checks
skip in these kits. The public checks for the scripted comparison and the
pinned planner scores still run.

See [release acceptance](docs/rc3-acceptance.md) for scope and
[release verification](docs/publication.md) for the sanitized source
handoff.
