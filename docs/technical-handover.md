# Filivra 0.1.0 · Technical handover

This is the historical baseline. Original model captures and downstream
training artifacts are private. See [provider terms and redistribution limits](../THIRD_PARTY_NOTICES.md#model-records-and-experiments)
before considering any older instructions. Use scripted examples for any
training exercise. The [release study roadmap](study-roadmap.md)
continues through [portable execution](portable-execution.md),
[composition](composition.md) and [annual reports and trends](research-execution.md).
Use the [release guide](../REVIEW.md) for the current installation and transfer steps.

The [compositional contract](composition.md) and [offline review](../experiments/composition-v1/README.md) cover the subsequent graph execution milestone.

For the later portable execution revision, see the [execution contract and transfer guide](portable-execution.md) and [measured replay and planning results](../experiments/portable-v1/README.md). The original release notes below describe the database-backed workflows.

Release review, 16 December 2026 IST. The supported product is a single-user
workbench for original US-GAAP annual 10-Ks. It connects a financial answer
to its calculation, selected observations, raw SEC responses and filing. The
same financial tools support interactive analysis, model evaluation and
training. The reference workspace covers AAPL, MSFT and GOOGL for FY2023–25.

**Research finding.** The on-device Apple pipeline verified 22/24 annual
cases and 6/6 history cases. All four tiny transformer checkpoints failed
all five held-out issuer cases. Keep these results separate from the
software acceptance checks. See the [experiment record](../experiments/workbench.md)
for run IDs, replication commands, controls and measured failures.

## 1. Start or restore the workbench

Run from the repository root. In this workspace, open
[the dashboard](http://127.0.0.1:8765/) if it is already running.
For a lightweight restart, use the existing Python 3.12 environment.

```sh
DB=evidence/research.duckdb
.venv/bin/fee dashboard --db "$DB" --policy evidence/training/sft-v1/policy.json
```

Stop the previous process with Ctrl-C before reusing the port. Omit
`--policy` if the trained classifier is absent. The CLI defaults to
`evidence/fee.duckdb`, which holds the earlier three-filing panel here.
Use `--db "$DB"` throughout for the nine-filing panel.

**Exact combined restart on this Mac.** This uses the existing framework
Python installation, project-local dependency directory and two local
checkpoints. It intentionally clears inherited environment variables,
including SEC contact and remote provider settings. The standard shell's
`python3.13` may identify a different installation.

```sh
RUN="$PWD/evidence/validation/release-1"
env -i PATH="/usr/bin:/bin:/usr/sbin:/sbin" HOME="$RUN/home" TMPDIR="$RUN/tmp" \
  PYTHONPATH="$RUN/deps313:$PWD/src:$PWD" HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 \
  TOKENIZERS_PARALLELISM=false OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 \
  /Library/Frameworks/Python.framework/Versions/3.13/bin/python3.13 -B -s \
  -m financial_evidence_engine dashboard --port 8765 --db evidence/research.duckdb \
  --policy evidence/training/sft-v1/policy.json --transformer "$RUN/tiny-sft-300"
```

**Clean machine.** Use Python 3.12+ with IANA time zones. The core requires
DuckDB and HTTPX. The static dashboard needs no frontend build. Node 22+
runs its tests. The optional transformer stack has a much larger footprint.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pip check
.venv/bin/fee --help
DB=evidence/research.duckdb
```

The ignored `evidence/` directory contains private runtime state. Source
installation alone starts with no filings, reports or weights. To restore
the reference panel, copy the original `apple-fy2024-live-network`,
`msft-fy2024-live` and `googl-fy2024-live` directories intact under
`evidence/`, or follow the [temporary SEC identity and capture steps](cli-reference.md#supply-evidence)
in a new workspace. A fresh capture has a new identity and may contain
changed observations. Preserve the originals for historical replay.

```sh
.venv/bin/fee replay evidence/apple-fy2024-live-network
.venv/bin/python experiments/build_panel.py --db "$DB"
.venv/bin/fee verify AAPL --fiscal-year 2024 --as-of 2025-06-01T00:00:00Z --db "$DB"
```

The builder reselects six additional issuer-years from the three captures,
validates the nine reports and checks the panel. It is idempotent for unchanged
inputs. For a different sample, ingest each saved bundle with `fee ingest
DIRECTORY --db PATH`. Database paths to bundles are absolute. Rebuild at the
new location after moving them. Retain the original run records separately.

## 2. Architecture and ownership

```mermaid
flowchart TD
  SEC[SEC directory, submissions and companyfacts] --> B[Hashed response bundle]
  B --> S[Original filing and period selection]
  S --> D[(DuckDB observations)]
  B --> V[Verify evidence and clocks]
  D --> V
  V --> M[Decimal metrics and factors]
  Q[CLI or dashboard question] --> P[Provider plan and scope check]
  P --> T[Bounded read-only tools]
  M --> T
  T --> A[Checked answer or abstention]
  A --> R[Trajectory and replay]
  R --> E[Benchmark verifier and rewards]
  G[Reviewed anchors and dated cases] --> E
  E --> L[Filtered supervision and RL episodes]
  L --> C[Local policy checkpoints]
  C --> P
```

All module names below are relative to [the Python package](../src/financial_evidence_engine/).

| Files | Responsibility |
| --- | --- |
| `cli.py`, `research_cli.py`, `__main__.py` | Console arguments, JSON results, bounded configurations and exit status |
| `sec_client.py`, `evidence.py`, `analysis.py` | Transport, original bytes, strict parsing, filing selection and accounting definitions |
| `store.py`, `factors.py` | Transactions, temporal queries, reconciliation, factor screens and formation schedules |
| `planning.py`, `providers.py`, `transformer.py`, [Swift helper](../native/Planner.swift) | Plan grammar, supported providers, local decoding and model identity |
| `analyst.py`, `traces.py` | Tool state, budgets, claims, recorded events and deterministic replay |
| `benchmarks/`, `benchmark.py`, `evaluation.py`, `rewards.py` | Versioned cases and anchors, truth construction, run comparison and verification |
| `datasets.py`, `environment.py`, `optimization.py`, `training.py` | Supervision, financial episodes, group objectives and small CPU policies |
| `dashboard.py`, `workspace.py`, `static/` | HTTP boundaries, application services, accessible controls, tables and evidence drawers |
| [Experiments](../experiments/), [tests](../tests/), [study notes](../study-notes/) | Repeatable research scripts, acceptance and regression checks, existing learning material |

## 3. How the numbers are produced

1. **Capture.** `SECClient` limits HTTPS destinations, validates JSON, spaces
   sequential requests by at least one second, allows up to three attempts
   and caps decoded bodies at 64 MiB by default. Supply an authorized
   `SEC_USER_AGENT` for retrieval only. See [SEC APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
   and [access guidance](https://www.sec.gov/about/developer-resources).
2. **Identify.** Resolve the ticker to a ten-digit CIK, confirm issuer identity,
   then join companyfacts to submissions by original accession, 10-K form,
   filing date and report end. Annual durations span 350–380 inclusive days.
   A comparative can share the filing's fiscal-year label. The exact period
   decides which value belongs to the current year.
3. **Select.** Revenue anchors the duration. Net income and operating cash
   flow must cover that duration. Assets, liabilities and stockholders'
   equity are fiscal-end instants. Equal duplicates retain their pointers.
   Ambiguous concepts, conflicting observations, mismatched units or
   incompatible periods fail. A partial `analyze --metrics` selection exposes
   only supported inputs. See [US-GAAP mappings](milestone-1.md#accounting-mappings).
4. **Persist.** A fresh bundle records URLs, retrieval times, raw bytes,
   SHA-256 hashes, the query and the result. Its manifest digest identifies
   the observation. Offline replay verifies the saved selection and pointers
   before a single DuckDB transaction. Duplicates add zero facts. Schema
   version 1 separates issuers, observed ticker mappings, filings, periods,
   facts, snapshots and bundles. See [schema and rebuild policy](milestone-2.md).
5. **Read.** Revalidate eligible bundles against their normalized rows.
   Compare overlapping evidence across captures. Select the earliest complete
   observation by latest constituent retrieval time, breaking ties by bundle
   digest. A metric's operands must occur together. Keep all compatible
   observation IDs. Missing evidence remains explicit in sparse panels.
   A strict comparison requires every requested peer.

**Clocks.** Distinguish reporting dates, filing date, raw SEC acceptance
field, availability, source retrieval and database insertion. The default
boundary is midnight in New York on the day after the later of the filing
date and the raw acceptance calendar date. Convert using the time zone for
that date. An aware cutoff equal to the boundary qualifies. AAPL FY2024 was
unavailable at `2024-11-02T03:59:59Z` and eligible one second later.
`--observed-only` also requires every source used to have been retrieved by
the cutoff. These modern API captures cannot reconstruct the historical API
state, intraday publication or prior ticker ownership. Deriving a year from
the same bytes preserves their retrieval clock.

**Arithmetic.** Store amounts as decimal text in unscaled currency units.
Calculate with 34 significant decimal digits and round half to even. Display
percentages to two decimals and retain the calculation value and operands.
For revenue `R`, immediately preceding comparative `P` from the same filing
and concept, and net income `N`, margin is `100 × N / R` and revenue growth
is `100 × (R − P) / P`. Require positive denominators. Reconcile assets with
liabilities plus stockholders' equity only for comparable instants and units.
Inspect individual verification statuses before using a result. Different
companies' fiscal years can end months apart.

## 4. Use the interface and inspect an answer

| Workflow | What to do | What to inspect |
| --- | --- | --- |
| Add a filing | Search by name or ticker. Select an issuer and year, then choose captured data or a new SEC retrieval. | A directory match does not guarantee usable facts. Offline selection needs saved companyfacts and submissions. |
| Explore | Choose **Overview**, then select a statement value. | Check the period, original 10-K link, accession, concept, unit, pointer, response digest and verification status. |
| Compare | Set issuer list, years, metric, cutoff and time basis in **Compare**. | Missing cells, company-specific year ends and the effect of changing the cutoff. |
| Screen | Set the universe, weights and date in **Factors**. | Coverage, input bundles, directions, raw factors and comparable composite scores. |
| Ask | Select a provider in **Model settings**. In **Ask analyst**, ask “What was Apple's net profit margin in FY2024?” | On eligible evidence, 93,736 ÷ 391,035 × 100 displays 23.97%. Open both operands and replay the saved run. [Apple 10-K](https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm) |
| Evaluate | In **Experiments**, run the annual dev split, select a case, inspect its signals and replay. Switch providers and run again. | Match dataset, split, cost and sources before comparing. Settings apply to new runs. Prior answers retain their original cutoff. |

CLI equivalents use the same services. Use a private trajectory path.

```sh
AT=2025-06-01T00:00:00Z
.venv/bin/fee panel AAPL MSFT GOOGL --years 2023 2024 --metrics revenue revenue-growth \
  --as-of "$AT" --db "$DB"
.venv/bin/fee ask "Compare Apple and Microsoft revenue in FY2023 and FY2024." \
  --as-of "$AT" --db "$DB" --trajectory evidence/handover-questions.jsonl
.venv/bin/fee replay-trajectory evidence/handover-questions.jsonl --db "$DB"
.venv/bin/fee factors AAPL MSFT GOOGL --fiscal-year 2024 --as-of "$AT" --db "$DB"
```

### Model and agent contract

- The built-in providers emit a four-field plan with `operation`, `metric`,
  `tickers` and `years`. Operations are report, highest, lowest and abstain.
  Specify one metric, up to ten distinct issuers and up to five explicit
  years. Rankings use one year. Apple, Microsoft, Google and Alphabet have
  aliases. Otherwise use uppercase tickers. Unsupported scope, including
  forecasts and quarter requests, can trigger a host refusal. Unfamiliar
  phrasing can cause false refusals. Supply the cutoff separately.
- The host validates intent, attaches the cutoff and dispatches typed
  `query_financial_fact`, `calculate_financial_metric`, `compare_companies`,
  `retrieve_evidence` or `verify_financial_result` calls. The model cannot
  choose a database, execute SQL or alter a filing. Built-in planners receive
  the question and instructions without filing prose. Validation covers
  arithmetic, units, evidence, all ranking peers and exact ties.
- Defaults are four turns, five calls, 20 seconds, zero retries and 8,192
  reported tokens. The UI allows 45 seconds per case. Duplicate calls,
  invalid results, budget exhaustion and evidence conflicts fail explicitly.
  Only transient provider errors qualify for retries. Missing token counts
  stay unknown. Timed-out custom workers may persist within a four-worker cap.
- Version 2 trajectories store filtered requests, actions, results, citations,
  timings and decisions. They omit hidden reasoning and credentials. Replay
  checks the digest, budget, event order and original arguments, then reruns
  tools and validates the answer without calling the model. A tool replay
  can pass while the recorded answer remains `failed_run`. Legacy answers
  marked `legacy_unverified` cannot qualify for supervision.
- `scripted` and `abstain` are controls. `policy` loads a trained classifier.
  For on-device inference, use `make apple` and `evidence/bin/fee-apple --check`
  on a compatible macOS 26+ system with Apple Intelligence. The helper uses
  [guided generation](https://developer.apple.com/documentation/foundationmodels/generating-swift-data-structures-with-guided-generation).
  The `transformer` adapter loads vetted local safetensors on CPU, disables
  downloads and remote code, validates Filivra checkpoint metadata and decodes
  greedily. An ordinary chat model may need another prompt adapter.
- The [provider guide](milestones-3-4.md) covers `local` schema chat, `ollama`,
  authorized `remote` HTTPS, endpoint settings, timeouts and trusted CLI
  extensions. Only local HTTP model IDs are editable in the browser.
  Keep remote credentials in the calling process. Review any forwarding by
  a local server and authorize transmission before using a network provider.

## 5. Benchmark, replay and reward

[Versioned inputs](../src/financial_evidence_engine/benchmarks/) contain
24 annual cases, six history cases and independent filing anchors.
Before inference, the evaluator checks CIKs, accessions, clocks, currency,
periods and all seven amounts for each required filing. A separate 60-digit
calculation verifies ratio displays. A pre-filing case proves the observation
exists after the cutoff during preparation. The agent receives only the
earlier cutoff. [All 63 reference amounts](../experiments/reference-review.md)
were independently compared to the nine original statements.

Nine signals must pass. They cover request identity, replay, temporal
eligibility, exact and displayed numbers, units, evidence, tool policy,
abstention and operation. If request, replay, time, evidence or units fail,
the default reward is −1. Other incorrect results score 0. Correct responses
and correct abstentions earn 1 by default, reduced by the configured cost
per tool call with a floor of zero. A correct number with a fabricated
citation or future observation fails. The separate verification flag remains
independent of shaping. Host refusals are counted separately.

```sh
.venv/bin/fee benchmark --provider scripted --dataset annual-v1 --db "$DB"
.venv/bin/fee benchmark --provider apple --dataset annual-v1 --db "$DB"
.venv/bin/fee episode --case a-margin --db "$DB" \
  --action '{"operation":"report","metric":"net_profit_margin","tickers":["AAPL"],"years":[2024]}'
```

Inspect `evidence/experiments/RUN_ID/report.json` and `traces.jsonl`.
`fee compare-runs BEFORE AFTER` requires identical dataset hash, ordered
case IDs and sources. Review changed runtime, code, provider, budget and
reward settings alongside per-case regressions, latency, token coverage,
call outcomes and abstention rates. Compare rewards only under comparable
schedules. A correct refusal enforced by the host measures the whole system.

## 6. Training implementation and evidence

Use only the scripted control in the [workbench recipes](../experiments/workbench.md)
with fresh output directories. Do not train on Apple model outputs. The core runs `export-sft`, `train`, `episode` and `ablate`
without a neural runtime. For a separate CPU transformer setup, install
`.[transformer]` in a dedicated environment as shown in the
[setup guide](cli-reference.md#optional-direct-transformer). The experiments use
a locally initialized tiny GPT-2 architecture. No pretrained weights are
required. The direct adapter expects a tokenizer, EOS token, safetensors
and enough context for the prompt plus the full completion bound.

1. **Supervision.** Verify the report, original inputs, trace identity and
   score again. Export the question and canonical plan. Keep issuer, source
   and digest metadata outside the training text. Folds are assigned before
   measuring success. Exclude cross-issuer challenges. Reject reuse of
   normalized prompts, traces, issuers, accessions, bundles or fact sources
   across partitions. `--exclude-guarded` removes host and unknown-origin
   unsupported refusals. Train on train only and reserve dev for selection.
2. **SFT.** The small CPU policy uses a bias, words and adjacent word pairs.
   It learns a softmax over operations and a conditional softmax over metrics,
   copying issuers and years from the question. Its full-batch objective is
   mean negative target log probability. The [transformer trainer](../experiments/train_transformer.py)
   optimizes completion tokens including EOS, masking the prompt from the
   loss. It uses CPU AdamW, zero weight decay and gradient norm clipping at 1.
3. **Episodes.** `FinancialEnvironment.reset` returns the task and cutoff.
   One `step` consumes a JSON plan and ends the episode. Invalid actions
   receive the invalid reward. A deliberate canonical abstention is required
   to earn unsupported-task credit. A host rejection cannot earn that credit.
4. **Group updates.** Sample G completions for one prompt, verify each action,
   freeze the old policy probabilities and advantages, then optimize the
   sampled token probabilities. Recompute them for every update. The same
   [objective implementation](../src/financial_evidence_engine/optimization.py)
   supplies derivatives to the classifier and to PyTorch through
   [backward](https://docs.pytorch.org/docs/stable/generated/torch.Tensor.backward.html).

For token ratio `r = exp(log p − log p_old)` and response advantage `A`,
minimize the sum of `−min(rA, clip(r)A) + β(exp(d) − 1 − d)` divided per
token by the denominator below. Here `d = log p_ref − log p`, `Lᵢ` is
completion length, `M` is the fixed cap and the reference policy is frozen.
The KL coefficient β defaults to zero. Population scaling uses a floor of
10⁻⁸ on the standard deviation.

| Method | Advantage | Default clip | Denominator |
| --- | --- | --- | --- |
| [GRPO](https://arxiv.org/abs/2402.03300) | Group-centered reward divided by population SD | 0.8–1.2 | G × Lᵢ |
| [Dr. GRPO](https://arxiv.org/abs/2503.20783) | Group-centered reward | 0.8–1.2 | G × M |
| [DAPO](https://arxiv.org/abs/2503.14476) | Group-centered reward divided by population SD | 0.8–1.28 | Sum of completion lengths |

DAPO resamples uniform groups within a bounded budget and records skipped
groups. An optional soft buffer subtracts a linear penalty reaching one at M.
These are small, inspectable CPU implementations. Their scope excludes
distributed training. The [gradient check](../experiments/check_gradients.py)
compares the implementation to an independent autograd expression with
unequal lengths, clipping and nonzero KL.

**What ran.** The small classifier verified 3/5 held-out cases. The
130,368-parameter transformer trained for 100 then 200 SFT updates with
a fresh optimizer for stage two. Each group method started from the same
SFT checkpoint and performed eight updates. Repeat runs reproduced weight
hashes and histories. Each final model verified 9/10 AAPL train, 0/4 MSFT
dev and 0/5 GOOGL test. Three test plans copied AAPL and two violated the
schema. All five reference actions passed. The width control produced no
exact dev plans. Sparse single-issuer training and memorization are plausible.
The experiment cannot isolate capacity from limited training or establish
generalization. Use fresh held-out data for future model selection studies.

## 7. Factor research and backtesting boundary

The [factor specification](factors.md) defines all nine measures and the
schedule format. In addition to growth and margin, use operating cash flow
`C`, cash-flow margin `100 × C / R`, cash conversion `C / positive N`,
and `100 × liabilities / assets`. The last measure includes non-debt
obligations. Leverage is mean assets divided by mean equity. ROA and ROE
are `100 × N` divided by mean assets and mean equity respectively. Each
mean needs two positive balances from adjacent fiscal years, same CIK and
currency, using the prior original filing for the opening balance. See the
[CFA ratio reference](https://www.cfainstitute.org/sites/default/files/-/media/documents/support/programs/cfa/cfa_program_level_ii_financial_ratio_list.pdf).

Compute population z-scores within each cross section. Reverse the signs
for leverage and liabilities/assets. Competition ties share a rank. Constant
series score zero. Fewer than two observations yield no ranks or scores.
Composite scores recompute each component on the same complete cohort,
then average using normalized positive weights. Defaults weight growth,
margin, cash-flow margin and liabilities/assets equally. Report coverage
and missing reasons. Each input carries its filing and capture clocks.

`fee formations schedule.json --db "$DB"` enforces increasing cutoffs and
checks any supplied membership timestamp against the formation date. No
historical universe is authenticated. Selecting current survivors biases
results. Before estimating returns, obtain dated universe membership,
delistings, security identifiers through ticker changes, corporate actions
and prices with consistent dividend, merger and split treatment. Specify
publication and trading lags, rebalancing, turnover, liquidity, spreads,
fees and slippage. The release ends at evidence-backed factor formation.

## 8. Deployment, security and recovery

- Build with `.venv/bin/python -m pip wheel --no-deps . -w dist`. Install
  that wheel with its dependencies into a clean environment and run
  `python -m pip check`. The CLI, three benchmark files and six static
  assets ship in the wheel. Keep the source repository for Swift builds,
  experiments and tests. See [local deployment](../README.md#local-deployment).
- Run `fee dashboard --db evidence/research.duckdb --root evidence` in a
  trusted private directory. The server binds loopback. It checks Host,
  same-origin JSON POSTs, the client header, route schemas and a 16 KiB
  request limit. Static files are allowlisted. CSP limits script and
  connection sources. There is no account authentication. Never expose
  the server through a public interface, proxy or tunnel.
- Existing databases open read-only for queries. DuckDB external access
  is disabled. Stop overlapping readers before an external writer needs
  exclusive access. Check the selected `--db` and schema version first on
  startup failures. A fresh database may be rebuilt without altering the
  old copy. Do not edit stored rows to resolve an evidence mismatch.
- Stop writes before backup. Preserve bundles, traces, reports, model
  directories, tokenizer, training manifests and the corresponding code.
  Keep an independently trusted copy of digests. Local hashes detect
  changes relative to that copy. They cannot authenticate a party able
  to rewrite both files and hashes. Treat prompts and logs as private.
  Redaction has limited pattern coverage. Trusted Python factories run
  with the operator's permissions.

## 9. Release checks and remaining limits

Use fresh acceptance output directories. These commands work offline with
the preserved reference panel and the installed development dependencies.

```sh
DB=evidence/research.duckdb
make check
make check-ui
.venv/bin/python -m ruff format --check src tests experiments
.venv/bin/python experiments/accept_platform.py --db "$DB" --output evidence/validation/new-cli
.venv/bin/python experiments/check_dashboard.py --db "$DB" --output evidence/validation/new-http
```

| Surface | Observed result |
| --- | --- |
| Regression | 441 Python tests, six frontend tests and three module syntax checks passed. Ruff lint, format and both dependency checks passed. |
| Evidence and CLI | Nine verified annual observations, 63 amounts, 72 metrics. Filing cutoff, observed-only exclusion, exact arithmetic, different year ends, trajectory replay, positive and invalid episodes passed. |
| Benchmark controls | Scripted 24/24 annual and 6/6 history. Always-abstain 3/24 annual. Apple 22/24 annual included three verified host refusals. Apple history 6/6 had none. |
| Browser | Chrome exercised offline search and ingestion, missing peers, both clocks, comparisons, factors, source links, questions, successful and failed replays, signals, provider changes and run comparison. |
| Distribution | Installed the wheel offline with existing dependencies. Compared 32 package files byte-for-byte. The packaged HTTP workflow returned 72 measurements, 4/4 scripted dev cases and both replay checks. |

Core validation used Python 3.12.5, DuckDB 1.5.6, HTTPX 0.29.0 and Node 24.3.
The optional stack used Python 3.13.2, torch 2.14.0, transformers 5.18.0,
tokenizers 0.23.2 and safetensors 0.8.0. These are observed versions.
The dependency ranges in [pyproject.toml](../pyproject.toml) allow others.
Recheck outputs when changing versions, platform, model or source captures.

The current release reused authorized SEC responses. A new live retrieval
requires a fresh temporary contact. Real inference ran on Apple, direct
CPU transformer and a loopback chat endpoint. The Ollama installation had
no available model and no authorized remote setup was supplied. Those two
contracts have simulated tests only. No paid inference was used. Further
limits include 10-K/A, restatement history, quarterly and IFRS filings,
custom tag inference, FX conversion and arbitrary inline-XBRL parsing.
See [open research questions](research-roadmap.md) and the
[durable checkpoint](../PROGRESS.md).

## 10. Learning sequence

| Order | Read and trace | Working check |
| --- | --- | --- |
| 1 | [SEC transport](../src/financial_evidence_engine/sec_client.py) → [evidence](../src/financial_evidence_engine/evidence.py) → [selection](../src/financial_evidence_engine/analysis.py) | Trace a revenue pointer, then inspect [selection failures](../tests/test_analysis.py). |
| 2 | [Storage](../src/financial_evidence_engine/store.py) → [factors](../src/financial_evidence_engine/factors.py) | Follow a cutoff boundary in [history tests](../tests/test_history.py) and an opening balance in [factor tests](../tests/test_factors.py). |
| 3 | [Planning](../src/financial_evidence_engine/planning.py) → [agent](../src/financial_evidence_engine/analyst.py) → [replay](../src/financial_evidence_engine/traces.py) | Compare one accepted and one rejected trajectory in [agent tests](../tests/test_analyst.py). |
| 4 | [Truth](../src/financial_evidence_engine/benchmark.py) → [reward](../src/financial_evidence_engine/rewards.py) → [export](../src/financial_evidence_engine/datasets.py) | Inspect [adversarial evaluations](../tests/test_evaluation.py) and [partition checks](../tests/test_training.py). |
| 5 | [Episode](../src/financial_evidence_engine/environment.py) → [loss](../src/financial_evidence_engine/optimization.py) → [trainer](../experiments/train_transformer.py) | Work through [objective tests](../tests/test_optimization.py) and the [transfer diagnostic](../experiments/diagnose_transfer.py). |
| 6 | [Workspace](../src/financial_evidence_engine/workspace.py) → [HTTP](../src/financial_evidence_engine/dashboard.py) → [UI](../src/financial_evidence_engine/static/) | Follow a case replay through the [HTTP tests](../tests/test_dashboard.py) and [frontend tests](../tests/test_dashboard_ui.mjs). |
