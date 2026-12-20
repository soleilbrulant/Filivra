# Why the financial tool owns the number

The model proposes a typed question such as `calculate_financial_metric` with
`ticker=AAPL`, `fiscal_year=2024`, `metric=net_profit_margin` and a cutoff. The
tool retrieves the normalized facts and returns the deterministic percentage with
period, currency, accession and source pointers. The model can phrase the answer;
the harness checks its explicit number against the tool result.

An unavailable filing leads to a structured tool error and abstention. A claim
such as `99%` when the tool returned `23.97%` fails. A valid answer still needs a
valid citation and reporting context. The verifier's rules are deliberately
narrow; natural language can express unsupported claims outside these patterns.

Tool-call traces let us inspect the exact sequence and replay tool results. A
replay failure may mean the database or evidence changed. It does not tell us
whether an external model would produce the same next message. Keep trajectory
evaluation separate from any later training reward.
