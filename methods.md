# 方法與版本

- run_id：`9ac9a07bc215ef43`
- 實驗：`asia12-2010-2023-v1`，快照 `study01`，程式版本 0.1.0
- 執行範圍：full，公開版

## 樣本

本研究的亞洲 12 經濟體樣本：臺灣、中國、香港、日本、韓國、印尼、馬來西亞、菲律賓、新加坡、泰國、越南、印度。期間 2010–2023 年，2009 年只用於計算年增率與落後一期的人口權重。這是目的性樣本，名單固定，沒有依程式結果調整，不代表整個亞洲。

## 算法

固定每年完整樣本 S，N = 12。

```text
full_t      = Σ g_it ÷ N                  （i 屬於 S）
minus_jt    = Σ g_it ÷ (N − 1)            （i 屬於 S，不含 j）
delta_jt    = full_t − minus_jt
check       = (g_jt − full_t) ÷ (N − 1)
influence_j = 各年 |delta_jt| 的平均
```

- 每一格驗算 delta 與 check，每年所有 delta 加總為零，容差 1e−10。
- 任何成員缺值，該來源該年不計算，不會改成少一個成員的比較。缺值不補零、不向前填補，也不用其他來源代替。
- 人口加權使用同一來源的前一年人口，剔除後重新正規化。這是以人口加權的成長率平均，不是區域 GDP 成長率。
- 混合來源固定 WDI 的非臺灣成員，分別加入主計總處或 IMF 的臺灣成長率，結果另列，不寫回 WDI。
- 名次由高到低，同分同名次（1、2、2、4），只用 IMF 同一版的當期美元資料。
- 迴歸是含截距的最小平方法，每個經濟體一個點，不做推論統計。

等權差值由「成員離平均多遠」和「樣本數」共同決定，這是算式的性質，不是經濟發現。

## 主要結果（Penn World Table 11.0，等權）

| 年 | 臺灣成長率（%） | 全部 12 個（%） | 拿掉臺灣後（%） | 差（百分點） |
|---|---:|---:|---:|---:|
| 2010 | 10.245445 | 8.489319 | 8.329671 | +0.159648 |
| 2011 | 3.674042 | 4.648575 | 4.737169 | −0.088594 |
| 2012 | 2.221514 | 4.728969 | 4.956919 | −0.227950 |
| 2013 | 2.483607 | 4.591159 | 4.782754 | −0.191596 |
| 2014 | 4.719241 | 4.544358 | 4.528459 | +0.015898 |
| 2015 | 1.465762 | 4.398848 | 4.665493 | −0.266644 |
| 2016 | 2.165099 | 4.476420 | 4.686540 | −0.210120 |
| 2017 | 3.311373 | 4.950244 | 5.099232 | −0.148988 |
| 2018 | 2.786778 | 4.518387 | 4.675805 | −0.157419 |
| 2019 | 3.063937 | 3.291255 | 3.311920 | −0.020665 |
| 2020 | 3.386639 | −2.969972 | −3.547846 | +0.577874 |
| 2021 | 6.620439 | 5.409431 | 5.299339 | +0.110092 |
| 2022 | 2.588412 | 4.040665 | 4.172687 | −0.132023 |
| 2023 | 1.279357 | 3.609999 | 3.821875 | −0.211876 |

| 名次 | 拿掉 | 平均絕對差 | 帶符號平均 | 最大絕對差的年份 | 有效年數 |
|---:|---|---:|---:|---:|---:|
| 1 | 日本 | 0.296447 | −0.296447 | 2011 | 14／14 |
| 2 | 中國 | 0.254023 | +0.239867 | 2020 | 14／14 |
| 3 | 越南 | 0.237255 | +0.200168 | 2020 | 14／14 |
| 4 | 香港 | 0.214070 | −0.198341 | 2022 | 14／14 |
| 5 | 印度 | 0.209770 | +0.173305 | 2023 | 14／14 |
| 6 | 菲律賓 | 0.205582 | +0.095277 | 2020 | 14／14 |
| 7 | 臺灣 | 0.179956 | −0.056597 | 2020 | 14／14 |
| 8 | 泰國 | 0.178824 | −0.146178 | 2021 | 14／14 |
| 9 | 新加坡 | 0.145058 | +0.012145 | 2010 | 14／14 |
| 10 | 韓國 | 0.133015 | −0.103538 | 2020 | 14／14 |
| 11 | 馬來西亞 | 0.106015 | +0.032122 | 2022 | 14／14 |
| 12 | 印尼 | 0.099803 | +0.048218 | 2010 | 14／14 |

## 來源

### Penn World Table 11.0

- 發布者：Groningen Growth and Development Centre, University of Groningen，https://www.rug.nl/ggdc/productivity/pwt/?lang=en
- 授權：CC BY 4.0，https://creativecommons.org/licenses/by/4.0/
- 標示：Feenstra, Robert C., Robert Inklaar and Marcel P. Timmer (2015), "The Next Generation of the Penn World Table", American Economic Review, 105(10), 3150-3182. Data: Penn World Table 11.0, doi:10.34894/FABVLR, CC BY 4.0. Growth rates and sample selection computed by this project.
- 版本：PWT 11.0
- `pwt110.xlsx`，SHA-256 `7b337e94f39dfe304bc459e433f8ce0624496c812707ae0c924888f5142b3ab3`，取得時間 2026-12-19T08:49:33+00:00，https://dataverse.nl/api/access/datafile/554105

### World Development Indicators

- 發布者：World Bank，https://datahelpdesk.worldbank.org/knowledgebase/articles/898581-api-basic-call-structures
- 授權：CC BY 4.0，https://datacatalog.worldbank.org/public-licenses
- 標示：Source: World Bank, World Development Indicators, CC BY 4.0. Computation by this project.
- 版本：WDI（Last Updated 2026-12-16）
- `FP.CPI.TOTL.ZG.zip`，SHA-256 `98c3f004fae7aab565b1e21a2991d82e49f59e334259c6ca336b5d9c7a103bbf`，取得時間 2026-12-19T08:51:09+00:00，https://api.worldbank.org/v2/en/indicator/FP.CPI.TOTL.ZG?downloadformat=csv
- `NY.GDP.MKTP.CD.zip`，SHA-256 `62132d097ba156605b2f0f8d2439973add2a089f7d3cf85ace7c5b7fabd96d94`，取得時間 2026-12-19T08:51:06+00:00，https://api.worldbank.org/v2/en/indicator/NY.GDP.MKTP.CD?downloadformat=csv
- `NY.GDP.MKTP.KD.ZG.zip`，SHA-256 `bb44debf30be3006cd9850e2c5068f16e5ae37cc9ef7344606cfcb7fead0d52f`，取得時間 2026-12-19T08:51:05+00:00，https://api.worldbank.org/v2/en/indicator/NY.GDP.MKTP.KD.ZG?downloadformat=csv
- `NY.GDP.PCAP.CD.zip`，SHA-256 `124c8e7a67a5b6973a1cc2ae3a5c30e33cdd28863b5ab3332a1e12731ce84e72`，取得時間 2026-12-19T08:51:08+00:00，https://api.worldbank.org/v2/en/indicator/NY.GDP.PCAP.CD?downloadformat=csv
- `SP.POP.TOTL.zip`，SHA-256 `49c4d1d14aca1ec98f91ae420efcf8294f47455226e6cc0fb1d3fd58daba68bd`，取得時間 2026-12-19T08:51:11+00:00，https://api.worldbank.org/v2/en/indicator/SP.POP.TOTL?downloadformat=csv

### 國民所得統計-常用資料-年

- 發布者：行政院主計總處，https://data.gov.tw/dataset/44218
- 授權：政府資料開放授權條款第 1 版，https://data.gov.tw/license
- 標示：資料來源：行政院主計總處「國民所得統計-常用資料-年」（data.gov.tw/dataset/44218），依政府資料開放授權條款第 1 版使用，由本專案計算。
- 版本：國民所得統計-常用資料-年（1951–2025）
- `na8101a1a.xml`，SHA-256 `9369bbdbaafb5cfe667a69f82af77d6550f089c9a9bfb6b238d400ca45b52eac`，取得時間 2026-12-19T08:51:13+00:00，https://ws.dgbas.gov.tw/001/Upload/461/relfile/11525/230514/na8101a1a.xml

### World Economic Outlook

- 發布者：International Monetary Fund，https://www.imf.org/external/datamapper/api/help
- 授權：IMF Copyright and Usage（含 Special Terms for Statistical Data），https://www.imf.org/en/About/copyright-and-terms
- 標示：Source: International Monetary Fund, World Economic Outlook Database, October 2026, https://data.imf.org/datasets/WEO (retrieved via IMF DataMapper). Averages, differences and ranks are computed by this project, not by the IMF. Reuse is subject to the IMF's terms: https://www.imf.org/en/About/copyright-and-terms.
- 版本：World Economic Outlook (October 2026)
- `LP.json`，SHA-256 `b4bafcfffd782557529a213ea2142a7e54de5345268c7a16229e51e2d8b45e0e`，取得時間 2026-12-19T08:51:30+00:00，https://www.imf.org/external/datamapper/api/v2/LP
- `NGDPD.json`，SHA-256 `baf886cc2d5b29bcd39977859cd5c02a74311e021fcaf7aa63a7befde21534d1`，取得時間 2026-12-19T08:51:24+00:00，https://www.imf.org/external/datamapper/api/v2/NGDPD
- `NGDPDPC.json`，SHA-256 `aa18aca223a7e2f74393daecc109a7f0ab8cf57b28751246cee563da64094e88`，取得時間 2026-12-19T08:51:26+00:00，https://www.imf.org/external/datamapper/api/v2/NGDPDPC
- `NGDP_RPCH.json`，SHA-256 `428f3e58534ac017d58e43bbda87d613f94c673171c102d5b64ee97f86f3cc61`，取得時間 2026-12-19T08:51:22+00:00，https://www.imf.org/external/datamapper/api/v2/NGDP_RPCH
- `PCPIPCH.json`，SHA-256 `3183be640193b22c1c81f4875e33c66b7a0390aec06de6377be90d52e59223d1`，取得時間 2026-12-19T08:51:28+00:00，https://www.imf.org/external/datamapper/api/v2/PCPIPCH

## 限制

- 換一組成員，數字和名次都會改變。
- 一次只剔除一個成員，看不出同時缺兩個以上的情況。
- 各來源的基期、修訂時間與估計方法不同，單看差額無法知道哪個比較準。歷史值也可能含估計與後續修訂。
- 沒有檢定、信賴區間或因果推論，也不推論任何資料機構的動機。

## 沒有執行的分析

- 單一來源的逐一剔除，主計總處：此來源只有部分經濟體，不能單獨組成樣本
