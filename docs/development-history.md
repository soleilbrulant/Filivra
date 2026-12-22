# Development history (retrospective)

This document records the verifiable development timeline of Filivra prior to
and through the stable `1.0.0` release on 22 December 2026. It was added
after `v1.0.0` as retrospective documentation. No pre-RC1 Git commits exist
and no commits were backdated or synthesized.

## Evidence boundaries

- **Earliest verifiable local activity:** **11 December 2026** (IST). Local
  workspace initialization metadata dates project creation to
  `2026-12-11` (`01:12 +0530`).
- **Pre-December-11 activity:** No verifiable local files, documentation
  references, charters, architecture decision records or session records
  preceding 11 December 2026 exist in the inspected development environment.
  **18 November 2026 is not verified as a start date** and is not claimed here.
- **Uncommitted pre-RC1 development:** Work from 11 December through
  19 December 2026 took place in an uncommitted local workspace. That local
  repository contains zero authored commit objects. All five genuine Git
  commits begin on 21 December 2026 with `v1.0.0rc1`.
- **Evidence classes:** Chronology below relies on dated `PROGRESS.md`
  checkpoints, embedded SEC retrieval timestamps in published experiment
  reports, document headers, validation-run records and Git commit metadata.
  Filesystem timestamps are treated strictly as corroborating metadata.

## Chronological milestones (IST)

| Date | Stage | Work completed | Key modules and records | Evidence basis | Commit |
| --- | --- | --- | --- | --- | --- |
| 2026-12-11 | Setup & baseline start | Project workspace and Python environment initialized; initial `SECClient` scoping began | Workspace scaffolding, early `sec_client` design | Local initialization metadata and earliest session timestamp | None |
| 2026-12-12 | Implementation | Hardened synchronous `SECClient`, exports, 119 offline unit tests, `pyproject.toml`, `.gitignore` | `sec_client.py`, `tests/test_sec_client.py`, `pyproject.toml` | File metadata and session timeline | None |
| 2026-12-13 | Implementation & live SEC | Milestone 1 (annual 10-K selection, decimal math, offline replay, Apple FY2024 live capture); Milestone 2 (DuckDB 1.5.6 store, MSFT/GOOGL live ingest); Milestones 3–4 offline checkpoint (read-only tools, harness, trajectory replay) | `analysis.py`, `evidence.py`, `cli.py`, `store.py`, `analyst.py`, `docs/milestone-{1,2}.md`, `experiments/apple-fy2024-live.json`, `experiments/milestone-2-live.json` | `PROGRESS.md`, embedded UTC `retrieved_at` timestamps (`2026-12-13T00:34–00:54Z`) | None |
| 2026-12-15 | Platform & ML experimentation | Historical filings, provider adapters, local workbench, quantamental factors; CPU transformer experiments (300 SFT steps, GRPO, Dr. GRPO, DAPO — all 0/5 held-out), failure diagnosis, width control and workbench integration | `experiments/reference-review.md`, `experiments/workbench.md`, `PROGRESS.md` | Dated `PROGRESS.md` checkpoints and validation records | None |
| 2026-12-16 | Local release `0.1.0` & v1.0 sprint | `0.1.0` local software acceptance, handover guide and UI checks; start of company coverage, terminal and evidence-explorer sprint | `docs/technical-handover.md`, `experiments/workbench.md`, `PROGRESS.md` | Dated handover (`16 December 2026`) and `PROGRESS.md` | None |
| 2026-12-17 | Live acceptance | Fresh issuer live SEC ingestion and live Chrome acceptance (six filings, Time Machine and replay) | `experiments/dynamic-review.md`, `PROGRESS.md` | Dated review (`2026-12-17`) and `PROGRESS.md` | None |
| 2026-12-18 | Architecture & experimentation | Portable execution archives (`fee-execution-v1`), isolated transfer checks, compositional graphs (`fee-execution-v2`), 16-case benchmark and RC1 intake | `docs/core-assessment.md`, `docs/composition.md`, `experiments/{portable-v1,composition-v1}/` | Dated docs (`18 December 2026`) and `PROGRESS.md` | None |
| 2026-12-19 | Release qualification | RC1 final local qualification, redistribution review, third-party notices and MIT attribution (`Copyright (c) 2026 Shashwat Verma`) | `docs/release-acceptance.md`, `THIRD_PARTY_NOTICES.md`, `LICENSE` | Dated report (`19 December 2026`) and `PROGRESS.md` | None |
| 2026-12-21 | RC1 publication | Public GitHub repository initialized and annotated tag `v1.0.0rc1` pushed | Public Filivra source tree (sanitized baseline) | Git commit and annotated tag | `f70990a` |
| 2026-12-22 | Corrective reviews & stable publication | RC2 corrective fixes (`072adc9`), RC3 semantic hardening and mixed-coverage conflict checks (`dfee351`), version/docs promotion (`a525357`), PR #1 merge (`748cd7f`), annotated tag `v1.0.0` and GitHub Release `v1.0.0` | `interpretation.py`, `composition.py`, `docs/{corrective,rc3}-acceptance.md`, `experiments/review-rc3.md` | Git commits, PR #1 and GitHub Release metadata | `072adc9`, `dfee351`, `a525357`, `748cd7f` |

## Genuine Git commit inventory (through `v1.0.0`)

| Commit SHA | Timestamp (IST) | Ref / Role | Summary |
| --- | --- | --- | --- |
| `f70990a282fd70f8862ea81d87b6467581a40bbf` | 2026-12-21 01:13:34 | `v1.0.0rc1` | Initial release: Filivra 1.0.0rc1 |
| `072adc90fac1f7fcfd105bda0346cba3c3ec9a9f` | 2026-12-22 08:04:40 | PR #1 (RC2) | Correct financial intent, evidence recovery, ticker binding and experiment identity |
| `dfee351023300f57b1667129e69bbb2481d309f5` | 2026-12-22 08:32:34 | PR #1 (RC3) | Harden annual request semantics and validate mixed-coverage captures for RC3 |
| `a525357149eb79221f6d89580a5673f76c89f1f1` | 2026-12-22 08:50:36 | PR #1 head | Release Filivra 1.0.0 for bounded offline research with human scope review |
| `748cd7f7fdbc755a915fcb5c08b636cbd4bc3aa5` | 2026-12-22 08:51:45 | `main`, `v1.0.0` | Release Filivra 1.0.0 (#1) |

See [CHANGELOG.md](../CHANGELOG.md) for release notes,
[PROGRESS.md](../PROGRESS.md) for detailed milestone checkpoints, and
[docs/research-report.md](research-report.md) for preserved negative ML/RL
experimental findings.
