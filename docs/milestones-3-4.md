# Analyst providers, execution and replay

Use a timezone-aware cutoff in the dashboard or `--as-of`. Ask for a single
annual metric and give each fiscal year separately. For example, “Compare Apple
and Microsoft revenue in FY2023 and FY2024.” For unambiguous identifiers use
uppercase tickers, including `$ON` for a symbol that overlaps an English word.
In a shell, single-quote prompts containing a dollar sign. Apple, Microsoft,
Google and Alphabet have built-in aliases. The legacy “which company” ranking
without a named universe means AAPL, MSFT and GOOGL. Explicit lists are preferable.

The scope check accounts for remaining words after identifying the issuers, years,
metric and operation. It can refuse unfamiliar but valid wording. Rephrase using
one of the [eight metric names](milestone-1.md) or use `fee panel`. Ambiguous
periods, unknown company names, quarterly or segment requests, forecasts,
investment advice and unsupported units cannot produce a verified number.
The caller owns the cutoff. A date in the question prompts a separate setting.

## Provider configuration

`fee ask` and `fee benchmark` accept `--provider`. The CLI accepts an HTTP model
ID with `--model` or reads one from the process environment. The workbench
uses **Model settings** for new questions and benchmarks in that tab. Only
the two local HTTP model IDs can be edited there.

| Provider | Requirements and behavior |
| --- | --- |
| `scripted` | Default deterministic grammar. Useful as a control. |
| `abstain` | Always declines. Measures the cost of indiscriminate refusal. |
| `policy` | Trained CPU classifier. CLI takes `--model PATH/policy.json`. Dashboard takes `--policy PATH/policy.json` at startup. |
| `transformer` | Offline CPU causal model, `transformer` extra and vetted local safetensors directory. Use `--model DIRECTORY` on the CLI or `--transformer DIRECTORY` when starting the dashboard. |
| `apple` | On-device [Apple system model](https://developer.apple.com/documentation/foundationmodels/systemlanguagemodel), Apple Intelligence available, macOS 26+ with a compatible Swift SDK. Build from the repository. |
| `ollama` | Already installed local schema-capable model, `FEE_OLLAMA_MODEL`. `FEE_OLLAMA_URL` defaults to `http://127.0.0.1:11434/api/chat`. |
| `local` | Compatible chat completion server and `FEE_LOCAL_MODEL`. `FEE_LOCAL_URL` defaults to `http://127.0.0.1:8080/v1/chat/completions`. |
| `remote` | Explicit HTTPS completion URL in `FEE_REMOTE_URL`, `FEE_REMOTE_MODEL` and a legitimate Bearer credential in `FEE_REMOTE_API_KEY`. No default endpoint or shared credentials. |
| `module:factory` | Trusted Python factory loaded only by the CLI. Executes with the operator's permissions. Review its code before use. |

```sh
DB=evidence/research.duckdb
Q="What was Apple's net profit margin in FY2024?"
make apple
evidence/bin/fee-apple --check
.venv/bin/fee ask "$Q" --db "$DB" --provider apple --trajectory evidence/apple-questions.jsonl
.venv/bin/fee replay-trajectory evidence/apple-questions.jsonl --db "$DB"
```

With a server you already operate, set the corresponding model and URL in the
calling process. Select the appropriate command below. An HTTP listener on
loopback might itself forward requests. Confirm its configuration before use.
Only use the remote option with explicit authorization to transmit questions
and incur any associated charges. Keep credentials out of command arguments,
prompts, model IDs, URLs, repository files and shell history.

```sh
.venv/bin/fee ask "$Q" --db "$DB" --provider local
.venv/bin/fee ask "$Q" --db "$DB" --provider ollama
.venv/bin/fee ask "$Q" --db "$DB" --provider remote
```

The [Swift helper](../native/Planner.swift) uses [guided generation](https://developer.apple.com/documentation/foundationmodels/generating-swift-data-structures-with-guided-generation).
[HTTP adapters](../src/financial_evidence_engine/providers.py) send a sanitized
question, fixed instructions and a schema. Ollama receives the schema in
`format` per [Ollama chat](https://docs.ollama.com/api/chat). The other two
use `response_format.type=json_schema` with one non-streamed chat completion,
temperature zero, a 256-token generation cap and a required stop reason.
See [vLLM structured output support](https://docs.vllm.ai/en/latest/features/structured_outputs/)
for one compatible server family. Endpoints must accept that exact contract.
The client disables environment proxies and redirects, limits response bodies
to 128 KiB and refuses embedded credentials, query strings and nonlocal HTTP.
No stored SEC response, tool result or database path is supplied to these models.

The [direct transformer](../src/financial_evidence_engine/transformer.py) uses
the same prompt as SFT. It disables remote code and downloads, loads float32
weights on CPU and decodes greedily through EOS. A Filivra checkpoint uses its
recorded completion bound after the report, model and tokenizer hashes are
checked. A standalone local model defaults to 96 new tokens. Training accepts
an explicit bound of 8–512. A model must fit the full prompt plus this allowance.
The experiment runtime records the fingerprints and limit without publishing
the filesystem path. The model name alone does not establish trust.

## Execution contract

```mermaid
flowchart LR
  Q[Question and cutoff] --> P[Provider plan]
  P --> V[Validate scope and budgets]
  V --> D[Read-only tools]
  D --> R[Checked values and references]
  R --> A[Render or abstain]
  R --> T[Recorded decisions and outcomes]
  A --> T
  T --> X[Replay against the store]
```

A [Plan](../src/financial_evidence_engine/planning.py) has exactly four fields.
`operation` is `report`, `highest`, `lowest` or `abstain`. `metric` is a supported
snake-case name or `unsupported`. `tickers` and `years` contain distinct symbols
and integers, with limits of ten and five. Rankings cover one fiscal year.
The host attaches the cutoff and issues one call per requested year.

| Tool | Checked inputs besides the cutoff | Output |
| --- | --- | --- |
| `query_financial_fact` | Ticker, fiscal year, fact | Amount, unit and references |
| `calculate_financial_metric` | Ticker, fiscal year, margin or growth | Decimal result, display and operands |
| `compare_companies` | Distinct tickers, fiscal year, metric | Compatible issuer rows with their own periods |
| `retrieve_evidence` | Ticker, fiscal year, metric | Structured source metadata |
| `verify_financial_result` | Ticker, fiscal year | Reconciliation checks and supporting balance sheet items |

Extensions implement `name` and `respond(messages, tools) -> ModelResponse`.
They can request multiple turns with `ToolCall` objects. The [harness](../src/financial_evidence_engine/analyst.py)
makes copies for the adapter, validates exact fields and call identifiers,
normalizes timezones and ticker ordering for duplicate detection, and opens
DuckDB read-only. Models cannot issue shell commands, arbitrary URLs, writes
or SQL. Filing prose never becomes a model instruction. Custom final text
and claims must reproduce the canonical computed answer. A trusted Python
extension is outside this isolation boundary.

`fee ask` defaults to `--max-turns 4 --max-tools 5 --deadline 20 --max-retries 0
--max-tokens 8192`. Hard limits are 16 turns, 32 calls, 300 seconds, two retries
and one million reported tokens. The dashboard allows 45 seconds per question
or benchmark case. Only transient provider failures are retryable. Usage counts
are enforced when reported. Missing token data stays unknown. A timeout ends
the run. A third-party Python worker can outlive the deadline, so at most four
workers can remain active. Built-in transports also enforce timeouts.

## Interpreting the record

- `completed` includes citations and the signed amounts. Rankings retain all
  peers and return every exact tie.
- `abstained_unsupported` and `abstained_unavailable` are successful decisions
  with no financial claim. Conflicts, invalid evidence, malformed generations
  and exhausted budgets are failures. A failed `ask` returns a nonzero exit code.
- For unsupported requests, `scope_guard=true` marks a host rejection and
  `false` marks an explicit provider refusal. A missing origin remains unknown.
  End-to-end benchmarks retain the original refusal criteria. The report
  counts host interventions and how many verified. `export-sft --exclude-guarded`
  omits host and unknown-origin refusals. RL episodes require a deliberate
  canonical abstention to earn that reward.
- `--trajectory` defaults to `evidence/trajectories.jsonl`. Dashboard questions
  use separate files under `evidence/questions/`. [Version 2 replay](../src/financial_evidence_engine/traces.py)
  checks the digest, schema, budgets, event order, arguments, recomputed tool
  results, final claims, citations and reported usage. It needs the original
  evidence and never calls a model. It cannot verify historical latency.
- A failed run can replay with `failed_run`. Legacy records report
  `legacy_unverified` for the answer. Neither earns verified supervision.
  SHA-256 detects changes against a trusted copy. Someone able to change both
  a record and its digest can recompute it. Verification therefore executes
  tools and checks an independent task definition.
- Records include the filtered question, decisions, timings, selected evidence
  and outcome. No chain of thought, provider response body, authentication
  header or private exception is needed. Redaction is a safeguard with limited
  pattern coverage. Treat the local traces as private.

See [measured runs](../experiments/workbench.md) for the distinction between
live on-device inference, a local fixture, and mocked provider contracts.
