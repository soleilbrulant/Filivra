# Progress

## 1.0.0 · 22 December 2026

Approved for bounded offline research with human scope review. All 38 RC3 runtime files matched the final freeze before versioning. Only the package version changes in the runtime. Retain prior evaluation records as historical results.

## RC3 final local gate (historical)

Installed regression passed 707 with two historical private-trace skips. Frontend passed 13/13.
Directory, financial, corruption, history and transfer gates passed on the replacement freeze.
See [acceptance](docs/rc3-acceptance.md) and [independent review](experiments/review-rc3.md).
This candidate remains for human scope review. Do not merge or tag automatically.

## RC3 replacement freeze · 22 December 2026

The first freeze is superseded. Independent review identified an unscored
ambiguous sales-between-issuers request. Require comparison semantics before
consuming a bridge and reserve fiscal range markers for periods. The first
full run also found an invalid timing equality in a new test. Validate latency
independently of deterministic fields. Five targeted checks then passed.
Final runtime pin `3d072269c80c33208859255805c35201651ad7cca174f26e7f3e558d09f991ac`.
A fresh [review](experiments/review-rc3.md) accepted four of five positives
and withheld all five negatives. No further language tuning. Three RC1 and
four RC2 controls matched their original records with historical scope labels.

## RC3 runtime freeze

14 corrective tests passed after the paired-operand check. Both mixed-coverage insertion orders rejected conflicts.
38 runtime files frozen at `b3e0f2814e730466d2b58d124a9d3c36fdfc43829605869ea44deadc195aedf5`
before the separate review. Preserve the earlier 76 cases without rescoring.

## RC3 integration

Started at 072adc9. Retained four RC2 controls including both incorrect answers for historical replay.
The first analyst, provider, portable, corrective, cache and training regression subset passed 213 tests.
No live data acquisition, training or model reruns. Storage checks use temporary fixture databases.

## RC2 integration gate

702 Python tests passed with two private-trace skips after limiting pytest's
temporary directory retention. Chrome passed at 390 and 1440 pixels.
See [candidate validation](docs/corrective-acceptance.md) and the
[transfer checks](docs/publication.md). Keep the candidate unmerged pending review.

## RC2 validation · 22 December 2026

The 38-file freeze matched `f1cf36cc61404a529a1dadad7898f08aaab1f332ce70234eed9ade14318ae318`.
The independent [trial](experiments/corrective-v1/results.json) ran once.
39 verified answers, one incorrect refusal and no incorrect acceptance in 76 cases.
Only 25/36 failure reasons matched. No subsequent runtime changes.
Ten published examples replayed offline. Three local RC1 mistakes replayed
exactly and revalidated with `legacy_recorded_scope_only`. All 13 UI tests passed.

## 2026-12-22 IST · Corrective integration

The three reported questions now produce a USD 145,913,000,000 difference, exactly the
two specified issuer-year observations, and a refusal to assume a net loss. The initial
12 corrective tests and the 73-test cache, clock and ticker gate passed. The first Chrome
run at 1440 px exercised the real workbench, both comparisons, filings, refusal, export,
reproduction and revalidation. A 154-test integration pass exposed over-broad growth
interval rejection and a new rerun test that invoked the parser before checking reserved
words. Both were repaired and the 12 targeted checks passed. The next focused run passed 50 tests.

Independent pre-freeze probes found US geographic restrictions, growth intervals, dollar
requests for percentage measures, punctuation, and corrupt normalized rows that could
hide conflicts. The branch now checks these cases. All three locally retained examples
of the original rc1 mistakes reproduced under their recorded policy. Scoring followed the runtime freeze. No model training, SEC retrieval, stable tag or merge.

## Corrective branch · 2026-12-21

Recovered the branch based on the public 147-file tree. The independent evaluator froze 76 cases before implementation
(`95aeae2ee9bc84c061d271f69f9d634f9c47af3afcb30f9eedab761f8a4df751`).
The initial targeted portable, provider, analyst, composition and history gate passed 252 tests.
The first directory pass covered 10,338 symbols and 7,953 CIKs. A local Apple revenue-only capture
recovered all eight FY2024 metrics with network access blocked. These are preliminary checks.
The comparison graph, integration and independent acceptance remain open. No stable tag.

## Current release candidate · 1.0.0rc1 · 2026-12-19 IST

[Consolidated local acceptance](docs/release-acceptance.md) ·
[Independent reviewer instructions](REVIEW.md) · [Release verification](docs/publication.md)

The release gate passed locally. The public reviewer kit contains ten
portable executions. The two additional native records in the earlier
private review remain excluded. The owner confirmed MIT attribution to
Shashwat Verma. Independent cross-machine confirmation remains open.
The chronology below preserves the original milestones and negative results.

## Historical release · 0.1.0 · 2026-12-16 IST

The single-user annual US-GAAP release passed local software acceptance.
Start with the [technical handover](docs/technical-handover.md), [measured
experiments](experiments/workbench.md) and [work queue](TASKS.md). The log
below preserves earlier intermediate results. The final checkpoint records
the release package, validation and external limits. The tiny transformer
checkpoints still score 0/5 on the held-out issuer.

## Baseline inspected — 2026-12-13

- Repository initially contains SECClient, its exports, 119 offline tests,
  pyproject.toml and .gitignore; all are initially untracked.
- Read existing source and tests. Baseline: **119 passed**, no live test included.
- SECClient provides HTTP, rate limiting, retry handling, strict JSON validation,
  URL restrictions, response-size bounds, retrieval time and SHA-256 hashing.
- No persistent project documentation or application pipeline existed.
- No SEC_USER_AGENT environment variable is configured. Requested a real identity
  for the live run; implementation and mocked tests can proceed independently.

## Implemented and validated — 2026-12-13

- Reused SECClient without modifying its source, exports or existing tests.
- Added ticker resolution, CIK consistency checks, companyfacts extraction, recent
  and historical submissions lookup, original 10-K selection, exact period/currency
  matching and explicit ambiguity/missing-data failures.
- Added all six requested financial facts, deterministic Decimal net profit margin
  and revenue growth. Growth uses the same filing's adjacent comparative year.
- Added original API response-byte snapshots, source metadata, SHA-256 hashes,
  JSON pointers, saved queries/results, and offline replay with integrity checks.
- Added conservative daily availability. Preserve raw SEC acceptance timestamps;
  do not assume inconsistent `Z` suffixes prove an intraday UTC instant.
- Added and installed `fee analyze` and `fee replay`, plus the module entry point.
- Added README, project conventions, architecture/selection documentation, study
  notes, future research roadmap and a reproducible acceptance experiment.

## Actual validation results

| Check | Result |
| --- | --- |
| Original SECClient baseline | 119 passed |
| Complete offline suite | **169 passed** (119 original + 50 added), 0.59 seconds |
| Ruff | All checks passed |
| Editable installation | Succeeded after approved network access for build dependency |
| Installed `fee --help` | Succeeded |
| Dependency consistency (`pip check`) | No broken requirements |
| Offline Apple acceptance experiment | 13 checks passed, explicitly labeled `synthetic_mock` |
| Installed `fee replay` on captured synthetic bundle | Recomputed result matched saved result |
| Original filing and index web review | Completed; reference amounts, fiscal end, accession and filing date agree |
| Production CLI live SEC retrieval | **Passed**, three real SEC responses captured |
| Live Apple acceptance experiment | **25 checks passed**, explicitly labeled `live_sec` |
| Offline replay of live bundle | Exit 0; stdout byte-for-byte identical to live analysis stdout |
| Negative cutoff on live snapshots | Rejected 2024-09-28T23:59:59Z with the expected missing-available-facts error |
| Modified financial evidence replay | Exit 1 with SHA-256 mismatch; original snapshots unchanged |

The initial live attempt was blocked by missing SEC_USER_AGENT. A real user-provided
identity has now been supplied and used only in the live subprocess environment.
The first identified attempt failed DNS resolution inside the sandbox; the required
network escalation succeeded. No rate limits or SECClient safeguards were changed.
No contact identity is written into source, documentation, result or evidence metadata.
A separate early web-tool attempt to open companyfacts/submissions was inaccessible;
it is not counted as a production integration test.

The full offline suite is independent of network access. The synthetic fixture
uses Apple's acceptance values and a synthetic acceptance timestamp; it is not
an archived live SEC response. Tests with altered financial inputs verify that
the implementation does not return hardcoded Apple results.

Actual synthetic-run outputs:

| Metric | Value |
| --- | ---: |
| Revenue | USD 391,035,000,000 |
| Net income | USD 93,736,000,000 |
| Total assets | USD 364,980,000,000 |
| Total liabilities | USD 308,030,000,000 |
| Shareholders' equity | USD 56,950,000,000 |
| Operating cash flow | USD 118,254,000,000 |
| Net profit margin | 23.97125576994386691728361911337860% (23.97% displayed) |
| Revenue growth | 2.021994077514121345734897008753278% (2.02% displayed) |

Fiscal period: 2023-10-01 to 2024-09-28. Reference accession:
`0000320193-24-000123`, filed 2024-11-01. See
`experiments/apple-fy2024-offline.json` for the saved experiment summary. The local
replay bundle is in
`evidence/offline-acceptance-20261213/test_apple_acceptance_all_metr0/run-0/` (gitignored).

One artifact-generation command initially failed because its pytest base directory
had no parent; creating `evidence/` and rerunning succeeded. The initial no-build-
isolation install found setuptools missing; normal installation with approved
network access succeeded. Neither issue required a production code workaround.

## Live acceptance completed — 2026-12-13

Milestone 1's Apple acceptance is complete. No next-milestone work has started.
All eight live metrics match the numeric outputs in the table above. Amounts were
cross-checked against the original filing's statements on pages 29, 31 and 33;
margin and growth were calculated from those inputs, rather than treated as
separately reported filing line items.

Live bundle: `evidence/apple-fy2024-live-network/`. Summary:
`experiments/apple-fy2024-live.json`. Exact stdout/stderr artifacts:
`experiments/apple-fy2024-live/`. The failed sandbox run's empty manifest remains
in `evidence/apple-fy2024-live/` and is not a successful evidence bundle.

Captured sources, in request order:

| URL | Retrieved at (UTC) | SHA-256 |
| --- | --- | --- |
| https://www.sec.gov/files/company_tickers.json | 2026-12-13T00:34:05.654928+00:00 | 9686b6800610bd6b4543eddc010a08b78dba37ee2ea87d6533e5ab3091e3f186 |
| https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json | 2026-12-13T00:34:07.727782+00:00 | f085735b4d08fb116ade18d24247ffabe11df8eb52eae6556b165831f15ef1ad |
| https://data.sec.gov/submissions/CIK0000320193.json | 2026-12-13T00:34:09.037208+00:00 | 303b9b9a5b32474c109f1760e5035185f7aee83f526b597d6ef276b89eed535a |

Verified current duration: 2023-10-01 through 2024-09-28 (364 days); balance sheet
instant: 2024-09-28; comparative revenue: 2022-09-25 through 2023-09-30 (371 days).
All selected amounts are USD with accession `0000320193-24-000123`, filed
2024-11-01. Raw live acceptance field: `2024-11-01T10:01:36.000Z`.
Conservative availability: `2024-11-02T04:00:00+00:00`; query cutoff:
`2024-11-03T00:00:00+00:00`. The filing index displays 06:01:36 New York time;
this captured API timestamp is consistent with that display. No generic intraday
guarantee has been added.

The negative test executes the same analysis API against captured live bytes with
the earlier cutoff, without additional network requests. The tamper test changes
one revenue number in a temporary copy, keeps the original manifest hash, and runs
the CLI replay. The temporary copy is removed afterward. Original raw hashes are
rechecked. The experiment now also verifies concepts, currencies, every fact's
period/accession, identity/filing pointers and original evidence preservation.

## Limitations

- Original annual 10-K, explicit US-GAAP concepts, 350–380 day durations only.
- Current ticker resolution and present API snapshots are not historical vintages.
- Availability is conservative daily, not independently verified intraday timing.
- No amendment/restatement selection, custom concepts, IFRS, quarterly/TTM or FX conversion.
- Original API bytes are saved; the CLI does not fetch/parse the original filing HTML.
- Hash/replay checks establish local consistency, not authenticated publication.
- All requested facts must be present; unsupported issuers fail explicitly.
- Dependencies have version ranges, not a complete reproducible lockfile.
- No frontend, LLM, execution harness, database, training or factor backtesting yet.

## Files added or modified

Added: `AGENTS.md`, `PROGRESS.md`, `README.md`, `docs/milestone-1.md`,
`docs/research-roadmap.md`, `study-notes/01-financial-evidence.md`,
`experiments/README.md`, `experiments/apple_fy2024.py`,
`experiments/apple-fy2024-offline.json`, `src/financial_evidence_engine/analysis.py`,
`src/financial_evidence_engine/evidence.py`, `src/financial_evidence_engine/cli.py`,
`src/financial_evidence_engine/__main__.py`, `tests/test_analysis.py`.
Modified: `pyproject.toml` (CLI entry point), `.gitignore` (runtime evidence bundles).
No commits or pushes. Existing files were already untracked at the start, so Git's
untracked status alone does not distinguish pre-existing files from this work.

Live-verification follow-up modified `experiments/apple_fy2024.py`,
`tests/test_analysis.py`, `PROGRESS.md`, `README.md`, `experiments/README.md`,
`docs/milestone-1.md` and `study-notes/01-financial-evidence.md`. Added the live
experiment report and exact output files under `experiments/apple-fy2024-live/`.
Production code, SECClient and its original tests remain unchanged in this follow-up.

## Next milestones

After this slice is validated: storage/normalization; historical identity and
point-in-time queries; deterministic verification; LLM tools; execution harness;
trajectory logging/evaluation; benchmarks; SFT and RLVR/GRPO/DAPO; factor research.
These are research directions, not implemented capabilities.

## Milestone 2 work in progress — 2026-12-13

- Added DuckDB 1.5.6 as the sole new runtime dependency, schema version 1, bundle
  ingestion, persistent query/compare/verify commands, and a live ticker ingest
  path that reuses SECClient and the Milestone 1 analyzer.
- Preserved the Apple Milestone 1 bundle; ingested it offline into
  `evidence/fee.duckdb` (7 normalized facts). Reingesting returned `duplicate`
  with zero added facts. A second database at `evidence/fee-rebuilt.duckdb` was
  rebuilt from the same bundle and returned the same Apple margin.
- Apple database query returned USD 391,035,000,000 revenue,
  USD 93,736,000,000 net income and 23.97125576994386691728361911337860%
  net profit margin. The original accession and 2023-10-01 to 2024-09-28
  duration were retained. `fee verify` returned `pass` for assets = liabilities
  + stockholders' equity (USD 364,980,000,000 both sides), evidence integrity,
  availability, units/periods and analyzer agreement.
- An offline query at 2024-09-28T23:59:59Z returned the explicit
  `No available evidence for ticker/fiscal year/accession/cutoff` error.
- Targeted offline tests cover duplicate ingestion, rollback after a write
  failure, conflicting snapshot values, incompatible currencies, unavailable
  evidence, raw hash tampering, normalized-value tampering, separate-process
  persistence and rebuilding, separate company fiscal periods, amendment
  exclusion, and inapplicable verification. Full suite: **181 passed**; Ruff passes.
- A real SEC identity is not stored in the environment. The user explicitly
  authorized reuse for this project. It was supplied only to temporary live
  retrieval processes and is absent from source, docs and evidence metadata.
- Added `store.py`, `tests/test_store.py`, `docs/milestone-2.md`, and
  `study-notes/02-persistent-evidence.md`. Updated CLI, dependency metadata,
  ignore rules, README and AGENTS.md. No commits or pushes.

## Milestone 2 live acceptance completed — 2026-12-13

- Live `fee ingest` captured Microsoft and Alphabet FY2024 using the approved SEC
  identity. Each added 7 normalized facts and 3 hashed SEC responses. Reingest
  returned `duplicate`, zero facts for both. Apple came from the preserved live
  Milestone 1 bundle. Three-company DuckDB row count: 3 bundles, 21 selected facts.
- Independent web review of each original 10-K and filing index confirmed all
  six statement amounts, fiscal dates, forms, primary documents and accessions.
  All eight metrics per company were then checked by the reproducible offline
  `experiments/milestone2_acceptance.py` (see `experiments/milestone-2-live.json`).
- `fee compare` returned distinct FY2024 periods: Apple 2024-09-28, Microsoft
  2024-06-30, Alphabet 2024-12-31. Their margins were 23.97%, 35.96% and 28.60%.
  Queries ran in separate CLI processes with no SEC identity or network use.
- `fee verify` passed all five checks for each company, including assets =
  liabilities + stockholders' equity. Every available original filing was rejected
  at a 2024-01-01 cutoff. A copied Microsoft snapshot with altered bytes failed
  hash validation. Rebuilding a fresh DuckDB database from all three preserved
  bundles reproduced every metric and the full comparison.
- Full offline regression suite: **181 passed**; Ruff: all checks passed; dependency
  check: no broken requirements. Milestone 1 behavior remains covered by its
  original 169 tests. No Milestone 3 work, commits or pushes.

## Milestones 3 and 4 offline checkpoint — 2026-12-13

- Implemented a provider-agnostic `Model` protocol, structured tool calls/results,
  trusted `module:factory` adapter loading, and a deterministic scripted model.
  No provider credentials or paid inference calls are used.
- Added the five requested financial tools on the read-only DuckDB layer,
  strict argument checks, a bounded execution loop, structured errors, claim
  checks, evidence citations, JSONL trajectory collection and tool replay.
- Scripted live-evidence demonstrations: Apple FY2024 margin `23.97%`; revenues
  Apple `391035000000`, Microsoft `245122000000`, Alphabet `350018000000` USD;
  highest FY2024 margin Microsoft `35.96%`. A pre-filing cutoff and an unavailable
  FY2010 request abstained with no numerical answer.
- The five-case offline dataset passed seven separate checks per case; trajectory
  replay passed. Adversarial unit tests reject invalid arguments, unsupported
  numbers, duplicate calls and modified trace results.
- Current suite: **190 passed**; Ruff passes. Exact demos are in gitignored
  `evidence/m3-*.json`; the inspectable evaluation report is
  `experiments/analyst-evaluation.json`. Milestones 1–2 remain regression covered.
- Added `analyst.py`, `tests/test_analyst.py`, `experiments/analyst-cases.json`,
  `experiments/evaluate_analyst.py`, `docs/milestones-3-4.md`, and
  `study-notes/03-agent-grounding.md`. Updated CLI, README, AGENTS, experiments
  README and this checkpoint. No commits or pushes.

### Next unfinished work

Real LLM adapter and evaluation are unimplemented. A future session can add an
explicitly configured provider adapter and held-out evaluation after reviewing
cost/credentials. The scripted parser and claim checker are deliberately narrow;
they do not establish general financial reasoning or prove arbitrary prose.
No SFT, RL, GPU training or frontend work has begun.

## Platform work started — 2026-12-15

Reproduced the existing baseline with 190 passing offline tests, clean Ruff and
pip check. The Git tree started with no commits and all project files untracked.
Found three original FY2024 live capture directories and the populated DuckDB file.
No new SEC contact or installed Ollama model is available in the current environment.
The scripted harness accepts model cutoffs independently of the run and the database
does not recheck filing metadata against the bundle. Addressing these before training.
See [TASKS.md](TASKS.md) for the current queue.

### Evidence and history

Added source-to-row comparison for the entire observation, strict raw paths, origin
and timestamp checks, and detection of tampered availability, result hashes,
identity, normalized facts and pointers. Added read-only panels, optional retrieval
cutoff, and offline annual reselection into independent bundles. The 78 financial
tests passed. Running `experiments/build_panel.py` against the three preserved SEC
captures produced 9 verified 10-Ks, 63 selected facts and 72 measurements for
FY2023–25 in `evidence/research.duckdb`. All balance sheets reconciled. The last
retrieval was 2026-12-13T00:54:19.880851+00:00. This was offline validation.

### Structured inference and harness

Implemented a shared structured plan, on-device Apple adapter, native Ollama and
schema-capable local or HTTPS chat adapters. The model emits an operation,
metric, companies and years. The host fixes the cutoff, checks typed calls and
builds figures, rankings and citations. Added timeout workers, retry and token
limits, duplicate normalization, redaction, and v2 replay of decisions, tools,
citations and answers. All 51 targeted analyst/provider tests passed. A cross-year
MSFT/GOOGL revenue query and v2 replay passed against the research database.
Legacy trajectories remain eligible only for tool checks.

The Mac has no Ollama weights in its standard directory. Its Apple on-device
model reported available. The sandbox denied model service access, then the
approved `evidence/bin/fee-apple --check` produced an actual AAPL FY2024 margin
plan. This first check used the adapter's short smoke schema. HTTP transports
were exercised offline with mocks. Full inference evaluation is recorded separately.

### Workbench and genuine model evaluation

Added annual-v1 (24 cases), history-v1 (6), accession/period/amount anchors,
independent reference percentages, per-case evidence and temporal checks, trace
replay, configurable bounded rewards and comparable experiment directories.
All 26 evaluation tests passed, including resealed false evidence, disguised
look-ahead, changed answers and malformed reward settings. Tested `compare-runs`.
The on-device Apple adapter ran the full public question sets with explicit
local model permission. Annual 22/24 and history 6/6 verified. Two answerable
questions caused abstention. All traces replayed. HTTP providers remain mock-only
validation. See [workbench run notes](experiments/workbench.md).

### Post-training

Implemented replay-filtered SFT exports with issuer, question, accession and
fact-source split checks. The on-device annual run exported 10 train, 4 dev and
5 test examples. Four challenges and one unverified training case were excluded.
Built a real one-step financial environment, CPU action policy, masked transformer
integration and shared clipped GRPO, Dr. GRPO and DAPO objectives. All 30 targeted
optimization and training tests passed, including numerical gradients, leakage
checks, deterministic checkpoint reload and actual weight updates.

Local CPU SFT, 15 steps on 10 examples, reduced token loss from 1.714627 to
0.597050. Matched four-step group runs each changed the checkpoint. The SFT
policy passed 3/5 issuer-held-out annual cases. These small runs establish
execution only. The optional transformer command parses and has a help page.
PyTorch, Transformers and suitable local weights are absent in this environment.
No large dependencies or model weights were downloaded. See experiments/workbench.md.

### Factor research

Added nine Decimal factors, raw input references, explicit average balance
conventions, missingness, favorable-sign population z-scores, competition
ranks, complete-case combinations and a dated formation schedule with optional
observed-only filtering. Ten targeted tests passed. Ran a three-company FY2024
cross section against preserved FY2023 and FY2024 evidence. This is a static user-selected universe. No prices, returns
or performance were generated. See [factor definitions](docs/factors.md).

### Local dashboard and browser acceptance

Implemented the loopback workbench with a strict JSON surface, static allowlist,
same-origin checks, issuer search, offline reselection and explicit live capture.
In Chrome, verified FY2023–25 charts and totals, the exact Apple margin drawer,
its underlying row, hash and original 10-K link, different company dates, factor
scores, weight controls, filing checks, search, the Microsoft overview, scripted
question and both replay signals. Ran the annual benchmark through the app and
observed 24/24 scripted passes. Comparing the Apple run showed the two recorded
misses and an 8.33 percentage point difference. Checked responsive rendering at
300% and compact navigation at 400% zoom, then restored 100%. Fixed the comparison
picker to offer matching runs and retained drafted questions across model changes.
25 HTTP integration tests passed including mocked SEC ingestion and hostile input.

### Release review and transformer validation, 2026-12-15

Hardened the cutoff and currency checks for prose questions, answer and replay
scope, redaction, provider configuration, CLI exit codes, duplicate submissions,
bundle replay and issuer identity across periods. Two hundred targeted tests
passed. Reran the three earlier acceptance programs on the saved SEC bytes.
All nine observations reingested as duplicates, all 72 panel values reproduced
and 30 Apple decisions replayed. Seven legacy traces still support tool checks
only. Artifacts are in `evidence/validation/release-1`.

Found the optional ML stack in a separate Python 3.13.2 interpreter. The base
3.12 virtual environment remains lightweight. Installed only DuckDB 1.5.6 and
HTTPX 0.29.0 under the repository's ignored validation directory for 3.13.
PyTorch 2.14.0, Transformers 5.18.0 and safetensors 0.8.0 were already installed.
Created a 130,368 parameter random CPU fixture from the training partition with
`experiments/make_tiny_model.py`. The saved SFT run finished 100 optimizer
updates and changed the weight hash. First and last sampled training losses
were 6.238535 and 0.287508 on different examples. This validates execution only.
No pretrained weights were downloaded. Resumed from this checkpoint to run
the three clipped group objectives, packaging checks and final regression.

### Completed CPU transformer and independent financial checks

The first transformer group trial after 100 SFT steps returned only invalid
rewards for the GRPO and Dr. GRPO groups. Both correctly made zero updates.
DAPO resampled and found one mixed group. Continued training from those SFT
weights for 200 more steps on the same ten training examples. From this shared
checkpoint, four groups of eight produced eight optimizer updates per method
and three distinct weight hashes. Reloaded each model for evaluation.
The SFT and three group checkpoints all verified **0/5 held-out test cases**.
Each made three out-of-scope decisions and produced two invalid plans. All five
token counts were captured per model after adding safe generation failure
labels. No model text from invalid outputs was stored. See
[the experiment log](experiments/workbench.md).

Checked 63 published USD figures against the benchmark anchors across the
[nine original annual filings](experiments/reference-review.md). All matched.
The source captures remain present-day observations. Corrected an ordering
issue reproduced by rebuilding two identical-value observations in reverse.
Citations now use the earliest complete capture time followed by manifest digest.
44 storage, history and factor tests passed. Added exact dashboard ordering,
half-even display and second-level timestamps. Three Node display checks and
27 dashboard tests passed. A trained policy can be pinned at server startup.
The integrated policy-to-dashboard test verified inference, replay, benchmark
execution and rejection of a browser-supplied checkpoint path.

### Release integration and scope review, 2026-12-15

Replayed the saved Apple on-device annual and history runs (22/24 and 6/6
verified), the one-case loopback transformer run and the seven legacy tool
traces. Both passes of the offline platform acceptance program succeeded,
including an isolated import from a locally built wheel. The program now
records its observed cutoff at execution, checks for nine source bundles and
three ranked issuers, and requires all three seeded group runs to change the
shared starting policy. The initial release pass had 390 Python and three JS
tests passing, plus Ruff and pip check.

In Chrome, selected the pinned CPU policy, asked for Apple's FY2024 margin,
inspected the 23.97% result with accession 0000320193-24-000123 and replayed its
tool. Restored the scripted baseline. During final review, reproduced a request
that could silently omit an unrecognized company. Tightened the request parser
around issuer names, partial years, qualifiers and comparison scope. Extended
credential redaction and added tests for valid names, explicit symbols and
rejected requests. All 206 targeted tests passed. Restarted the loopback service
and verified the original browser question's tool and answer replay, the new
abstention, 72 measurements, observed-only exclusion, source rows, factor ranks,
run comparison and origin rejection via HTTP. Final packaging and regression
are recorded below after the parser changes.

### Training investigation, 2026-12-15

Compared the trainer with native PyTorch on 130,368 parameters using
`experiments/check_gradients.py` and the existing 300-step checkpoint.
The prompt-masked SFT gradient differed by at most 1.3411e-7. GRPO, Dr. GRPO
and DAPO gradients matched exactly on the 21- and 36-token control, including
clipping and nonzero KL. The ten verified training examples have nine AAPL
actions and one abstention. None of the five GOOGL test cases called a tool.
The next diagnostic keeps the frozen tasks, verification criteria and original
reports intact. Any added capacity or data checks use train and dev only.

The first transfer diagnosis reproduced the five original SFT failures under
the unchanged verifier. Three parsed plans reused the training ticker, two
also missed the metric. Two more completions failed the schema. The correct
actions passed all five checks. The model got 9/10 training cases and 0/4
development cases. Predeclared capacity control for this diagnosis only:
increase hidden width from 48 to 96, hold the tokenizer, training IDs, seeds,
300-step schedule, context, precision and learning rates fixed, and examine
training and development only. Run once on CPU. The five held-out examples
remain diagnostic replays of the four original checkpoints only. No model
selection or changes to scoring.

### Transfer controls, attribution and financial checks, 2026-12-15

Reproduced the original evaluation signals, per-case usage, rewards and
terminations across all four checkpoints in `evidence/validation/transfer-2`.
The SFT, GRPO, Dr. GRPO and DAPO models each verified 9/10 training examples,
0/4 development cases and 0/5 test cases. All five known-correct test actions
verified. The longest target was 37 of 48 allowed tokens. The 96-wide control
had 371,328 parameters and used a byte-identical tokenizer. Its 8/10 training
and 1/4 development results include one correct host refusal on development,
with zero exact development plans. No test cases were run on this control.

The earlier trainer hash differed after generation-error accounting changed.
Repeated the 48-wide control with current code, matched training IDs and steps
with the wider control and reproduced the original weight hashes and every
loss for both SFT stages. Repeated all three eight-update group runs, matching
all three weight hashes and histories. Artifacts in
`evidence/validation/width-control`. The default and optional training math
checks passed.

New records distinguish provider abstention from host intervention without
changing any benchmark case, score or reward. The dashboard and reports
surface the distinction. Strict `export-sft --exclude-guarded` drops host
refusals and unknown origins. The Apple on-device rerun verified 22/24 annual
cases, including three correct host refusals out of five, and 6/6 history
cases. Both the new and previous saved Apple runs replayed successfully.

A permutation check on the real panel reproduced four numeric outputs for
the same screen. Stabilized decimal accumulation and added working precision
for normalization. Twelve input orderings now agree. A previously reproducible
nonzero z-score for identical observations is fixed. Factors show the full
capture time and policy-specific eligibility. Sparse panels reject incompatible
currencies and formation schedules reject issuer changes under a single symbol.
The harness rechecks fact concepts, periods, source locations, availability and
the calculation against each tool's operands. The targeted suites passed 76
storage, factor and dashboard checks and 187 agent, evaluation and training checks.

### Local transformer and workbench integration, 2026-12-15

Moved the CPU checkpoint adapter into the package. Direct CLI and server-pinned
workbench inference use the same offline weights, tokenizer and action bound.
The optional stack loaded the 300-step SFT checkpoint. The core environment
reported the missing extra cleanly. The CLI and loopback API answered the
in-training Apple margin question at 23.97% and replayed it. The dashboard
read 72 measurements, rejected a path override and a foreign origin, and saved
a four-case development report. All four outcomes matched the trainer, with
zero verified. The direct CLI again verified zero of five test cases.

Rechecked the loopback chat adapter with the real tiny model, 294 input and
28 completion tokens. All nine signals passed on the one training prompt.
A fresh eight-update DAPO run matched the original weights and history.
Gradient checks against PyTorch passed. The stricter Apple export kept
9 train, 3 dev and 4 test rows. Saved runs now bind the checkpoint, decoding
limit and runtime versions for the local transformer. Exports recheck the
original case, anchor and source fingerprints. The UI labels the time basis
of saved questions and avoids reusing answers across cutoff changes.
Targeted validation passed 94 Python and four JavaScript checks. See
`evidence/validation/direct-transformer` for local artifacts.

### Release integration and browser validation, 2026-12-16 IST

An overlapping CLI and dashboard package check exposed an unnecessary database
write lock during dashboard startup. Existing databases now open read-only.
All engine connections validate the schema and disable DuckDB external access.
A fresh installed wheel passed both workflows with an additional reader open.
The main research database still has nine observations, 63 facts and 72 metrics.

Chrome exposed a missing variable in the time-policy warning and a missing
experiment ID on case replay. Fixed both. Confirmed an answer from the pinned
transformer, an older-answer warning, correct one-case labels, every verification
signal, replay of the saved HTTP model case and the two filing operands.
The held-out transformer run still showed 0/5 and the failed growth plan.
The actual HTTP acceptance preserved `failed_run` on a failed case replay.

In a separate workspace under `evidence/validation/ui-release`, Chrome selected
MSFT via immediate Enter, ingested FY2023 from stored SEC responses and showed
four bundles. Confirmed two unavailable FY2023 peers, separate FY2024 year ends,
Microsoft ROA and both original filing links. The December 2025 cutoff hid
FY2024 with observation filtering and passed all five filing checks without it.
The two-year analyst answer showed both accessions and passed tool and answer
replay. Ran and compared the four dev cases in the UI. Scripted verified 4/4,
the small classifier 2/4 including one host refusal. The form had reset to all
cases between runs. Fixed tab-local selection retention and added a sixth UI
test.

### Release checkpoint · 0.1.0 · 2026-12-16 IST

Chrome retained `history-v1`, dev and a 0.125 call cost across a provider
change. Switched to `annual-v1`, ran Apple dev and verified that the form
retained those settings after completion. In the isolated workspace, run
`04bc29bfd06d4dffba0e26ffa9e009de` verified 4/4 with one host refusal.
The three one-call cases earned 0.875 each. Mean reward was 0.90625.
Replay passed for the unavailable `m-early` case. The separate scripted
and classifier comparison used cost zero. Stopped the isolated server.
Left the combined dashboard at `http://127.0.0.1:8765/` with the nine-bundle
research panel. Restart commands are in the handover.

Final software checks after the last UI fix passed. Python 3.12.5 ran
441 tests in 15.44 seconds. Node 24.3 checked three JavaScript modules and
passed six frontend tests. Ruff lint and formatting passed across 50 Python
files. Both the core and Python 3.13.2 ML environments passed `pip check`.
A scoped scan of 62 run, trace, export and log files found no common
credential or email patterns. Keep the artifacts private.

Distribution artifacts below are relative to `evidence/validation/release-1/`.

- `release-0.1.0/financial_evidence_engine-0.1.0-py3-none-any.whl` is 115,321
  bytes. SHA-256 is `400734a3ecab41c457dfb1a0cfccfb17e1077847eb879451bcc160bf634afb29`.
  Built from staged package sources and installed offline into an isolated
  target using existing dependencies. The entry point worked. All 23 Python
  modules, three benchmark files and six static assets matched the working
  tree, wheel and installation byte-for-byte.
- `release-0.1.0-http/dashboard.json` verifies that installed wheel with
  72 measurements, 4/4 scripted dev, standalone and benchmark-case replay.
  `release-acceptance/acceptance.json` and `release-acceptance-http/dashboard.json`
  cover concurrent readers with identical Python sources before the final
  form-state edits. These supersede the incomplete lock-failure trial.
  `validated-default/acceptance.json` records the default offline CLI path.
- The full scripted controls verified 24/24 annual and 6/6 history.
  Always-abstain verified 3/24. The small classifier verified 3/5 test.
  Apple on-device verified 22/24 annual including three host refusals and
  6/6 history. Direct transformer and loopback model inference ran locally.
  Verified training and replay did not change the 0/5 held-out results for
  SFT, GRPO, Dr. GRPO and DAPO. See the experiment record for controls.

The [technical handover](docs/technical-handover.md) covers operation,
recovery, architecture, financial clocks, model controls, objective math,
experiments, limitations and a reading path. Local links and shell syntax
were checked. No fresh live retrieval ran without a temporary SEC identity.
Ollama had no installed model and remote HTTPS had no authorized setup.
Their simulated contracts passed. The formation layer has no historical
universe or price feed. No investment performance was estimated. No paid
services, model downloads, automatic commits or pushes were used.

## v1.0 sprint · 2026-12-16 IST

1. Added SEC name, ticker and CIK discovery, persistent per-URL evidence caching
   and serialized automatic annual loading with progress and an older-year picker.
   Reused the strict original 10-K selector. Only missing inputs allow partial
   coverage. Conflicts still fail. Observed-only requests never retrieve new data.
   The 100 dashboard, history and selection checks passed. Eight new synthetic
   coverage tests and all 27 dashboard tests then passed together. Six UI tests
   passed. Live capture awaits a temporary SEC contact in this process.

2. Added multi-year comparison cells with issuer-specific end dates and filing
   links, selectable history windows and interactive company-name/CIK binding.
   An implicit ranking expands to the chosen peers before planning. The trace
   preserves the filtered original request and explicit scope. Benchmark input
   files and training prompts are unchanged. All 140 provider, agent and
   dashboard tests, 11 dynamic coverage tests and six frontend tests passed.

3. Implemented the evidence explorer and SHA-256 sealed claim and panel
   exports. The CLI reconstructs every graph, missing cell, time constraint
   and result from verified bundles. Tested tampering including resealed
   operands, fabricated source hashes and changed dependency edges. 74
   targeted Python and seven UI tests passed. An offline 32-claim replay
   passed for AAPL and MSFT, FY2024–25 (evidence/validation/sprint-panel.json).

4. [Dynamic acceptance](experiments/dynamic-review.md) passed in two modes.
   Chrome ran empty-workspace CIK and name lookup, annual loads, multi-year
   comparisons, original filing links, graph inspection and a four-citation
   scripted answer with successful tool and answer replay. The NVDA/NKE
   transport used transcribed figures, with 26 amounts, eight percentages
   and two missing fields. A separate test derived FY2022 from real saved
   AAPL/MSFT responses and matched 14 amounts and four percentages to their
   10-Ks. The offline GOOGL FY2022 probe correctly stopped at a missing
   historical submissions page. No fresh SEC identity was present.
   Added explicit history refresh, short 404 suppression, zero-denominator
   handling and a browser download handler test. 463 Python and eight UI
   tests, Ruff, format and dependency checks passed. Both fixed scripted
   controls passed (24/24 annual, 6/6 history).

### Validation checkpoint · 2026-12-17 IST

- Time Machine passed both policy checks. In Chrome, AAPL FY2024 was hidden
  at 2024-11-02 03:59:59 UTC, filing-eligible at 04:00:00 and observable from
  the saved capture at 2026-12-13 00:34:09.037208 UTC. The local
  HTTP report (`evidence/validation/v1-http/dashboard.json`) covers 72
  measurements, both boundaries, a captured-only export and replay. Rechecked
  its digest. The stored 32-claim CLI export also reproduced exactly.
- Fixed generic SEC name matching for hyphens and registry suffixes. Provider
  instructions now use resolved issuer scope in interactive sessions. The
  benchmark and training prompts retain their original scope. Snapshot-only
  directory searches cannot fetch live data and retain older captures after refresh.
- The [dynamic checks](experiments/dynamic-review.md) recorded a first
  on-device NVDA/NKE failure before planning. The original combined error
  cannot identify the cause. Both symbol formats later produced valid plans.
  Apple and the scripted provider separately passed 4/4 exact tool, scope,
  no-evidence abstention and replay checks with eight real directory entries.
  Apple returned and replayed four citations on the two-year transcribed
  NVDA/NKE fixture. A separate on-device AAPL/MSFT comparison on saved SEC
  evidence returned four citations and passed tool and answer replay
  (`evidence/validation/v1-local-analyst.jsonl`). No generalization claim.
- Final fixture control matched 26 inputs, eight percentages and four margin
  graphs down to raw pointers, with 30 replayed claims, two explicit gaps and
  correct filing and capture cutoffs. Saved FY2022 responses passed 14 input
  and four percentage checks with 16 replayed claims. The new live command
  stopped before directory creation or any request because `SEC_USER_AGENT`
  was absent. The user supplied a temporary contact later in this sprint.
- Final `make check` and `make check-ui` passed with 470 Python tests,
  nine UI tests, JavaScript syntax, Ruff and pip dependency checks.
  Ruff format passed for 56 files. No training, commits or pushes.

### Live SEC acceptance · 2026-12-17 IST

- [Fresh issuer validation](experiments/dynamic-review.md#live-acceptance-results)
  passed in `evidence/validation/v1-live-issuers/financial.duckdb`. NVDA and
  NKE FY2024–25 matched 26 original statement inputs and eight percentages,
  including four raw margin inspections. Duplicate requests reused bundles.
  Scripted and genuine Apple on-device answers each replayed with four
  verified citations. These were separate from simulated transport checks.
- The loopback dashboard API added KO FY2024 and verified the net income
  pointer. COST FY2024 had two distinct eligible concepts at the same value.
  Strict rejection preserved the original rule. Five bundles passed ten
  Time Machine boundary transitions, each checked one microsecond earlier.
- `panel.json` reproduced 37 claims and four gap records. Three balance
  sheet identities lack standalone liabilities. KO FY2025 was outside the
  selected ingestion set. `apple-comparison.jsonl` replayed all three FY2024
  net income citations. The initial native failure remains unexplained.
- The SEC contact was confined to retrieval processes. The saved-artifact
  scan found no identity pattern. The reference database stayed separate.
  Post-capture regression passed 470 Python and nine UI tests, JavaScript
  syntax, Ruff lint and formatting, and pip dependency checks.

### Live browser checkpoint · 2026-12-17 IST

- [Chrome acceptance](experiments/dynamic-review.md#live-chrome-acceptance)
  began empty in `evidence/validation/v1-live-browser`. CIK and name searches
  loaded NVDA and NKE FY2024–26 from SEC. Inspected the NVIDIA ratio and
  Nike raw row, filing and hash. The scripted three-year question returned
  six correct citations. Both browser and offline tool and answer replay passed.
- Verified 39 amounts, 12 percentages, 12 temporal boundaries, six cached
  repeat loads and 45 replayed claims. Three Nike liabilities totals remain
  unavailable. A fresh process with network connections blocked verified the
  original five responses and unchanged file hashes. The server is stopped.
  The identity pattern scan was clean. The native failure remains recorded.
- 196 targeted Python tests, nine UI tests, syntax and lint passed. No
  production changes or new workstream. The prior full suite remains at
  470 passing Python tests. The reference database and benchmarks are intact.

## 2026-12-18 · Portable execution baseline

[Assessment](docs/core-assessment.md) records the local pre-change checks.
The independent review excluded DuckDB. Local bundle relocation, hash and
timing checks, UI suite, scripted comparison and database-backed export replay
confirmed the distinction between saved evidence and current-store execution.
The next step is preserving the proposal and the inputs required for replay.

## 2026-12-18 · First portable round trip

Added structured proposal review to v2 traces, including host rejections.
144 provider, analyst and evaluation tests passed after that change.
A real preserved FY2024 AAPL/MSFT question and a caller-supplied plan each
returned 23.97% and 35.96%. The first temporary ZIP reproduced byte-equivalent
canonical execution JSON using a fresh in-memory store. CLI `execute`,
`reproduce`, `revalidate` (unchanged) and `rerun --provider scripted` passed a
local smoke check. No new inference was claimed. Isolated package acceptance,
browser transfer and adversarial review remain.

## 2026-12-18 · Isolated transfer acceptance

The preserved [profitability ZIP](experiments/portable-v1/profitability.zip)
is 895,549 bytes with two issuer bundles, five distinct snapshots and ten
members. ZIP SHA-256 is
`67151e858815f6b5f8bd4d1998c87219c13100bee9a4de5aed5d5e9921776955`.
The separately transcribed filing amounts and four source pointers passed
[the checker](experiments/check_portable.py). A non-editable 0.1.0+execution.1
wheel installed offline in a new Python 3.12.5 environment with DuckDB 1.5.6
and local dependencies passed pip check. An isolated process with only the
renamed ZIP in its working directory, a cleared environment, disabled model
generation, a tested Python socket/subprocess guard and blocked original
repository reads reproduced the entire JSON record, including both graphs,
cutoff and all verification fields. No blocked operation was attempted.
This was a local relocation test with the installed DuckDB library. No
original DB, external reviewer runtime or live SEC service was involved.
A new compatible observation changed current provenance and a conflict stopped
current verification. Neither changed the historical answer.

## 2026-12-18 · Interface and model attribution checks

Chrome displayed the two real margins and accessions and passed current-store
tool and answer replay. Native file selection could not be verified with the
browser controls. Installed loopback HTTP separately transferred actual ZIPs
in both directions, rejected damaged bytes, reran the scripted decision and
reproduced the answer on an empty workspace while current data was unavailable.
The Node view test covers the file input handlers. Real Apple inference failed
to generate a proposal in the sandbox. An explicit on-device rerun outside
returned the expected plan with issuer scope supplied by the host. Both
decisions are retained privately.
No diagnosis of the underlying cause is implied.

The [paired experiment](experiments/portable-v1/README.md) used the local frozen
SFT model and new name and ticker variants, without training. Scripted 20/20,
unconstrained checkpoint 0/20, host-constrained checkpoint 1/10, reference
plans 10/10. All 60 decisions re-scored from the retained artifacts without
inference. This is ten task groups, not 60 independent questions. The earlier
annual and held-out results remain unchanged.

## 2026-12-18 · Portable execution review copy

Local checkpoint for engine `0.1.0+execution.1` and `fee-execution-v1`.
The [acceptance report](experiments/portable-v1/README.md#final-review-checkpoint)
records scope and limitations. The staged source passed **517 Python tests**
in 27.84 s and **10 Node tests**, JavaScript syntax checks, Ruff lint,
formatting of 63 Python files and dependency checks for development and the
installed reviewer runtime. All 36 packaged runtime files matched the source
and installation byte for byte. The four SEC operands, two margins and full
record reproduced with no original DB, model or network access.

The local transfer is `evidence/validation/portable-v1/FEE-Portable-Execution-Review.zip`.
Its `REVIEW.md` starts the offline review. `REVIEW-MANIFEST.json` covers every
other member. The kit retains five portable executions, both Apple decisions,
60 paired planning decisions and the 12 reports cited in the workbench with
139 linked trace digests. Checked paths, relative links, archive integrity,
credential patterns and nested payloads. Synthetic redaction and invalid-URL
tests remain intact. The archive excludes the original warehouse and weights.

The frozen planner still verified 0/20 unassisted, with one host-constrained
success in ten attempts. The Apple generation failure is unresolved. Native
file-picker automation and independent reproduction on another machine
remain unverified. No training, fresh inference or live retrieval was needed
to close this checkpoint.

## 2026-12-18 · Compositional execution inspection

[Source inspection](docs/composition.md) confirmed that existing claim graphs
describe one measured result. The annual selector and portable evidence
reader can serve the new bounded graph. The preserved research store returned
all six FY2023–24 margin selections for AAPL, MSFT and GOOGL. No live
retrieval is needed. The v1 review archive remains unchanged.

## 2026-12-18 · Profitability change vertical slice

The [structured graph](experiments/composition-v1/profitability-change.json)
ran on the six retained FY2023–24 issuer-years. The [ZIP](experiments/composition-v1/profitability-change.zip)
reproduced exactly. Revalidation on the same store was unchanged. Ranking
by the signed change in net margin gave GOOGL +4.597022, MSFT +1.809735
and AAPL −1.334978 percentage points, rounded here only for reporting.
The standard-library [checker](experiments/check_composition.py) verified
12 source operands against the earlier independent statement transcriptions
and recomputed the order with rational arithmetic. The first targeted
composition and portable suites passed 75 tests including resealed mutations.
No model or live SEC service was used.

## 2026-12-18 · Growth, profitability and cutoff

The FY2024 [two-predicate filter](experiments/composition-v1/growth-and-margin.zip)
included MSFT and excluded AAPL and GOOGL. At 2024-11-02 04:00 UTC the
[historical request](experiments/composition-v1/historical-cutoff.zip)
covered AAPL and MSFT. Alphabet's FY2024 filing was ineligible. The explicit
partial outcome carried no ranking. Both records reproduced. The separate
checker tied 12 and 10 operand references respectively to the transcriptions
and raw pointers, including repeated revenue inputs. The 27 focused cases
passed, including simulated ties, conflicting store changes and the distinction
between five points and 25% relative growth.

## 2026-12-18 · Compositional execution checkpoint

The [operation contract and interface examples](docs/composition.md)
describe `fee-composition-v1` inside `fee-execution-v2`. The [measured
benchmark](experiments/composition-v1/results.json) reproduced 16/16
records. All ten completed results and six explicit abstentions agreed
with their references. Lineage and operand checks passed for 14/14
claim-bearing records, with 88 operand checks. Fifteen time checks passed.
Nine invalid graphs, five arithmetic controls and two resealed mutations
behaved as expected. The separate text check recognized two supported
forms and rejected four variants. These cases establish no model benefit.

Full regression passed **588 Python tests and 11 frontend tests**. Ruff
lint, formatting of 67 Python files, JS syntax and both dependency checks
passed. An installed wheel matched all 37 runtime files. A renamed A ZIP
reproduced the complete JSON in a fresh working directory with the original
project data, network, subprocesses and inference unavailable. The same
wheel replayed five v1 records. Headless Chrome tested the real loopback
views and three ZIPs with programmatic file input. The native file picker
and independent DuckDB execution elsewhere remain unverified.

The local [acceptance report](experiments/composition-v1/README.md) records
limitations and review commands. The sanitized kit is
`evidence/validation/composition-v1/FEE-Compositional-Execution-Review.zip`.
Begin with `REVIEW.md`. The earlier transfer is unchanged. Retained SEC
snapshots establish filing eligibility under the declared rule only.
No live SEC calls, new inference, training, deployment or commits.

## 2026-12-18 · Release candidate intake

Resumed from the completed compositional transfer. The new evaluation inputs were
frozen before expanding the grammar. The release will extend the existing typed
schedule and portable verifier. Prior execution profiles, evidence and failed
research records stay available. No live retrieval or new training planned.

### RC1 · Research and interpretation checkpoint

The report builder compiles into the existing bounded schedule and one
typed report node. Natural and structured inputs use the same evaluator.
A new exclusive restore operation seeds an empty local store. Versions 1
and 2 retain their previous replay profiles. Four genuine v3 ZIPs
reproduced in full. The annual example covers 42 claim cells, six
issuer-years and 14 columns. See [examples](experiments/research-v1/README.md).

The [frozen evaluation](docs/research-report.md) verified 6/8 answerable
paraphrases. All four negative requests were refused but two ambiguous
cases were misclassified. All ten generated records reproduced, 148
operand visits were checked and both resealed edits were rejected. No
new inference. The prior negative training and Apple results are retained.

Targeted tests passed for the existing graph and portable suites (114),
new research cases (43), new HTTP cases (8) and frontend (12). Headless
Chrome exposed a partial-screen label that could imply final membership.
The inspector now labels intermediate predicates separately. A subsequent
browser run timed out before evidence selection. Complete browser and
distribution checks before sign-off.

### 2026-12-19 · Final local release qualification

**1.0.0rc1.** The original regression run passed 665 Python tests in
79.47 seconds, all 12 frontend tests and three syntax checks. Ruff lint,
formatting and dependency checks passed. The browser transfer subsequently
passed at both tested widths after correcting incomplete predicate labels
and adjusting the temporary Chromium launch. The flow used cached AAPL
FY2023 data and derived FY2022 from the original saved SEC responses.

Both qualification archives were extracted and verified. The source kit
rebuilt a byte-identical 164,437-byte wheel. The reviewer wheel installed
without the package index into a new environment provisioned with local
copies of its dependencies. The existing editable development environment
retains old packaging metadata. The transferred installation, its metadata
and CLI report 1.0.0rc1.

The extracted examples passed the documented Python, CLI and isolated
transfer checks. All five v1, three v2 and four v3 records reproduced
exactly. The 16-case graph benchmark and release evaluation matched their
frozen reports. The 60 planner decisions and both recorded Apple attempts
re-scored with the same outcomes. The four v3 fixtures independently
checked 66 claims and 120 operand visits. No decision was regenerated.

The superseded private distributions remain under `evidence/validation/release-1.0.0rc1/release/`.
See `RELEASE-MANIFEST.json` and `SHA256SUMS` for their exact file sizes
and digests. The private local delivery receipt resides one level above
the distribution. The qualification copies are intermediate working files.
These pre-license builds must remain private. The changes after initial
qualification were documentation and Git exclusions.

[Acceptance](docs/release-acceptance.md) records the limits, including
incorrect refusals, negative model findings and the unresolved Apple
adapter failure. The initial build predated the MIT licensing decision. No SEC retrieval,
new inference, training, publication, commit or push was performed
during release qualification.

### 2026-12-19 · Redistribution review

The owner approved MIT for original source code and documentation to
the extent of their rights. Checked the SEC FAQ and dissemination policy,
the seven distinct API objects, six filing identifiers, default and optional
dependency metadata and the origin of recorded model decisions. The
[notice](THIRD_PARTY_NOTICES.md) records the basis and open restrictions.

The earlier local reviewer archive is unchanged. Both new public profiles
exclude 28 of its members, including two native ZIPs, native and paired
decision logs and twelve report/trace pairs. Their 201 JSONL entries
remain local. The score-only check validates the frozen report and
recounts paired outcomes without access to private inputs. Local tests
for the release packager, historical review and evaluator passed 33 checks.
No training, inference or financial experiment was repeated for licensing.

The public profile passed 31 targeted checks with two explicit private-trace
skips. Its installed wheel reproduced ten reviewed financial ZIPs in
isolation, including three refusals. Published score counts matched the
archived evaluation. The earlier 665 Python and 12 UI regression gate
predates the packaging changes. The engine and financial fixtures did
not change.

### 2026-12-19 · Final attribution and release files

The confirmed [MIT license](LICENSE) reads `Copyright (c) 2026 Shashwat Verma`.
The installed wheel reports Shashwat Verma as author and includes both
notices. The third-party notice and redistribution exclusions are unchanged.

### 2026-12-19 · Filivra public source

The public source was prepared in a clean extraction of the approved
distribution. The project name, workbench and release packaging now use
Filivra. The `fee` command, package namespace and replay identifiers remain
stable. The original notices, financial evidence and prior negative research
results were retained. The installed Filivra wheel reproduced the documented
ranking, linked the two Alphabet filings and revalidated the new export as
unchanged. The earlier cutoff withheld the ranking. See
[release verification](docs/publication.md) for the tag and kit checks.
