# Missing Taiwan

**從跨國統計中拿掉臺灣，結論會變嗎？**

研究者常用世界銀行的 WDI 做跨國比較，而 WDI 的下載檔沒有臺灣這一列。這個專案把「少了臺灣」變成可以重跑的實驗：同一年、同一個來源、同一組經濟體，只差要不要算進臺灣，看平均值差多少；再把其他經濟體也逐一拿掉，看臺灣造成的差距算大還是小。

![2010 到 2023 年，加入臺灣後 12 個經濟體平均成長率的差值](docs/figures/pwt-deltas.svg)

## 主要結果

樣本是「本研究的亞洲 12 經濟體樣本」：臺灣、中國、香港、日本、韓國、印尼、馬來西亞、菲律賓、新加坡、泰國、越南、印度。資料是 Penn World Table 11.0，指標是實質 GDP 成長率的等權平均。

- 2010–2023 年，加入或移除臺灣，平均每年差 **0.180** 個百分點。4 年拉高平均，10 年拉低。
- 在 12 個經濟體裡，臺灣的影響排**第 7**。拿掉日本、中國、越南、香港、印度、菲律賓造成的平均差距都更大。日本最大，0.296。
- 改用前一年人口加權，臺灣的平均差距縮小到 0.022，排第 9。
- 用 IMF 的 World Economic Outlook（2026 年 10 月版）獨立重跑，平均每年差 0.179，也排第 7；14 年的方向都和 PWT 相同。

兩個年份的例子，一個是差最多的 2020 年，一個是 PWT 的最後一年 2023 年：

| 年 | 臺灣成長率 | 全部 12 個的平均 | 拿掉臺灣後 11 個的平均 | 差，百分點 |
|---|---:|---:|---:|---:|
| 2020 | 3.387% | −2.970% | −3.548% | +0.578 |
| 2023 | 1.279% | 3.610% | 3.822% | −0.212 |

只看 2020 年會以為臺灣的影響特別大，所以研究頁固定並列全部年份與逐一剔除的比較。

**這些數字不能說明什麼。** 這是描述統計，沒有因果推論，也沒有做顯著性檢定。樣本是事先選定的，換一組成員，數字和名次都會改變，也不能當成亞洲總體的成長率。結果不說明任何資料機構為什麼列或不列臺灣。

## 先看示範

不需要網路、帳號或真實資料：

```bash
uv sync --frozen
uv run mt demo --out build/demo
```

終端機會印出三地比較，`build/demo/report.html` 是完整的研究頁。示範裡的數字都是編的，頁面上有固定標記。

## 用真實資料重跑

```bash
uv run mt fetch --config configs/asia12.yaml --snapshot study01
uv run mt validate --snapshot study01 --config configs/asia12.yaml
uv run mt run --snapshot study01 --config configs/asia12.yaml --out build/study01 --offline
uv run mt check --run build/study01
uv run mt export --run build/study01 --profile public --out build/public
```

| 命令 | 做什麼 |
|---|---|
| `fetch` | 從官方端點下載缺少的檔案，共 12 個請求。遇到 403 或 429 就停，並列出要人工下載的網址 |
| `ingest` | 匯入人工下載的檔案，只補缺檔，不覆寫 |
| `validate` | 檢查雜湊、格式、版本與控制列，通過就封存 |
| `run` | 離線重算全部表格與研究頁。`--profile pwt-only` 只跑主實驗；`--degraded` 把失敗的次要來源標成「無法判斷」後繼續 |
| `check` | 用 SQL 從觀察值重算一次，核對所有研究不變量；公開資料夾則檢查白名單 |
| `export` | 依每個來源登記的公開層級重算，輸出可公開的資料夾。IMF 只放算出的結果，不放個別原始數值 |

結束碼：0 成功、2 參數錯、3 來源或快照無效、4 研究不變量失敗、5 公開輸出違反白名單。

下載受阻時要手動存哪些檔案，見 [DATA_SOURCES.md](DATA_SOURCES.md)。

## 資料怎麼處理

- 「資料庫有代碼」「下載檔有這一列」「那一年有數字」「彙總值有算進去」是四件事，分開記錄。
- 來源讀取失敗是「無法判斷」，不是「沒有臺灣」，也不顯示成 0%。
- 任何成員缺值，那一年就不算。不補零、不向前填補、不用別家資料自動代替。
- 混合來源（WDI 補上主計總處或 IMF 的臺灣）另外列，標明不是任何機構發布的版本。
- 原始檔案封存後不可覆寫。run_id 由檔案雜湊、設定、程式與鎖檔決定，同樣的輸入會得到逐位元組相同的表格。

## 相近的工作

[CEPII Gravity](https://www.international-economics.eu/PDF_PUB/wp/2022/wp2022-05.pdf#page=29) 已有用臺灣官方統計補 WDI 缺口的先例，[WDI 的 R 套件](https://github.com/vincentarelbundock/WDI)可以下載世界銀行指標。補值本身不是新東西。這裡做的是把樣本組成、資料版本與資料來源的影響拆開，並附上可以重跑的檢查。

## 開發

```bash
uv run pytest -q
uv run ruff check .
```

CI 只用自造的小檔案，不下載外部資料。真資料驗收測試在沒有本機快照時會自動略過。實作細節與限制見 [docs/IMPLEMENTATION_REPORT.md](docs/IMPLEMENTATION_REPORT.md)。

## 授權

程式碼採 [MIT](LICENSE)。來源資料依各自條款，不在 MIT 範圍內，見 [DATA_SOURCES.md](DATA_SOURCES.md)。

圖表資料：Feenstra, Robert C., Robert Inklaar and Marcel P. Timmer (2015), "The Next Generation of the Penn World Table", *American Economic Review*, 105(10), 3150–3182。Penn World Table 11.0，[doi:10.34894/FABVLR](https://doi.org/10.34894/FABVLR)，CC BY 4.0。年增率與選樣由本專案計算。

IMF 結果：Source: International Monetary Fund, World Economic Outlook Database, October 2026, <https://data.imf.org/datasets/WEO>。平均、差值與名次由本專案計算，不是 IMF 發布的數字。

## In English

Does the answer change when Taiwan is left out of cross-country statistics? For the same year, source and list of economies, this project compares the average real GDP growth rate with and without Taiwan, then drops every other economy in turn to see whether Taiwan's effect is large. In a purposive sample of 12 Asian economies (Penn World Table 11.0, 2010–2023, equal weights), including Taiwan moves the yearly average by 0.180 percentage points on average, which ranks 7th of 12. These are descriptive statistics, not causal estimates. Run `uv run mt demo --out build/demo` for an offline demo with synthetic data.
