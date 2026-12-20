# Milestone 2: persistent evidence observations

DuckDB stores selected annual facts from validated Milestone 1 bundles. The raw
response bytes remain in their immutable bundle directories. `fee ingest` accepts
a saved bundle without network or captures a new ticker with SECClient before
inserting it. One database transaction writes the normalized observation.

## Schema version 1

```mermaid
erDiagram
  companies ||--o{ ticker_observations : CIK
  bundles ||--o{ evidence_snapshots : contains
  bundles ||--o{ ticker_observations : records
  bundles ||--o{ filings : records
  filings ||--|| reporting_periods : labels
  filings ||--o{ financial_facts : discloses
  evidence_snapshots ||--o{ financial_facts : supports
```

`schema_info` fixes the schema version. `companies` uses ten-digit CIK as its key.
`ticker_observations` records the ticker/CIK mapping **as observed** in each bundle,
with a pointer into the saved ticker-directory response. It does not assert
historical symbol ownership. `filings` stores the original 10-K accession, CIK,
form, report date, filing date, raw acceptance field, conservative available-from
time, filing URL and metadata pointer. `reporting_periods` stores the fiscal-year
label and exact current annual duration. `financial_facts` stores each selected
metric's namespace, concept, unit, original decimal value as text, start/end,
accession, source URL/hash and JSON pointer. `evidence_snapshots` stores every API
response URL, retrieval timestamp, hash and raw path. `bundles` stores the absolute
bundle path, saved query, result hash and database ingestion timestamp.

Primary keys prevent re-inserting the same bundle observation. The bundle ID is
SHA-256 of its manifest bytes. New captures use new bundle IDs; prior observations
are never replaced. The same response can appear in multiple bundles. Fact values
are decimal strings so DuckDB and Python never silently round them through floats.
The original JSON lexeme is preserved in the hashed raw response.

The bundle is validated by offline replay before insertion: all raw hashes,
result equality, ticker and filing pointers, and each selected fact pointer are
checked. If any row insert fails, the transaction rolls back. Re-ingesting the
same bundle returns `duplicate` and adds zero facts. The database can be rebuilt
by ingesting the preserved bundles into a fresh `.duckdb` file. Keep the bundles;
the database contains paths and hashes, not copies of the raw bytes.

## Query and time semantics

`fee query` requires ticker, fiscal-year label, metric and timezone-aware cutoff.
An optional accession narrows the selected original 10-K. It filters on the same
conservative `available_from` policy as Milestone 1, then replays all eligible
source bundles and computes the result from normalized decimal facts. It rejects
different eligible CIKs, accession numbers or conflicting fact observations.
Identical observations remain separate evidence records. A changed fact in a
later snapshot is an explicit conflict, including potential restatements.
Amended 10-K/A filings remain unsupported by the original 10-K selection policy.

These clocks remain separate: economic reporting period, official filing date,
raw SEC acceptance field, conservative availability, snapshot retrieval time, and
database ingestion time. The query cutoff filters filing availability. Current
SEC APIs are not historical source vintages, so the database cannot reconstruct
what the API contained at an arbitrary earlier time. Source observations remain
auditable by their retrieval times. The stored ticker mapping is observed today,
not validated as of the historical cutoff.

`fee compare` runs independent company queries using each company's fiscal-year
label and returns each company's exact reporting dates and filing accession. It
does not assert aligned calendar periods. The comparator requires all requested
companies to have eligible evidence; missing data is an error.

`fee verify` checks a compatible balance sheet identity with exact decimals,
evidence hashes, cutoff, units/periods and agreement with the existing analysis
pipeline. Checks return `pass`, `fail`, `inapplicable` or `unavailable` with reasons.
The identity is only applied when assets, liabilities and stockholders' equity
share unit and fiscal-end instant. It is not a replacement for accounting audit.

## Commands

```sh
# Existing bundle, offline; safe to repeat
fee ingest evidence/apple-fy2024-live-network

# New capture, requires a real SEC_USER_AGENT in this process
fee ingest MSFT --fiscal-year 2024

fee query AAPL --fiscal-year 2024 --metric net-profit-margin \
  --as-of 2024-11-03T00:00:00Z
fee verify AAPL --fiscal-year 2024 --as-of 2024-11-03T00:00:00Z
fee compare AAPL MSFT GOOGL --fiscal-year 2024 \
  --as-of 2024-11-03T00:00:00Z
```

All persistent commands accept `--db`; default is `evidence/fee.duckdb`.
Choose a cutoff after **all** filings when comparing companies. The data file and
raw bundle directories are gitignored. Rebuilding requires rerunning `fee ingest`
for each saved bundle into a fresh database path.

## Deliberate bounds

This vertical slice normalizes facts selected by the validated annual analyzer,
not every fact in a company's large companyfacts response. Query coverage is
therefore limited to the metric set captured in each bundle. No migration engine,
historical name table, IFRS rules, amendment policy, or intraday acceptance
guarantee is implemented. Conflicts are surfaced for human review rather than
resolved with an undocumented precedence rule.

## Acceptance status

Live original-filing bundles for Apple, Microsoft and Alphabet FY2024 were ingested
and queried offline. All eight metrics per company matched the preserved SEC
evidence; six reported statement amounts per company were cross-checked against
their original 10-Ks. Reingest was idempotent, a fresh DuckDB rebuild reproduced
the results, all applicable balance-sheet identities passed, and pre-filing and
tamper attempts were rejected. See `experiments/milestone-2.md` and its JSON report.

## Multi-period extension

`fee derive BUNDLE --fiscal-year YEAR --as-of ISO --db PATH` verifies a saved
selection, runs the same annual analyzer on its raw responses and creates a fresh,
self-contained bundle. Source retrieval clocks and hashes are copied unchanged.
Missing submissions pages require new retrieval. This never backdates an observation.

`fee panel AAPL MSFT --years 2023 2024 --metrics revenue net-profit-margin --as-of ISO`
returns company-specific periods and evidence per metric. Add `--allow-missing`
to enumerate coverage gaps. Integrity and currency conflicts still stop the query.
Query, compare, verify and panel also accept `--observed-only` to require every
source in a selected bundle to have been retrieved by the cutoff. This supports
actual locally captured snapshots only, without inferring observations between
captures. The default uses filing availability. Every selected observation is
recomputed and its full normalized metadata and financial rows checked against
the pinned manifest and result hashes. Keep the database and raw files together.

When equivalent observations coexist, the returned citation uses the earliest
completed capture among eligible bundles containing the required inputs. The
manifest digest breaks ties. Insertion order does not affect the results.
Comparisons reject different source currencies even for percentages, different
CIKs for one ticker and different tickers for one CIK in the same comparison.
Sparse panels check these constraints across all available cells even when
the issuers have no metric in common. Missing cells carry a reason.

All connections check the schema version and disable DuckDB external access.
Only empty writable databases are initialized. Dashboard startup on an existing
panel, queries, verification, replay and model tools are read-only. Several
processes can read concurrently. Schedule ingestion or derivation separately
from other processes using that database.
