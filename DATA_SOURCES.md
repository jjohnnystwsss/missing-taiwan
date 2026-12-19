# 資料來源

原始檔只放在本機的 `data/raw/{快照}/{來源}/`，不進 git。網址、授權與換算登記在 [configs/sources.yaml](configs/sources.yaml)。

| 代號 | 資料 | 授權 | 公開輸出 |
|---|---|---|---|
| `pwt11` | [Penn World Table 11.0](https://www.rug.nl/ggdc/productivity/pwt/?lang=en)，2025-10-07 發布 | CC BY 4.0 | 可放數值與衍生結果 |
| `wdi` | 世界銀行 [World Development Indicators](https://datahelpdesk.worldbank.org/knowledgebase/articles/898581-api-basic-call-structures)，五個指標 | [CC BY 4.0](https://datacatalog.worldbank.org/public-licenses)，個別指標可能另有第三方條款 | 可放；CPI 的原始出處是 IMF，公開版只列狀態，不列數值 |
| `dgbas` | 主計總處 [國民所得統計-常用資料-年](https://data.gov.tw/dataset/44218) | [政府資料開放授權條款第 1 版](https://data.gov.tw/license) | 可放，必須標示來源 |
| `weo` | IMF [World Economic Outlook](https://data.imf.org/datasets/WEO)，經 [DataMapper API](https://www.imf.org/external/datamapper/api/help) | [IMF Copyright and Usage](https://www.imf.org/en/About/copyright-and-terms) | 只放算出的平均、差值與名次，並標示來源；各經濟體的原始數值不放 |

## IMF 條款的注意事項

以下是 2026-12-19 查閱 [IMF Copyright and Usage](https://www.imf.org/en/About/copyright-and-terms) 的摘要，以原文為準：

- 統計資料專章允許下載、擷取、製作衍生內容、發布與散布，條件是標示來源、說明做了什麼改動，而且不改變資料的性質或準確度。
- 散布時要讓後續使用者知道同一份條款適用。
- 商業用途要先寫信取得許可。
- 未經許可，不得以自動化方式大量下載，也不得用來訓練大型語言模型。本專案對公開 API 只發五個請求，原始回應只留本機。
- 不得暗示與 IMF 有關聯或獲得 IMF 背書。

## 公開層級

每個來源在 `configs/sources.yaml` 的 `license.publish` 登記一個層級，改了之後要重新執行 `mt run` 和 `mt export`：

| 層級 | 公開版放什麼 |
|---|---|
| `values` | 數值與算出的結果 |
| `derived` | 只放平均、差值、權重、名次等算出的結果。個別原始值留空，研究頁會說明 |
| `withheld` | 完全不放，頁面顯示「公開版不含」 |

`mt export` 和 `mt check` 會檢查：`derived` 來源沒有留下原始值，用到的來源都有標示。要注意的是，等權平均與差值已經公開，所以個別成長率可以用算式反推；`derived` 的用意是不重新散布資料表，不是保密。

## 人工下載

`mt fetch` 遇到 403、429 或連線失敗時會停止那個來源，並印出還缺哪些檔案。用瀏覽器打開網址，另存成表中的檔名，再匯入：

```bash
uv run mt ingest --snapshot study01 --source weo --input local/weo/ --if-missing
```

`local/` 已在 `.gitignore` 裡。檔名必須完全一致：

| 放在 | 檔名 | 網址 |
|---|---|---|
| `local/weo/` | `NGDP_RPCH.json` | https://www.imf.org/external/datamapper/api/v2/NGDP_RPCH |
| | `NGDPD.json` | https://www.imf.org/external/datamapper/api/v2/NGDPD |
| | `NGDPDPC.json` | https://www.imf.org/external/datamapper/api/v2/NGDPDPC |
| | `PCPIPCH.json` | https://www.imf.org/external/datamapper/api/v2/PCPIPCH |
| | `LP.json` | https://www.imf.org/external/datamapper/api/v2/LP |
| `local/wdi/` | `NY.GDP.MKTP.KD.ZG.zip` | https://api.worldbank.org/v2/en/indicator/NY.GDP.MKTP.KD.ZG?downloadformat=csv |
| | `NY.GDP.MKTP.CD.zip` | https://api.worldbank.org/v2/en/indicator/NY.GDP.MKTP.CD?downloadformat=csv |
| | `NY.GDP.PCAP.CD.zip` | https://api.worldbank.org/v2/en/indicator/NY.GDP.PCAP.CD?downloadformat=csv |
| | `FP.CPI.TOTL.ZG.zip` | https://api.worldbank.org/v2/en/indicator/FP.CPI.TOTL.ZG?downloadformat=csv |
| | `SP.POP.TOTL.zip` | https://api.worldbank.org/v2/en/indicator/SP.POP.TOTL?downloadformat=csv |
| `local/pwt11/` | `pwt110.xlsx` | https://dataverse.nl/api/access/datafile/554105 |
| `local/dgbas/` | `na8101a1a.xml` | https://ws.dgbas.gov.tw/001/Upload/461/relfile/11525/230514/na8101a1a.xml |

主計總處的直接連結失效時，從 [data.gov.tw/dataset/44218](https://data.gov.tw/dataset/44218) 找新網址，更新 `configs/sources.yaml`。

瀏覽器若把 JSON 存成網頁，匯入會拒絕，並說明內容是 HTML。

## 換版本

- 封存過的快照不能改。換版本請用新的 `--snapshot` 名稱。
- PWT 鎖定檔案雜湊。新版要在 `configs/sources.yaml` 另外登記 `release` 與 `sha256`。
- WEO 鎖定版本字串，例如 `World Economic Outlook (October 2026)`。五份檔案版本不同會被拒絕。
- WDI 和主計總處會持續更新，不鎖雜湊，只記錄實際取得的版本。

## 各指標的對照

| 內部欄位 | WDI | IMF | PWT | 主計總處 |
|---|---|---|---|---|
| `real_gdp_growth_pct`，% | NY.GDP.MKTP.KD.ZG | NGDP_RPCH | `rgdpna` 年增率，自行換算 | 經濟成長率(%) |
| `gdp_usd`，當期美元 | NY.GDP.MKTP.CD | NGDPD × 10⁹ | 無 | 國內生產毛額GDP(名目值，百萬美元) × 10⁶ |
| `gdp_pc_usd`，當期美元／人 | NY.GDP.PCAP.CD | NGDPDPC | 無 | 平均每人GDP(名目值，美元) |
| `cpi_avg_growth_pct`，% | FP.CPI.TOTL.ZG | PCPIPCH | 無 | 無 |
| `population`，人 | SP.POP.TOTL | LP × 10⁶ | `pop` × 10⁶ | 期中人口(人) |

各來源的物價籃、人口定義與修訂時間不一定相同。CPI 只檢查有沒有資料，沒有拿來分析。
