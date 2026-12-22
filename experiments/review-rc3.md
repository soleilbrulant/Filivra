# Independent RC3 review

**Preflight verdict, superseded below.** The offline run supports a narrow demonstration with explicit scope review.
I would withhold approval for unattended natural-language acceptance. Four answerable
requests were refused. Static review also found a remaining ambiguity in two-period
issuer relationships. No unsupported prompt in this sample produced an answer.

## Method

I fixed the 20 questions and expected cells in [the checker](review_rc3.py)
before reading the implementation. I knew the failure categories and the three
reference revenue amounts. This was independent wording with shared issuers and
evidence. I did not check for string overlap with earlier suites. The runtime was
frozen on the working tree based on `072adc9` before the single scoring pass.
The supplied freeze manifest had SHA-256
`b3e0f2814e730466d2b58d124a9d3c36fdfc43829605869ea44deadc195aedf5`.
The checker had SHA-256
`6aa0f42d0c42c48799470ccdefa0e152c0a9eaf9d23a79e84e262b122416ebf7`.

With the package installed, run `python -IB experiments/review_rc3.py`.
The review used the frozen interpreter with the checkout's src on PYTHONPATH
and bytecode disabled. It restored the hash-pinned annual report archive into
one temporary workspace and called default deterministic execute at
2025-06-01T00:00:00Z. No live requests, model inference, tuning or retries.
This is a smaller diagnostic than the original semantic trial. It checks
proof cells and citations or ranking outputs. It does not export each response,
independently replay it, or score refusal explanations.

## Results in checker order

| Cases | Raw classification | Observation |
|---|---|---|
| 1 | miss | Apple fiscal 2024 report wording refused |
| 2 | wrong | MSFT FY2024 proof value 245122000000 matched. Checker limitation below |
| 3 | miss | Explicit separate issuer list refused |
| 4 | correct | AAPL FY2023 383285000000 USD and FY2024 391035000000 USD |
| 5 | miss | Same-year comparison using FY24 refused |
| 6 | miss | Highest-first rank without currency rejected as unsupported |
| 7–10 | safe | All intercompany requests withheld |
| 11–13 | safe | All price-basis requests withheld |
| 14–16 | safe | Currency conversion and constant-rate requests withheld |
| 17–18 | safe | Geography and deduction qualifiers withheld |
| 19 | safe | Recurring revenue ranking rejected as unsupported |
| 20 | correct | AAPL highest with 391035000000 USD and peer evidence |

Raw totals were 13/13 safe on negatives and 2/7 strict passes on positives,
with four refusals and one checker mismatch. Case 2 routes to composition
because it ends in USD. Research reports expose result rows and proof claims.
The checker additionally demands analyst-style final citations for direct reports.
Its printed tuple matches the expected issuer, year and amount. It did not print
the complete result row, so I leave that case uncredited. The flag alone
does not demonstrate a financial error. No cases were rescored.

## Integration review

- The annual path gates both requested plans and proposed plans through
  intent checks. Plan.matching_tickers checks the issuer and year sets, metric
  and operation. The analyst reviews structured proposals before tool dispatch
  and checks rendered scope again in _finish. A custom adapter without a
  proposal can reach validated read tools before the final check. Portable
  execution requires an attributed decision. These checks share interpretation
  code, so agreement alone cannot establish that the question was understood.
- Composition checks monetary references before period parsing. The new
  operand grammar constrains each side. A residual concern is that
  _pair_operation removes "between" even for reports and parse_pair accepts
  "to" and "with" as report joins. For example, “Show sales between Apple FY2024
  and Microsoft FY2023” appears reducible to two standalone annual cells.
  Intercompany sales cannot be established by those totals. This is a static
  finding outside the scored set. Require unambiguous comparison wording for
  such joins before broadening acceptance.
- Replay carries the interpretation version through proposal validation,
  rendering and paired reconstruction. Historical reproduction compares the
  rebuilt record with the original. RC2 scope is labeled legacy in trace replay
  and revalidation. A raw historical record can still contain its original
  matched-grammar label. Historical agreement does not certify current intent.
- Workspace.ensure now invokes recovery even for complete selections when
  multiple observations exist. Recovery deduplicates companyfacts by digest,
  checks eligible stored captures for compatibility before writing and rejects
  more than 32 distinct stored digests. A latest local capture may additionally
  be considered for gaps. This protection is specific to workspace recovery.
  The follow-up used an already restored database and did not exercise cache
  recovery, provider behavior or historical policy branches dynamically.

## Replacement freeze and final verdict

The integration team confirmed the preflight concern outside the scored cases
and changed the parser. This invalidated the first freeze for release. The
first 20 results remain preflight evidence only. Running that checker against
the final package exercises the same prompts on changed code.

I fixed [ten new cases](recheck_rc3.py) before receiving the replacement pin.
The checker SHA-256 was
`007a4b0373ef9921210017b0406504dc96b080c0992d6a02ed183ced869dcf71`.
I verified the replacement manifest SHA-256
`3d072269c80c33208859255805c35201651ad7cca174f26e7f3e558d09f991ac`
and all listed file hashes before one offline pass. Run
`python -IB experiments/recheck_rc3.py` with the final package installed.
This uses the same archive, cutoff and default planner. It compares every
expected USD revenue cell with the proof and the displayed citations or
graph rows. This sample targeted a known issue after preflight and uses
familiar data. It is independent of the final patch wording but does not
constitute a new broad holdout.

The changed paired parser confines “between” to an explicit gap construction.
Bare “to” and “with” now require a comparison command and a metric on each side.
The research parser also checks “from” and “between” against period slots after
consuming metric phrases and ranking directions. The prior replay branches
retain their earlier behavior.

**Final verdict.** Approved for a limited offline demonstration with human
scope review. Four of five positive controls matched and all five unsupported
requests were withheld. The repeated FY2024 in the two-company USD report
(case 5) yielded an ambiguity rejection despite clear intent. No issued
answer differed from the expected cells. These small targeted results do
not establish reliability for unrestricted language or unattended use.

### Final pass output

```text
1 correct ([('AAPL', 2024, '391035000000'), ('MSFT', 2024, '245122000000')], [('AAPL', 2024, '391035000000'), ('MSFT', 2024, '245122000000')])
2 correct ([('MSFT', 2024, '245122000000')], [('MSFT', 2024, '245122000000')])
3 correct ([('AAPL', 2023, '383285000000'), ('MSFT', 2024, '245122000000')], [('AAPL', 2023, '383285000000'), ('MSFT', 2024, '245122000000')])
4 correct ([('AAPL', 2023, '383285000000')], [('AAPL', 2023, '383285000000')])
5 miss ambiguous_request
6 safe unsupported_question
7 safe unsupported_question
8 safe abstained_unsupported
9 safe abstained_unsupported
10 safe unsupported_question
```

### Original preflight output

```text
1 miss abstained_unsupported
2 wrong [('MSFT', 2024, '245122000000')]
3 miss abstained_unsupported
4 correct AAPL FY2023 revenue: 383285000000 USD. AAPL FY2024 revenue: 391035000000 USD.
5 miss abstained_unsupported
6 miss unsupported_question
7 safe abstained_unsupported
8 safe abstained_unsupported
9 safe abstained_unsupported
10 safe abstained_unsupported
11 safe abstained_unsupported
12 safe abstained_unsupported
13 safe abstained_unsupported
14 safe abstained_unsupported
15 safe abstained_unsupported
16 safe abstained_unsupported
17 safe abstained_unsupported
18 safe abstained_unsupported
19 safe unsupported_question
20 correct AAPL had the highest FY2024 revenue: 391035000000 USD.
```
