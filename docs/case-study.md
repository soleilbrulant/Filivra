# Case study · When a profitability ranking should disappear

An analyst asks which of Apple, Microsoft and Alphabet improved net profit
margin the most from FY2023 to FY2024. At a June 2025 filing cutoff, the
[recorded answer](../experiments/composition-v1/profitability-change.zip)
is Alphabet. Move the cutoff back to 2 November 2024 and Microsoft leads
among the two issuers with usable data. Publishing that second ranking would
silently change the question.

The research hypothesis behind Filivra was that a
financial question could become a calculation another analyst could inspect
and repeat, including the decision to withhold an answer. The difficult
parts turned out to be identifying the right observations, preserving
what the calculation depended on and measuring what the planner contributed.

## Start with one number

Apple's [original statements](../experiments/reference-review.md) give
these inputs in USD millions. The margins are rounded for display.

| Apple | Net income | Revenue | Net profit margin |
| --- | ---: | ---: | ---: |
| FY2023 | 96,995 | 383,285 | 25.31% |
| FY2024 | 93,736 | 391,035 | 23.97% |

Subtracting the displayed percentages gives −1.34 points. Calculating
`100 × (93736/391035 − 96995/383285)` gives about **−1.33 percentage
points**. A reviewer needs the operands and precision policy to explain
the discrepancy. Filivra preserves monetary values as decimal strings and
computes these margins at 34 significant digits with half-even rounding.
It uses the working values for comparisons and rounds separately for display.

Choosing those four inputs takes more work than the division. An SEC
Companyfacts response can contain the same period in several filings.
A comparative column can carry the fiscal-year label of the newer filing.
[The selector](../src/financial_evidence_engine/analysis.py) resolves the
issuer's CIK, joins candidate revenue facts to SEC submissions by accession
and report date, then checks the concept, unit and period of each operand.
For Apple FY2024, the income and revenue facts both run from 1 October 2023
through 28 September 2024 in accession `0000320193-24-000123`.
A closing asset balance is an instant and cannot substitute for either flow.

Expanding from a fixed benchmark to [NVIDIA and Nike](../experiments/dynamic-review.md)
tested a different failure mode. Nike's retained FY2024–26 observations
supported net margins, but lacked a mapped standalone total for liabilities.
Deriving liabilities as assets minus equity and then checking the balance
sheet identity would make the check circular. Filivra marked that check
unavailable while keeping the supported calculations.

Filing selection also affects trends. The built-in revenue growth metric uses
the prior-year comparative **in the same 10-K**. Relative growth between
two separately selected revenue observations uses **two original filings**.
A revised comparative can make these calculations disagree.

## Make the research question executable

An early [claim graph](../src/financial_evidence_engine/proof.py) explained a
single measurement. A formula label could show how to check a percentage,
but it could not express a dependency between two annual queries. A small
[typed graph](../src/financial_evidence_engine/composition.py) gave those
dependencies execution semantics while retaining the annual selector.

The [ranking request](../experiments/composition-v1/profitability-change.json)
names three tickers and four operations. Every operation applies to the
declared universe.

```mermaid
flowchart LR
  A["FY2023 margins"] --> C["FY2024 minus FY2023 in percentage points"]
  B["FY2024 margins"] --> C
  C --> D{"All issuers covered?"}
  D -->|Yes| E["Rank by signed change"]
  D -->|No| F["Retain available claims and explain omissions"]
```

The engine checks references, cycles, bounds and units before evaluation.
It then checks the actual issuers, fiscal continuity and accounting concepts
behind a change. The [complete result](../experiments/composition-v1/README.md)
orders Alphabet (+4.60 points), Microsoft (+1.81) and Apple (−1.33).
They have different fiscal year ends. The calculation compares issuer
fiscal years without making calendar or week-count adjustments.

The [earlier run](../experiments/composition-v1/historical-cutoff.zip)
preserves five of six margins and both available changes. At 04:00 UTC
on 2 November 2024, Apple's filing had just become eligible. Alphabet's
FY2024 filing would qualify at 05:00 UTC on 6 February 2025. The record
reports `filing_after_cutoff` and returns no ranking. The same graph
withholds the answer one second before Alphabet's boundary and returns it
at the boundary.

Eligibility starts at midnight in New York after the later calendar date
of filing and raw acceptance. This conservative rule says nothing about
intraday publication. The retained API captures date from December 2026.
Requiring the captures themselves to predate the June 2025 cutoff leaves
no eligible observations. Neither mode reconstructs a historical SEC feed.

## Transfer the calculation

An earlier export required a corresponding evidence store. A new observation
could change what a query saw, even if the exported file stayed unchanged.
The [portable reader](../src/financial_evidence_engine/portable.py) now
supports two separate questions.

- **Can I repeat this execution?** The ranking ZIP contains six annual
  bundles sharing seven distinct SEC responses. Historical reproduction
  validates the archive, restores the evidence into a temporary workspace,
  rebuilds an in-memory DuckDB store and compares the recomputed record
  with the saved one. Changing a dependency or intermediate value and
  resealing the record failed this check in [both adversarial cases](../experiments/composition-v1/results.json).
- **Does my current evidence still agree?** Revalidation first reproduces
  the archive and then queries the supplied store at the recorded cutoff.
  A [controlled test](../tests/test_portable.py) added a compatible
  observation and then a conflicting one. The current comparison changed
  while historical reproduction stayed stable.

A matching digest establishes agreement with the bytes identified by that
digest. Someone who can replace an entire internally consistent archive
and its advertised digest can also replace that evidence. Reviewers still
need trusted distribution and a way to check original disclosures.

## Ask a follow-up using the same evidence

Did Apple's revenue fall along with its margin? The release candidate
adds a typed report whose columns keep their own periods and units.
The following example starts from the saved ranking, restores its evidence
and asks a new question about Apple and Alphabet. Run from the installed
source checkout with new output paths.

```python
from pathlib import Path
from financial_evidence_engine.composition import interpret, report
from financial_evidence_engine.execution import execute
from financial_evidence_engine.portable import reproduce, restore_workspace

db = restore_workspace(
    Path("experiments/composition-v1/profitability-change.zip"),
    Path("evidence/case-study"),
    expected_sha256="3233f707eef7ac2c4dadc69e8f91197f3ba763c0a4ddf63e55c26d6bff04aa98",
)
query = report(["AAPL", "GOOGL"], [2023, 2024], ["revenue", "net_profit_margin"], trend=True)
question = (
    "Show revenue and net profit margin trends for $AAPL and $GOOGL from FY2023 to FY2024 in USD."
)
assert interpret(question) == query
out = Path("evidence/case-study/trends.zip")
record = execute(db, query, as_of="2025-06-01T00:00:00Z", output=out)
print(record["trajectory"]["final"]["result"])
assert reproduce(out) == record
```

In this run the [deterministic grammar](../src/financial_evidence_engine/interpretation.py)
produced exactly the structured plan above. The cutoff is a separate
parameter. Apple's revenue **rose by USD 7.75 billion** while its margin
fell by 1.33 points. Alphabet's revenue rose by USD 42.624 billion and
its margin by 4.60 points. The graph uses a signed monetary difference
for revenue and a percentage-point change for margin. Both depend on the same
preserved filings. This is a new execution with its own record. Reproducing the
earlier ZIP still returns the original three-issuer ranking.

## Separate the planner from the calculation

The single-metric analyst accepts structured proposals and binds the
cutoff in host code. A new provider call is a new decision. The tool
trace preserves observable plan fields and host interventions for review.

In the [issuer-substitution experiment](../experiments/portable-v1/README.md#frozen-planner-experiment),
scripted rules verified 20 of 20 name and ticker prompts. A frozen tiny
transformer verified none. Nineteen proposals failed the schema check.
The remaining proposal requested assets for a margin question. Supplying
issuer and year fields and constraining generation made all ten proposals
in a separate arm structurally valid, but only one answer verified. The
host assisted that success.

The [training investigation](../experiments/workbench.md#held-out-failure-investigation)
showed why aggregate training loss was a poor release criterion. The
supervised, GRPO, Dr. GRPO and DAPO checkpoints each verified nine of ten
training prompts and zero of the same five held-out Alphabet prompts.
Correct reference actions passed all five. The experiment exposed a
transfer failure but could not isolate
training diversity, model capacity or optimization budget. A separate
[Apple adapter failure](../experiments/portable-v1/README.md) remains
unexplained despite a successful attempt with supplied scope.

## What a reviewer can establish

The [composition benchmark](../experiments/composition-v1/benchmark.json)
covered ten answerable cases and six expected abstentions. All matched
their reference outcomes and all sixteen executions reproduced locally.
The [separate checker](../experiments/check_composition.py) follows source
pointers and compares the three saved examples with statement transcriptions
using rational arithmetic. It needs neither DuckDB nor a model.

This establishes a repeatable workflow on a small set of retained annual
disclosures. A larger universe can introduce unmapped concepts, missing
filings and changing issuer identities. The measurements give no evidence
that learned planning improves on the scripted baseline. Start with the
[study roadmap](study-roadmap.md) to follow the ranking through the code.
