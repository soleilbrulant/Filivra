# Offline statement recovery

A saved analysis can contain one selected fact even when its SEC companyfacts
response contains a full statement. To expand a partial import, open **Load
history**, select the fiscal year and use **Load selected years**. The
[workbench](../src/financial_evidence_engine/workspace.py) calls `ensure`.
Panel reads, ordinary queries and historical replay do not insert observations.

1. The [annual selection](../src/financial_evidence_engine/store.py) finds candidates
   by either normalized ticker and period or the recorded query. It validates
   every matching bundle before filtering on accession or either clock. A damaged
   post-cutoff bundle therefore blocks the query even though its values would be
   ineligible. Removing both scope references or a whole bundle can still hide it.
   Selection checks every supported metric. A derived metric can
   already be available from its stored operands.
2. For gaps or multiple eligible observations, the workbench reruns [annual extraction](../src/financial_evidence_engine/coverage.py)
   on each distinct eligible companyfacts capture for that selection. It keeps
   the reporting currency, source bytes, hashes and original retrieval times.
   Even a complete panel must agree with narrowly imported captures on
   re-extractable facts. The workbench checks up to 32 distinct selected
   companyfacts digests per issuer-year and fails closed above this limit.
   This applies to `ensure`. Ordinary reads compare materialized facts only.
   Neither path scans every unselected response in the source cache.
   If gaps remain, it can also check the newest eligible locally cached sources,
   including an earlier explicit refresh. Recovery never initiates retrieval.
3. Original and proposed observations must agree on issuer, filing, period,
   units, concepts and overlapping values before ingestion. Each new bundle
   must supply at least one missing metric. Each metric uses operands from one
   bundle. The original bundles stay intact.

`recovered_metrics` lists newly available metrics on successful enrichment.
`facts_added` counts stored rows, including the new bundle's revenue anchor.
A repeat against unchanged evidence returns `cached` and adds zero rows.
Unsupported inputs and undefined calculations remain in `missing`. Conflicts,
damaged bytes or missing files in a selected bundle stop the operation.

When no eligible annual selection exists, ordinary discovery can require an
additional SEC response. Without a configured live client or cached dependency
the workbench reports unavailability. The observed-only policy always requires
eligible local captures. Filing eligibility alone cannot reconstruct historical
data vintages.

## Reproduce the check

From the checkout with development dependencies installed, run

```sh
python -m pytest -q tests/test_coverage_recovery.py tests/test_coverage.py
```

The [offline test](../tests/test_coverage_recovery.py) verifies the digest of the
[retained archive](../experiments/research-v1/annual-report.zip), creates a
separate revenue-only workspace and blocks socket connections and live client
creation. Apple FY2024 expands from one to eight metrics. For FY2016 the
retained evidence lacks the mapped operating cash flow for the exact period,
so seven metrics are available. Other tests use simulated responses to exercise
conflicts, missing bytes, capture cutoffs and refreshed sources.
