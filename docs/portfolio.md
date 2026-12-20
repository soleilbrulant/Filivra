# Filivra

Python · DuckDB · SEC EDGAR · Decimal arithmetic · JavaScript · PyTorch

## Portfolio case study

**Problem.** An analyst repeats a profitability ranking at an earlier
cutoff. Silently dropping the company whose filing was unavailable would
change the winner. How can another analyst spot that omission and check
the calculation?

**Implementation.** I built a Python research engine that resolves
US-GAAP facts to original 10-K accessions, checks reporting periods and
filing eligibility, and evaluates typed calculations over a declared issuer
universe. The local workbench exposes the intermediate values and their
source references. A portable ZIP carries the request, calculation graph
and SEC response bytes so another analyst can recompute the outcome
offline.

**Demonstration.** In a [three-company comparison](../experiments/composition-v1/README.md),
Alphabet led FY2023–24 net margin improvement at +4.60 percentage points.
At 04:00 UTC on 2 November 2024, the same graph retained the two supported
changes and withheld the ranking. The [reproduction check](../experiments/check_composition.py)
lets a reviewer trace both decisions to the underlying facts.

**Research finding.** On [20 paired question variants](../experiments/portable-v1/README.md#frozen-planner-experiment),
the verifier accepted all 20 answers from scripted rules and none from
a tiny frozen transformer. I kept structured plans authoritative and
measured model proposals separately from host corrections. These small,
local experiments establish neither general model performance nor
historical data vintages.

[Technical case study](case-study.md) · [Source reading guide](study-roadmap.md)

## Résumé bullets

- Built a Python and DuckDB engine for SEC annual filings that checks
  issuer identity, accession, financial periods and units. Reconciled 63
  benchmark amounts against [nine original 10-Ks](../experiments/reference-review.md).
- Implemented typed computation graphs for financial trends, rankings
  and screening. Matched ten reference answers and correctly abstained in
  six cases on the [16-case composition benchmark](../experiments/composition-v1/results.json).
- Packaged SEC evidence and calculation dependencies for offline replay.
  Reproduced all 16 benchmark outcomes locally and verified a transferred
  [six-filing comparison](../experiments/composition-v1/README.md#installed-transfer)
  without the original database, network or model provider.
- Evaluated supervised fine-tuning, GRPO, Dr. GRPO and DAPO on a
  130,368-parameter CPU transformer. Diagnosed [zero verified answers on five
  held-out prompts per checkpoint](../experiments/workbench.md#held-out-failure-investigation)
  using reference actions, schema checks and token-level loss analysis.
