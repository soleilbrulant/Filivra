# Composed annual financial execution

This describes the original graph and its v2 execution records. The
[release profile](research-execution.md) adds typed report columns and
broader deterministic interpretation while preserving these examples.

## Inspection and extension boundary · 18 December 2026

Following `execution.execute` through `planning.Plan.response` shows one metric
per proposal. Each fiscal year produces an independent read-only tool call.
`analyst._finish` can report measurements or select extrema. `traces._replay`
checks those same tool decisions against a supplied store. No tool consumes
another tool's output. The existing provider schema has no dependency field.

`analysis._select_fact` joins US-GAAP facts to the original 10-K accession,
filing date, fiscal context and exact dates. Duration facts cover revenue,
net income and operating cash flow. Assets, liabilities and equity are
closing instants. The annual revenue duration anchors the filing. `store.annual`
applies the two cutoff policies, revalidates evidence and rejects conflicting
observations. `AnnualEvidence.metric` requires co-present inputs. Net margin
and revenue growth are percentages with positive denominators. Growth uses
comparative revenue in the same filing. `panel` can expose sparse cells.
That alone cannot authorize a ranking of just the available issuers.

`proof.claim_graph` independently checks ratios, percentages and the growth
numerator, then links a measurement to sources, eligibility and reconciliation.
Its formula labels are descriptive strings. `proof.replay_export` rebuilds
the query. It never interprets those labels. In portable v1, `_historical`
restores only archived bundles and compares a reconstructed execution
against the saved one. The agent trace assumes a single proposed plan.

Keep these contracts for v1. Extend `execute` with a versioned, typed request
whose nodes act on the same declared issuer universe. Validate the whole
graph before reading evidence. Reuse annual selection and the existing claim
graph at each leaf. Record the dependencies and results of a small set of
host-defined operations above them. Dispatch on the execution version when
rebuilding the record inside the same portable reader. No formula text, model
proposal, file path or SQL from a graph is executable.

The preserved research store has six original filings for AAPL, MSFT and
GOOGL in FY2023–24. All six annual margins and their supporting accessions
were available at 2025-06-01 UTC. The prior external review reported seven
bundle reproductions and ten operand checks. It lacked DuckDB and did not
verify this extension.

## Request contract

Install the repository using Python 3.12 or newer, DuckDB, HTTPX and IANA
time zone data for America/New_York. See [setup](../README.md#quickstart).
`Composition.parse` accepts the JSON in [A](../experiments/composition-v1/profitability-change.json)
or [B](../experiments/composition-v1/growth-and-margin.json). The caller
supplies a separate, mandatory timezone-aware cutoff and an optional
`observed_only` boolean. This is the same outer clock interface as v1.
The sealed execution records both the original input and the validated graph.

- `version` is `fee-composition-v1`. It specifies all operation definitions.
  `tickers` is an ordered list of 1–10 distinct ticker symbols. Specify one
  uppercase three-letter `currency`. There is no currency conversion.
  Eligible observations must resolve a ticker to a single CIK across years.
  The same CIK cannot fill two places in a universe.
- Each of 1–16 `nodes` has a unique `id`, a named `op` and only the fields
  defined for it. IDs start with a lowercase letter, followed by lowercase
  letters, digits or underscores, up to 24 characters in all. `output` names
  a single root. Dependency references in `inputs` can point forward.
- `Composition.schedule` visits dependencies in input order before a
  consumer, once per node. Unknown, duplicate, cyclic or unreachable
  dependencies fail validation. Maximum depth is eight including leaves.
  At most five distinct years, 32 issuer-years and 32 candidate bundles fit.
  The CLI additionally caps the request file at 32 KiB.
- Each node evaluates a series keyed by the declared issuer. Every binary
  operation pairs values of the **same issuer**. A select or computed series
  permits side-by-side comparison. A rank or filter is terminal.
  A fiscal year identifies an issuer's own dates. A cross-section need not
  cover the same calendar days. No week-count adjustment is made.

### Operations

| `op` | Inputs and meaning | Result |
| --- | --- | --- |
| `select` | `metric` and integer `year`. The six direct annual facts above, `net_profit_margin` or `revenue_growth`. | Reported currency for a fact, `percent` for the two derived metrics. |
| `ratio` | [numerator, denominator] from the same annual filing and period. Allowed pairs are net income / revenue, operating cash flow / revenue, total liabilities / total assets. | Dimensionless multiple `x`. The last pair uses closing balances. |
| `difference` | [current, previous] amounts or multiples. Subtract previous from current. | Signed result in the original unit. |
| `absolute_difference` | Same operands. Take the magnitude of the difference. | Nonnegative amount or multiple. |
| `percentage_points` | [current, previous] of the same percentage measure. | Signed change in `pp`. |
| `relative_growth` | [current, previous] of one amount, multiple or percentage. Divide the signed difference by the positive base and multiply by 100. | `percent` with intermediate difference and ratio. |
| `compare` | [current, previous] of a like measure, or [input] plus explicit `threshold` and `unit`. Choose `operator` from `lt`, `le`, `eq`, `ge`, `gt`. | Boolean per issuer. Thresholds must be ordinary signed decimal strings with up to 24 integer and 12 fractional digits. No exponent syntax. |
| `rank` | [numeric series] and `direction` of `asc` or `desc`. At least two declared issuers. | Values and competition ranks. Ties share a rank such as 1, 1, 3. Ticker breaks display ties only. |
| `filter` | One to four predicates with the same ending fiscal year. Every predicate must be evaluable, even after one is false. | Membership by conjunction, with ordered included and excluded lists. |

Cross-period operations require adjacent fiscal years in [newer, older]
order, contiguous underlying periods, like financial measures, stable
accounting concepts and matching units. The older closing instant must
anchor the preceding year for a balance-sheet change. A ratio never divides
a duration by a closing balance. Net margin is net income / revenue × 100.
The `revenue_growth` selection uses the current 10-K's comparative revenue.
Explicit `relative_growth` on two revenue selections compares two original
filings. These bases can disagree if the comparative was revised.

Input amounts are decimal strings. Working precision is 34 significant
digits with half-even rounding. Monetary differences exceeding that exact
precision are declined. Division may round at working precision. Ranking,
growth and predicates use the stored values before display rounding. A move
from 20% to 25% gives **+5 pp** and **+25% relative growth**. Negative
numerators are allowed. Denominators and growth bases must be positive.

### Evidence and failure policy

Every leaf follows `store.annual` → `AnnualEvidence.metric` →
`analyst._check_measurement` → `proof.claim_graph`. An issuer-year selection
is reused within a run. The release gate is inclusive at midnight New York
after the later of the filing and raw acceptance calendar dates.
`observed_only` additionally requires the last source capture by the cutoff.
The original retained responses include other periods and can contain
later filings. They are audit inputs, never a reconstruction of an earlier
feed or an intraday knowledge state.

`proof.order` lists the evaluation order. Start at `proof.root` and follow
`proof.nodes[id].inputs`. Each per-ticker row carries exact values or an
error. Its `claims` are zero-based indices into `proof.claims`. The annual
graph there links the accession, issuer, temporal checks, monetary facts,
concepts and source JSON pointers to the exact preserved objects. For
example, the first ranked issuer in A references its FY2024 and FY2023
claim indices. Check `verification.filings_for_review` separately from
arithmetic checks. Passing a filing-level identity is no guarantee of truth.

Invalid plans raise `GraphError` with a category before financial evaluation.
Integrity failures stop execution. Missing observations, cutoff exclusions,
conflicting observations, mismatched identities or currencies, incompatible
periods or concepts, and invalid denominators yield named cell failures.
Dependent cells identify the blocking operations. Complete, partial and
unavailable refer to coverage of the declared output. Only complete
coverage can issue a final result. A complete filter can legitimately select
zero issuers. A partial filter or rank has `result: null` and no assigned
ranks. Inspect `trajectory.final.failures` and `covered`. The CLI saves
the abstention and returns exit 1. Reproducing it exactly returns exit 0.

## Use from a clean review copy

The review helper restores a disposable store from the pinned A artifact.
Run the following from the extracted root after installation. A caller with
a verified database can supply its path directly to `execute`.

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from experiments.evaluate_composition import review_store
from financial_evidence_engine.composition import Composition
from financial_evidence_engine.execution import execute
from financial_evidence_engine.portable import reproduce, revalidate

samples = Path("experiments/composition-v1")
graph = Composition.parse(json.loads((samples / "profitability-change.json").read_bytes()))
with review_store() as db, TemporaryDirectory() as work:
    target = Path(work) / "analysis.zip"
    result = execute(db, graph, as_of="2025-06-01T00:00:00Z", output=target)
    print(result["trajectory"]["final"]["result"])
    print(result["proof"]["nodes"]["change"]["rows"]["AAPL"])
    assert reproduce(target) == result
    assert revalidate(target, db)["status"] == "unchanged"
```

With your own populated store, choose new output paths.

```sh
S=experiments/composition-v1
DB=evidence/research.duckdb
.venv/bin/fee execute --graph "$S/profitability-change.json" --db "$DB" \
  --as-of 2025-06-01T00:00:00Z --output ranking.zip
.venv/bin/fee reproduce ranking.zip --full
.venv/bin/fee revalidate ranking.zip --db "$DB"
.venv/bin/fee execute --graph "$S/growth-and-margin.json" --db "$DB" \
  --as-of 2025-06-01T00:00:00Z --output members.zip
# Expected exit 1 on the reference data. The ZIP retains the partial outcome.
.venv/bin/fee execute --graph "$S/profitability-change.json" --db "$DB" \
  --as-of 2024-11-02T04:00:00Z --output early.zip
```

The Python and CLI `execute` paths recognize two narrow text forms. In a
shell, use single quotes around the full question to preserve the dollar
signs. Names, inferred peers, ambiguous changes, missing threshold units,
unspecified direction and cutoff prose are outside these forms.

- `Rank $AAPL, $MSFT, $GOOGL by net profit margin change in percentage points from FY2023 to FY2024 descending using USD.`
- `Filter $AAPL, $MSFT, $GOOGL for FY2024 revenue growth at least 10% and net profit margin at least 30% using USD.`

In the local workbench use **Ask analyst → Portable execution → Reproduce
offline**. Choose the inner execution ZIP. Inspect a node, select an input,
then open an issuer-year claim for filing references and source pointers.
Revalidation separately compares the workspace. The analyst text box and
model adapters retain their existing single-metric scope.

## Compatibility and trust

`fee-execution-v2` uses the existing bounded ZIP layout and exact engine
tag `financial-evidence-engine/0.1.0+composition.1`. `portable._historical`
rebuilds a fresh in-memory store and recomputes the entire typed plan, its
checks, results and dependency links from the original input. Reproduction
requires canonical equality. The graph's run ID is a deterministic content
identifier. Identical runs can share it. The old v1 profile keeps its original
compatibility tag and single-plan verifier. Earlier readers cannot read v2.

Current revalidation first reproduces the saved execution, then evaluates its
input at the original cutoff in the supplied store. Inspect added and removed
evidence, errors and the current output. For a fresh computation use `execute`.
Composed records contain no model proposal. Model `rerun` is available on
the existing v1 path only, with its original attribution rules.

All [portable path, transfer, size and trust limits](portable-execution.md#defensive-limits-and-trust)
still apply. Internal hashes detect inconsistencies. They cannot establish
completeness of the sender's universe or independently authenticate the SEC,
a clock or an internally consistent replacement record. Check an externally
trusted digest and consult the [original filings](../experiments/reference-review.md).
