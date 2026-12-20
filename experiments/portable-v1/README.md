# Portable execution review · 18 December 2026

This is a local replication package. For setup and the request contract see
[portable execution](../../docs/portable-execution.md). For the pre-change
review boundary see [core assessment](../../docs/core-assessment.md).

## Reproduce the measurement

With this revision installed, run from the repository or review kit root.

```sh
.venv/bin/fee reproduce experiments/portable-v1/profitability.zip \
  --sha256 67151e858815f6b5f8bd4d1998c87219c13100bee9a4de5aed5d5e9921776955
.venv/bin/python -IB experiments/check_portable.py experiments/portable-v1/profitability.zip
```

The first command needs only the ZIP and installed Filivra. The second checks
[transcribed statements](../reference-review.md) and follows four JSON
pointers in the actual SEC bytes. Both run offline. The public distribution
includes score records only for the model trials described below. See the
[redistribution boundary](../../THIRD_PARTY_NOTICES.md). The original
private review included additional records that cannot be re-scored from
this public kit.

| Preserved case | Inputs | Result |
| --- | --- | --- |
| [Profitability](profitability.zip) | Scripted comparison, FY2024, filing clock at 2025-06-01 00:00 UTC | Two claims, five distinct SEC responses. Both filing reconciliations passed. |
| [Alphabet](alphabet.zip) | Human-authored Plan, same period and cutoff | 28.60% margin. Provides the third issuer for the paired experiment. |
| [Unsupported](unsupported.zip) | Request for a future share price | Explicit refusal with no tools, evidence or claim. |
| Apple adapter (private) | Two separate reruns on the profitability evidence | Generation failed in the restricted environment. A separate local attempt outside it proposed the requested scope and passed. The prompt supplied the tickers. Both are retained locally. |

Original filings used to check the first comparison, in USD millions

| Issuer | Fiscal year ended | Available from UTC | Net income | Revenue | Margin |
| --- | --- | --- | ---: | ---: | ---: |
| [Apple](https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm) | 2024-09-28 | 2024-11-02 04:00 | 93,736 | 391,035 | 23.97% |
| [Microsoft](https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm) | 2024-06-30 | 2024-07-31 04:00 | 88,136 | 245,122 | 35.96% |

The request compares issuer fiscal years, with different period ends. Margin
is 100 × net income / revenue. The artifact includes exact SEC API responses
and filing references. It contains no HTML filing copy. The measurement
reused saved bytes and prior statement transcriptions without a fresh SEC call.

## Local acceptance scope

- A new Python 3.12.5 environment installed a wheel built from this revision,
  with DuckDB 1.5.6 and HTTPX 0.29.0 from locally available dependencies.
  The 895,549-byte profitability ZIP was copied alone to an empty working
  directory and renamed. The process started with a minimal environment.
  Python audit hooks denied network sockets, provider subprocesses and opens
  of the source repository outside the test and install locations. The socket
  denial was checked. Model generation was disabled. The full reproduced JSON
  matched the recorded object exactly, including dependency graphs.
- Reproduced FY2023–24 growth for AAPL and MSFT, FY2024–25 margins for
  NVDA and NKE and the three-issuer FY2024 margin ranking using separate
  genuine preserved captures. The latter two dynamic issuers' original filing
  references are in [dynamic review](../dynamic-review.md). Their captures
  are outside the small transfer sample.
- One second before Apple's eligibility boundary the execution abstained.
  At the boundary it returned the reported net income. A 2025 cutoff with
  retrieval gating excluded the later capture. All three decisions replayed.
- Adding a compatible observation changed current evidence coverage.
  A conflicting observation blocked current verification. The original ZIP
  still reproduced. These drift mutations used synthetic unit-test inputs.
- In Chrome, the scripted question showed both margins, accessions and
  passing tool and answer replay. Native file chooser automation was
  unavailable. Installed loopback HTTP tests separately downloaded and
  uploaded a genuine ZIP, revalidated, created a new scripted run, rejected
  damaged input and reproduced into an empty workspace. That workspace
  correctly reported current data unavailable. Node tests exercised the
  view handlers with a DOM double.

This is local validation. The earlier independent review had no DuckDB
runtime and did not evaluate this transfer implementation. The Python
guards are test instrumentation, not an operating-system security boundary.

## Frozen planner experiment

[Code](../planner_substitution.py) · [results and per-task metrics](planning/results.json)

There are ten underlying tasks, **20 distinct question strings and 60
decisions**, including repeated controls. Three FY2024 templates ask for
margin, net income and growth. Each substitutes Apple (training issuer),
Microsoft (development) and Alphabet (held-out). One additional comparison
asks for the higher margin between Apple and Microsoft. These exact strings
were absent from the saved training export and original benchmark definitions.
The original prompt still contains issuer aliases. No claim about pretraining
novelty or population generalization follows.

A uses names and B supplies explicit ticker symbols. Both use the same
scripted rules or the same frozen tiny SFT checkpoint and greedy decoding.
C uses the explicit question and a greedy prefix mask for 24 operation/metric
combinations plus abstention. It supplies the issuer and year slots using the
host parser. D supplies a human reference plan. Only the scorer sees the
reference amount and target. All trials use the same two source archives,
cutoff and financial verifier. A rejected plan never earns completion.

| Arm | Schema | Issuers | Operation | Metric | Year | Verified | Guarded | Total ms | Tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Scripted A | 10 | 10 | 10 | 10 | 10 | 10 | 0 | 704 | — |
| Scripted B | 10 | 10 | 10 | 10 | 10 | 10 | 0 | 806 | — |
| Frozen A | 1 | 2 | 6 | 0 | 7 | 0 | 1 | 481 | 3,303 |
| Frozen B | 0 | 0 | 5 | 0 | 5 | 0 | 0 | 330 | 3,261 |
| C, host constrained | 10 | 10 | 9 | 1 | 10 | 1 | 9 | 657 | 3,384 |
| D, reference | 10 | 10 | 10 | 10 | 10 | 10 | 0 | 797 | — |

Each row has ten trials. Slot accuracy credits independently valid fields
retained from malformed plans, so a slot count can exceed the schema count.
Operation is report or ranking, scored separately from the financial metric.
Latency sums recorded agent times and excludes later review. Failed plans
typically ran fewer tools. Tokens are prompt plus completion when available.
The harness accepted zero incorrect answers on this small sample.

Nineteen unconstrained model proposals failed schema validation. The only
parseable one chose assets instead of margin. Supplying ticker strings alone
did not restore performance. C fixed structural validity but missed nine
metrics. Its one verified Alphabet income answer was host-assisted. This
experiment establishes no uplift over deterministic planning. It does not
isolate model capacity from the very small training set. The [earlier
four 0/5 held-out outcomes](../workbench.md) remain unchanged. The two Apple
adapter attempts are separate from this experiment. Their differing outcomes
do not establish the cause of the failure.

The historical run used torch 2.14.0, transformers 5.18.0 and tokenizers
0.23.2. Its model and tokenizer fingerprint is
`6c5105fae9bea61bcdf4a9e9a6f79d7dad750630cd6bb6f90cbe02e24bbb6a38`.
Raw decisions, training exports and weights are private. Use
`python -B experiments/evaluate_release.py --published-scores` to check
the archived totals alongside the release trial. This cannot revalidate
the original model inputs or the paired prompts.

## Final review checkpoint

The portable execution milestone passed local acceptance with engine
`0.1.0+execution.1` and schema `fee-execution-v1`. The original review kit is private. The table records that earlier check.
Follow the current [public review guide](../../REVIEW.md) for reproduction.

| Check | Measured result |
| --- | --- |
| Staged review source | 517 Python tests passed in 27.84 s with pytest 9.2.0. All 10 frontend tests and three syntax checks passed with Node 24.3.0. |
| Packaging | Ruff 0.17.7 lint and formatting passed on 63 Python files. Both development and installed runtime dependency checks passed. All 36 runtime files matched source, wheel and installation. |
| Offline comparison | 895,549-byte ZIP, five SEC objects, four reconciled operands, two matching claims. Tool, answer, temporal, evidence integrity and claim checks passed. Full JSON equality included the dependency graphs. |
| Controls | The Alphabet reference returned 28.60%. The unsupported case reproduced a refusal. Two additional Apple ZIPs retain the failed and assisted runs separately. |
| Review material | 60 paired decisions are linked to the measured report. The 12 earlier workbench reports validated against their own summaries and 139 trace digests. These older traces still require the original evidence store for full financial replay. |
| Sanitization | Checked payload names, relative links, hashes and nested ZIP and wheel contents. No private paths, personal contact identity or live credentials were found. Synthetic security test strings remain. |

The [portable guide](../../docs/portable-execution.md#defensive-limits-and-trust)
defines resource and trust boundaries. Reproduction is limited to the recorded
annual scope, policy and supplied evidence. There is no independent proof of
source authenticity, complete coverage or historical data vintages. Current
revalidation requires a separate store. A fresh provider run is a new decision.

**Remaining limits** include the unresolved Apple generation failure, unverified
native browser file selection, and no independent second-machine validation
of this revision. The frozen planner showed no improvement over scripted
rules. Constrained success used host-supplied fields. All four earlier
checkpoints remain at 0/5 held-out. Re-scoring uses recorded outputs and
cannot establish model generalization, reproduce private reasoning or explain
the failed provider attempt. Live remote and Ollama inference remain outside
this offline acceptance. No additional model training or inference was run
for the final package checks.
