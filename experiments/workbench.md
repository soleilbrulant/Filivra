# Workbench runs on captured SEC evidence

On 2026-12-15, `experiments/build_panel.py` built a separate DuckDB database from
the preserved API captures. No SEC calls were made. All 63 reference amounts
across FY2023–25 have since been checked against the public statements. See
[the original filing review](reference-review.md) for links and the check by issuer.

| Dataset | Provider | Verified | Local run ID |
| --- | --- | ---: | --- |
| annual-v1 | scripted-v2 | 24/24 | dc321a97781a4e83add7a1625ca4e8ba |
| annual-v1 | always-abstain | 3/24 | 7a8faa9c7d9947e1a86421a5e8c757ad |
| annual-v1 | Apple on-device model | 22/24 | 619d86954ac343b58085bc0f7aff390b |
| history-v1 | scripted-v2 | 6/6 | c6dac739c00343659de9b36b5670fdfc |
| history-v1 | Apple on-device model | 6/6 | 3ad9a3a2d62b469bb80bd998f1242378 |

Apple annual failures were unnecessary abstentions on `a-boundary` and `c-high`.
All seven negative cases passed. Median annual latency was 1140.5 ms and p95 was
1912 ms on this machine, including process setup and tool execution. No Apple
token count was returned by the adapter. All 30 Apple decisions replayed without
calling a model. These tiny sets test the whole constrained pipeline, including
host-side checks and rendering. They cannot measure open-ended analyst quality
or financial predictability. The scripted agent uses known phrases and aliases.

```sh
.venv/bin/python experiments/build_panel.py
make apple
.venv/bin/fee benchmark --provider apple --db evidence/research.duckdb
.venv/bin/fee benchmark --provider apple --db evidence/research.duckdb --dataset history-v1
.venv/bin/fee benchmark --provider scripted --db evidence/research.duckdb
.venv/bin/fee benchmark --provider abstain --db evidence/research.duckdb
.venv/bin/fee compare-runs evidence/experiments/BEFORE evidence/experiments/AFTER
```

Reports and question-level JSONL traces are runtime artifacts under
`evidence/experiments/ID/`. Compare only runs sharing the same case set and source
observations. Runtime and code fingerprints expose implementation differences.

## Small CPU learning runs

**Historical results.** The original training export and its downstream
artifacts are private pending rights review. See [provider restrictions](../THIRD_PARTY_NOTICES.md#model-records-and-experiments).
Use a new scripted benchmark run for the example commands. Never use Apple
model outputs as training input. Results below apply to the original local
record only. A different source run changes the experiment.

The Apple annual report generated 10 training, four development and five test
examples. The example IDs and trace digests are in the local export. The
reference classifier learns operation and metric tokens. It copies company and
year slots. From a fresh policy on the 10 training prompts, its supervised
token loss before the first and last of 15 updates was 1.714627 and 0.597050.
The resulting policy verified 3/5 annual test prompts. It missed `g-growth`
and `g-equity`. Its evaluation ID is `1bb8d7cc6e614132813a4fae65c6ffb5`.
Four-step group runs changed all three policies. No generalization gain is inferred.

```sh
DB=evidence/research.duckdb
# Supply the directory printed by a new annual benchmark using --provider scripted.
RUN="${SCRIPTED_RUN:?Set SCRIPTED_RUN to the scripted run directory}"
ROOT=evidence/training/repeat
.venv/bin/fee export-sft "$RUN" --db "$DB" --output "$ROOT/examples"
.venv/bin/fee train "$ROOT/examples" --method sft --steps 15 --output "$ROOT/sft" --db "$DB"
.venv/bin/fee ablate "$ROOT/examples" --initial "$ROOT/sft/policy.json" --steps 4 --output "$ROOT/variants" --db "$DB"
.venv/bin/fee benchmark --provider policy --model "$ROOT/sft/policy.json" --db "$DB" --split test
```

Use a fresh output path for every run. The existing local run directories are
`evidence/training/apple-v1`, `sft-v1` and `ablate-v1` under the same parent.

## Optional CPU transformer validation

The first 100 SFT steps used a randomly initialized, 130,368-parameter GPT-2
architecture and a byte-level tokenizer fitted only to the ten training examples.
No pretrained weights were used. At this point, three groups of eight gave
GRPO and Dr. GRPO uniform negative rewards and zero updates. DAPO exhausted
two resampling budgets and found one informative group in the third step.
Continued SFT from the supervised checkpoint with a fresh optimizer for 200
more updates. The final 20 sampled training losses averaged 0.031292.

The matched runs below started at that 300-step checkpoint, seed 17, four
groups of eight, two optimizer iterations per group, learning rate 0.0001,
maximum 48 completion tokens, zero KL and no length penalty. Every group
contained both successes and failures. All three final weight hashes differ.
Each held-out result used five greedy GOOGL generations. In every run the
harness declined three out-of-scope plans and rejected two invalid plans.
Total measured tokens per evaluation were 1,479 prompt and 161 completion.
These small experiments demonstrate training and failure handling. They show
no improvement on the held-out issuer.

| Checkpoint | Group updates | Test verified | Local evaluation ID |
| --- | ---: | ---: | --- |
| SFT | 0 | 0/5 | e80bdca4e585435cb99e9c9d2460951d |
| GRPO | 8 | 0/5 | 6acacca972024f47b45e34bad6e05ffd |
| Dr. GRPO | 8 | 0/5 | 067a34286d6e4ae89c441303f960c58f |
| DAPO | 8 | 0/5 | 746d053b57b342af980ce2dd2e74444d |

On this Mac the optional stack used Python 3.13.2, torch 2.14.0, transformers
5.18.0, tokenizers 0.23.2 and safetensors 0.8.0. The Python 3.12 project
environment does not include that stack. Use an environment with the
`transformer` extra and an unused output directory for the commands below.
On a new machine, point `EXAMPLES` at a verified export. Changed training
examples or runtime versions can change all outcomes.

```sh
EXAMPLES=evidence/training/repeat/examples
T=evidence/training/transformer-repeat
python experiments/make_tiny_model.py --examples "$EXAMPLES" --output "$T/base"
python experiments/train_transformer.py --examples "$EXAMPLES" --model "$T/base" \
  --method sft --steps 100 --seed 17 --max-length 48 --learning-rate 0.004 --output "$T/sft100"
python experiments/train_transformer.py --examples "$EXAMPLES" --model "$T/sft100" \
  --method sft --steps 200 --seed 18 --max-length 48 --learning-rate 0.002 --output "$T/sft300"
for METHOD in grpo dr_grpo dapo
do
  python experiments/train_transformer.py --examples "$EXAMPLES" --model "$T/sft300" \
    --method "$METHOD" --steps 4 --group-size 8 --learning-rate 0.0001 --max-length 48 \
    --seed 17 --output "$T/$METHOD"
done
for MODEL in sft300 grpo dr_grpo dapo
do
  python experiments/train_transformer.py --examples "$EXAMPLES" --model "$T/$MODEL" \
    --method evaluate --split test --max-length 48 --output evidence/experiments
done
```

The original tiny models are under `evidence/validation/release-1`, with
`tiny-start`, `tiny-sft`, `tiny-sft-300`, then `tiny-300-grpo`,
`tiny-300-dr_grpo` and `tiny-300-dapo`. The three directories without
`300` in their group names belong to the early uniform-reward trial.

## Release measurements, 2026-12-16 IST

Repeated the Apple evaluations against the same nine-bundle database. These
are end-to-end results, including the host's checks. Both sets replayed offline.

| Set | Verified | Host refusals verified / total | Calls | Median / p95 ms | Local run ID |
| --- | ---: | ---: | ---: | ---: | --- |
| annual-v1 | 22/24 | 3/5 | 19 | 1121.5 / 1684 | `6bebc30ec249412f83cb4c4ee5a5606e` |
| history-v1 | 6/6 | 0/0 | 15 | 1380 / 2060 | `4a9f02e5ff6a4211b1929ac12645ec83` |

The same two annual positives failed. All seven negatives passed, including
four unavailable cases. Apple token usage remains unknown. In the historical audit the
`--exclude-guarded` setting removed host and unattributed unsupported
refusals. This yielded 9/3/4
train/dev/test rows on the newer Apple annual run. Default exports retained
10/4/5 from Apple and 11/4/5 from scripted. Four cross-issuer cases stay out
of training and partition evaluation. The original ten-row training
export remains in the private research workspace. No redistribution or new
training from those records is authorized here.

### Held-out failure investigation

The diagnostic compares greedy actions, teacher-forced negative log likelihood
(NLL) per target token, and reference actions through the same environment.
Verification counts and NLL answer different questions. NLL measures scoring
of the intended continuation given its correct prefix. A greedy generator has
to recover the whole plan from the question.

| Checkpoint | Verified train / dev / test | Train NLL | Dev NLL | Test NLL |
| --- | --- | ---: | ---: | ---: |
| SFT 100 | 2/10 · 0/4 · untested | 0.516555 | 1.870910 | — |
| SFT 300 | 9/10 · 0/4 · 0/5 | 0.035904 | 1.918527 | 2.123590 |
| GRPO | 9/10 · 0/4 · 0/5 | 0.034178 | 1.899235 | 2.097376 |
| Dr. GRPO | 9/10 · 0/4 · 0/5 | 0.034277 | 1.899567 | 2.097132 |
| DAPO | 9/10 · 0/4 · 0/5 | 0.034322 | 1.899869 | 2.097500 |
| Width 96, SFT 300 | 8/10 · 1/4 · untested | 0.019348 | 2.282664 | — |

For all four evaluated checkpoints, `g-sales` and `g-equity` copied AAPL
and chose the wrong metric. `g-early` also copied AAPL. `g-growth` and
`g-quarter` failed schema validation. No financial tool ran. No completion
was truncated. The longest target occupied 37 of 48 tokens. The five correct
reference actions all verified. The original outcomes, verification signals,
usage and rewards reproduced without changing scoring.

Only AAPL occurs in training. For SFT 300, 12 of 141 GOOGL target positions
used tokens absent from training completions and contributed 45.66% of test
NLL. Doubling width from 48 to 96 (371,328 parameters) with the same tokenizer
recipe and training schedule produced zero exact MSFT plans. Its single
verified dev result came from a host refusal. The width control never ran
on test. Evidence favors memorization and insufficient task diversity. The
controls found no scoring or length defect explaining the misses. They cannot
separate effects of capacity, initialization and training budget or predict
how a pretrained model would perform.

### Reproduction and independent checks

Use the optional environment, variables and new output paths from the recipe
above. A second two-thread CPU run reproduced the supervised stages and all
three group variants by weight hashes and training histories. Checkpoints
and diagnostics are local artifacts under `evidence/validation/width-control`
and `evidence/validation/transfer-2`. For the width control, start a separate
output tree with `make_tiny_model.py --width 96`, repeat only the supervised
stages, then run the default train/dev diagnostic.

```sh
python experiments/check_gradients.py --examples "$EXAMPLES" --model "$T/sft300"
python experiments/diagnose_transfer.py --examples "$EXAMPLES" --model "$T/sft300" \
  --output "$T/decision-check"
python experiments/check_local_inference.py --model "$T/sft300"
python experiments/check_dashboard.py --transformer "$T/sft300" --output "$T/ui"
```

For an audit of a **retained** test run, point `--model` at its original
checkpoint and add `--include-test --original evidence/experiments/RUN_ID`
to the diagnostic with a fresh output directory. Keep test results out of
model selection. Freeze a new independent set before further development.

The gradient check used PyTorch autograd with 21- and 36-token completions,
clipping and nonzero KL. Maximum SFT loss and gradient differences were
2.39 × 10⁻⁷ and 1.35 × 10⁻⁷ or less. Group loss differences were below
7 × 10⁻¹⁷ and the compared group gradients agreed exactly. A real CPU
generation served through a temporary loopback chat endpoint used 294 prompt
and 28 completion tokens on `a-margin`. This training example checks the
transport, tools and replay. Ollama and remote HTTPS were tested with
simulated transports only.
