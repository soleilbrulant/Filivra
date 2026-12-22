# Filivra 1.0.0rc2 corrective acceptance

22 December 2026 · Local candidate for independent review. The base is
[RC1](release-acceptance.md) at `f70990a282fd70f8862ea81d87b6467581a40bbf`.
No stable tag or merge is approved.

## Defects and evidence

| Gate | Local result | Reproduction |
| --- | --- | --- |
| Financial intent | PASS. FY2024 Apple revenue 391,035,000,000 USD (0000320193-24-000123) less Microsoft 245,122,000,000 (0000950170-24-087843) gives 145,913,000,000. Paired FY2023 Apple / FY2024 Microsoft returns exactly two observations. Presumed Apple net loss is refused. | [Regression cases](../tests/test_corrective.py) and [contract](research-execution.md#ordered-requests) |
| Structured symbols | PASS. All 10,338 unique symbols across 7,953 CIKs matched plan and graph. 20,676 case bindings include JAN, OR, NOV, BY, INR, DEC and VS. Ten sampled symbols across three routes produced 30 replays. This checks identity handling, including absent data. | [Directory checker](../experiments/check_tickers.py) |
| Cached statements | PASS. With retrieval blocked, one FY2024 Apple revenue fact expanded to eight measures. Two concurrent requests inserted once. FY2016 retained a genuine gap. Tests include missing or corrupt sources, incompatible currency, conflicts and filing and capture boundaries. | [Recovery cases](../tests/test_coverage_recovery.py) and [policy](cache-recovery.md) |
| Experiment identity | PASS. Six matching checkout and installed probes, including unrelated working directories and a decoy Swift source. Changed Python source detected. Prior identifiers retained. | [Fingerprint policy](fingerprints.md) |
| Historical isolation | PASS. All ten published archives reproduced with the installed package in isolated child processes. Three local RC1 counterexamples also reproduced exactly and revalidated with `legacy_recorded_scope_only`. | [Transfer guide](../REVIEW.md) and [replay policy](portable-execution.md) |

Independent development probes found dropped geographic and currency qualifiers,
ambiguous growth intervals, punctuation problems and damaged indexes hiding conflicts.
The corrections preceded scoring. A valid graph alone cannot certify interpretation.
Integrity checks cannot establish SEC authorship or detect every coordinated deletion.

## Frozen independent evaluation

The [protocol](../experiments/corrective-v1/SEMANTIC-PROTOCOL.md) and
[76 cases](../experiments/corrective-v1/semantic-v1.json) preceded the implementation
review. One offline run used CPython 3.12.5 and DuckDB 1.5.6 in 85.062 seconds.
The [scored rows](../experiments/corrective-v1/results.json) preserve the misses.
No model inference or subsequent tuning took place.

| Measure | Observed |
| --- | ---: |
| Incorrect acceptances / all prompts | 0/76 |
| Interpretation | 72/76 |
| Issuer-period scope | 45/48 |
| Verified answerable questions | 39/40 |
| Issued calculations | 39/39 |
| Correct refusals under the protocol | 33/36 |
| Failure classifications | 25/36 |
| Evidence checks | 46/46 |
| Portable reproduction | 60/60 |

39 records answered, 21 withheld and 16 requests stopped before execution.
Case d12 incorrectly refused relative operating cash flow wording. Cases b01 and
b02 rejected reserved symbols in prose before lookup. Case b04 withheld an
INR conflict at a different stage than expected. Eleven failure labels missed.
Use structured requests for reserved symbols. No perfect classification or
general language guarantee follows from zero incorrect acceptances.

The 38 runtime files are bound by SHA-256
`f1cf36cc61404a529a1dadad7898f08aaab1f332ce70234eed9ade14318ae318`
over UTF-8 sorted two-space-indented JSON with a trailing newline, `package`
(version), both `code_identity()` fields and `files` mapping each repository-relative
`src/` file path to its SHA-256 hex digest. Python code identity is
`14db35e1177ce4e81fa570f73f34c28686cbbe0c1a4ca5a184884b930850f8d3`.

## Integration

- Installed wheel with extracted tests on macOS. `python -B -m pytest -q -rs -p no:cacheprovider -o tmp_path_retention_policy=failed -o tmp_path_retention_count=1` passed 702 in 102.96 seconds. Two existing skips require excluded native and planner traces. The first run exhausted storage (636 passed, two skipped, one failure and 65 errors). Only temporary-directory retention changed.
- `make check-ui` passed 13/13. Ruff lint and format passed (118 formatted files). Dependency check found no broken requirements.
- Isolated Chrome at 390 and 1440 pixels passed discovery, history, filing review, transfer, directed gap, paired selection, premise, screening, refusal and cutoff checks. A concurrent mobile run lacked a completion marker. Its standalone retry passed. Tests use retained data and programmatic file selection.
- Annual reference checks covered 120 operand visits. The earlier graphs covered 12, 12 and 10. Standalone profitability checked four operands and five snapshots. Composition scored 10/10 financial, 6/6 abstentions, 16/16 replay, 15/15 temporal, 14/14 provenance, 9/9 invalid graph, 5/5 arithmetic and 2/2 resealed adversarial cases.
- The earlier language baseline retained 6/8 verified, 4/4 refusals and 2/4 reasons. The 60 published planner scores are a recount. Private model outputs remain excluded. The [negative learning results and Apple adapter limitations](research-report.md) stand. No training, live retrieval or inference was needed.

## Distribution and review

[Build and verify](publication.md) the source ZIP, wheel and reviewer ZIP with the
[review procedure](../REVIEW.md). The source inventory excludes local receipts,
databases, private traces and credentials. The release manifest and SHA256SUMS
travel separately to avoid self-reference. Check their digests against a trusted
delivery record. Historical filing eligibility does not reconstruct source vintages.
Independent final change review and stable approval remain pending. The independent
prompt study is limited to this corpus and does not substitute for that review.
