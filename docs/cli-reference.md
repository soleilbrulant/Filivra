# Acquisition, analytical commands and optional providers

For the credential-free six-filing workspace, start with [the quickstart](../README.md#quickstart). These commands cover separate, optional operations. Several examples assume a larger local store or a pre-existing model.

## Structured ticker input

After the [demo restore](../README.md#execute-a-graph-from-the-cli), run

```sh
printf '%s\n' '{"operation":"report","metric":"revenue","tickers":["AAPL"],"years":[2024]}' > evidence/demo/request.json
fee execute --plan evidence/demo/request.json --db evidence/demo/research.duckdb \
  --as-of 2025-06-01T00:00:00Z --output evidence/demo/single.zip
```

The plan binds tickers directly, including `JAN` and `OR`. A syntactically
valid symbol still needs eligible local evidence. Natural-language reserved
words remain restricted. See [cache recovery](cache-recovery.md) and
[experiment identity](fingerprints.md).

## Install on a clean machine

Use Python 3.12 or newer with IANA timezone data. The core installation requires
DuckDB and HTTPX. The dashboard assets ship with the Python package.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/fee --help
DB=evidence/research.duckdb
```

Runtime databases, raw evidence, traces, helper binaries and trained weights
under `evidence/` are excluded from Git. The CLI defaults to
`evidence/fee.duckdb`. Use `--db "$DB"` consistently for the research panel.
An empty workspace can start with `.venv/bin/fee dashboard --db "$DB"`.

### Supply evidence

For existing captures, verify a saved selection or build the three-company
FY2023–25 panel offline. The builder expects the three folder names below
under `evidence/`. Re-running with the same inputs is idempotent.

```sh
.venv/bin/fee replay evidence/apple-fy2024-live-network
.venv/bin/python experiments/build_panel.py --db "$DB"
```

To capture new inputs, use a real project/contact identity with permission
to access SEC EDGAR. In a local Bash or Zsh terminal, enter the identity after
`read`. The subshell keeps it temporary. Run this only on a clean workspace
with **new** capture directories. Do not overwrite preserved evidence.

```sh
(
  read -rs SEC_USER_AGENT
  export SEC_USER_AGENT
  .venv/bin/fee ingest AAPL --fiscal-year 2024 --db "$DB" --evidence-dir evidence/apple-fy2024-live-network
  .venv/bin/fee ingest MSFT --fiscal-year 2024 --db "$DB" --evidence-dir evidence/msft-fy2024-live
  .venv/bin/fee ingest GOOGL --fiscal-year 2024 --db "$DB" --evidence-dir evidence/googl-fy2024-live
)
.venv/bin/python experiments/build_panel.py --db "$DB"
```

### Search and load another company

Start the dashboard with the temporary SEC identity for new retrievals.
`Search companies` accepts a name, ticker or CIK. Selecting a new company
checks up to three recent annual filings. `Load history` offers up to ten
periods per request. Stored responses and verified bundles survive restarts.
Use `Refresh SEC directory` or `Refresh SEC history` to check for updates.
Refreshing history updates the source cache for new selections and keeps
existing bundles intact. Only eligible original US-GAAP 10-Ks with a supported
USD revenue anchor qualify. Missing metrics stay visible as gaps. Conflicting
facts block the selection.

Choose peers and a history range in **Compare**. In **Ask analyst**, use stored
names, a CIK or explicit symbols such as `$NVDA` with fiscal years. Open a value
to follow the evidence graph. **Export analysis** saves the selected claims,
missing cells, clocks and dependencies. Verify the JSON against the same
evidence with `.venv/bin/fee verify-export PATH.json --db "$DB"`.
See [dynamic acceptance](../experiments/dynamic-review.md) for test modes.

For a full CLI capture, run `fee ingest TICKER --fiscal-year YEAR --db PATH` with
the same temporary identity. A supported filing needs all
six statement facts and a compatible revenue comparative for a full ingest.
For partial coverage use `fee analyze` with `--metrics`, then ingest its saved
directory. Directory membership alone cannot guarantee coverage. Run SEC
jobs sequentially and follow the [SEC access guidance](https://www.sec.gov/about/developer-resources).

### Explore and verify

```sh
DB=evidence/research.duckdb
AT=2025-06-01T00:00:00Z
.venv/bin/fee query AAPL --metric net-profit-margin --fiscal-year 2024 --as-of "$AT" --db "$DB"
.venv/bin/fee verify AAPL --fiscal-year 2024 --as-of "$AT" --db "$DB"
.venv/bin/fee compare AAPL MSFT GOOGL --fiscal-year 2024 --as-of "$AT" --db "$DB"
.venv/bin/fee panel AAPL MSFT --years 2023 2024 --metrics revenue revenue-growth --as-of "$AT" --db "$DB"
.venv/bin/fee factors AAPL MSFT GOOGL --fiscal-year 2024 --as-of "$AT" --db "$DB"
.venv/bin/fee ask "Compare Apple and Microsoft revenue in FY2023 and FY2024." \
  --as-of "$AT" --db "$DB" --trajectory evidence/research-questions.jsonl
.venv/bin/fee replay-trajectory evidence/research-questions.jsonl --db "$DB"
```

Use the cutoff control or `--as-of` for the information date. The default
time basis filters preserved API responses by the first midnight in New York
after both filing and raw acceptance dates. Add `--observed-only` to also
require every source retrieval by the cutoff. These are different questions.
**Time Machine** shows both policies at the same cutoff. Use **Show archive
dates** to see retrospective event dates and jump to the filing boundary, one
second earlier or the first complete capture for the selected metric.
A modern capture cannot reconstruct the historical API, intraday release,
issuer universe or symbol history. Fiscal-year labels can span different dates.

For the single-metric agent, ask about one annual metric at a time. Spell out each year. Use a stored
issuer name, `CIK` followed by its number, or an explicit ticker.
A dollar sign disambiguates a ticker such as `$ON` in the analyst.
Single-quote such questions in a shell. Unrecognized words or incomplete
comparisons can trigger abstention. For multiple metrics, use the [report builder](research-execution.md) or `panel`.

### Inference and research

`scripted` is the default offline baseline. For genuine local inference on a
compatible Mac with Apple Intelligence enabled, build the helper and use it
explicitly. Neither an API key nor a downloaded checkpoint is needed for that
path. The system model must be available. Review the
[provider terms](../THIRD_PARTY_NOTICES.md#model-records-and-experiments).
Keep Apple model records private and out of training workflows.

```sh
make apple
evidence/bin/fee-apple --check
.venv/bin/fee ask "What was Apple's net profit margin in FY2024?" --provider apple --db "$DB"
.venv/bin/fee benchmark --provider apple --db "$DB"
.venv/bin/fee benchmark --provider scripted --dataset history-v1 --db "$DB"
```

See [provider configuration and controls](milestones-3-4.md) for
Ollama, local schema-capable endpoints, optional remote HTTPS and trusted
adapters. See [experiment commands](../experiments/workbench.md) for evaluation,
verified SFT exports, CPU policy learning, transformer training, GRPO,
Dr. GRPO and DAPO. [Factor definitions and schedules](factors.md)
describe all nine measures, weights, missingness and selection risks.

### Optional direct transformer

Use a trusted local causal model with a tokenizer, EOS token and safetensors
weights. This adapter expects a JSON financial plan in response to the
[training prompt](../src/financial_evidence_engine/datasets.py). A general chat
checkpoint may need a different adapter. The historical SFT fixture failed to generalize to the held-out issuer.
Its artifacts remain private. Use a separately authorized checkpoint.

The base virtual environment intentionally excludes the larger ML packages.
On a machine with space for CPU PyTorch, an optional isolated setup is
`python3.13 -m venv evidence/ml-env` followed by
`evidence/ml-env/bin/python -m pip install -e '.[transformer]'`.
Alternatively, use an existing compatible environment. No weights are
downloaded by the adapter. Set `MODEL` to an existing checkpoint.

```sh
DB=evidence/research.duckdb
MODEL="${MODEL:?Set MODEL to an authorized local checkpoint}"
CLI=evidence/ml-env/bin/fee
"$CLI" ask "What was Apple's net profit margin in FY2024?" --provider transformer --model "$MODEL" --db "$DB"
"$CLI" dashboard --db "$DB" --transformer "$MODEL" --port 8765
```

Stop the earlier server before reusing its port. Select **Local transformer**
in the workbench. Model directories are chosen by the server operator.
