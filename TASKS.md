# Filivra work queue

## Stable 1.0.0

Publication approved for bounded offline research with human scope review.

## RC3 · historical checkpoint

- Full-string analyst grammar, explicit replay of RC2 decisions and conflict checks across narrow and complete selections integrated.
- Generated controls, replacement freeze, independent follow-up and installed regression gate complete. See [RC3 acceptance](docs/rc3-acceptance.md).
- Review completed for the declared scope. Preserve RC2 scores, the valid same-year refusal in the follow-up and the original tag.

## Corrective candidate 1.0.0rc2 · 2026-12-22 IST

Branch `corrective/financial-intent-and-evidence` starts at `v1.0.0rc1` (`f70990a`).
Retain the published tag. Review and acceptance precede stable promotion.

- Integrated typed single-metric requests, ordered comparisons, premise and unit checks,
  legacy replay labels, stricter candidate integrity checks, offline recovery and package fingerprints.
- Targeted checks passed for the original three prompts and the workbench at 1440 px.
- Frozen trial complete. Retain all misses. No training or live retrieval.
- Local regression passed. See [RC2 checks](docs/corrective-acceptance.md). Independent final review and stable approval remain open.

Last checkpoint 2026-12-19 IST. **1.0.0rc1 passed the local release gate.**
See [the consolidated acceptance report](docs/release-acceptance.md),
[review instructions](REVIEW.md) and [validation log](PROGRESS.md).

| State | Work | Acceptance and dependencies |
| --- | --- | --- |
| Done | Inspect starting state | Read existing CLI, storage, harness and tests. Baseline 190 offline tests, lint and dependency checks pass. Three existing FY2024 bundles. |
| Done | Financial integrity and history | Bind metadata and facts to source, prevent cutoff bypass, support multiple years from preserved snapshots, test comparisons and missing evidence. |
| Done | Providers and harness | Local and remote structured inference, bounded execution and replay. Reject unsupported answers, secret leaks, untrusted instructions and future calls. |
| Done | Evaluation and rewards | Versioned, independently anchored cases with verified evidence, hard gates, experiment comparison and adversarial tests. |
| Done | SFT and RLVR | Replay-filtered splits, executable training, environment, GRPO variants and ablations with math tests. Depends on verifier. |
| Done | Quantamental research | Exact factors, history, ranked cross sections and provenance with explicit coverage and timing. Depends on financial layer. |
| Done | Dashboard | Loopback-only app for ingestion, statements, comparison, tools, evaluation and factors. Verify browser and backend. |
| Done | Transformer validation | 300 CPU SFT updates. GRPO, Dr. GRPO and DAPO each made eight updates from one checkpoint. All four models verified 0/5 held-out. Confirmed distinct hashes and full token counts. |
| Done | Diagnose held-out failures | Original reports reproduced. Three copied tickers, two invalid schemas, 5/5 reference actions. SFT and RL weight hashes reproduced. Width control tested on train and dev only. |
| Done | Use trained transformers in the workbench | CLI and loopback dashboard answered and replayed the same training question. Checkpoint integrity and fixed server selection enforced. Trainer and dashboard agreed on all four development outcomes. |
| Done | Browser workflow checks | Verified offline ingestion, sparse and full comparisons, factors, the two cutoff policies, saved answers, benchmark evidence, replay, host decisions and matched runs in Chrome. |
| Done | Release checks | Chrome retained the selected cases and cost through a provider switch and a real run. Installed wheel matched all 32 files and passed HTTP acceptance. 441 Python tests, six UI tests, Ruff, formatting and both dependency checks passed. |
| Done | [Technical handover](docs/technical-handover.md) | Consolidated setup, deployment, evidence, algorithms, findings, limits and learning path. Checked local links and shell examples. |

## v1.0 sprint

| State | Priority | Acceptance |
| --- | --- | --- |
| Done | 1 · Company coverage | Name, ticker and CIK discovery, durable capture reuse, automatic annual selection, explicit gaps and progress. |
| Done | 2 · Terminal | Multi-issuer history, comparisons, charts and grounded questions from the workspace. |
| Done | 3 · Evidence explorer | Trace claims to operations and sources. Export and reproduce the result. |
| Done | 4 · Acceptance | [Live Chrome run](experiments/dynamic-review.md#live-chrome-acceptance) went from zero companies to six real filings. Reuse, reconciliation, six citations and 45 claims passed after restart. |
| Done | Time Machine | All twelve transitions passed on six live browser bundles. The earlier five-bundle run passed all ten. |
| Done | Analyst validation | Apple replayed four NVDA/NKE citations and a separate FY2024 NVDA/NKE/KO comparison on live captures. Four missing-evidence plans also passed per provider. |
| Incomplete | Native failure diagnosis | One early Apple failure could not be reproduced. Availability and generation errors are now distinct. Keep the failed observation. |
| Done | Fresh issuer acceptance | NVDA and NKE FY2024–26 and KO FY2024 ingested across separate validation workspaces. COST FY2024 correctly rejected under the existing multiple-concept rule. No change to the reference panel. |
| Done | Regression boundary | 470 Python and nine UI tests, Ruff, formatting and pip checks passed. See the [v1.0 roadmap](docs/research-roadmap.md#v10-sprint-status). |

The archived 0.1.0 [experiments](experiments/workbench.md) retain the negative held-out results.

## Portable financial execution

| State | Work | Acceptance |
| --- | --- | --- |
| Done | [Pre-change assessment](docs/core-assessment.md) | Reproduce saved cases locally, trace a comparison, bound independent findings. |
| Done | Portable records and proposal attribution | Structured decisions, original CPU action, validated calls, policy, scoped evidence and content-addressed ZIP. |
| Done | Historical replay, revalidation, rerun and interfaces | Python, CLI, loopback handler and UI transfer tests passed. Compatible and conflicting drift distinguished. |
| Done | Adversarial and isolated review | [Real comparison](experiments/portable-v1/profitability.zip) reproduced with wheel only. Checked changed inputs, hashes and resealed claims. |
| Done | [Local milestone acceptance](experiments/portable-v1/README.md#final-review-checkpoint) | Staged review copy passed 517 Python and 10 UI tests, formatting, lint and both dependency checks. Wheel and reference ZIP reproduce offline. Chrome and loopback scope recorded. |
| Local only | Historical reviewer transfer | `FEE-Portable-Execution-Review.zip` includes source, tests, five executions, wheel, recorded decisions, 12 earlier reports, checksums and `REVIEW.md`. See [checkpoint](PROGRESS.md#2026-12-18--portable-execution-review-copy). |
| Recorded limitation | Planner contribution | Scripted 20/20, frozen 0/20, constrained 1/10 host-assisted, references 10/10. No demonstrated uplift. No new training. |
| Unresolved | Apple adapter and external coverage | No proposal in the restricted attempt. A separate assisted success leaves the cause open. Native browser file selection and an independent second-machine reproduction remain unverified. |

## External constraints

| External check | Dependency and acceptance |
| --- | --- |
| Live Ollama and remote HTTPS | Requires an installed schema-capable Ollama model or an explicitly authorized endpoint and credentials. Verify a structured answer, evidence and replay. Transport tests used simulated responses. |
| Historical investment study | Requires dated security membership, corporate actions, prices and costs. The software produces formation inputs only. |

## Compositional financial execution

| State | Work | Acceptance |
| --- | --- | --- |
| Done | [Architecture inspection](docs/composition.md) | Trace selection, proof, execution, replay and six preserved filings. |
| Done | A · Profitability change | Six genuine filings, 12 independently checked operands, signed percentage-point changes, strict ranking, CLI and portable replay passed. |
| Done | B and C | MSFT alone met both conditions. GOOGL was unavailable at the historical cutoff, so no three-issuer rank was issued. Both ZIPs and independent checks passed. |
| Done | CLI, workbench and planning | Structured requests and two deterministic question forms. Tested three ZIPs in headless Chrome, including a filing graph and an empty-store revalidation. |
| Done | [Benchmark](experiments/composition-v1/README.md#evaluation) | Ten complete answers and six abstentions matched references. All 16 reproduced. Typed graph, scalar, tamper and text controls reported separately. |
| Done | Local regression and install | 588 Python and 11 frontend tests passed. Ruff, dependency checks, clean wheel isolation and all five legacy executions passed. |
| Local only | Historical reviewer transfer | `evidence/validation/composition-v1/FEE-Compositional-Execution-Review.zip` contains the wheel, source, tests, reference evidence, measured results, instructions and checksums. |
| Unverified | Independent replication | A second machine with DuckDB has yet to confirm this revision. File selection in Chrome was programmatic. No new model evaluation or training. |

## Final release candidate 1.0.0rc1

| State | Work | Acceptance |
| --- | --- | --- |
| Done | Annual reports, trends and interpretation | The v3 record adds typed report columns and per-filing checks. [Four examples](experiments/research-v1/README.md) reproduced, including an incomplete universe. |
| Done | Interface and portable integration | The complete loopback flow passed at 1440 and 560 pixels. Incomplete selections show predicate states. Offline reproduction and explicit revalidation passed. |
| Done | Research evaluation and study materials | [Study](docs/research-report.md), [case](docs/case-study.md), [portfolio](docs/portfolio.md) and [reading sequence](docs/study-roadmap.md). Six of eight answerable questions verified. Two of four negative reasons matched. |
| Done | Original release gate | 665 Python tests, 12 UI tests, lint, formatting and dependency checks passed. The pre-license reviewer kit reproduced all 12 original records. |
| Local only | Earlier distribution | Preserve prior kits and local receipts privately. They include material excluded from publication. |
| Done | Redistribution review | [Third-party notices](THIRD_PARTY_NOTICES.md) document the seven SEC objects, six accessions and terms. Excluded raw provider records, model derivatives and training exports. Keep these private pending a separate review. |
| Done | Redistribution checks | MIT metadata, notices and review profile. Targeted checks passed 33 locally and 31 in the extracted profile with two private-trace skips. Ten public records reproduced in isolation. |
| Done | Final attribution | `Copyright (c) 2026 Shashwat Verma` in the MIT license and package description. Installed author and both notices checked. |
| Done | [Filivra release source](docs/publication.md) | Prepared from the approved archive. Keep the package namespace, CLI, replay identifiers, MIT attribution and evidence unchanged. |
| Open · external | Replication and limitations | Independent DuckDB replay on a second machine, native picker behavior and the unresolved Apple planning failure remain unverified. The failed model and language trials remain on record. |
