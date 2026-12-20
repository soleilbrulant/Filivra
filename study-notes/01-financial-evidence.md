# From a financial statement to a verifiable answer

## Stocks and flows

Revenue, net income and operating cash flow describe activity **over a period**.
Assets, liabilities and shareholders' equity describe balances **at an instant**.
An annual income statement cannot be paired with quarterly revenue merely because
both facts end on the same date.

```mermaid
flowchart TD
  F[Financial fact] --> V[Value and unit]
  F --> C[Accounting concept]
  F --> P[Duration or instant]
  F --> A[Filing accession]
  A --> D[Availability date]
  F --> E[Source URL, raw bytes, hash, pointer]
```

## Apple's FY2024 example

The [consolidated statements of operations, page 29](https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm)
show amounts in millions of US dollars:

| Input | Displayed amount | Base USD units |
| --- | ---: | ---: |
| Revenue (total net sales) | 391,035 million | 391,035,000,000 |
| Net income | 93,736 million | 93,736,000,000 |

`net profit margin = 93,736,000,000 / 391,035,000,000 × 100 = 23.9712557699…%`

The output displays **23.97%**. Units cancel in the ratio, so using millions for
both numerator and denominator also works. Mixing millions with base dollars does
not. Production code obtains these inputs from SEC evidence; this note is a worked
example, not a data source for the program.

## Fiscal year is not filing year

Apple's year ended September 28, 2024. The 10-K was filed November 1, 2024, according
to the [filing index](https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/0000320193-24-000123-index.html).
Knowing the fiscal end date does not mean an investor could know those figures on
that date. Using a later filing at an earlier cutoff creates look-ahead bias.

`fy=2024` in companyfacts describes filing metadata and can appear on a 2023
comparative. Match the accession and actual dates; do not filter solely on `fy`.

## Revenue growth and comparability

`growth = (current revenue − previous revenue) / previous revenue × 100`

Using the same filing keeps the accounting presentation aligned. It can include
comparative revisions already disclosed in that filing. An original-vintage growth
series is a different research definition and needs a different selection policy.
Apple's 52-week FY2024 and 53-week FY2023 are adjacent annual periods, but the raw
growth rate does not adjust for their different lengths.

## Verification is a chain

Reproduce the source bytes → check the hash → follow the pointer → check the
concept, unit, period and filing → recompute the formula → check the cutoff.
Correct arithmetic alone cannot repair an incorrect financial fact selection.

The live Apple acceptance exercise demonstrates this distinction: replay recovered
the same answer from saved SEC responses, an early cutoff returned no eligible
facts, and editing a revenue number in a copy caused a hash mismatch before any
calculation. See `experiments/apple-fy2024-live.json`. Hashes verify consistency
with the saved manifest; they do not authenticate a manifest rewritten by an attacker.
