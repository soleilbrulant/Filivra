# Third-party materials and attribution

Financial Evidence Engine (FEE) 1.0.0rc1 · Redistribution review, 19 December 2026

The accompanying `LICENSE` applies to FEE's original source code and original
project documentation to the extent the copyright holder owns the rights.
It grants no rights in third-party evidence, filing content, taxonomies,
dependencies, trademarks, model weights or provider outputs. Inclusion of a
reference or measurement does not relicense the referenced material.

**Research use.** FEE is an independent research tool. It is not affiliated
with, sponsored by or endorsed by the U.S. Securities and Exchange Commission
(SEC), any issuer or any model provider. Its results are not investment,
legal, tax or accounting advice. Check the underlying filings and assumptions
before relying on a result. This caution adds no restriction to the MIT grant.

## SEC data and issuer disclosures

Source credit goes to the [U.S. Securities and Exchange Commission](https://www.sec.gov/)
and the identified filers. The [SEC Webmaster FAQ](https://www.sec.gov/about/webmaster-frequently-asked-questions)
addresses reuse of government-created material and public EDGAR filings.
The [Website Dissemination policy](https://www.sec.gov/about/privacy-information)
permits copying and further distribution of public information, requests
source credit and distinguishes artwork and marks. SEC and EDGAR are SEC
trademarks used here for identification. No SEC seal, agency logos, stock
photographs, issuer graphics or third-party filing exhibits are supplied.

The ten public execution examples contain seven distinct, unmodified SEC
JSON responses in total. The SEC [describes its APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
for issuer submissions and aggregated XBRL disclosures. Companyfacts includes
concept names, labels and descriptions. We rely on the SEC dissemination
policy for the SEC-produced responses as delivered. The Financial Accounting
Foundation (FAF) describes the Commission's rights in the
[2026 GAAP taxonomy technical guide, page 2](https://xbrl.fasb.org/resources/annualrelease/2026/GAAP_Financial_Reporting_Taxonomy_and_Data_Quality_Committee_Rules_Taxonomy_Technical_Guide.pdf#page=2).
[48 CFR 52.227-14](https://www.acquisition.gov/far/52.227-14) defines the
scope of those government rights. FAF, XBRL US and other contributors retain
rights in taxonomy materials. No separate taxonomy distribution or license
is supplied. Consult the [FAF authorized uses notice](https://xbrl.fasb.org/terms/TaxonomiesTermsConditions.html)
before extracting or republishing taxonomy material separately.

### Preserved response inventory

The links point to live endpoints that can change. Hashes below identify
the archived bytes. Each bundle manifest records the URL, retrieval time and
SHA-256 of each response. Each execution identifies its selected accessions
and filing links. Hashes allow integrity checks and do not authenticate the
source or certify accounting accuracy.

| SEC response | SHA-256 of preserved bytes |
| --- | --- |
| [api/xbrl/companyfacts/CIK0000320193.json](https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json) | `f085735b4d08fb116ade18d24247ffabe11df8eb52eae6556b165831f15ef1ad` |
| [api/xbrl/companyfacts/CIK0000789019.json](https://data.sec.gov/api/xbrl/companyfacts/CIK0000789019.json) | `8c1903c041f5c27e86ed15f37debb1f41882b7904bba129ef9edc76478b1e8ea` |
| [api/xbrl/companyfacts/CIK0001652044.json](https://data.sec.gov/api/xbrl/companyfacts/CIK0001652044.json) | `e4b7685f57b8d6fc9be74c23dc891dfd81de5716d0551338914385fa11bf43a6` |
| [submissions/CIK0000320193.json](https://data.sec.gov/submissions/CIK0000320193.json) | `303b9b9a5b32474c109f1760e5035185f7aee83f526b597d6ef276b89eed535a` |
| [submissions/CIK0000789019.json](https://data.sec.gov/submissions/CIK0000789019.json) | `d703510240333bf6f8f1e268dc95041631096750453829139c3a2a15067fd453` |
| [submissions/CIK0001652044.json](https://data.sec.gov/submissions/CIK0001652044.json) | `a94971a8d7ac78460f39a1cbd217408fbf7b07bd1ce2950796677f23ae592414` |
| [files/company_tickers.json](https://www.sec.gov/files/company_tickers.json) | `9686b6800610bd6b4543eddc010a08b78dba37ee2ea87d6533e5ab3091e3f186` |

### Original 10-K references in the portable records

| Issuer | Fiscal year | EDGAR accession and filing |
| --- | --- | --- |
| Alphabet Inc. | 2023 | [0001652044-24-000022](https://www.sec.gov/Archives/edgar/data/1652044/000165204424000022/goog-20231231.htm) |
| Alphabet Inc. | 2024 | [0001652044-25-000014](https://www.sec.gov/Archives/edgar/data/1652044/000165204425000014/goog-20241231.htm) |
| Apple Inc. | 2023 | [0000320193-23-000106](https://www.sec.gov/Archives/edgar/data/320193/000032019323000106/aapl-20230930.htm) |
| Apple Inc. | 2024 | [0000320193-24-000123](https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm) |
| Microsoft Corporation | 2023 | [0000950170-23-035122](https://www.sec.gov/Archives/edgar/data/789019/000095017023035122/msft-20230630.htm) |
| Microsoft Corporation | 2024 | [0000950170-24-087843](https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm) |

The benchmark also includes transcribed financial amounts and accession
references for other years. The source and reviewer kits contain the filing
links in `experiments/reference-review.md`. They do not contain the complete
HTML filings. The application wheel includes benchmark definitions and
anchors, without the portable ZIPs.

## Software and services

FEE declares DuckDB and HTTPX as runtime dependencies. They and their
dependencies are installed separately under their own terms. The local
review found MIT, BSD-3-Clause, MPL-2.0 and PSF-2.0 designations in the
runtime stack. See `docs/third-party.md` in the source kit for versions,
development tools, optional PyTorch and Hugging Face software, and metadata
limits. No dependency distribution, certificate bundle, JavaScript package,
Apple framework, compiled Swift helper or pretrained model is bundled.
Redistributing an environment or container would require a separate review
of its actual components and notices.

## Model records and experiments

The Swift integration source uses Apple's Foundation Models framework.
Apple software, services and output remain subject to the applicable terms,
including the [Apple Developer Program License Agreement, section 3.2](https://developer.apple.com/support/terms/apple-developer-program-license-agreement/)
and [Foundation Models acceptable use requirements](https://developer.apple.com/apple-intelligence/acceptable-use-requirements-for-the-foundation-models-framework/).
The current agreement restricts using Apple model output to train, fine-tune
or improve another AI model. The original workbench log describes training
examples derived from Apple run decisions. Which terms applied to those past
runs and whether separate rights exist have not been established. Do not
use those historical runs as a training recipe.

Both public kits omit the native response log, the two native execution
archives, mixed historical reports and traces, frozen planner decision logs,
training exports, policies and checkpoints. The kits retain the project's
measurement tables, task definitions, score fields, identifiers and digests.
These records allow an audit of the counts. Regenerating or re-scoring
the private responses would need additional inputs and permissions. Public execution ZIPs use scripted or structured requests.
The Apple Inc. financial data is issuer evidence, independent of the Apple
model experiments. Check the terms for any separately configured provider
and any input data before use or redistribution.
