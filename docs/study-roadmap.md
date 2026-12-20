# Code-reading roadmap

Follow one [annual profitability ranking](../experiments/composition-v1/profitability-change.json)
from original disclosures to offline reproduction. Then switch to a
[single-metric execution](../experiments/portable-v1/profitability.zip) to
study the optional planner. The ranking runs without a model.

After [installation](../README.md), run from the source checkout with
the environment active. These commands need no live SEC access or weights.

```sh
python -ISB experiments/check_composition.py
fee reproduce experiments/composition-v1/profitability-change.zip --full
fee reproduce experiments/composition-v1/historical-cutoff.zip
fee plan 'Show revenue and net profit margin trends for $AAPL and $GOOGL from FY2023 to FY2024 in USD.'
```

## 1 · Follow the evidence

| Step | Source and entry points | What to check |
| --- | --- | --- |
| 1. Financial statements | [Original 10-K review](../experiments/reference-review.md) → [annual anchors](../src/financial_evidence_engine/benchmarks/anchors-v1.json) | Divide Apple's FY2024 net income by net sales. Distinguish both duration facts from period-end assets. Reconcile assets with liabilities plus equity. |
| 2. SEC discovery | [workspace.py](../src/financial_evidence_engine/workspace.py) `Workspace.search`, `coverage`, `ensure` → [coverage.py](../src/financial_evidence_engine/coverage.py) `search_directory`, `SourceCache`, `Selection` | Follow a ticker to a CIK. Separate candidate years from evidence sufficient for a metric. |
| 3. Acquisition | [sec_client.py](../src/financial_evidence_engine/sec_client.py) `SECClient.get_json` → [evidence.py](../src/financial_evidence_engine/evidence.py) `EvidenceSession.fetch`, `_load` | Inspect HTTP allowlisting, rate limits, retry and byte bounds. Follow the URL, retrieval timestamp and SHA-256 into the manifest. |
| 4. XBRL and time | [analysis.py](../src/financial_evidence_engine/analysis.py) `analyze` → `_entries`, `_select_filing`, `_available_from`, `_select_fact` | Join SEC-extracted US-GAAP facts to EDGAR submissions by accession. Compare the fiscal interval, filing date, raw acceptance time and next-day New York boundary. |
| 5. Persistence | [store.py](../src/financial_evidence_engine/store.py) `validate_bundle` → `ingest` → `annual` → `AnnualEvidence.metric` | Trace decimal strings into DuckDB. Find the cross-snapshot conflict check, the optional `observed_only` capture gate and the requirement for co-present operands. |

## 2 · Execute, inspect and reproduce

6. **Enter through the contract.** Follow [CLI dispatch](../src/financial_evidence_engine/research_cli.py)
   `_execution` into [execution.py](../src/financial_evidence_engine/execution.py)
   `execute` and `_composed_record`. Locate the original request, normalized
   cutoff, validated plan and evidence inventory. Compare a structured
   [two-metric trend](case-study.md#ask-a-follow-up-using-the-same-evidence)
   built by `composition.report` with text interpreted by `composition.interpret`.
   In [interpretation.py](../src/financial_evidence_engine/interpretation.py),
   follow `parse_research` through `_scope` and `_frame`. Look for a
   missing currency and an unsupported modifier in the rejection paths.
7. **Read the directed acyclic graph.** In [composition.py](../src/financial_evidence_engine/composition.py)
   follow `Composition.parse` → `Node.parse` → `Composition.schedule` →
   `_signature`. Compare the JSON order with `proof.order`. The depth-first
   traversal visits `current` first because `change` takes the newer input
   first. Check cycle rejection and the output units in `Series`. In
   `fee-composition-v2`, the terminal report keeps each column's type.
8. **Compute.** Follow `evaluate` → `_leaf` and `_compute` → `_period_check`,
   `_change` and `_rank`. Explain why 20% to 25% gives +5 points or +25%
   relative growth. Compare [screening predicates](../experiments/composition-v1/growth-and-margin.json)
   with [incomplete coverage](../experiments/composition-v1/historical-cutoff.zip).
9. **Trace a claim backwards.** In the full ranking record,
   `proof.nodes.leaders.rows.GOOGL.claims` points to `proof.claims`
   entries 2 and 5. Follow `percentage` → `ratio` → `net_income` and
   `revenue` in each claim's nodes. Compare `store.selection_checks`,
   [analyst.py](../src/financial_evidence_engine/analyst.py) `_check_measurement`
   and [proof.py](../src/financial_evidence_engine/proof.py) `claim_graph`.
   [The checker](../experiments/check_composition.py) `inspect_claims` follows
   JSON pointers into the archived bytes.
10. **Transfer.** In [portable.py](../src/financial_evidence_engine/portable.py)
    trace `_pack`, then `reproduce` → `_historical` → `_members` → `_restore`
    → `execution.rebuild_record`. Locate the canonical equality check.
    Find the version dispatch for the original ranking (`fee-execution-v2`)
    and the follow-up report (`fee-execution-v3`). `restore_workspace`
    creates a fresh persistent store. `revalidate` compares current data.
    `rerun` requests a new single-metric provider decision.
    See [drift tests](../tests/test_portable.py)
    and [workbench inspection](../src/financial_evidence_engine/static/research.js)
    via `compositionView`.

## 3 · Separate interpretation, verification and learning

11. **Planner and agent.** Compare [planning.py](../src/financial_evidence_engine/planning.py)
    `ScriptedModel.respond` with [providers.py](../src/financial_evidence_engine/providers.py)
    `AppleModel.respond` and [Swift](../native/Planner.swift) `Request.schema`.
    Follow `Plan.parse`, `Plan.response` and `review_proposal` through
    `analyst.run_agent`. Inspect `Budget`, `RunState.validate`, `_tool_result`,
    `_finish` and `execution._attribution`. [traces.py](../src/financial_evidence_engine/traces.py)
    `replay_record` reruns recorded decisions against a supplied store.
12. **Evaluation and verifiable rewards.** Read [benchmark.py](../src/financial_evidence_engine/benchmark.py)
    `prepare` and `Truth.expected`, then [evaluation.py](../src/financial_evidence_engine/evaluation.py)
    `evaluate` and [rewards.py](../src/financial_evidence_engine/rewards.py)
    `score`. Find the checks a correct amount with a false citation would
    fail. [FinancialEnvironment.step](../src/financial_evidence_engine/environment.py)
    uses the same verifier for a single plan action. Compare the separate
    [composition evaluator](../experiments/evaluate_composition.py) `answer_matches`,
    `lineage` and `corruption`.
13. **Supervised fine-tuning.** [datasets.py](../src/financial_evidence_engine/datasets.py)
    `export_verified` and `check_partitions` filter trajectories and guard
    issuer splits. Contrast the [linear policy](../src/financial_evidence_engine/training.py)
    `Policy.decide` with [tiny GPT-2 construction](../experiments/make_tiny_model.py)
    `create`. In [transformer.py](../src/financial_evidence_engine/transformer.py)
    compare `Transformer.sample` with `logps`. The [trainer](../experiments/train_transformer.py)
    `optimize` minimizes mean negative log probability on completion tokens
    including the end marker during supervised training.
14. **Reinforcement learning with verifiable rewards.** In [optimization.py](../src/financial_evidence_engine/optimization.py)
    trace `Objective.advantages` and `group_loss`. GRPO standardizes group
    rewards and weights each sequence equally. Dr. GRPO centers rewards
    and uses a fixed length denominator. DAPO weights sampled tokens equally,
    uses asymmetric default clipping and retries uniform groups within a
    budget. Compare derivatives with [autograd](../experiments/check_gradients.py).
15. **Read the failures last.** Compare [held-out diagnostics](../experiments/diagnose_transfer.py)
    `inspect_case` with [saved results](../experiments/workbench.md#held-out-failure-investigation).
    Each of four checkpoints verified 0/5 on the same held-out issuer.
    In [planner substitution](../experiments/planner_substitution.py) `score`,
    separate schema validity, metric choice, host intervention and completion.
    Compare the [60 recorded scores](../experiments/portable-v1/planning/results.json)
    with `paired_planners(published_scores=True)` in
    [the evaluator](../experiments/evaluate_release.py). Raw model decisions
    are excluded, so this checks counts only.
