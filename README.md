# Missing Taiwan

**English** | [繁體中文](README.zh-TW.md)

**Does the answer change when Taiwan is left out of cross-country statistics?**

**[Open the results page](https://jjohnnystwsss.github.io/missing-taiwan/)** · [Interactive report, in Traditional Chinese](https://jjohnnystwsss.github.io/missing-taiwan/report.html)

Files downloaded from the World Bank's World Development Indicators (WDI) have no row for Taiwan, so a comparison built only on them runs without it. This project turns that gap into an experiment you can rerun: take the same year, the same source and the same 12 Asian economies, compute the average real GDP growth rate with and without Taiwan, then leave out every other economy in turn to see whether Taiwan's effect is large.

**Short answer: the average moves by 0.180 percentage points a year, and Taiwan ranks 7th of 12. Its effect is not unusually large.** Leaving out Japan, China, Viet Nam, Hong Kong, India or the Philippines moves the average more.

![Yearly difference in the 12-economy average with and without Taiwan, 2010 to 2023](docs/figures/pwt-deltas.en.svg)

![Average effect of leaving out each economy in turn: Japan is first, Taiwan is seventh of twelve](docs/figures/pwt-ranking.en.svg)

## Findings

Data: Penn World Table (PWT) 11.0, 2010–2023, equal weights.

- Including Taiwan raises the average in 4 years and lowers it in 10.
- 2020 stands out, and looking at that year alone would be misleading. The reports always show every year and every economy.

| Year | Taiwan | All 12 | Without Taiwan | Difference, percentage points |
|---|---:|---:|---:|---:|
| 2020, the largest change | 3.387% | −2.970% | −3.548% | +0.578 |
| 2023, the last year in PWT | 1.279% | 3.610% | 3.822% | −0.212 |

- An independent rerun on the IMF's World Economic Outlook (October 2026) also puts Taiwan 7th, at 0.179. The direction matches PWT in all 14 years.
- With previous-year population as weights, Taiwan's average effect falls to 0.022 and it ranks 9th, because China and India hold 78% of the sample's population.

## Try it offline

You need [uv](https://docs.astral.sh/uv/). No account, no downloads of real data:

```bash
uv sync --frozen
uv run mt demo --out build/demo
```

This runs the full pipeline on three made-up places and writes `build/demo/index.html` (English) and `build/demo/report.html` (interactive, Traditional Chinese). Synthetic numbers are labelled on every page. Command-line messages are in Traditional Chinese.

## Run it on real data

```bash
uv run mt fetch --config configs/asia12.yaml --snapshot study01
uv run mt validate --snapshot study01 --config configs/asia12.yaml
uv run mt run --snapshot study01 --config configs/asia12.yaml --out build/study01 --offline
uv run mt check --run build/study01
uv run mt export --run build/study01 --profile public --out build/public
```

| Command | What it does |
|---|---|
| `fetch` | Downloads the 12 missing files from the official endpoints. Stops at HTTP 403 or 429 and lists what to download by hand |
| `ingest` | Adds files you downloaded by hand. Fills gaps only, never overwrites |
| `validate` | Checks hashes, format, release and control rows, then seals the snapshot |
| `run` | Recomputes every table and page offline. `--profile pwt-only` runs the main experiment alone; `--degraded` marks a failed secondary source as unknown and continues |
| `check` | Recomputes the results from the observations in SQL and verifies every invariant |
| `export` | Rebuilds a folder that is safe to publish, following each source's licence level |

Exit codes: 0 success, 2 bad arguments, 3 unusable source or snapshot, 4 failed invariant, 5 public folder breaks the whitelist.

## Method

For each year, with growth rates *g* and a fixed sample of *N* = 12:

```text
full     = mean of all N economies
minus_j  = mean of the N − 1 economies without j
delta_j  = full − minus_j  =  (g_j − full) / (N − 1)
effect_j = average over the years of |delta_j|
```

- Rows for "the file has no such economy", "the economy has no value that year" and "the source failed to load" are kept apart. A failed download is never reported as missing data.
- If any member lacks a value, that year is skipped. Nothing is imputed, carried forward or borrowed from another source.
- Series that add Taiwan to WDI from another source are reported separately and labelled as hybrids. No institution publishes them.
- Sealed files cannot be overwritten. The run ID is a hash of the inputs, configuration, code and lockfile, and the same inputs give byte-identical tables.

## Limits

- These are descriptive statistics, with no causal claim and no significance test.
- With equal weights, the formula above makes each effect a matter of arithmetic: distance from the mean, divided by the number of others. What is informative is how far each economy is from the mean in real data.
- The list is fixed and was not adjusted to the results. It does not represent Asia. A different list gives different numbers and ranks.
- One economy is left out at a time.
- The results say nothing about why a source lists or omits an economy.

## Data and licences

| Source | Licence | In the public output |
|---|---|---|
| [Penn World Table 11.0](https://www.rug.nl/ggdc/productivity/pwt/?lang=en) | CC BY 4.0 | Values and results |
| [World Development Indicators](https://datacatalog.worldbank.org/public-licenses), World Bank | CC BY 4.0 | Values and results; CPI as availability only |
| [National accounts, annual](https://data.gov.tw/dataset/44218), DGBAS, Taiwan | [Open Government Data License 1.0](https://data.gov.tw/license) | Values and results |
| [World Economic Outlook](https://data.imf.org/datasets/WEO), IMF | [IMF terms](https://www.imf.org/en/About/copyright-and-terms) | Computed averages, differences and ranks only |

Raw files stay on your machine and are not in this repository. If you reuse the IMF-based results, the IMF's terms apply to you as well; commercial reuse needs their permission. Details and manual download steps are in [DATA_SOURCES.md](DATA_SOURCES.md) (Traditional Chinese).

Code is under the [MIT licence](LICENSE), which does not cover the source data.

- Feenstra, Robert C., Robert Inklaar and Marcel P. Timmer (2015), "The Next Generation of the Penn World Table", *American Economic Review*, 105(10), 3150–3182. Data: Penn World Table 11.0, [doi:10.34894/FABVLR](https://doi.org/10.34894/FABVLR). Growth rates and sample selection computed by this project.
- Source: International Monetary Fund, World Economic Outlook Database, October 2026, <https://data.imf.org/datasets/WEO>. Averages, differences and ranks are computed by this project, not by the IMF.

## Related work

Filling the WDI gap with Taiwan's own statistics is not new: [CEPII's Gravity database](https://www.international-economics.eu/PDF_PUB/wp/2022/wp2022-05.pdf#page=29) does it, and the [WDI package for R](https://github.com/vincentarelbundock/WDI) downloads World Bank indicators. This project separates the effects of sample composition, data release and data source, and ships the checks needed to rerun them.

## Development

```bash
uv run pytest -q
uv run ruff check .
```

Tests and CI use small synthetic files only. Tests that need the real snapshot are skipped when it is absent. See the [verification report](docs/IMPLEMENTATION_REPORT.md) and [publishing notes](docs/PUBLISHING.md) (both in Traditional Chinese).

To cite this project, use [CITATION.cff](CITATION.cff).
