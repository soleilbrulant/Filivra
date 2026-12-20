# Annual research examples · Filivra 1.0.0rc1

All four ZIPs were executed locally against a store restored from the
[preserved six-filing comparison](../composition-v1/profitability-change.zip).
Each archive contains only the issuer-years in its own scope, including
the corresponding raw SEC responses. The filing cutoff was 2025-06-01
00:00:00 UTC. Capture dates are later. This is a filing-eligibility
experiment on retained data. No inference provider, live request or
new training was used.

| Execution | Observations | Annual claims | Reproduced outcome |
| --- | ---: | ---: | --- |
| [Annual report](annual-report.zip) · [input graph](annual-report.json) | 6 | 42 | Seven metrics × two years × three issuers. All six balance sheets reconciled. |
| [Revenue and margin trend](margin-trend.zip) | 6 | 12 | Six typed columns per issuer, including signed annual changes. |
| [Screen](screen.zip) | 3 | 6 | MSFT and GOOGL met both conditions. AAPL did not. |
| [Missing issuer](missing-input.zip) | 6 | 6 | NVDA has no observations in this fixture. The final four-company report was withheld. |

Reproduction yielded exact records for all four. Revalidation against the
restored store reported `unchanged` for the complete examples and
`unavailable` for the last. That status describes **current coverage**.
An abstention can be faithfully reproduced.

## Check a calculation

| Issuer | FY2023 revenue (USD millions) | FY2024 revenue | Signed change | Change in net profit margin (pp, shown to 4 places) |
| --- | ---: | ---: | ---: | ---: |
| AAPL | 383,285 | 391,035 | 7,750 | −1.3350 |
| MSFT | 211,915 | 245,122 | 33,207 | +1.8097 |
| GOOGL | 307,394 | 350,018 | 42,624 | +4.5970 |

Using the [independent transcriptions](../reference-review.md), Alphabet’s
change is `100 × (100118 / 350018 − 73795 / 307394)` percentage points.
The report retains each unrounded intermediate at 34 significant decimal
digits. Dollar cells use base units. Examine the `change2_2024` node of the
trend, then its `m2_2024` and `m2_2023` input rows and their claim indices.
The claims identify the two original filings, periods, source digests and
JSON pointers.

## Recreate the requests

Run from the repository root after [installation](../../REVIEW.md). Use
a fresh workspace name and unused output paths.

```sh
fee restore experiments/research-v1/annual-report.zip --workspace trial
DB=trial/research.duckdb
AT=2025-06-01T00:00:00Z
fee execute --graph experiments/research-v1/annual-report.json \
  --db "$DB" --as-of "$AT" --output trial/report.zip
fee execute 'Trend annual revenue and net margin for $AAPL, $MSFT and $GOOGL from FY2023 to FY2024 in USD.' \
  --db "$DB" --as-of "$AT" --output trial/trend.zip
fee execute 'Which of AAPL, MSFT and GOOGL had FY2024 net profit margins above 28% and revenue growth at least 10% in USD?' \
  --db "$DB" --as-of "$AT" --output trial/screen.zip
fee reproduce trial/trend.zip --full
fee revalidate trial/trend.zip --db "$DB"
```

```python
from pathlib import Path
from financial_evidence_engine.composition import report
from financial_evidence_engine.execution import execute
from financial_evidence_engine.portable import reproduce

plan = report(["AAPL", "MSFT", "GOOGL", "NVDA"], [2023, 2024], ["net_profit_margin"], trend=True)
record = execute(
    Path("trial/research.duckdb"),
    plan,
    as_of="2025-06-01T00:00:00Z",
    output=Path("trial/missing.zip"),
)
assert record["trajectory"]["final"]["result"] is None
assert record == reproduce(Path("experiments/research-v1/missing-input.zip"))
```

## Archive digests

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| annual-report.zip | 1,146,099 | `28e5ab539df70cbdab959dd10ead265d459e09f95587403b86baf39e50d68c30` |
| margin-trend.zip | 1,136,607 | `36ebb271c764e4a2046b8a4a3e6b02f27bf37dc5f1b84be2e4bf3357194abc2f` |
| screen.zip | 1,125,608 | `e1933ba6b0c69b92af6036b48e49f223645d0f07b51d80d56f748dd2efdffafc` |
| missing-input.zip | 1,134,908 | `eb13772b083b3428d4a656c1c7d42502d3393821316e65d6e8e0f9262cba689d` |

Treat the published hashes as useful pins only if you trust the channel
that supplied them. Different compression libraries may produce different
ZIP bytes. The decisive replay comparison is the complete canonical record.
