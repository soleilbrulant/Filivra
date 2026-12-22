# Annual research execution contract · RC3

## Where to enter

The [Python entry point](../src/financial_evidence_engine/execution.py) is
`execute(db_path, request, *, as_of, observed_only=False, output=None)`.
Use `pathlib.Path` for paths and a timezone-qualified ISO timestamp.
`Composition.parse(mapping)` validates a graph. `composition.report(...)`
builds one from ordered tickers, years and metric names.
`composition.interpret(text)` is a bounded deterministic planner.
`execute` returns the sealed record. Supplying a new output path also
freezes the evidence. See the [runnable examples](../experiments/research-v1/README.md).

| Input profile | Execution record | Meaning |
| --- | --- | --- |
| Single-metric `planning.Plan` or agent question | `fee-execution-v1` | Recorded tool execution with observable planning and intervention attribution |
| `fee-composition-v1` | `fee-execution-v2` | Original typed annual graph and two legacy textual forms |
| `fee-composition-v2` with `coverage_policy: complete` | `fee-execution-v3` | Extended deterministic grammar and numeric reports with filing checks |
| `fee-composition-v3` ordered selectors | `fee-execution-v4` | Paired reports and ordered two-input comparisons |

The version in the installed distribution describes the software. The
engine tag in each record identifies its replay profile. RC3 keeps the
previous tag and grammar when reconstructing legacy records. Older readers
may lack v3 or v4 support. Renaming a prior graph's version is insufficient.
There is no automatic schema migration.

## Ordered requests

`fee execute 'Compare Apple FY2023 revenue and Microsoft FY2024 revenue.'`
with the [demo database and cutoff](../README.md#execute-a-graph-from-the-cli)
selects exactly two issuer, year and metric tuples. A rectangular report still
uses its explicit universe and period list. A winner requires an extremum request.
The v4 `request.intent` stores the operation, ordered operands, premise and unit.
For a successful result the execution checks the sequence against the proof claims.

For two compatible measurements A and B, `difference` is A − B in the original
unit. `absolute_difference` is its magnitude. `relative_growth` returns
100 × (A − B) / B percent and requires B > 0. `percentage_points` subtracts
percentage levels. Directional wording checks the premise before returning
a magnitude, retaining the signed calculation where applicable. A false
direction withholds the answer. A presumed net loss is unsupported. Request
signed net income explicitly. Currency conversion is unsupported.

The current intent policy `fee-intent-v3` also applies to new single-metric
requests. A grammar match documents the host interpretation only. It cannot
prove the user's intended meaning. For reserved words use [structured
input](cli-reference.md#structured-ticker-input). The [trial](corrective-acceptance.md)
measures known failures. Historical reproduction can retain an incorrect RC1 or RC2
interpretation. `legacy_recorded_scope_only` limits comparison to the old scope.
Submit the original text anew to apply current interpretation. No model runs
during reproduction.

## Language boundary

The analyst checks the entire resolved question before accepting a single-metric
plan. [Annual forms](../src/financial_evidence_engine/interpretation.py) share
the research metric vocabulary and list grammar. A list of names or symbols
must occupy one issuer position. The fiscal list must occupy one period position.
For example, `Compare Apple and Microsoft revenue for FY2024` requests two
consolidated amounts. `Microsoft revenue generated for Apple` establishes
neither a peer list nor evidence of a business relationship.

An amount uses the reported currency. A price reference year is outside
the fiscal list. Constant-dollar, inflation and purchasing-power adjustments,
geographic splits and segment allocations require separate evidence.
Explicitly paired comparisons consume one operand on each side. Use `versus` or name both metrics with `compare … with …`. A bare transfer preposition cannot establish comparison scope. Research
graphs use their existing bounded parser and never delegate to a model.
Provider proposals for the analyst cannot enlarge the supported scope.
Concise paraphrases can still be refused. Specify the operation with
`--plan` or `--graph` if the underlying computation is supported.

New v1 and v4 records use `financial-evidence-engine/intent.3`. RC2's
`intent.2` policy is used only to reproduce recorded decisions. A reproduced
record preserves the original verification fields. Read the engine identity
and historical scope warning before interpreting them as a current decision.

## A small structured request

```json
{
  "version": "fee-composition-v2",
  "coverage_policy": "complete",
  "tickers": ["AAPL", "MSFT"],
  "currency": "USD",
  "nodes": [
    {"id": "old", "op": "select", "metric": "net_profit_margin", "year": 2023},
    {"id": "new", "op": "select", "metric": "net_profit_margin", "year": 2024},
    {"id": "delta", "op": "percentage_points", "inputs": ["new", "old"]},
    {"id": "margin", "op": "report", "inputs": ["old", "new", "delta"]}
  ],
  "output": "margin"
}
```

Save as `margins.json` and run against the [quickstart](../README.md#quickstart)
workspace. The information cutoff is a required execution argument and is
sealed together with the graph.

```sh
fee execute --graph margins.json --db evidence/demo/research.duckdb \
  --as-of 2025-06-01T00:00:00Z --output evidence/demo/margins.zip --full
```

### Graph rules

[Composition.schedule](../src/financial_evidence_engine/composition.py) visits
the root's dependencies in input order and rejects cycles, unknown references,
duplicate identifiers and unreachable operations. All operations are defined
by the engine. Limits are 16 nodes, depth eight, ten distinct ticker symbols,
five fiscal years, 32 issuer-year pairs and 32 underlying bundles per
execution. A cell may be missing even when its issuer is in the directory.

| Operation | Inputs | Result and failure rule |
| --- | --- | --- |
| `select` | Metric and issuer fiscal year | A currency amount or percent from one annual selection. No guess for a missing fact. |
| `ratio` | Net income or operating cash flow over revenue, or liabilities over assets | Dimensionless `x`. Same filing and period, matching instant or duration basis, positive denominator. |
| `difference`, `absolute_difference` | Current and previous values of the same amount or ratio | Signed difference or magnitude in input units. |
| `percentage_points` | Current and previous values of the same percentage | Signed difference in `pp`. A change from 20% to 25% is +5 pp. |
| `relative_growth` | Current and positive previous value of the same measure | `100 × (current − previous) / previous` in percent. The same 20% to 25% change is +25%. |
| `compare` | Numeric input and decimal-string threshold with matching unit, or two compatible annual values | Boolean. Supported predicates are `gt`, `ge`, `lt`, `le` and `eq`. |
| `filter` | One to four predicates sharing their ending year | Logical AND, with an explicit list of included and excluded issuers only under complete coverage. |
| `rank` | One numeric input, direction `asc` or `desc` and at least two issuers | Competition ranking. Equal values tie and consume positions. Ticker orders the tied display. |
| `report` | One to fifteen distinct numeric series | Column-preserving display, no arithmetic between columns. Mixed contexts and units remain individually typed. |

Arithmetic changes use `[current, previous]`. The fiscal years must be
consecutive, filing periods contiguous, identities equal and underlying
concepts consistent. A balance is an instant at fiscal year end. Its
year-to-year change uses the adjacent annual filing contexts. Periods
can have different day counts, including 52- and 53-week years.

The builder sorts levels chronologically. `trend=True` requires at least
two consecutive years and adds signed changes after each later level.
Percentage measures get percentage-point changes. A five-year trend
therefore needs nine columns per metric. Invalid or oversized plans fail
before any financial values are selected.

### Accounting and eligibility

[Analysis](../src/financial_evidence_engine/analysis.py) anchors the
original annual 10-K on the filed revenue duration. [Store selection](../src/financial_evidence_engine/store.py)
rehashes eligible observations and checks identity, accession and overlapping
facts. Growth uses the comparative revenue reported in that **same filing**.
An explicit graph that selects each year's original revenue and applies
`relative_growth` asks a different question if the comparative was revised.
No FX conversion, amendment substitution or automatic restatement matching
is performed. Reports juxtapose issuer fiscal years without aligning them
to calendar dates.

Money is kept in base units. The arithmetic context uses Decimal, 34
significant digits and half-even rounding. Inexact monetary subtraction
fails. The percentage kernel divides before multiplying by 100. Ambient
Python precision and two-place UI formatting do not set decision thresholds.

`verification.accounting` indexes the checks for claim-bearing accessions.
The simple balance-sheet test compares assets with liabilities plus
shareholders' equity. The pipeline comparison checks agreement on the
available margin calculation. Unavailable or failed filing checks are
carried separately in `filings_for_review`. A numerical pass on a particular
claim does not certify the entire filing. A different equity scope or a
missing line can require manual reconciliation.

## Reading the result

```mermaid
flowchart TD
  R[Report cell] --> D[Signed margin change in pp]
  D --> N[FY2024 margin]
  D --> P[FY2023 margin]
  N --> I[Net income]
  N --> S[Revenue]
  P --> H[Prior annual claim and its facts]
  I --> A[Accession, period and eligibility]
  S --> A
  A --> E[Preserved SEC objects and JSON pointers]
  H --> E
```

1. Read `request.original`, `request.issuers`, the two clock settings
   and `validated_plan`. Check that the question and plan mean the same
   thing. A schema pass alone cannot establish that.
2. Check `trajectory.final.status`, `coverage`, `failures` and
   `verification.output`. A failed issuer or dependency withholds the
   final universe result. `covered` describes the supported subset.
3. For a complete report, iterate `result.columns` in order. Each
   `result.rows[i].value[id]` is a string. Its measure, fiscal years,
   accounting context and unit are in `proof.nodes[id].type`.
4. Follow `inputs`, `formula` and `rows[ticker].claims`. Each claim
   index addresses `proof.claims`, which contains an annual measurement
   and a filing graph. Use the fact's SHA-256 and JSON pointer to inspect
   the original SEC entry. Use the filing URL for statement review.
5. Inspect `observations[].exclusions`. A retained post-cutoff source
   explains a refusal and is never a financial operand. The ZIP can
   contain later information. It must not be passed wholesale to a
   planner intended to see only eligible facts.

## Questions and failures

Use **command-first** questions, one explicit ticker group, one fiscal
period group and a reporting currency at the end. Dollar-prefix symbols
when in doubt. A separate `--as-of` controls eligibility. Text explicitly
requesting a trend selects levels plus changes. A plain multi-year comparison
can return levels only. Inspect the graph with `fee plan` before execution.

```sh
fee plan 'Compare AAPL vs. MSFT on operating cash flow and net profit margin from FY2023 through FY2024 in USD'
fee plan 'Order $MSFT, $GOOGL and $AAPL by change in net profit margin in percentage points between FY2023 and FY2024, descending in USD.'
fee plan 'Which of AAPL, MSFT and GOOGL had FY2024 net profit margins above 28% and revenue growth at least 10% in USD?'
```

The [grammar](../src/financial_evidence_engine/interpretation.py) consumes
the full input. Ambiguous scopes can raise `ambiguous_request`. Unsupported
forms raise `unsupported_question`. The distinction remains imperfect,
including two [measured misclassifications](research-report.md). Invalid
graphs carry codes such as `incompatible_context`, `incompatible_unit`,
`incompatible_period` and `cycle`. Missing data, conflicting observations,
post-cutoff filings and invalid denominators instead produce execution
failure cells with explicit causes. Integrity failures abort the operation.

The graph path cannot invoke a model. Use `fee ask` or the agent interface
for a single-metric proposal. [Provider settings](cli-reference.md)
and [recording policy](portable-execution.md) describe where a host
intervention can occur.

## Transfer and drift

- `portable.reproduce` rebuilds the historical execution from its own
  evidence in temporary storage. It does not read a current database.
- `portable.restore_workspace` first verifies the archive and then writes
  the validated bundles and a fresh `research.duckdb` under an unused
  local directory. It never merges or overwrites an existing store. If a
  disk error interrupts persistence, check the partial directory and retry
  with a new destination.
- `portable.revalidate` first reproduces, then reruns the validated request
  against the selected current store **at the original cutoff**. Inspect
  added or removed observation IDs, changed values, conflicts or unavailable
  evidence. To change the cutoff, execute a new request.
- `fee rerun` requests a new provider decision for an eligible v1 agent
  record. Deterministic graphs have no such proposal. A recorded response
  cannot recover a model's hidden reasoning.

See [archive controls](../SECURITY.md) and the [portable profile](portable-execution.md)
for integrity limits.
