# Annual fundamental factors

`factors.py` consumes verified annual observations and uses 34 significant decimal
digits with half-even rounding. Amounts remain in unscaled reporting currency.
Each row carries the accession, clocks, reporting period and references for every
input. The default panel uses filing availability. Add `--observed-only` to require
all source captures by the cutoff as well.

`available_from` is the latest availability among the inputs. `captured_at`
is the latest complete bundle retrieval they depend on, including the opening
year when needed. `eligible_from` is the first timestamp under the chosen
policy, the filing boundary by default and the later of both clocks with
`--observed-only`. Inspect the input bundle IDs and JSON pointers for provenance.

| Factor | Definition | Direction in a score |
| --- | --- | --- |
| revenue_growth | 100 × (revenue − prior comparative revenue) / prior comparative revenue | High |
| net_profit_margin | 100 × net income / revenue | High |
| operating_cash_flow | Reported operating cash flow in base currency units | High |
| cash_flow_margin | 100 × operating cash flow / revenue | High |
| cash_conversion | Operating cash flow / positive net income | High |
| liabilities_to_assets | 100 × total liabilities / total assets | Low |
| financial_leverage | Average assets / average stockholders' equity | Low |
| return_on_assets | 100 × net income / average assets | High |
| return_on_equity | 100 × net income / average stockholders' equity | High |

The equity multiplier and average-balance approach follow the
[CFA financial ratios reference](https://www.cfainstitute.org/sites/default/files/-/media/documents/support/programs/cfa/cfa_program_level_ii_financial_ratio_list.pdf).
Growth uses the selected accession's comparative. Opening balances use the
previous original filing from the same CIK in the same currency. Its reporting
end must immediately precede the current annual start. Each average is the
arithmetic mean of two positive balances. This treatment excludes nonpositive
equity, avoids a silent closing-balance substitute and can differ from restated
comparatives. The liabilities ratio includes non-debt liabilities. Cash flow
conversion can be volatile around small positive income.

```sh
.venv/bin/fee factors AAPL MSFT GOOGL --fiscal-year 2024 --as-of 2025-06-01T00:00:00Z \
  --db evidence/research.duckdb --weights net-profit-margin=2 financial-leverage=1
.venv/bin/fee formations schedule.json --db evidence/research.duckdb
```

Default weights are one each on growth, net margin, cash-flow margin and
liabilities/assets. Positive weights are normalized by their sum. This is an
illustrative research specification. There is no optimization to returns. Each
raw factor ranks available names (competition ties 1, 1, 3). A higher oriented
z-score is favorable under the declared direction. Compute (x − population mean)
divided by population standard deviation and negate for low-preferring factors.
A constant cross section receives zero z-scores. Below two observations no
rank or score is reported. The composite recomputes component z-scores on
the same complete companies before taking their weighted mean. Missing inputs
stay missing. Corruption, mixed currency and repeated CIKs stop a screen.
To make the result independent of the input order, normalization sorts the
values and uses eight extra digits beyond the larger of 34 and the input
digit span. Published z-scores use 34 significant digits. Component weights
are accumulated in a stable order. A schedule rejects a symbol that refers
to different observed issuers across formation dates.

A formation schedule is a JSON array of rows like the following.

```json
[
  {"fiscal_year":2023,"as_of":"2024-06-01T00:00:00Z","tickers":["AAPL","MSFT","GOOGL"],"membership_as_of":null},
  {"fiscal_year":2024,"as_of":"2025-06-01T00:00:00Z","tickers":["AAPL","MSFT","GOOGL"],"membership_as_of":null}
]
```

Cutoffs must increase. If provided, the user-declared membership timestamp must
be no later than the cutoff. The engine cannot authenticate historical membership.
A static selection of today's issuers has survivorship and selection bias. Fiscal
labels need not align on the calendar. A tradable study additionally requires
dated membership including delistings, security identifiers through ticker changes,
publication and trading lags, prices adjusted consistently for splits, dividends,
mergers and spinoffs, turnover, spreads, slippage, fees and liquidity. Model
transaction costs at rebalance and evaluate out of sample. Do not interpret
these formation inputs as performance. See
[CFA backtesting and simulation](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/backtesting-and-simulation).
