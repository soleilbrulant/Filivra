# Portable annual execution · v1

This version answers one supported annual question, packages its observable
decision and evidence, and checks the result without contacting the sender.
[Baseline assessment](core-assessment.md) and [measured review](../experiments/portable-v1/README.md)
describe the scope of the evidence.

The [composition revision](composition.md) preserves this v1 profile
and adds a separate v2 record for explicitly dependent operations.
[Annual reports and trends](research-execution.md) use v3. RC2 also supports [ordered requests](research-execution.md#ordered-requests) in v4. Older records retain their original scope.

## Try a transfer

Use Python 3.12 or newer with IANA time zone data for America/New_York.
Install this revision from the repository or a wheel built from it. The core
package needs HTTPX and the DuckDB **library**. The recipient needs no DuckDB
file, source checkout, SEC identity, provider, checkpoint or API key.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/fee reproduce experiments/portable-v1/profitability.zip \
  --sha256 67151e858815f6b5f8bd4d1998c87219c13100bee9a4de5aed5d5e9921776955
.venv/bin/fee reproduce experiments/portable-v1/unsupported.zip --full
.venv/bin/python -IB experiments/check_portable.py experiments/portable-v1/profitability.zip
```

The first result includes both filing accessions and **23.97% for AAPL,
35.96% for MSFT**. The second reproduces a refusal. The separate reviewer
script checks the first result against [transcribed original statements](../experiments/reference-review.md).
It also blocks Python socket and subprocess operations. The script is optional.

For an air-gapped recipient, prepare a wheel directory on a connected machine
with matching Python, operating system and CPU. Use a fresh directory.
Transfer the directory and the ZIP. A system without an IANA database also
needs `tzdata` installed.

```sh
python3.12 -m pip wheel --wheel-dir wheelhouse .
# On the recipient
python3.12 -m venv .venv
.venv/bin/python -m pip install --no-index --find-links wheelhouse 'financial-evidence-engine==1.0.0rc2'
.venv/bin/python -m pip check
.venv/bin/fee reproduce transfer.zip --full
```

## Produce, inspect and compare

The author needs a local store with verified bundles for the requested scope.
Use existing [ingestion commands](../README.md) or ingest relocated v1
directories with `fee ingest DIRECTORY --db research.duckdb`. Each output path
must be new. ZIPs contain the question and public SEC responses. Inspect them
before sharing.

```sh
DB=evidence/research.duckdb
.venv/bin/fee execute 'Compare Apple and Microsoft net profit margin in FY2024.' \
  --db "$DB" --as-of 2025-06-01T00:00:00Z --output comparison.zip
.venv/bin/fee reproduce comparison.zip --full
.venv/bin/fee revalidate comparison.zip --db "$DB"
.venv/bin/fee rerun comparison.zip --provider scripted --output second.zip
```

| Operation | Inputs and meaning |
| --- | --- |
| `execute` | One question, one cutoff and optional `--observed-only`. The default scripted planner uses deterministic parsing. Use `--provider` and `--model` for an explicitly configured alternative. |
| `reproduce` | Rebuild an isolated in-memory store from the ZIP, check the recorded proposal and tool events, reselect evidence and rebuild the graph. Compare the canonical execution record. No inference. |
| `revalidate` | First reproduce. Then run the approved scope against the specified current store with the **original cutoff**. Report exact values, additions and removals. `unchanged`, `evidence_changed` and `changed` distinguish coverage from numerical change. Conflicts, changed identity or units, unavailable or invalid evidence and no validated plan have separate outcomes. |
| `rerun` | First reproduce. Run the caller-selected provider on the saved resolved question with only the preserved evidence. A new run ID and `rerun_of` identify the new decision and previous record digest. A different model can abstain or fail. |
| Legacy commands | `verify-export` and `replay-trajectory` still use the supplied current DB. They can diverge after new observations. Existing analysis JSON and old trajectories do not magically acquire source bytes or discarded proposals. `replay` still checks a single bundle. |

Use `--sha256` on any command reading a ZIP to compare the complete transfer
against a digest from a trusted channel. The CLI's `archive_sha256` covers
the ZIP. `sha256` in the record covers canonical execution content excluding
its own digest field. `--full` prints the machine-readable record including
all dependency nodes. A successful reproduction of a refusal or recorded
failure is distinct from a verified financial answer. Check
`trajectory.final.termination_reason`, `attribution` and `verification`.
Generation failures are recorded outcomes. Replay cannot reproduce a timeout,
provider outage or private reasoning. A failed execution returns a nonzero
CLI status even when a failure record is saved.

## Python

```python
from pathlib import Path
from financial_evidence_engine.execution import execute
from financial_evidence_engine.planning import Plan, ScriptedModel
from financial_evidence_engine.portable import export_execution, reproduce, revalidate, rerun

db = Path("evidence/research.duckdb")
cutoff = "2025-06-01T00:00:00Z"
plan = Plan("report", "net_profit_margin", ("AAPL", "MSFT"), (2024,))
record = execute(db, plan, as_of=cutoff)
path = Path("review.zip")
expected = export_execution(db, record, path)
assert reproduce(path, expected_sha256=expected) == record
print(record["proof"]["claims"][0]["nodes"]["ratio"])
print(revalidate(path, db)["status"])
new = rerun(path, model=ScriptedModel(), output=Path("new.zip"))
```

Pass a question string in place of `plan` for the interactive resolver, or
supply `output=path` to `execute` to freeze immediately. An explicit `Plan`
uses the same host checks and financial tools. Delayed export compares the
whole execution again and rejects drift. Exceptions such as `AnalysisError`
denote invalid inputs, unsupported structured requests or failed integrity checks.

In **Ask analyst**, use **Download execution** on a new saved question.
**Reproduce offline** reads a local ZIP through the loopback server. Inspect
the validated plan, proposals, verification and issuer-specific dependency
graphs. **Revalidate against workspace** checks the current DB separately.
**Run the provider again** requires a separate user action. Review provider
settings before sending a resolved question to any remote adapter.
**Replay tools** continues to check the current workspace. The workbench pins
candidate membership at question time and refuses export if it drifts.

## Record and policy

`fee-execution-v1` is a ZIP of JSON files with an exact engine compatibility
tag. No executable code or serialized database is accepted.

| Member | Contents |
| --- | --- |
| `execution.json` | Sealed record with engine, request, resolved issuer CIKs, scope, approved plan, v2 trajectory, attribution, observation exclusions, v1 claim graphs, verification and prerequisites. |
| `bundles/<id>/manifest.json` | Original bundle manifest bytes. The ID is their SHA-256. Each source records its SEC URL, retrieval time, digest and logical path. |
| `bundles/<id>/result.json` | Original analysis bytes. Re-analysis checks amounts, concepts, exact dates, contexts and JSON pointers before use. |
| `objects/<sha256>.json` | Original SEC response bytes shared by all manifests with the same source digest. A temporary bundle maps `raw/<sha256>.json` to these bytes. |

`execution.py` binds the existing `Plan`, `analyst.run_agent` and
`traces._replay` to `store.annual` and `proof.analysis_export`.
`portable.py` handles transfer, reconstruction and drift reporting.
The graph links claim → percentage → ratio → operands → filing → issuer
and SEC snapshot. Revenue growth also includes the difference and same-filing
prior revenue. Arithmetic uses 34-digit Decimal precision, half-even rounding
and two display decimals for percentages. Ranking uses unrounded results and
retains all tied winners. Inspect `verification.filings_for_review` for
unavailable or failed filing-level reconciliation checks.

The portable profile accepts one structured decision with up to ten issuers,
five fiscal years and one supported annual metric. It covers the existing
original US-GAAP 10-K mapping. Arbitrary multi-turn adapters and partially
executed tool sequences are outside this profile. Entity and scope checks
use the existing bounded grammar. They cannot prove the intended meaning of
every sentence. A structured provider proposal is retained before guards
or tool binding. Malformed output retains only safe typed fields. The CPU
policy records its original action tokens. Host-supplied issuers, years,
prompt scope and rejections are distinguished from successful unassisted
plans. Explicit abstention on a supported, answerable scope is checked
against the evidence. These labels depend on the recorded provider identity.

The first eligible instant is midnight New York after the later of filing
and raw acceptance calendar dates, inclusive. `observed_only` also gates
on the last retrieval in the bundle. The dates label issuer fiscal years,
which may overlap differently. A present-day snapshot can contain later
filings. For audit the ZIP includes issuer-year candidates excluded by the
cutoff, and the full underlying SEC responses can contain unrelated periods.
Never train or evaluate an as-of system by feeding these raw files to a
model. Only eligible facts enter the calculations. Neither clock reconstructs
the SEC feed as it existed historically.

## Defensive limits and trust

The reader accepts bounded ordinary ZIPs with stored or deflated members
at exact generated paths. It rejects unexpected paths, duplicates, links,
unreferenced objects, unsupported schemas, extra metadata and invalid CRCs
or digests. It uses a private temporary directory and generated paths,
without general ZIP extraction. Limits are 48 MiB transferred, 96 MiB of
unique contents, 192 MiB including repeated source references, 256 members
and 32 bundles. Individual limits are 8 MiB for the record, 1 MiB each
for a manifest or result and 24 MiB per SEC response. JSON structural
limits also apply. Narrow the scope if a legitimate request exceeds them.

Recomputation detects changed dependencies and incompatible facts even
if someone edits a record and updates its checksums. An attacker who replaces
all source bytes and constructs a new consistent record can evade internal
checks. Hashes cannot authenticate SEC origin, the provider, clock observations,
the original universe, completeness or financial truth. Verify an externally
trusted digest and consult the linked original filings for consequential use.
The ZIP is unencrypted. Keep confidential information out of research questions.
