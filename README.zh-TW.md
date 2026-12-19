# Missing Taiwan

[English](README.md) | **繁體中文**

**從跨國統計中拿掉臺灣，結論會變嗎？**

**[打開互動頁面](https://jjohnnystwsss.github.io/missing-taiwan/report.html)** · [英文頁](https://jjohnnystwsss.github.io/missing-taiwan/)

世界銀行 WDI 的下載檔沒有臺灣這一列，只用它做比較，就不會算到臺灣。這個專案把這個缺口變成可以重跑的實驗：同一年、同一個來源、同樣 12 個亞洲經濟體，比較算進臺灣和不算臺灣的平均實質 GDP 成長率；再把其他經濟體也逐一拿掉，看臺灣的影響算大還是小。

**簡單說：平均每年差 0.180 個百分點，臺灣的影響在 12 個經濟體裡排第 7，並不特別大。** 拿掉日本、中國、越南、香港、印度或菲律賓，平均值的變動都更大。

![2010 到 2023 年，加入臺灣後 12 個經濟體平均成長率的差值](docs/figures/pwt-deltas.svg)

![逐一拿掉每個經濟體的平均影響：日本第一，臺灣第七](docs/figures/pwt-ranking.svg)

## 主要結果

資料是 Penn World Table（PWT）11.0，2010–2023 年，等權平均。

- 14 年裡，加入臺灣有 4 年拉高平均，10 年拉低。
- 2020 年特別突出，只看那一年會誤導，所以報告固定並列全部年份和每個經濟體。

| 年 | 臺灣成長率 | 全部 12 個 | 拿掉臺灣後 | 差，百分點 |
|---|---:|---:|---:|---:|
| 2020，差最多的一年 | 3.387% | −2.970% | −3.548% | +0.578 |
| 2023，PWT 的最後一年 | 1.279% | 3.610% | 3.822% | −0.212 |

- 用 IMF 的 World Economic Outlook（2026 年 10 月版）獨立重跑，臺灣也排第 7，平均差 0.179；14 年的方向都和 PWT 相同。
- 改用前一年人口加權，臺灣的平均影響縮小到 0.022，排第 9，因為中國和印度這兩個經濟體占樣本人口的 78%。

## 離線示範

需要先安裝 [uv](https://docs.astral.sh/uv/)。不需要帳號，也不會下載真實資料：

```bash
uv sync --frozen
uv run mt demo --out build/demo
```

這會用三個編造的地方跑完整個流程，產生 `build/demo/report.html`（互動頁，繁體中文）和 `build/demo/index.html`（英文頁）。每一頁都標明數字是編的。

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
| `fetch` | 從官方端點下載缺少的檔案，共 12 個。遇到 403 或 429 就停，並列出要人工下載的網址 |
| `ingest` | 匯入人工下載的檔案，只補缺檔，不覆寫 |
| `validate` | 檢查雜湊、格式、版本與控制列，通過就封存 |
| `run` | 離線重算全部表格與頁面。`--profile pwt-only` 只跑主實驗；`--degraded` 把失敗的次要來源標成「無法判斷」後繼續 |
| `check` | 用 SQL 從觀察值重算一次，核對所有不變量 |
| `export` | 依每個來源的授權層級，重建一份可以公開的資料夾 |

結束碼：0 成功、2 參數錯、3 來源或快照無效、4 研究不變量失敗、5 公開資料夾違反白名單。

## 算法

每一年的成長率是 *g*，樣本固定為 *N* = 12：

```text
full     = 全部 N 個的平均
minus_j  = 拿掉 j 之後 N − 1 個的平均
delta_j  = full − minus_j  =  (g_j − full) ÷ (N − 1)
effect_j = 各年 |delta_j| 的平均
```

- 「檔案沒有這個經濟體」「那一年沒有數值」「來源讀取失敗」分開記錄。下載失敗不會被當成缺資料。
- 任何成員缺值，那一年就不算。不補值、不沿用前一年，也不借用別的來源。
- 把其他來源的臺灣補進 WDI 的混合版另外列，並標明不是任何機構發布的版本。
- 檔案封存後不能覆寫。run_id 由輸入檔、設定、程式與鎖檔的雜湊決定，同樣的輸入會得到逐位元組相同的表格。

## 限制

- 這是描述統計，沒有因果推論，也沒有做顯著性檢定。
- 等權時，影響的大小由上面的算式決定：離平均多遠，除以其他成員的個數。有資訊的是真實資料裡每個經濟體離平均多遠。
- 名單固定，沒有依程式結果調整，也不代表亞洲。換一組成員，數字和名次都會改變。
- 一次只拿掉一個經濟體。
- 結果不說明任何來源為什麼列或不列某個經濟體。

## 資料與授權

| 來源 | 授權 | 公開輸出 |
|---|---|---|
| [Penn World Table 11.0](https://www.rug.nl/ggdc/productivity/pwt/?lang=en) | CC BY 4.0 | 數值與結果 |
| 世界銀行 [World Development Indicators](https://datacatalog.worldbank.org/public-licenses) | CC BY 4.0 | 數值與結果；CPI 只列有沒有資料 |
| 主計總處 [國民所得統計-常用資料-年](https://data.gov.tw/dataset/44218) | [政府資料開放授權條款第 1 版](https://data.gov.tw/license) | 數值與結果 |
| IMF [World Economic Outlook](https://data.imf.org/datasets/WEO) | [IMF 條款](https://www.imf.org/en/About/copyright-and-terms) | 只有算出的平均、差值與名次 |

原始檔只留在你的電腦，不在這個倉庫裡。轉用以 IMF 資料算出的結果時，IMF 的條款同樣適用，商業用途要先取得許可。細節和人工下載步驟見 [DATA_SOURCES.md](DATA_SOURCES.md)。

程式碼採 [MIT 授權](LICENSE)，不包含來源資料。

- Feenstra, Robert C., Robert Inklaar and Marcel P. Timmer (2015), "The Next Generation of the Penn World Table", *American Economic Review*, 105(10), 3150–3182。資料：Penn World Table 11.0，[doi:10.34894/FABVLR](https://doi.org/10.34894/FABVLR)。年增率與選樣由本專案計算。
- Source: International Monetary Fund, World Economic Outlook Database, October 2026, <https://data.imf.org/datasets/WEO>。平均、差值與名次由本專案計算，不是 IMF 發布的數字。

## 相近的工作

用臺灣的官方統計補 WDI 缺口不是新做法：[CEPII 的 Gravity 資料庫](https://www.international-economics.eu/PDF_PUB/wp/2022/wp2022-05.pdf#page=29)已經這樣做，[WDI 的 R 套件](https://github.com/vincentarelbundock/WDI)可以下載世界銀行指標。這個專案把樣本組成、資料版本與資料來源的影響分開，並附上重跑所需的檢查。

## 開發

```bash
uv run pytest -q
uv run ruff check .
```

測試與 CI 只用自造的小檔案。需要真實資料的測試，在沒有本機快照時會略過。驗證結果見[驗證報告](docs/IMPLEMENTATION_REPORT.md)，發布步驟見[發布說明](docs/PUBLISHING.md)。

引用這個專案請用 [CITATION.cff](CITATION.cff)。
