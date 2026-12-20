# Milestone 1: an evidence-backed annual analysis

## Data flow

```mermaid
flowchart LR
  Q[CLI query] --> T[SEC ticker directory]
  T --> C[CIK]
  C --> X[Companyfacts: SEC-extracted XBRL]
  C --> S[Submissions and historical pages]
  X --> F[One original 10-K and exact period]
  S --> F
  F --> D[Decimal calculations]
  D --> R[JSON result with evidence pointers]
  T --> E[Raw bytes and SHA-256 manifest]
  X --> E
  S --> E
  E --> O[Offline replay]
  O --> R
```

## Modules

| File | Responsibility |
| --- | --- |
| `sec_client.py` | Existing HTTP policy and validated JSON responses; unchanged |
| `evidence.py` | New capture directory, original bytes, manifest, Decimal decoding, offline hash checks |
| `analysis.py` | Explicit accounting mappings, issuer and filing joins, exact fact selection, formulas |
| `cli.py` / `__main__.py` | Arguments, environment identity, JSON output, errors, replay |
| `tests/test_analysis.py` | Synthetic integration and adversarial financial-selection cases |

The evidence bundle is intentionally a small filesystem format, not a storage
platform. A live session fetches each URL once. Runs are not reused as a network
cache. All requests pass through one SECClient instance.

## Selection algorithm

1. Normalize the ticker and require one matching entry in the current SEC ticker
   directory. Pad the CIK to ten digits. Verify that companyfacts and submissions
   return that same CIK.
2. Look only under `facts.us-gaap` and the requested currency unit. SEC's
   [companyfacts API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
   contains standardized, entity-wide XBRL facts. No segment sums or custom-tag
   guesses are performed.
3. Find annual revenue candidates with `form=10-K`, `fp=FY`, requested `fy`, and a
   duration of 350–380 inclusive days. This admits 52/53-week years. It rejects
   quarters, nine-month YTD periods and short transition years.
4. Join candidate accession numbers to submissions. Retrieve historical pages only
   when needed, using their published filing-date ranges. Missing metadata fails.
5. Require the fact end date to equal the filing's `reportDate`. **`fy` alone is
   insufficient:** comparative-year facts can carry the current filing's `fy`.
   Never use calendar frames to choose a company's fiscal year.
6. Require availability by the cutoff and matching fact/submissions filing dates.
   Require exactly one eligible original 10-K and one current annual start date.
   Do not choose a later amendment or silently pick the newest of competing filings.
7. Select duration facts by exact start/end; select balance sheet facts as instants
   at the same end date. Require the same accession, 10-K form and filing date.
   Equal duplicate values for one concept retain all pointers. Conflicting values
   or multiple eligible concepts fail, even if the values happen to match.
8. Calculate requested metrics. Revenue is always required as the annual-period
   anchor. A margin-only query does not require assets or cash flow. A full query
   is all-or-error, with no partial success disguised as a complete report.

## Accounting mappings

| Metric | US-GAAP concept(s) | Context |
| --- | --- | --- |
| Revenue | RevenueFromContractWithCustomerExcludingAssessedTax; Revenues; SalesRevenueNet | Annual duration |
| Net income | NetIncomeLoss | Same duration |
| Total assets | Assets | Fiscal-end instant |
| Total liabilities | Liabilities | Fiscal-end instant |
| Shareholders' equity | StockholdersEquity | Fiscal-end instant |
| Operating cash flow | NetCashProvidedByUsedInOperatingActivities | Same duration |

Revenue concepts are bounded alternatives, not a priority fallback that resolves
conflicting disclosures. Goods-only revenue, gross revenue including assessed
taxes, income available to common shareholders, and equity including noncontrolling
interests are not substituted. Companies needing other concepts fail explicitly.
IFRS needs its own economic definitions, taxonomy mapping and acceptance fixtures.

## Time and look-ahead controls

Keep four different notions separate:

- **Reporting period:** when economic activity happened, or balance sheet instant.
- **Filing date:** official EDGAR filing date associated with the accession.
- **Acceptance field:** the raw `acceptanceDateTime` supplied by submissions.
- **Retrieval time:** when this machine received the API response.

SEC submissions acceptance timestamps have documented inconsistent timezone
labeling. A `Z` suffix alone is insufficient to establish an intraday instant;
see the [SEC submissions timestamp audit](https://iangow.github.io/sec_submissions/timestamps/).
This milestone preserves that field as `acceptance_datetime_raw` and sets:

`available_from = midnight America/New_York after max(filing date, raw acceptance calendar date)`

The cutoff is inclusive and timezone-aware. This daily policy deliberately delays
eligibility. It handles DST using `zoneinfo`, and permits an after-hours acceptance
to have a later official filing date. Exact intraday support requires corroborating
the original submission header/index and modeling dissemination latency.

Original-accession selection excludes later restated facts. It does not reconstruct
the historical contents of the API itself. The ticker directory is also current.
Historical security identity, removed/corrected API facts and feed publication lags
remain outside this milestone's point-in-time guarantee.

## Arithmetic and result contract

Financial amounts are decimal strings in base currency units, not displayed
millions. Original JSON number lexemes are parsed directly to Decimal, avoiding a
float roundtrip. Ratios use decimal precision 34 and ROUND_HALF_EVEN, with two
decimal places only for display. Inputs and formula strings accompany each result.

- Margin (%) = net income / revenue × 100.
- Revenue growth (%) = (current revenue − previous revenue) / previous revenue × 100.

Denominators must be positive. Losses produce negative margins. Growth requires an
immediately adjacent prior annual period, the same currency, the same concept,
and comparative facts from the selected current filing. It is growth **as presented
in that filing**, not growth computed from two separate original-year filings.
Different week counts are reported by the period dates and are not normalized.

Facts contain values, units, concepts, start/end, accession, filing date,
availability boundary, original filing URL and evidence pointers. Each pointer
identifies a JSON row within the hashed response. Filing metadata points to its
accession index in parallel submissions arrays. Identity has its own pointer.

The CLI's original filing URL is derived from submissions `primaryDocument` and
accession metadata. The CLI saves the original **API** bytes; it does not download
or parse the original HTML filing. The Apple acceptance check is independently
cross-checked against the original filing, as recorded in experiments/.

## Evidence and reproducibility limits

SHA-256 is over HTTPX-decoded response-body bytes, not compressed wire bytes. The
saved bytes are authoritative; mutable parsed client data is not used for arithmetic.
Replay checks hashes before parsing and rejects changed results. Manifest and result
writes use atomic replacement. Each live run starts in a new directory to avoid
overwriting another query. No fsync/crash-durable database or signed manifest exists.

A hash detects accidental/tampered byte changes relative to the manifest. An attacker
who edits both bytes and manifest can create a new internally consistent bundle;
these files are not a cryptographic authentication of SEC publication. Replay is
local reproducibility, not an independent audit oracle.

## Live acceptance record

The 2026-12-13 Apple run retrieved three SEC API responses through the unchanged
SECClient and passed all eight metric checks. The acceptance experiment now checks
identity, concepts, currency, current/comparative/instant periods, accession and
filing metadata, and resolves each evidence pointer into the captured response.
CLI replay matches the original stdout exactly. A pre-filing query on the saved
snapshots fails with the expected selection error; CLI replay of a modified copy
fails with a hash mismatch. See `experiments/apple-fy2024-live.json` and the exact
stdout/stderr artifacts in `experiments/apple-fy2024-live/`.

Original-filing comparison is an independent web review of the statements and
filing index. The experiment's numeric reference constants come from that review;
it does not independently fetch or parse the original HTML when rerun offline.
