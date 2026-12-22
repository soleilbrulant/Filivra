# Filivra · 1.0.0rc1 release acceptance

Historical RC1 report. See [RC2 acceptance](corrective-acceptance.md) for the corrective candidate.

**19 December 2026 · Local release candidate accepted.** The source kit,
application wheel and independent reviewer kit carry the confirmed MIT credit
`Copyright (c) 2026 Shashwat Verma`. The grant covers original code and
documentation within the holder's rights. The third-party notices and
redistribution exclusions remain unchanged. Independent replication on
another machine remains open. The original local gate did not involve
publication, deployment, a paid service, a live SEC call or a training run.

[Reviewer commands](../REVIEW.md) · [Financial contract](research-execution.md) ·
[Research report](research-report.md) · [Publication steps](publication.md)

## What was established

A supported annual request can be turned into a typed calculation, checked
against a declared universe and cutoff, exported with its SEC inputs and
recomputed without the original database or an inference provider. An
incomplete universe prevents a final ranking, screen or report. These
findings apply to the tested profiles, issuers and fixtures. They do not
establish general interpretation quality, source authenticity or investment
performance.

The [reference trend](../experiments/research-v1/margin-trend.zip) gives
the following changes from FY2023 to FY2024. Arithmetic uses actual USD
amounts and 34-significant-digit decimal calculations. The table rounds
the margin differences only for display.

| Issuer | Revenue change, USD | Net margin change, percentage points |
| --- | ---: | ---: |
| AAPL | +7,750,000,000 | −1.3350 |
| MSFT | +33,207,000,000 | +1.8097 |
| GOOGL | +42,624,000,000 | +4.5970 |

The [full annual report](../experiments/research-v1/annual-report.zip)
contains 14 columns per issuer and 42 annual claims. All six balance sheets
reconciled under the stated equity definition. The saved screen uses
growth ≥10% and net margin >28%, selecting MSFT and GOOGL. The README
uses a stricter >30% threshold and selects MSFT alone. The missing-input
example adds NVDA to this specific store, retains three supported rows
and withholds the four-company answer.

## Engineering acceptance

The original qualification measured the engine before the licensing pass.
The new public set retains its runtime code. Historical private-only checks
below cannot be repeated from the public set.

| Check | Local observation |
| --- | --- |
| Regression gate | 665 Python tests passed in 79.47 s. 12 frontend tests and three JavaScript syntax checks passed. No additional training or live provider validation. |
| Static and dependency checks | Ruff lint and formatting passed. Development and isolated installed environments passed `pip check`. |
| Runtime | macOS arm64, CPython 3.12.5, DuckDB 1.5.6, HTTPX 0.29.0. Tests used pytest 9.2.0, Ruff 0.17.7 and Node 24.3.0. |
| Installation | A fresh virtual environment received copies of the eight locally available runtime dependency distributions. Pip installed the extracted reviewer wheel with the index disabled. The CLI returned `fee 1.0.0rc1`. |
| Source rebuild | Rebuilding from the extracted source with CPython 3.13.2, setuptools 84.0.0, pip 24.3.1 and `SOURCE_DATE_EPOCH=1797552000` produced a byte-identical wheel. All 38 runtime files matched the source. |
| CLI and Python | Executed the README workflow on the extracted source using the installed wheel. The preview matched the executed plan. CLI replay matched the saved trend digest, Python replay matched the full record and current revalidation reported `unchanged`. The example structured margins graph also executed. |
| Browser | Headless Chrome completed the loopback workflow at 1440 and 560 pixel window widths, including the installed wheel at 560. Searched the retained directory by CIK, reused AAPL FY2023, derived FY2022 offline, built and previewed a report, followed the intermediate margin to the filing and source hash, transferred the ZIP and checked current evidence. |
| Browser failures and repair | The first run showed final-sounding membership labels on an incomplete screen. The corrected inspector shows predicate states. Two subsequent browser starts timed out before evidence selection. After adjusting the isolated profile launch, the complete flow passed, including screening, missing data, an unsupported request and a cutoff refusal. |
| Earlier private compatibility | The pre-license reviewer kit reproduced 12/12 distinct records, comprising five v1, three v2 and four v3 records. Each used a new working directory, one ZIP and a non-editable installation. Full record equality includes refusals, one recorded provider failure and a separate host-assisted success. |
| Earlier private packaging | The two Apple ZIPs and 12 historical reports with 139 linked trace digests remain private. The public kits omit these files and two other decision logs. |

The transfer harness removes provider settings, rejects Python socket and
subprocess calls, checks its checkout-read guard and disables provider
generation. The normal DuckDB library is required. The tests are local
process-level controls. Native browser dialogs, OS-wide network isolation,
a fresh public-index resolution and independent DuckDB execution elsewhere
were not verified. The browser used programmatic file selection and
intercepted the generated download in memory.

## Financial and research acceptance

| Sample and method | Result |
| --- | --- |
| [Fixed v3 examples](../experiments/research-v1/README.md) | A standard-library checker followed 120 operand references across 66 claims, including repeated annual anchors, against source JSON and original statement transcriptions. |
| [Earlier graphs](../experiments/composition-v1/README.md) | 12, 12 and 10 operand visits for profitability, screening and the historical refusal. The installed benchmark matched 10/10 answers, 6/6 abstentions, 15/15 applicable time checks, 14/14 provenance checks and 16/16 reproductions. Nine invalid graphs and two altered records were rejected. |
| [Structured release controls](../experiments/release-v1/results.json) | Four controls reproduced. One second before 2025-02-06 05:00 UTC, GOOGL FY2024 blocked a complete balance-sheet report. At that instant it was eligible. Two resealed edits involving amounts and dependencies were rejected. |
| [Frozen text trial](../experiments/release-v1/questions.json) | 6/8 answerable prompts verified. The issuer-first report and an alternative ranking phrase were refused. All four negative prompts were refused, only 2/4 with the expected classification. No incorrect financial answer was issued on this sample. |
| Combined release controls and text trial | Ten issued records, including two structured abstentions, reproduced exactly. The scorer checked 82 annual claims and 148 operand visits. Six text refusals created no execution. Denominators overlap with other checks. |
| [Measurements](../experiments/release-v1/resources.json) | One warm-up and five measured rounds per workload. Median complete trend execution and export 868.6 ms, replay 1,218.7 ms. Peak process RSS 197.1 MiB. Timing was not a pass threshold. |
| [Recorded planner decisions](../experiments/portable-v1/README.md) | All 60 decisions re-scored. In 20 paired variants the scripted planner verified 20/20 and the frozen transformer 0/20. Constrained generation verified 1/10 with host assistance. Reference plans verified 10/10. No model advantage was established. |
| [Historical learning results](../experiments/workbench.md) | The small SFT, GRPO, Dr. GRPO and DAPO checkpoints each verified 0/5 on the same held-out issuer tasks. Neither memorized answers nor successful training updates demonstrate transfer. The earlier annual benchmark recorded scripted 24/24 and Apple 22/24 including host controls. The separate Apple adapter failure remains unexplained. |

The earlier private review reproduced the saved evaluations without fitting a
model, changing the criteria, retuning the grammar or repeating the
profiling experiment. Reference amounts were transcribed from the same
underlying disclosures independently of the execution code. Three familiar
issuers, two annual periods and a small set of questions cannot establish
broad reliability.

## Redistribution checks

The release tooling ran 33 targeted checks in the private development
tree. The extracted public profile passed 31 and skipped the two checks
that require private traces. The installed profile reproduced all ten
published ZIPs in isolation across v1, v2 and v3. Seven contain verified
positive examples and three retain explicit refusals. The six accessions,
source hashes and raw SEC bytes remain available. The release evaluator's
`--published-scores` path recounted the frozen planner scores without the
raw decisions. It cannot verify the historical prompt pairs.

These packaging checks supplement the original regression gate. They
do not represent new training, inference or independent replication.
See [third-party notices](../THIRD_PARTY_NOTICES.md) for the provider
restriction and why the original training records remain private.

## Release inventory and publication gate

| File | Purpose |
| --- | --- |
| `Filivra-1.0.0rc1-source.zip` | Filivra source tree with ten bounded examples. The transfer manifest is excluded from Git. |
| `Filivra-1.0.0rc1-review.zip` | Same public source with the application wheel. No raw model logs or learned checkpoints. |
| `wheelhouse/financial_evidence_engine-1.0.0rc1-py3-none-any.whl` | Application, benchmark anchors, browser assets, MIT expression, license and third-party notices. |
| `LICENSE` and `THIRD_PARTY_NOTICES.md` | Also inside each kit and the wheel. Retain the notices alongside the examples. |
| `examples/` | Standalone portable ZIPs for offline inspection, including [these four current fixtures](../experiments/research-v1/README.md#archive-digests). |
| `RELEASE-MANIFEST.json` and `SHA256SUMS` | Sizes and SHA-256 digests for the finished distributions. Each kit has its own `PAYLOAD-MANIFEST.json`. Final archive hashes are recorded externally to avoid a self-reference. |

The [packaging checks](../experiments/package_release.py) compare the
allowlisted files and wheel, scan nested text and evidence for credential
and private-path patterns, verify both notices and pin the 24 reviewed
experiment data files by SHA-256. Reviewed negative test strings remain. No live secret or private path was found
in the selected payload. This is a bounded inspection. Check the
[security guidance](../SECURITY.md) and [dependency inventory](third-party.md)
before distribution. The [third-party notices](../THIRD_PARTY_NOTICES.md)
record SEC attribution and restrictions on the historical model material.
The optional ML stack was not bundled or freshly installed. This review includes no external vulnerability audit.

The [technical case study](case-study.md), [source reading sequence](study-roadmap.md)
and [portfolio and résumé](portfolio.md) accompany the software.
See [release verification](publication.md) to identify the source tag or
check the separately built distributions.
