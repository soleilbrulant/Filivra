# Three different times in a financial database

Apple's FY2024 income statement covers 2023-10-01 through 2024-09-28. The 10-K
was filed on 2024-11-01. The SEC snapshot was retrieved on 2026-12-13; the
database ingestion happened after retrieval. These dates describe different
events and must not be used interchangeably.

```mermaid
flowchart LR
  P[Reporting period] --> F[Filing date and acceptance]
  F --> A[Conservative availability]
  A --> R[Snapshot retrieval]
  R --> I[Database ingestion]
```

An as-of query compares its cutoff with the conservative availability time.
It cannot prove what today's SEC companyfacts API contained on that earlier day.
A later snapshot can restate a prior fact, so the database retains both observations.
If they disagree for the same requested context, the query raises a conflict.

The live three-company FY2024 comparison makes fiscal labels concrete: Microsoft's
year ended June 30, Apple's September 28, and Alphabet's December 31. A comparison
is a cross-company view of each company's reported FY2024, not a same-day panel.

Store monetary XBRL values as decimal text. A binary floating-point roundtrip can
change large integers or precise ratios. Recompute percentages using Decimal,
then display two places only at the boundary.

The accounting identity `assets = liabilities + shareholders' equity` applies
when all three facts refer to the same entity, fiscal-end instant, currency,
compatible US-GAAP concepts and filing. A missing equity fact makes the check
unavailable; incompatible context makes it inapplicable. A failed equality
deserves investigation and must not be silently adjusted away.
