# Filivra

A deterministic financial computation engine with typed execution graphs, filing-level provenance and portable replay, written in Python.

**Version 1.0.0 supports bounded offline financial research with human scope review.**
Check the resolved issuers, periods, units, operation and filing cutoff before relying on an answer.
Use structured requests when precision matters. The ten-question RC3 follow-up
does not establish general language reliability.

**Which company improved its net profit margin most between FY2023 and FY2024?**
The answer depends on the issuer universe, the accounting concepts used for
income and revenue, and which filings were available when the question was asked.
Filivra records those choices alongside the arithmetic. A reviewer can follow
a result back to a filing and recompute it offline from a single ZIP.

[Quickstart](#quickstart) · [Execution contract](docs/research-execution.md) · [Research results](docs/research-report.md) · [Independent review](REVIEW.md)

## A calculation you can inspect

The [example graph](experiments/composition-v1/profitability-change.json)
selects two annual net margins per issuer, subtracts the earlier margin from
the later one and ranks the changes. The information cutoff is June 1, 2025
at 00:00 UTC. Each company uses its own fiscal year.

| Rank | Issuer | FY2023 margin | FY2024 margin | Change in percentage points |
| ---: | --- | ---: | ---: | ---: |
| 1 | Alphabet (GOOGL) | 24.01% | 28.60% | +4.5970 |
| 2 | Microsoft (MSFT) | 34.15% | 35.96% | +1.8097 |
| 3 | Apple (AAPL) | 25.31% | 23.97% | −1.3350 |

For Alphabet, the [FY2023](https://www.sec.gov/Archives/edgar/data/1652044/000165204424000022/goog-20231231.htm)
and [FY2024](https://www.sec.gov/Archives/edgar/data/1652044/000165204425000014/goog-20241231.htm)
income statements give the following calculation in USD millions.

```text
100 × (100118 / 350018 − 73795 / 307394) = +4.597022364525… percentage points
```

The engine ranks the changes before rounding for display. Move the cutoff to
November 2, 2024 at 04:00 UTC and Alphabet's FY2024 filing is ineligible.
The [earlier execution](experiments/composition-v1/historical-cutoff.zip)
retains the Apple and Microsoft calculations and withholds the ranking.
Dropping Alphabet would have changed the winner.

## How it works

```mermaid
flowchart TD
    A["SEC EDGAR responses"] --> B["Hashed evidence bundles"]
    B --> C[("DuckDB observations")]
    D["Structured graph or supported question"] --> E["Validate operations, types and dependencies"]
    C --> F["Select eligible facts by issuer, period and accession"]
    E --> F
    F --> G["Evaluate decimal operations and check coverage"]
    G --> H["Result or explicit abstention"]
    H --> I["Portable record with proof and source bytes"]
    I --> J["Offline reproduction"]
    I --> K["Current-store revalidation"]
    C --> K
```

- **Evidence selection.** A fact carries its concept, unit, period, filing
  accession and source pointer. Missing or conflicting observations surface
  as explicit failures. Annual flows and point-in-time balances are distinct.
- **Typed computation.** A bounded acyclic graph supports annual reports,
  compatible ratios, differences, growth, percentage-point changes, comparisons,
  rankings and screens. Arithmetic uses 34 significant decimal digits with
  half-even rounding. Monetary values cross the API boundary as decimal strings.
- **Verification.** Intermediate values retain their input claims and filing
  references. The graph checks units and dependencies, and requires coverage
  of the declared universe before returning a ranking or screen.
- **Time policy.** A filing becomes eligible at midnight in New York after the
  later of its filing and raw acceptance calendar dates. `--observed-only` also
  requires the source captures to exist by the cutoff. A modern snapshot
  filtered by filing date cannot reconstruct a missing historical data vintage.

## Quickstart

Use Python 3.12 or newer and IANA time zone data for `America/New_York`.
The commands use a POSIX shell. After installing the dependencies, all examples
run on bundled SEC evidence without API credentials, live retrieval or a model.

```sh
git clone --branch v1.0.0 --depth 1 https://github.com/soleilbrulant/Filivra.git
cd Filivra
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install .
python -m pip check
```

Filivra retains the `fee` command and `financial_evidence_engine` Python
namespace for compatibility. Start by reproducing the three-company result.

```sh
fee reproduce experiments/composition-v1/profitability-change.zip \
  --sha256 3233f707eef7ac2c4dadc69e8f91197f3ba763c0a4ddf63e55c26d6bff04aa98
```

### Execute a graph from the CLI

Restore the six filing selections into a fresh workspace, then execute the
graph and export the result. Choose unused workspace and output paths on a
subsequent run.

```sh
fee restore experiments/research-v1/annual-report.zip --workspace evidence/demo \
  --sha256 28e5ab539df70cbdab959dd10ead265d459e09f95587403b86baf39e50d68c30

DB=evidence/demo/research.duckdb
fee execute --graph experiments/composition-v1/profitability-change.json \
  --as-of 2025-06-01T00:00:00Z --db "$DB" --output evidence/demo/ranking.zip
fee reproduce evidence/demo/ranking.zip --full
fee revalidate evidence/demo/ranking.zip --db "$DB"
```

The unchanged workspace should revalidate as `unchanged`. For a supported
question, `fee plan` previews the graph before execution. The structured
request is authoritative.

```sh
fee plan 'Trend annual revenue and net margin for $AAPL, $MSFT and $GOOGL from FY2023 to FY2024 in USD.'
```

Filivra distinguishes a requested gap from a ranking. This comparison uses
two FY2024 revenue observations and returns USD 145,913,000,000.

```sh
fee execute 'How much higher was Apple FY2024 revenue compared to Microsoft?' \
  --db "$DB" --as-of 2025-06-01T00:00:00Z --output evidence/demo/gap.zip
fee reproduce evidence/demo/gap.zip
fee revalidate evidence/demo/gap.zip --db "$DB"
```

See the [ordered request contract](docs/research-execution.md#ordered-requests)
and [RC3 validation report](docs/rc3-acceptance.md). Use one independent issuer
list for consolidated annual facts. Requests for inflation-adjusted amounts or
revenue generated by one issuer for another require evidence outside this engine.
RC2 accepted two such questions during later review. Its original trial below
measures only that frozen set. See the [separate follow-up](experiments/review-rc3.md).

### Inspect the calculation in Python

Run this from the same checkout after `fee restore`. The `change` node
links Alphabet's margin change to the two annual measurements.

```python
import json
from pathlib import Path

from financial_evidence_engine.composition import Composition
from financial_evidence_engine.execution import execute
from financial_evidence_engine.portable import reproduce

graph = Path("experiments/composition-v1/profitability-change.json")
plan = Composition.parse(json.loads(graph.read_text()))
db = Path("evidence/demo/research.duckdb")
archive = db.parent / "python-ranking.zip"
run = execute(db, plan, as_of="2025-06-01T00:00:00Z", output=archive)

assert run["verification"]["output"] == "computed"
change = run["proof"]["nodes"]["change"]
cell = change["rows"]["GOOGL"]
print(cell["value"], change["type"]["unit"])
for index in cell["claims"]:
    measurement = run["proof"]["claims"][index]["measurement"]
    print(measurement["accession"], measurement["filing_url"])

assert reproduce(archive) == run
```

### Portable replay

Transfer `ranking.zip` to another machine with Filivra and its runtime
dependencies installed. Run `fee reproduce ranking.zip --full` there.
The archive carries the request, validated plan, evidence bytes, digests,
operands, intermediate results and verification outcomes. Historical
reproduction uses the embedded evidence and needs no original database.
`fee revalidate` explicitly consults a current store. A provider rerun
creates a new decision. See [offline installation](REVIEW.md#offline-installation)
and the [archive format and trust boundaries](docs/portable-execution.md).

## Local deployment

```sh
fee dashboard --db evidence/demo/research.duckdb --root evidence/demo
```

Open [the local workbench](http://127.0.0.1:8765/). Under **Ask analyst**,
use **Build report** to select issuers, years and metrics. Preview the plan,
run the research and follow a calculation to its filing. **Portable execution**
can reproduce a downloaded ZIP or compare it with the workspace. Keep the
single-user server on loopback.

## Evaluation

These are local engineering measurements on small, fixed datasets.
The financial checks use [separate statement transcriptions](experiments/reference-review.md)
from the same underlying filings.

| Evaluation | Recorded result |
| --- | --- |
| [Compositional benchmark](experiments/composition-v1/README.md#evaluation) | 10/10 financial answers correct, 6/6 abstentions correctly classified, 16/16 records reproduced |
| [Graph and archive controls](experiments/composition-v1/results.json) | 9/9 invalid graphs rejected, 2/2 resealed modifications detected |
| [RC2 independent prompts](experiments/corrective-v1/results.json) | 39/40 answerable requests verified, 0 incorrect acceptances in 76 cases, 25/36 failure reasons matched and 60/60 records reproduced |
| [Held-out language trial](experiments/release-v1/results.json) | 6/8 answerable questions verified. All four negative requests refused, with 2/4 reasons correctly classified |
| [Paired planner study](experiments/portable-v1/README.md#frozen-planner-experiment) | Scripted 20/20, frozen transformer 0/20. Constrained decoding produced one host-assisted completion in ten |
| [Annual benchmark](experiments/workbench.md) | Scripted 24/24, Apple on-device 22/24 including host controls. A separate adapter failure remains unexplained |

The tiny transformer trained with supervised fine-tuning verified 9/10
training tasks and 0/5 on the held-out issuer. GRPO, Dr. GRPO and DAPO
also scored 0/5 each. These trials established no advantage over deterministic
planning. The public distribution retains the measured scores and failure
analysis. Private decision logs, training exports and weights are excluded,
so reviewers can recount the scores but cannot independently rescore those
model outputs. See the [research report](docs/research-report.md).

## Scope and documentation

The supported profile uses mapped US-GAAP concepts in original annual 10-Ks.
Filivra does not resolve arbitrary custom tags, convert currencies, substitute
amendments or infer intraday availability. Hashes detect changes relative to
a trusted digest. They cannot establish source authenticity, accounting truth
or coverage of every relevant filing.

- [CLI and evidence acquisition](docs/cli-reference.md) · [Graph semantics](docs/composition.md)
- [Technical case study](docs/case-study.md) · [Code-reading roadmap](docs/study-roadmap.md)
- [Release acceptance](docs/release-acceptance.md) · [Reviewer instructions](REVIEW.md) · [Security](SECURITY.md)

## License

Copyright (c) 2026 Shashwat Verma

The [MIT License](LICENSE) covers original source and documentation within
the holder's rights. [Third-party notices](THIRD_PARTY_NOTICES.md) retain
the original project name and identify separate terms for SEC evidence,
dependencies and provider material. Filivra is independent of the SEC and
has no SEC endorsement or affiliation. Results are for research and do not
constitute investment advice.
