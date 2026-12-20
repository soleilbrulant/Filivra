# Filivra

## Goal and scope

Build a verifiable financial research platform in small, executable vertical slices.
The SEC EDGAR annual analysis CLI and evidence store underpin the analyst,
evaluation, training, factor research and local workbench. Preserve the working
financial slice when extending later layers. Track current status in TASKS.md
and durable validation in PROGRESS.md.

## Engineering conventions

- Inspect existing code, tests, documentation and Git status before changing behavior.
- Reuse the hardened synchronous `SECClient`; preserve its conservative rate limiting,
  bounded retries, strict JSON parsing, allowlist, response limits and hashing.
- Keep source bytes, URLs, retrieval timestamps and SHA-256 hashes. A hash provides
  integrity, not proof that a third party authenticated a source.
- Keep reporting period, filing date, acceptance timestamp and retrieval time separate.
- Preserve raw SEC acceptance timestamps; the current availability policy is midnight
  New York after both filing and raw acceptance dates. Do not claim intraday accuracy.
- Join facts to a specific filing accession. Reject missing, conflicting or incompatible
  facts; never guess, silently mix currencies, or substitute later restatements.
- Use decimal arithmetic with explicit precision and rounding. Production results
  must come from evidence, never from acceptance-test constants.
- Unit tests use mocked external services; report live verification separately.
- Use a real, user-provided SEC contact identity. Never invent one or store credentials.
- No paid APIs, GPU training, automatic commits or pushes.
- Update README.md, PROGRESS.md, docs/, study-notes/ and experiments/ as work evolves.
- Prefer understandable code, focused tests and Mermaid diagrams over abstractions
  designed for speculative requirements.

## Architecture

`SECClient -> evidence snapshots -> ticker/submissions/companyfacts -> strict annual
selection -> decimal calculations -> JSON CLI result`

Milestone 2 adds `validated evidence bundles -> DuckDB observations -> offline
query/compare/verify`. Database values remain exact decimal strings. Retain all
observations, reject conflicts, and keep bundles available for hash verification
and database rebuilding. See `docs/milestone-2.md` for schema and temporal policy.

Milestones 3–4 add `trusted model adapter -> validated read-only financial tools ->
claim checks -> JSONL trajectory/replay`. Scripted mode is an offline harness
demonstration; do not claim LLM quality from it. Model output cannot execute SQL
or shell commands. See `docs/milestones-3-4.md`.

Benchmark expectations live only under `benchmarks/`, tests and experiments.
Keep training, development and test issuers disjoint. Use the same verifier in
evaluation and the RL environment. Label native inference, model fixtures and
scripted baselines separately. Preserve failed runs and report skipped updates.
Keep optional transformer dependencies outside the default installation.

Keep dashboard data access in `workspace.py` and serve only on loopback.
The browser may select a configured provider. It cannot specify a Python
factory, checkpoint path, credential or service URL. Keep exact values as
decimal strings through the presentation boundary. Never infer investment
returns from fundamental data alone.

SEC companyfacts exposes SEC-extracted XBRL facts. This milestone does not implement
an arbitrary inline-XBRL parser. Accounting mappings are explicitly US-GAAP; future
IFRS mappings need independent definitions and tests rather than label substitution.

## Validation

Use `.venv/bin/python -m pytest -q` and `.venv/bin/python -m ruff check .`.
Also run `.venv/bin/python -m pip check` and `make check-ui` for release work.
See `docs/technical-handover.md` for the offline acceptance commands.
Keep offline and live results clearly labeled. See README.md for the CLI and
docs/milestone-1.md for selection rules and known limits.
