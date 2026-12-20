# Financial execution assessment · 18 December 2026

This is the baseline **before portable execution**. The hypothesis is that a bounded
annual question can be turned into an inspectable computation and reproduced from
the evidence that supported it. A passing example establishes a case, not a
general claim about question understanding or accounting accuracy.

## Observed path

I ran `analyst.interactive_run` on `evidence/research.duckdb` with the scripted
provider, “Compare Apple and Microsoft net profit margin in FY2024.” and
cutoff `2025-06-01T00:00:00Z`.

1. `planning.bind_companies` binds names using stored identities. The planner
   and `analyst.run_agent` share operation, metric, issuer and year parsing.
   `RunState` applies budgets. `_validate` restricts read-only calls and scope.
2. `_read_tool` → `_tool_result` → `_execute` runs `compare_companies`.
   `store.annual` selects by fiscal year and cutoff and `_validated` reconciles
   database rows with `validate_bundle`. `analysis.analyze` reads retained SEC
   bytes through `EvidenceSession` and checks the original 10-K accession,
   annual duration, concept, unit and instant or duration dates.
3. `AnnualEvidence.metric` and `calculate_metric` require co-present inputs.
   Net income divided by revenue times 100 gave 23.97% for AAPL
   (CIK 0000320193, 0000320193-24-000123) and 35.96% for MSFT
   (CIK 0000789019, 0000950170-24-087843). `_finish` validates requested
   coverage and claims, then `_render` supplies the cited answer.
   `traces.replay_record` reproduced the tool output and answer on that store.

## What is supported and what was tested

| Area | Evidence and limits |
| --- | --- |
| Independent review | Reported three relocated FY2024 bundles, 21 facts, six calculations, nine timing cases, three corruption rejections and nine UI tests. DuckDB was unavailable. This establishes no independent coverage of the full Python suite or agent. |
| Local confirmation | Copied Apple, Microsoft and Alphabet bundles to temporary paths, validated all 3 × (7 facts + 2 calculations), tested one second before, at and after each boundary and changed a copied raw source in each. All nine boundaries behaved as declared and three hashes failed. Node passed 9/9. Local DuckDB was available. |
| Information clocks | The first eligible instant is midnight New York after both the filing and raw acceptance dates. The three boundaries above were 2024-11-02 04:00, 2024-07-31 04:00 and 2025-02-06 05:00 UTC respectively. Capture gating additionally requires the latest source retrieval by cutoff. Later snapshots filtered by filing date cannot reconstruct a historical SEC feed or intraday availability. |
| Storage and proof | `store.ingest` records normalized observations and paths. All nine reference DB paths were absolute. `proof.claim_graph` includes dependencies, independent arithmetic checks and pointers. `proof.replay_export` re-created all 32 claims of the saved sprint panel using that DB. The v1 export contains references without raw sources. `traces._replay` also reruns tools against the supplied DB. A new observation can affect either operation. Failed traces have weaker replay checks. |
| Provider boundary | `AppleModel.respond` and `HTTPModel.respond` parse into `Plan` then `Plan.response` constructs calls or a guarded abstention. Only the resulting `ModelResponse` reached the v2 event. Original rejected proposals and some host interventions cannot be inferred from old traces. Remote and Ollama transport tests are simulated. Native Apple runs are genuine, including a prior failure that was not reproduced. |
| Evaluation | Local `evaluation.load_report` confirmed annual-v1 scripted 24/24 and Apple 22/24. SFT, GRPO, Dr. GRPO and DAPO each verified 0/5 held-out Alphabet tasks. The diagnosis retained three issuer substitutions and two invalid plans. See [experiments](../experiments/workbench.md). There is no demonstrated uplift. Benchmark anchors are reviewed separately, some expected evidence also uses the engine. |
| Interfaces | `cli` / `research_cli` and `workspace.Workspace` share analyst and proof functions. The loopback app's `research.js` and `ui.js` render results and request replay. No frontend arithmetic is required for evidence verification. Legacy implicit peer questions still use a fixed reference set. Explicit interactive names resolve against the catalog. |

## Consolidation boundary

Keep independent checks of arithmetic and claims. Reuse the bundle validator,
plan, sealed trajectory and proof graph. Bind an explicit policy and issuer
identity to each execution. Package its scoped evidence once per digest,
rebuild only from that set for historical reproduction and expose comparison with
the current store separately. Preserve observable proposals before conversion.
A new inference is a distinct experiment. Hashes alone cannot authenticate SEC
origin, prove completeness of the original store or establish financial truth.
