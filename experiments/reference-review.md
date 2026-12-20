# Independent check of benchmark amounts

On 2026-12-15 the nine public original 10-Ks below were inspected separately
from the saved SEC companyfacts responses. For each fiscal year, the issuer
link opens the filing used for that row. Figures are **USD millions**. The
prior column uses the comparative reported in that same annual filing.
The figures from these statements were transcribed and multiplied by 1,000,000.
All 63 amounts matched the decimal strings in
[`anchors-v1.json`](../src/financial_evidence_engine/benchmarks/anchors-v1.json).
All nine balance sheets also reconciled exactly at this scale.

| Original 10-K | Year end | Revenue | Prior | Net income | Assets | Liabilities | Equity | Operating cash flow |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [AAPL 2023](https://www.sec.gov/Archives/edgar/data/320193/000032019323000106/aapl-20230930.htm) | 2023-09-30 | 383,285 | 394,328 | 96,995 | 352,583 | 290,437 | 62,146 | 110,543 |
| [AAPL 2024](https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm) | 2024-09-28 | 391,035 | 383,285 | 93,736 | 364,980 | 308,030 | 56,950 | 118,254 |
| [AAPL 2025](https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm) | 2025-09-27 | 416,161 | 391,035 | 112,010 | 359,241 | 285,508 | 73,733 | 111,482 |
| [MSFT 2023](https://www.sec.gov/Archives/edgar/data/789019/000095017023035122/msft-20230630.htm) | 2023-06-30 | 211,915 | 198,270 | 72,361 | 411,976 | 205,753 | 206,223 | 87,582 |
| [MSFT 2024](https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm) | 2024-06-30 | 245,122 | 211,915 | 88,136 | 512,163 | 243,686 | 268,477 | 118,548 |
| [MSFT 2025](https://www.sec.gov/Archives/edgar/data/789019/000095017025100235/msft-20250630.htm) | 2025-06-30 | 281,724 | 245,122 | 101,832 | 619,003 | 275,524 | 343,479 | 136,162 |
| [GOOGL 2023](https://www.sec.gov/Archives/edgar/data/1652044/000165204424000022/goog-20231231.htm) | 2023-12-31 | 307,394 | 282,836 | 73,795 | 402,392 | 119,013 | 283,379 | 101,746 |
| [GOOGL 2024](https://www.sec.gov/Archives/edgar/data/1652044/000165204425000014/goog-20241231.htm) | 2024-12-31 | 350,018 | 307,394 | 100,118 | 450,256 | 125,172 | 325,084 | 125,299 |
| [GOOGL 2025](https://www.sec.gov/Archives/edgar/data/1652044/000165204426000018/goog-20251231.htm) | 2025-12-31 | 402,836 | 350,018 | 132,170 | 595,281 | 180,016 | 415,265 | 164,713 |

Use the consolidated income or operations statements for sales and net income,
the balance sheets for the three closing balances, and the operating section
of cash flows for cash generated from operations. Apple calls revenue net sales.
Read the year headings since Alphabet presents annual columns in the opposite
order from Apple and Microsoft. Apple also uses 52 or 53 weeks. No week-count
adjustment was applied.

This compares the face amounts in each public filing with the separate SEC
extraction used for the numerical benchmarks. It provides a second reading of
the same underlying disclosure. The engine stores the API bytes, links to the
original filing, and does not archive or parse that HTML. This review does not
establish historical availability of an API snapshot, point-in-time ticker
membership, independent audit assurance or intraday release times. Re-run
`experiments/build_panel.py` and both benchmarks to check the saved API
evidence against the pinned amounts after code or database changes.
