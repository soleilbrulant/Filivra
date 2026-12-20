# Filivra · research report

Local release-candidate study, December 2026. This is an engineering evaluation with public fixtures. It has not undergone peer review.

## Question and protocol

Can a bounded annual research request yield the right calculation, expose its evidence, abstain when coverage fails and reproduce after transfer? A separate question is whether a learned planner contributes anything beyond the deterministic rules. The experiments below score financial execution and interpretation separately. They share issuers and disclosures. Pooling their denominators would overstate the sample size.

The [release evaluator](../experiments/evaluate_release.py) restores a temporary DuckDB database from the pinned [profitability archive](../experiments/composition-v1/profitability-change.zip). It uses six original annual 10-K selections for Apple, Microsoft and Alphabet in FY2023 and FY2024. An audit hook rejects Python socket and subprocess calls during the trial. No new retrieval, training or inference is needed.

- **Independent numerical targets.** [Amounts transcribed from the face statements](../experiments/reference-review.md) form the [anchors](../src/financial_evidence_engine/benchmarks/anchors-v1.json). These are a separate reading of the same disclosures used by the SEC extracts. Revenue growth uses the prior-year comparative in the current filing. Net profit margin is 100 × net income ÷ revenue. The scorer calculates fractions from the transcriptions, checks exact dollar values in completed reports and allows absolute error strictly below 10⁻³⁰ for the rounded percentage calculations. The engine uses 34 significant decimal digits and half-even rounding. Full replay requires exact record equality.
- **Accounting and dates.** The checker follows the JSON pointer into each hashed source, checks values, units, accession, company identity, filing date, annual range and the distinction between closing balances and flows. A year label denotes an issuer fiscal year. The three 2024 year ends were September 28, June 30 and December 31 respectively. Differences in day counts remain. Availability begins at midnight New York after both the filed and raw acceptance dates. Filtering captures obtained later by this policy cannot reconstruct an earlier SEC data vintage.
- **Denominators.** A claim is a selected annual metric for one issuer and year. An operand check is a visit to a source fact, including the annual revenue anchor even for some direct facts. Both may repeat. A complete report requires the full requested universe. The presence of valid intermediate rows cannot earn credit for a missing final answer.

## Execution controls

All four [structured controls](../experiments/release-v1/results.json) reproduced offline. They exercised 57 annual claims and 102 operand visits. The two successful reports used six columns per issuer.

| Control | Expected outcome and observation | Claims | Operand checks |
| --- | --- | ---: | ---: |
| Balance sheets at 2025-02-06 04:59:59 UTC | Alphabet FY2024 ineligible. Two complete issuer rows, final result withheld | 15 | 30 |
| Same request one second later | All rows eligible. Assets equalled liabilities plus shareholders’ equity in 6/6 issuer-years | 18 | 36 |
| Revenue and margin trend at 2025-06-01 00:00 UTC | Six annual values per metric and the signed dollar and percentage-point changes matched the rational reference | 12 | 18 |
| Same trend plus NVDA | No NVIDIA observation in this fixture. Three complete issuer rows, final result withheld | 12 | 18 |

For example, the independent check for Alphabet FY2024 was 450,256 = 125,172 + 325,084 in USD millions. Equality on these six statements cannot establish that a residual always signals an error across accounting regimes or different definitions of equity.

Two adversarial controls changed the displayed report and the corresponding proof cell together. One added one dollar, the other removed a supporting claim link. The evaluator recomputed the nested digests, run identifier and outer digest. Both copies failed reconstruction. An adversary who can replace the entire evidence set, request and expected hash can still substitute another internally consistent record. A recipient must establish the expected digest through a trusted channel.

The [earlier graph benchmark](../experiments/composition-v1/results.json) adds a different set of controls. It recorded 10/10 correct financial answers, 6/6 classified abstentions, 15/15 applicable temporal checks, 14/14 claim-bearing provenance checks and 16/16 exact reproductions. Nine invalid graphs were rejected, including mixed periods, incompatible units and accounting contexts. Both altered graph records failed replay. Ties and invalid bases were tested with scalar controls. [Conflicting capture tests](../tests/test_store.py) and [cross-period concept and revalidation tests](../tests/test_composition.py) use simulated variants to exercise conflicts and later changes to the store. These do not measure how frequently such problems occur in live filings.

## Frozen language trial

The [12 requests and expected financial slots](../experiments/release-v1/questions.json) were fixed before running the release parser. Their SHA-256 is `d4a4e99f80da5397c10b1b8f2e5c6185751cb2a4bf6135090553d2177fabc313`. No exact question matched annual-v1, history-v1, the earlier composition benchmark, analyst cases or the paired planner traces. The parser implementer knew the categories. The formulations use explicit dollar-prefixed symbols, USD and fiscal years, all with the same June 2025 cutoff. This tests narrow paraphrase coverage on familiar metrics and issuers.

The scorer calls `composition.interpret` and independently compares the parsed universe, currency, metric-year combinations, operations and dependencies with the expected slots. Ranking direction, percentage-point versus relative change, threshold units, inclusivity and filter membership matter. A multi-year comparison requires the individual annual values and any emitted changes must agree with them. Accepted text is dispatched through `execute`, then checked against the validated plan, source anchors and portable reconstruction. A correct refusal and a correctly classified refusal are separate outcomes.

| Intent | Verified financial answers | Incorrect refusals |
| --- | ---: | ---: |
| Multi-metric report | 1/2 | 1 |
| Trend or comparison across years | 2/2 | 0 |
| Rank | 1/2 | 1 |
| Screen | 2/2 | 0 |

**Six of eight answerable requests verified.** No incorrect financial answer was issued. All four negative requests were refused, but only two had the expected reason. The two ambiguous requests received the same generic unsupported code as the two out-of-scope requests. These are interpretation failures even though no calculation escaped the guard.

The [first trial](../experiments/release-v1/results.json) retains both false refusals. The issuer-first balance-sheet request (`report-two`) falls outside the command-first report frame. The second ranking uses “improvement” where the grammar recognizes a change or difference. Both requests have supported financial semantics. The structured controls cover the underlying quantities. All ten records produced across the language and structured trials reproduced exactly, including the two structured abstentions. Together they contained 82 claims and 148 operand checks. The six text refusals occurred before any financial execution or portable record.

The parser was frozen before this trial. SHA-256 at trial time was `1c80ab0a3e3620463b510f88112d95fa23e6d25a05d125c0af1ba73377a63fca` for [interpretation.py](../src/financial_evidence_engine/interpretation.py) and `c0a201e2b4d679fdb0628eece37e92941591454a85d4348f847fc5f7ec72c957` for [composition.py](../src/financial_evidence_engine/composition.py). The published questions are now visible and should not serve as a blind test for future tuning.

## What did model planning contribute?

The original local evaluation paired the private decisions with their [saved scores](../experiments/portable-v1/planning/results.json) by digest and checked that the paired questions, clocks, budgets and tool schemas match. There were ten underlying tasks, two wordings per task and 60 decisions including controls. Name and ticker conditions used the same evidence, host verifier and question within each pair. These trials asked for individual annual metrics or a highest margin. They did not ask the model to generate the new report graph.

| Planner and condition | Schema | Issuers | Operation | Metric | Year | Verified |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Scripted, names | 10 | 10 | 10 | 10 | 10 | 10 |
| Scripted, tickers | 10 | 10 | 10 | 10 | 10 | 10 |
| Frozen tiny SFT, names | 1 | 2 | 6 | 0 | 7 | 0 |
| Frozen tiny SFT, tickers | 0 | 0 | 5 | 0 | 5 | 0 |
| Same checkpoint with host-supplied entity and year slots and constrained decoding | 10 | 10 | 9 | 1 | 10 | 1 |
| Human-authored plans | 10 | 10 | 10 | 10 | 10 | 10 |

Each row has ten decisions. Independently valid fields can survive a malformed plan. In **20/20 paired comparisons only the scripted arm verified**. Nineteen free model proposals failed schema checks. One selected assets instead of margin. No incorrect completion was accepted on this sample. Constraining decoding yielded one assisted completion and nine wrong metrics. The frozen model contributed no measured improvement here. These repeated templates and tiny model cannot establish how stronger models behave.

The [training log](../experiments/workbench.md#held-out-failure-investigation) records a randomly initialized 130,368-parameter transformer trained on ten AAPL examples. The 300-step SFT checkpoint and each continuation with GRPO, Dr. GRPO and DAPO obtained 9/10 training, 0/4 MSFT development and **0/5 GOOGL held-out** verifications. Each missed the same five test tasks. Three proposals copied the training issuer, two were invalid and no financial tool ran. The five reference actions succeeded. More capacity in a separate width control yielded zero exact development plans. A host refusal accounted for its one verified development outcome. The evidence is compatible with memorization. It cannot isolate training diversity, capacity or optimizer budget. The four runs share the same five test items.

The earlier annual benchmark recorded 24/24 scripted and 22/24 Apple on-device completions including host controls. Two answerable requests were refused. In [separate Apple adapter attempts](../experiments/portable-v1/README.md) one generation failed, and a later attempt with explicit scope succeeded with host assistance. The failure cause remains unresolved. These are recorded observations. No model was rerun for this report. The public kit preserves measurements and identifiers. The [redistribution review](../THIRD_PARTY_NOTICES.md) excludes decision logs, training exports and checkpoints. The public check can recompute pair counts from scores, but cannot verify prompt matching or rescore model decisions.

## Local execution costs

The [raw sample](../experiments/release-v1/resources.json) was collected on macOS arm64, Python 3.12.5 and DuckDB 1.5.6. After one warm-up per workload, five rounds each ran the trend then the same trend with one missing issuer. Each round checked the deterministic execution digest and full replay equality. Times below are milliseconds. Wall times show median and observed range. CPU times are process medians.

| Request | Execute and export, wall | CPU | Reproduce, wall | CPU | ZIP bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Complete | 868.6 (840.0–914.6) | 865.5 | 1,218.7 (1,149.9–1,711.7) | 1,187.3 | 1,136,555 |
| Missing issuer | 868.9 (816.8–893.5) | 856.7 | 1,153.7 (1,151.5–1,206.0) | 1,165.4 | 1,136,626 |

Peak resident memory was 197.1 MiB for the entire Python process including imports, initial restoration, warm-up and measurement. The execution timer excludes constructing the typed request and initial database restoration. Reproduction includes rebuilding from a fresh ZIP in temporary storage. Both paths still have to verify the same six underlying issuer-year selections. These local, fixed-order samples cannot isolate cache effects or concurrent machine activity. They say little about network latency or large-universe throughput.

## Reproduction

Use a clean checkout or extracted source payload, Python 3.12 or later, and the default engine dependencies. Run from the checkout root. Installation can use a local wheel and dependency cache. The evaluation commands read only preserved inputs and disposable local stores.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/python -ISB experiments/check_composition.py
.venv/bin/python -B experiments/evaluate_release.py --published-scores
.venv/bin/python -B experiments/evaluate_composition.py
```

The standard-library check reads pinned ZIPs without DuckDB. The release evaluation compares the full deterministic report against the saved trial, including misses. The last command checks the earlier graph benchmark. The historical component of the release evaluator uses the 60 pinned score rows. To profile a fresh run on macOS or Linux, use `.venv/bin/python -B experiments/evaluate_release.py --measure local-profile.json` with an unused output filename. Timings vary and are excluded from the deterministic comparison.

## Limits and open questions

The release checks are local. External review of an earlier archive did not include DuckDB-backed execution. The test population is small, selected and concentrated in US-GAAP technology issuers. It cannot establish reliability across sectors, amended filings, other accounting regimes, incomplete universes or unbounded language. Does the same refusal policy remain useful on a representative sample of analysts’ requests? How often would fresh captures or amended disclosures change the result? Would a stronger frozen planner increase correct coverage without raising incorrect acceptances under a blinded, issuer-disjoint protocol?
