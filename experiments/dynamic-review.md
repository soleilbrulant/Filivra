# Dynamic company acceptance

Run from the repository root in the installed environment. The checks use temporary
workspaces under `evidence/validation` and leave the fixed benchmarks untouched.

```sh
.venv/bin/python experiments/check_dynamic.py --saved-history
.venv/bin/python experiments/check_dynamic.py --fixture
```

**Saved SEC responses.** The first command starts from the preserved Apple and
Microsoft FY2024 bundles, discovers FY2022, loads each selection twice and requires
the second load to reuse it. It checks 14 statement amounts and four percentages
against [Apple FY2022](https://www.sec.gov/Archives/edgar/data/320193/000032019322000108/aapl-20220924.htm)
and [Microsoft FY2022](https://www.sec.gov/Archives/edgar/data/789019/000156459022026876/msft-10k_20220630.htm).
All 16 claims replayed. The snapshots were retrieved after the reporting periods.

**New issuers.** The second command runs cold discovery, annual loads, duplicate
requests, comparison, a scripted question, cutoff checks and graph replay.
The HTTP transport simulates SEC API envelopes with the figures below transcribed
from the original statements. Its pointers, retrieval clocks and hashes belong to
a disposable fixture. This checks the workflow and arithmetic only. Separate
[live results](#live-acceptance-results) use genuine SEC API responses.

| Original statement | Sales | Prior sales | Earnings | Assets | Liabilities | Equity | Operating cash | Margin | Growth |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [NVIDIA FY2024](https://www.sec.gov/Archives/edgar/data/1045810/000104581024000029/nvda-20240128.htm) | 60,922 | 26,974 | 29,760 | 65,728 | 22,750 | 42,978 | 28,090 | 48.85% | 125.85% |
| [NVIDIA FY2025](https://www.sec.gov/Archives/edgar/data/1045810/000104581025000023/nvda-20250126.htm) | 130,497 | 60,922 | 72,880 | 111,601 | 32,274 | 79,327 | 64,089 | 55.85% | 114.20% |
| [Nike FY2024](https://www.sec.gov/Archives/edgar/data/320187/000032018724000044/nke-20240531.htm) | 51,362 | 51,217 | 5,700 | 38,110 | — | 14,430 | 7,429 | 11.10% | 0.28% |
| [Nike FY2025](https://www.sec.gov/Archives/edgar/data/320187/000032018725000047/nke-20250531.htm) | 46,309 | 51,362 | 3,219 | 36,579 | — | 13,213 | 3,698 | 6.95% | −9.84% |

Amounts are USD millions. Margin equals earnings divided by sales. Growth uses
the change in sales over the preceding annual sales in the same filing. Percentages
are rounded to two places. The fixture omits a standalone liabilities total for
Nike. It checks that neither missing total is inferred. The run matched 26 source
amounts, eight percentages and four citations. All 30 available claims replayed.
The [Nike FY2025 index](https://www.sec.gov/Archives/edgar/data/320187/000032018725000047/0000320187-25-000047-index.htm)
anchors the midnight New York boundary at 2025-07-18 04:00:00 UTC.

For an isolated browser check run `.venv/bin/python experiments/check_dynamic.py --serve-fixture 8793`
and open [the temporary test workspace](http://127.0.0.1:8793/). Search for CIK
`1045810` and Nike, inspect the margin graph, compare revenue across years and ask
“Compare NVIDIA and Nike revenue in FY2024 and FY2025.” Replay the tools. Stop with
Ctrl-C. Keep these simulated responses separate from research evidence.

For independent validation, load NVDA and NKE FY2024 and FY2025 through the normal
dashboard with a temporary authorized SEC identity. Then run
`.venv/bin/python experiments/check_dynamic.py --db "$DB"` on the captured database.
This mode uses only stored bundles and checks the same reported amounts and dates.
An actual source with additional supported facts may have fewer gaps.

## Additional sprint checks · 2026-12-17

```sh
.venv/bin/python experiments/check_dynamic.py --plans-from evidence/research.duckdb
.venv/bin/python experiments/check_dynamic.py --plans-from evidence/research.duckdb --apple
.venv/bin/python experiments/check_dynamic.py --fixture --apple
```

The last two commands require the installed on-device Apple model and the
native helper. The plan checks resolve names from the preserved directory,
then use an empty fact store. The expected behavior is the exact comparison
tool, both issuers, metric, fiscal year, no citations and a replayable
unavailability decision. Both providers passed all four cases separately.

| Issuers | Requested metric | Fiscal year |
| --- | --- | --- |
| NVIDIA and Nike | Revenue | 2025 |
| AMD and Intel | Operating cash flow | 2024 |
| Costco Wholesale and Coca-Cola | Net income | 2024 |
| Home Depot and Walt Disney | Net profit margin | 2024 |

The first single-year NVIDIA/Nike on-device attempt failed before any plan
was returned. The original helper error combined service unavailability
and generation failure. Its exact cause cannot be recovered. Direct checks
with and without `$` both returned the requested comparison. The new adapter
separates those exit categories without recording system diagnostics.
The two-year on-device run over the transcribed fixture returned four
correctly scoped citations and replayed. This is a small integration check.
It provides no estimate of generalization.

## Live acceptance procedure

From the repository root, with an authorized SEC contact, use a new destination.
The following subshell reads the identity without echo or shell history.

```sh
(
  read -rs SEC_USER_AGENT
  export SEC_USER_AGENT
  .venv/bin/python experiments/check_dynamic.py --live evidence/validation/v1-live-issuers
)
```

This runs the same validated dashboard service for directory search,
discovery, annual ingestion and duplicate detection. It closes the client,
drops the process identity and reopens the database for verification.
The live check uses the scripted analyst by default. Add `--apple` for local
inference or repeat with `--db evidence/validation/v1-live-issuers/financial.duckdb --apple`.
Errors leave the captures available for diagnosis. Only a successful fresh
run produces `acceptance.json`. Use a new destination if the saved run already exists.

## Live acceptance results

On 2026-12-17 the live run started empty. Five distinct SEC responses supplied
the directory and companyfacts and submissions for NVDA and NKE. The service
selected FY2024–25 for both issuers and reused each repeated selection. After
reopening offline, the verifier matched 26 statement inputs and eight
percentages, checked four margin graphs and replayed 30 claims. The scripted
analyst and Apple on-device model each returned four verified revenue
citations. Both tool and answer replays passed.
The two standalone liabilities totals for Nike remained unavailable.

A separate loopback HTTP test added [Coca-Cola FY2024](https://www.sec.gov/Archives/edgar/data/21344/000002134425000011/ko-20241231.htm).
It matched $47,061 million in net operating revenues and $10,631 million in
net income attributable to shareowners. A second load reused the bundle.
[Costco FY2024](https://www.sec.gov/Archives/edgar/data/909832/000090983224000049/cost-20240901.htm)
reported $254,453 million total revenue. The same accession and annual period
had both `Revenues` and `RevenueFromContractWithCustomerExcludingAssessedTax`
with this value. The [existing selection policy](../docs/milestone-1.md)
rejects distinct eligible concepts even with equal values. No Costco claim
or bundle was added.

For all five ingested filings, the revenue cell appeared exactly at each
respective filing and capture boundary and was absent one microsecond earlier.
At the August 2025 cutoff, the three-company panel reproduced 37 claims.
The four gap records cover three unsupported liabilities totals and one
unselected issuer-year, KO FY2025. The original 2026 retrieval timestamps
remain intact. The August cutoff uses filing availability.

Replay the isolated local artifacts without a live identity.

```sh
D=evidence/validation/v1-live-issuers
.venv/bin/fee verify-export "$D/panel.json" --db "$D/financial.duckdb"
.venv/bin/fee replay-trajectory "$D/apple-comparison.jsonl" --db "$D/financial.duckdb"
```

The saved Apple trajectory compares FY2024 net income for NVDA, NKE and KO.
Both tools and answer replayed. The initial `acceptance.json` covers only
the two-issuer scripted run. The original native failure remains unexplained.

## Live Chrome acceptance

**Passed 2026-12-17.** This run used a separate empty database with no
companies, bundles, snapshots, cache or prior runs. In Chrome, the initial
screen showed zero companies and zero bundles. Searching for CIK `1045810`,
then for Nike, triggered real SEC retrieval through the normal dashboard.
The workspace grew to three and then six bundles for FY2024–26.

Chrome showed the NVIDIA margin, its net income and revenue operands,
the unrounded ratio and five passing checks. For Nike FY2024, the viewer
showed accession `0000320187-24-000044`, the companyfacts USD row at index
77, its hash and the $51,362 million amount. The balance sheet check was
unavailable for Nike in each year because no supported standalone total
liabilities was present. The engine did not infer a total.

The first four filings matched the FY2024–25 table above. The additional
figures below are in USD millions, except percentages.

| Original statement | Sales | Prior sales | Earnings | Assets | Liabilities | Equity | Operating cash | Margin | Growth |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [NVIDIA FY2026](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm) | 215,938 | 130,497 | 120,067 | 206,803 | 49,510 | 157,293 | 102,718 | 55.60% | 65.47% |
| [Nike FY2026](https://www.sec.gov/Archives/edgar/data/320187/000032018726000088/nke-20260531.htm) | 46,398 | 46,309 | 3,108 | 38,410 | — | 14,865 | 2,868 | 6.70% | 0.19% |

The browser used `scripted-v2` for “Compare NVIDIA and Nike revenue in
FY2024, FY2025 and FY2026.” All six citations matched their filing and amount.
Both replay checks passed in Chrome and again after restart. The earlier
Apple model failure and later on-device results remain separate observations.
None establishes generalization.

In Time Machine, Nike FY2025 first appeared on the filing basis at
2025-07-18 04:00:00 UTC. It was absent one second earlier. All three Nike
years appeared on the captured basis at 2026-12-17 02:58:22.186573 UTC.
Across six filings, the offline check verified all twelve boundaries at
the exact instant and one microsecond earlier. Earlier filing-based values
use later captures and cannot reconstruct a vintage of the SEC API.

After stopping the server, a fresh process without an SEC identity blocked
network connections and DNS resolution. All six repeat selections returned
`cached` with unchanged bundle IDs and zero new facts. Five distinct response
hashes and retrieval times matched the database. The 46 files under `cache/`,
`runs/` and `questions/` retained their hashes. The full check matched 39
statement inputs, 12 percentages and six margin graphs. The exported panel
replayed 45 claims with three explicit gaps. The canonical SHA-256 was
`f059fc3be7248f72b1ab405e17fbfa466473c011a04dd777514fa527ff350fdd`.

Replay the saved browser question or open this workspace locally without
a contact identity. The files are under the ignored validation directory.

```sh
D=evidence/validation/v1-live-browser
.venv/bin/fee replay-trajectory "$D/questions/746de2fb693f4623ae8a6bea9c31694f.jsonl" --db "$D/financial.duckdb"
.venv/bin/fee dashboard --db "$D/financial.duckdb" --root "$D" --port 8795
```

The follow-up regression run passed 196 Python tests for SEC transport,
history, company coverage, dashboard and proofs, nine UI tests, JS syntax
checks and Ruff. No production or test code changed after the full 470-test run.
