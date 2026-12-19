# Missing Taiwan: does the answer change when Taiwan is left out of cross-country statistics?

**Question.** Same year, same source, same list of economies. How much does the average real GDP growth rate move when Taiwan is included or left out, and is that large compared with leaving out any other economy?

**Design.** This study's purposive sample of 12 Asian economies: China, Hong Kong, India, Indonesia, Japan, Malaysia, Philippines, Singapore, South Korea, Taiwan, Thailand, Viet Nam. 2010–2023. For every year we compute the mean of all 12 economies and the mean after dropping one, for each economy in turn. A year is skipped if any member is missing; nothing is imputed. The list is fixed and was not adjusted to the results. This is a purposive sample, not an estimate for Asia.

**Result (Penn World Table 11.0, equal weights).** Including Taiwan changes the yearly average by 0.180 percentage points on average in absolute terms (−0.057 with sign). It raises the average in 4 years and lowers it in 10. The largest change is +0.578 in 2020. Taiwan ranks 7 of 12 by mean absolute change; the largest is Japan at 0.296.

| Year | All 12 (%) | Without Taiwan (%) | Difference (pp) |
|---|---:|---:|---:|
| 2010 | 8.489 | 8.330 | +0.160 |
| 2011 | 4.649 | 4.737 | −0.089 |
| 2012 | 4.729 | 4.957 | −0.228 |
| 2013 | 4.591 | 4.783 | −0.192 |
| 2014 | 4.544 | 4.528 | +0.016 |
| 2015 | 4.399 | 4.665 | −0.267 |
| 2016 | 4.476 | 4.687 | −0.210 |
| 2017 | 4.950 | 5.099 | −0.149 |
| 2018 | 4.518 | 4.676 | −0.157 |
| 2019 | 3.291 | 3.312 | −0.021 |
| 2020 | −2.970 | −3.548 | +0.578 |
| 2021 | 5.409 | 5.299 | +0.110 |
| 2022 | 4.041 | 4.173 | −0.132 |
| 2023 | 3.610 | 3.822 | −0.212 |

**Other series.** Rank of Taiwan by mean absolute change:

| Series | Rank | Mean absolute change (pp) | Years |
|---|---:|---:|---:|
| IMF WEO, equal weights | 7 of 12 | 0.179 | 14/14 |
| Hybrid: WDI plus Taiwan from DGBAS, equal weights | 7 of 12 | 0.181 | 14/14 |
| Hybrid: WDI plus Taiwan from IMF WEO, equal weights | 7 of 12 | 0.179 | 14/14 |
| PWT, population weights | 9 of 12 | 0.022 | 14/14 |
| IMF WEO, population weights | 9 of 12 | 0.022 | 14/14 |

Hybrid series take the other members from WDI and only Taiwan from the second source. No institution publishes them.

**Where is Taiwan listed?** A separate row exists in: PWT, DGBAS, IMF WEO. No row in the downloaded files of: WDI. A missing row does not tell us whether the database has a code for the economy or whether published aggregates include it.

**Limits.** Descriptive statistics only: no causal claim, no significance test, and no inference about why a source lists or omits an economy. Results depend on the chosen sample. Historical values may contain estimates and later revisions.

**Data.**

- Feenstra, Robert C., Robert Inklaar and Marcel P. Timmer (2015), "The Next Generation of the Penn World Table", American Economic Review, 105(10), 3150-3182. Data: Penn World Table 11.0, doi:10.34894/FABVLR, CC BY 4.0. Growth rates and sample selection computed by this project.
- Source: World Bank, World Development Indicators, CC BY 4.0. Computation by this project.
- Source: Directorate-General of Budget, Accounting and Statistics (DGBAS), Executive Yuan, Taiwan, annual national accounts series (data.gov.tw/dataset/44218), Open Government Data License, version 1.0. Computation by this project.
- Source: International Monetary Fund, World Economic Outlook Database, October 2026, https://data.imf.org/datasets/WEO (retrieved via IMF DataMapper). Averages, differences and ranks are computed by this project, not by the IMF. Reuse is subject to the IMF's terms: https://www.imf.org/en/About/copyright-and-terms.

run_id `9ac9a07bc215ef43`, Missing Taiwan 0.1.0.
