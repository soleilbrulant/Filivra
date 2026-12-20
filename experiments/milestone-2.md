# Milestone 2 acceptance log

The Apple original SEC response bundle was captured during Milestone 1 and is
reused here without another SEC request. The following commands were executed:

```sh
.venv/bin/fee ingest evidence/apple-fy2024-live-network --db evidence/fee.duckdb
.venv/bin/fee ingest evidence/apple-fy2024-live-network --db evidence/fee.duckdb
.venv/bin/fee query AAPL --fiscal-year 2024 --metric net-profit-margin \
  --as-of 2024-11-03T00:00:00Z --db evidence/fee.duckdb
.venv/bin/fee verify AAPL --fiscal-year 2024 \
  --as-of 2024-11-03T00:00:00Z --db evidence/fee.duckdb
.venv/bin/fee ingest evidence/apple-fy2024-live-network --db evidence/fee-rebuilt.duckdb
```

First ingest: `inserted`, 7 facts. Reingest: `duplicate`, 0 facts. The rebuilt
database yields the same 23.97125576994386691728361911337860% margin. All five
Apple verification checks pass, including the balance-sheet identity at
USD 364,980,000,000 on each side. A query before the 2024-11-01 filing returns
`No available evidence for ticker/fiscal year/accession/cutoff`.

Apple's source bundle is `evidence/apple-fy2024-live-network/`; exact previous
live acceptance results are in `experiments/apple-fy2024-live.json`. The original
filing is linked there. These are actual Apple results, not new live SEC requests.

## Three-company live acceptance — completed 2026-12-13

The user authorized reuse of the SEC identity for the project. It was used only
in two temporary retrieval process environments; no identity was saved in source,
documentation or evidence artifacts. Microsoft and Alphabet were each captured
with three SEC API responses, selected through the same original 10-K analyzer,
and ingested with seven facts. Both returned `duplicate` and zero new facts when
their bundles were ingested again.

| Company | Exact fiscal period | Original accession | Revenue (USD) | Net income (USD) | Margin |
| --- | --- | --- | ---: | ---: | ---: |
| Apple | 2023-10-01–2024-09-28 | 0000320193-24-000123 | 391,035,000,000 | 93,736,000,000 | 23.97% |
| Microsoft | 2023-07-01–2024-06-30 | 0000950170-24-087843 | 245,122,000,000 | 88,136,000,000 | 35.96% |
| Alphabet | 2024-01-01–2024-12-31 | 0001652044-25-000014 | 350,018,000,000 | 100,118,000,000 | 28.60% |

The Microsoft [original 10-K](https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm)
and [filing index](https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/0000950170-24-087843-index.html)
confirm its annual period, accession, revenue, net income, USD 512,163 million
assets, USD 243,686 million liabilities, USD 268,477 million equity and USD
118,548 million operating cash flow. The Alphabet [original 10-K](https://www.sec.gov/Archives/edgar/data/1652044/000165204425000014/goog-20241231.htm)
and [filing index](https://www.sec.gov/Archives/edgar/data/1652044/000165204425000014/0001652044-25-000014-index.html)
confirm its annual period, accession, revenue, net income, USD 450,256 million
assets, USD 125,172 million liabilities, USD 325,084 million equity and USD
125,299 million operating cash flow. Apple was independently reviewed in the
Milestone 1 experiment. All three accounting identities reconcile exactly.

The experiment `milestone2_acceptance.py` ingests the three captured bundles into
a fresh temporary DuckDB database, reingests to test idempotency, queries all
eight supported metrics for each company, checks the six filing amounts, verifies
the accounting identity and pipeline agreement, rejects a 2024-01-01 cutoff,
rebuilds another database, and detects a tampered Microsoft response in a copy.
It performs no new SEC requests. Run:

```sh
.venv/bin/python experiments/milestone2_acceptance.py
```

The exact result, including each metric's base-unit value, reporting period,
filing URL, three source URLs, retrieval timestamps and hashes, is saved in
`experiments/milestone-2-live.json`. The independent database comparison is saved
locally as `evidence/m2-compare.json`; the rebuilt comparison is identical. The
three bundles and DuckDB files are gitignored, so keep them to reproduce this run.

The offline regression suite reports **181 passed** and Ruff reports
all checks passed. A mocked two-company comparison test demonstrates that a
shared FY2024 label retains separate 2024-09-28 and 2024-06-30 fiscal ends.
