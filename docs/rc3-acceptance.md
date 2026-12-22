# Filivra 1.0.0rc3 · corrective acceptance

RC3 is an offline research candidate for human scope review. Keep the
[RC2 trial](../experiments/corrective-v1/results.json) and [RC2 report](corrective-acceptance.md)
bound to `072adc90fac1f7fcfd105bda0346cba3c3ec9a9f`. Neither was rescored or edited.

## Decision boundary

A new single-metric question must match a complete [annual form](../src/financial_evidence_engine/interpretation.py)
after issuer resolution. The planner and host review use the same financial vocabulary,
list delimiters and period roles. The existing narrower graph interpreter handles
research forms. Paired questions require complete operand shapes and a compatible
connector. Unsupported requests may be refused by a graph error before execution
or by an analyst abstention without a claim. See [language examples](research-execution.md#language-boundary).

| Control | Expected and observed |
| --- | --- |
| Compare Apple and Microsoft FY2024 revenue in 2023 dollars. | Unsupported purchasing-power transformation. No conversion or extra reporting year. |
| How much revenue did Microsoft generate for Apple in FY2024? | Unsupported attribution. No issuer totals returned. |
| Show sales between Apple FY2024 and Microsoft FY2023. | Rejected ambiguous counterparty relationship. |
| Apple FY2024 revenue compared to Microsoft, asking how much higher | USD 145,913,000,000, with both accession-backed operands. |
| Apple FY2023 and Microsoft FY2024 revenue, explicitly paired | Two observations only. |
| Apple FY2024 net loss | Unsupported sign premise. |
| Complete plus narrow capture with conflicting net income | Offline workspace load rejected both insertion orders in simulated fixtures. |

[Generated controls](../tests/test_corrective.py) vary issuer order, metrics, monetary
basis, business and geographic restrictions and attribution. They include a fixture
provider that proposes ordinary consolidated reporting. [Recovery tests](../tests/test_coverage_recovery.py)
also check retained Apple data, concurrency and source integrity. The [cache contract](cache-recovery.md)
distinguishes materialized facts from eligible source captures. Coordinated removal
of both database scope references can still conceal a bundle.

## Independent review

The [reviewer's report](../experiments/review-rc3.md) separates two single-pass samples.
A 20-question preflight found four refusals of supported requests and a checker
mismatch. The reviewer separately found an ambiguity in paired requests.
We confirmed the ambiguity outside the scored cases, invalidated that runtime for
release and tightened the bridge between operands. The first regression run also
found an incorrect comparison of elapsed milliseconds across independent calls
(705 passed, one failed, two skipped). The new test checks nonnegative integer
timing on each invocation and exact equality of all other final fields.

Final freeze SHA-256 `3d072269c80c33208859255805c35201651ad7cca174f26e7f3e558d09f991ac`
uses the 38-file procedure in the RC2 report. The final Python identity is
`d470112a09baac84eed3742c9075882d86d8a2067ceb97ae54585bd68f9cd642`.
The fresh ten-question evaluation accepted four of five positives, rejected all
five unsupported questions and issued no wrong answer. It refused a valid same-year
two-company USD report with repeated revenue labels. The 30 new prompts had no
exact normalized wording overlap with one another or the 118 earlier annual,
history, release and corrective questions (lowercase ASCII letters and digits).
Shared issuers, evidence and known risk categories limit generalization. These small
trials measure deterministic execution only. Do not pool the two freezes.

## Local gates

- CPython 3.12.5 installed wheel, DuckDB 1.5.6, macOS. `python -B -m pytest -q -rs -p no:cacheprovider -o tmp_path_retention_policy=failed -o tmp_path_retention_count=0` passed 707 in 129.45 seconds. The two existing private-trace skips remain. `make check-ui` passed 13/13. Ruff lint and format passed (122 files checked for formatting). Dependency check passed.
- The [directory checker](../experiments/check_tickers.py) matched 10,338/10,338 symbols, 7,953 CIKs and 20,676 case bindings with 30 sample replays. All seven reserved symbols worked as structured inputs. Six fingerprint probes agreed and a Python source change was detected.
- Financial references covered 120 annual operand visits and four standalone profitability operands. Composition passed 10/10 financial, 6/6 abstention, 16/16 reproduction, 9/9 invalid graphs, 2/2 resealed adversarial cases, 14/14 provenance, 15/15 temporal and 5/5 arithmetic. The earlier release trial retained 6/8 verified, 4/4 withheld and 2/4 correct reasons.
- All ten original public ZIPs reproduced offline. Three additional local RC1 mistakes and four locally preserved RC2 controls (including both original review failures) reproduced exactly. Their revalidation reports showed historical scope. Six were unchanged and the sign-premise refusal had no validated plan.
- Headless Chrome at 390 and 1440 px passed directory discovery, history, report, filing, transfer, gap, pairing, sign premise, both new refusal paths, screen, missing evidence and cutoff controls. This is a loopback test with retained sources and programmatic file selection.

## Remaining limits

Historical reproduction can replay an earlier semantic error. The original record
retains its historical verification fields. Review its engine version and use a new
execution to apply current policy. A correct calculation and a grammar match alone
cannot establish intended meaning. Use typed requests for unsupported wording when
the requested operation is representable. Review issuer scope, fiscal labels, currency
and operation before relying on a result. No live SEC retrieval, paid inference or
training took place. Previous [negative model findings](research-report.md) stand.

See [review commands](../REVIEW.md) and [distribution verification](publication.md).
No merge or stable tag is authorized by this report.
