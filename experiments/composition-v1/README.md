# Composed annual execution · local acceptance, 18 December 2026

[Contract and examples](../../docs/composition.md) · [Statement transcriptions](../reference-review.md)
· [Benchmark definitions](benchmark.json) · [Measured results](results.json)

## Review the saved executions

Run from the checkout or extracted review root. With just Python's standard
library, the [fixture checker](../check_composition.py) verifies the pinned
ZIPs, follows the SEC pointers and compares the operands and calculations
to separately transcribed original filings. This path does not invoke Filivra
or DuckDB. Use the installed engine for the other commands.

```sh
python3.12 -ISB experiments/check_composition.py
S=experiments/composition-v1
.venv/bin/fee reproduce "$S/profitability-change.zip" \
  --sha256 3233f707eef7ac2c4dadc69e8f91197f3ba763c0a4ddf63e55c26d6bff04aa98
.venv/bin/fee reproduce "$S/growth-and-margin.zip" --full
.venv/bin/fee reproduce "$S/historical-cutoff.zip" --full
.venv/bin/python -B experiments/evaluate_composition.py
```

### A · Rank by FY2023–24 change in net profit margin

[Graph](profitability-change.json) · [Execution ZIP](profitability-change.zip)

The declared universe is AAPL, MSFT and GOOGL. The filing cutoff is
2025-06-01 00:00 UTC. Each issuer's annual margin uses net income divided
by revenue times 100. The ranking uses the signed difference of stored
percentages. The displayed values below were rounded separately.

| Rank | Issuer | FY2023 | FY2024 | Change in percentage points |
| ---: | --- | ---: | ---: | ---: |
| 1 | Alphabet | 24.01% | 28.60% | +4.60 |
| 2 | Microsoft | 34.15% | 35.96% | +1.81 |
| 3 | Apple | 25.31% | 23.97% | −1.33 |

For example, Apple's change is `100 × (93736/391035 − 96995/383285)`.
Subtracting the two displayed margins would give a different answer. The
1,134,668-byte ZIP carries six annual bundles and seven distinct SEC objects.
The checker confirmed all twelve operand references.

### B · Filter on two FY2024 conditions

[Graph](growth-and-margin.json) · [Execution ZIP](growth-and-margin.zip)

At the same cutoff, require revenue growth of at least 10% **and** net
margin of at least 30%. Each growth rate uses the comparative revenue
within the FY2024 10-K. Of three fully covered companies, only Microsoft
qualified. Microsoft had 15.67% growth and 35.96% margin. Alphabet passed
growth at 13.87% but missed the margin threshold at 28.60%. Apple had
2.02% growth and 23.97% margin. Twelve operand references passed, counting
revenue in both calculations.

### C · Apply an earlier filing cutoff

[Same graph as A](profitability-change.json) · [Execution ZIP](historical-cutoff.zip)

At 2024-11-02 04:00 UTC Apple was exactly eligible and Microsoft already
eligible. Alphabet's FY2024 filing became eligible on 2025-02-06 at
05:00 UTC. The request abstained with `filing_after_cutoff`. Its five
eligible margin claims and ten operand references remain inspectable.
The record contains no rank for any issuer. The benchmark also withholds
the ranking one second before Alphabet's boundary and issues it exactly
at that boundary. Enabling the capture gate at the June 2025 cutoff
produces no eligible observations. All source captures date to December 2026.

## Evaluation

The [offline runner](../evaluate_composition.py) reconstructs a disposable
store from A, executes structured requests and checks fresh ZIPs against
their full records. By default it compares the recomputed report with
`results.json`. To write a separate run, use `--output` with a new filename.
Only the original requests and clock enter execution. Expectations stay in
the review scripts and benchmark. Answers use integer amounts and rational
references from [statement anchors](../../src/financial_evidence_engine/benchmarks/anchors-v1.json).
Monetary strings must match exactly. For the measured ratios and percentages
the absolute error limit is strictly below 10⁻³⁰ in output units. Replay
requires exact equality of the serialized content after canonicalization.

| Check | Local result | Denominator |
| --- | ---: | --- |
| Correct numerical or predicate results | 10/10 | Completed reference answers including order and tie policy where applicable |
| Correct coverage | 16/16 | Ten complete, four partial and two entirely unavailable |
| Abstention and failure classification | 6/6 each | Ineligible filings, unavailable snapshots, absent issuer evidence or mismatched reporting currency |
| Temporal decisions | 15/15 | Records with claims or a clock exclusion |
| Provenance | 14/14 | All claim-bearing records, 88 operand checks including repeated inputs |
| Portable reproduction | 16/16 | Includes six recorded abstentions |
| Invalid graph rejection | 9/9 | Context, periods, units, dependencies, graph limits, partial ranking and unknown operations |
| Resealed modifications detected | 2/2 | Fabricated intermediate value and substituted ranking edge |
| Arithmetic controls | 5/5 | Five points, 25% relative growth, zero and negative bases and competition ties |
| Text interpretation | 6/6 | Two exact supported forms and four explicit rejections, scored separately |

The controls for equal ranks and invalid denominators are scalar examples.
Separate unit tests exercise these paths with simulated filings. NVIDIA's
missing rows reflect the six-bundle review panel only. The engine made
no claim about whether those disclosures exist elsewhere.

## Verification boundary

- The full Python suite passed 588 tests in 67.37 seconds. All 11 frontend
  tests, three JavaScript syntax checks, Ruff lint, formatting of 67 Python
  files and dependency checks passed.
- A real local headless Chrome session used a temporary profile, the
  installed workbench and all three ZIPs. It inspected the exact change,
  opened a source graph with an accession, revalidated against an empty
  workspace, displayed the filter threshold and identified the cutoff
  exclusion. The harness supplied browser File objects. The native file
  chooser was outside this test.
- Six genuine issuer-years give a small reproducibility demonstration.
  The results depend on the supplied universe, historical filing policy,
  USD amounts and the documented US-GAAP mappings. Neither hash agreement
  nor the separate rational calculation authenticates the sources.
  The ZIP contains SEC API bytes and links to original filings, without HTML.
- There was no fresh model inference or training. [Earlier planning failures](../portable-v1/README.md#frozen-planner-experiment)
  remain intact. The frozen model verified 0/20 unassisted. The host-constrained
  result was 1/10. All four tiny checkpoints failed all five held-out cases.
  The unresolved Apple failure and a separate assisted success remain
  distinct. This benchmark cannot establish a model contribution.
- Local DuckDB-backed checks do not replace independent replication. The
  earlier external review covered the previous kit and lacked DuckDB.

## Installed transfer

The local Filivra wheel `0.1.0+composition.1` matched all 37 runtime files.
With Python 3.12.5, DuckDB 1.5.6 and HTTPX 0.29.0 installed, the only
file in a new working directory was a renamed copy of A. The process used
a cleared environment, disabled model generation and tested Python audit
guards on socket and subprocess creation and original project file reads.
Reproduction attempted none of those operations. The entire parsed JSON
matched the saved record, including its graph, issuer coverage, cutoff and
verification fields. The execution digest is
`d893959f09fc77ce9dd9127685d88d9412a066cf66579105170b24742a5ef47b`.
This checks local relocation with test instrumentation. It does not establish
OS-level isolation or cross-platform compatibility.

The same installation reproduced all five retained v1 executions exactly,
including the failed Apple attempt. The reader accepted the original v1
engine tag without reinterpreting its requests as composed operations.
The original reviewer archive stays private. See the [public review guide](../../REVIEW.md)
for the retained records.
