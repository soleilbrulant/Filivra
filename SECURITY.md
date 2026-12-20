# Security and evidence boundaries

## Intended environment

Run Filivra as one trusted local user. The server binds to 127.0.0.1, checks
the Host and Origin on workbench submissions, requires the client header
and uses an asset allowlist. It has no account system or remote access
controls. Keep it off tunnels, public interfaces and reverse proxies.
Use a trusted working directory. Do not open another party's DuckDB
database or run their Python adapter to inspect a calculation.

The annual evidence path uses the allowlisted SEC client, bounded reads
and retries, rate limiting, strict JSON and source digests. Live retrieval
requires an operator-supplied contact identity in the process environment.
Keep credentials, endpoint configuration, model files and raw local data
outside Git. The release examples require no live access.

## Research inputs

- Treat filings, questions, model responses, local files and transferred
  records as untrusted data. The bounded graph contains operation names
  and typed fields. It cannot supply SQL, Python, filesystem locations or
  executable expressions.
- Keep provider settings on the host. The research path is deterministic.
  The separate analyst and benchmark paths can call configured providers.
  Review the question and provider before any such call. An explicit model
  rerun can disclose a resolved question to that provider.
- Prefer neutral identifiers. Redaction and package scans are best-effort
  safeguards. Never enter a credential or personal contact in a question.
  A portable ZIP contains the original public request, source responses
  and potentially ineligible observations. Review its contents before
  sharing. Never use the full artifact as a pre-cutoff model input.

## Receiving an execution

1. Obtain an expected archive digest separately and verify the provenance
   of the installed software. For application ZIPs use `fee reproduce
   artifact.zip --sha256 EXPECTED_DIGEST`. Do not manually unpack uploaded
   financial artifacts into a project directory.
2. [Portable validation](src/financial_evidence_engine/portable.py)
   checks the central directory, allowed member names, file types,
   compression, duplicate entries, counts, sizes, raw object hashes,
   reference closure, record versions and execution digest. The bounds
   include 48 MiB transferred, 96 MiB expanded, 192 MiB logical data
   including repeated source references, 256 members and 32 bundles.
3. Filivra restores only generated paths, re-ingests each observation,
   follows its pointers and compares the recomputed record in full.
   Historical reproduction uses a temporary database. Persistent
   `restore` first reproduces and then requires a new directory. Avoid
   untrusted parent directories and allow space for the database.
4. Check the accession, period, concept and result against the original
   filing. A matched digest and deterministic reconstruction show internal
   consistency under this implementation. They cannot prove a trusted
   origin, absence of missing filings, economic comparability or financial
   truth. A fully substituted, internally consistent archive requires an
   independently established reference to detect.

## Reporting a problem

Report issues privately to the repository owner. Include the affected
version, command, expected behavior and a minimal sanitized reproducer.
Omit secrets, raw logs, machine paths and private datasets. If a credential
may have been exposed, revoke or rotate it with the relevant provider.
See [dependency review](docs/third-party.md) for what was checked locally.
