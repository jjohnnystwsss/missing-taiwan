# 實作報告，v0.1

日期 2026-12-19。依 `Missing-Taiwan-v0.1-SPEC.md` 第 9 節的順序完成。程式碼放在私有 repo，沒有公開，也沒有部署網站。

## 結論

- 規格第 7 節的命令全部實際跑過，結束碼 0、2、3、4、5 都出現過。
- M01–M10 都有測試。pytest 117 項通過（含 14 項真資料驗收），ruff 通過。乾淨 clone 在沒有資料時，真資料驗收的 14 項會略過。
- 四個來源都從官方端點取得，共 12 個請求，沒有遇到 403 或 429。結果與先導數字全部相符。
- 臺灣的平均影響在 12 個經濟體中排第 7。換成 IMF 或兩種混合來源，仍是第 7；改用人口加權是第 9。

## 真實資料版本

快照 `study01`，run_id `138527bdbdb8926c`。

| 檔案 | 版本 | SHA-256 | 與規格 |
|---|---|---|---|
| pwt110.xlsx | PWT 11.0 | `7b337e94…b3ab3` | 相同 |
| NY.GDP.MKTP.KD.ZG.zip | WDI，2026-12-16 更新 | `bb44debf…0d52f` | 相同 |
| na8101a1a.xml | 1951–2025 | `9369bbdb…52eac` | 相同 |
| WDI 另外四個 ZIP | WDI，2026-12-16 更新 | 見 `data/raw/study01/manifest.json` | 規格沒有列雜湊；內部日期相同 |
| IMF 五份 JSON | World Economic Outlook (October 2026)，預測起年 2026 | 同上 | 規格沒有列雜湊；版本相同 |

## 與先導數字的差異

全部在容差內，沒有差異需要解釋。先導值只寫在 `tests/acceptance/pilot_2026-12-19.yaml`，分析程式不讀它。

| 項目 | 先導 | 本次計算 |
|---|---:|---:|
| PWT 2020 差值 | +0.577874 | +0.577874 |
| PWT 2023 差值 | −0.211876 | −0.211876 |
| IMF 2020 差值 | +0.578030 | +0.578030 |
| IMF 2023 差值 | −0.220455 | −0.220455 |
| WDI＋主計總處 2020 差值 | +0.579285 | +0.579285 |
| WDI＋主計總處 2023 差值 | −0.219988 | −0.219988 |
| PWT 14 年平均絕對差 | 0.179956 | 0.179956 |
| PWT 14 年帶符號平均差 | −0.056597 | −0.056597 |
| OLS 斜率，全樣本 | −1.1406722 | −1.1406722 |
| OLS 斜率，拿掉臺灣 | −1.2286000 | −1.2286000 |
| 涵蓋格數 WDI／IMF／主計總處 | 770/840、840/840、56/56 | 相同 |

IMF 數字的來源：International Monetary Fund, World Economic Outlook Database, October 2026，經 DataMapper；平均與差值由本專案計算。

## 其他發現

- PWT 與 IMF 在 14 年裡，臺灣造成的差值方向每年都相同。
- 每人名目 GDP 的前五名單，14 年都會因為拿掉臺灣而換人：2010–2019 年由馬來西亞遞補，2020–2023 年由中國遞補。名目 GDP 的前五名單沒有一年改變。
- 迴歸斜率的變動，臺灣在 12 個裡排第 5。變動最大的是新加坡。
- 同一年同一經濟體在不同來源差超過 1 個百分點的有兩格：越南 2010 年（PWT 11.6%，WDI 6.4%，IMF 6.4%）和日本 2021 年（PWT 2.6%，WDI 3.6%，IMF 3.6%）。只標示，沒有剔除，也沒有查成因。

## 真資料驗收

- [x] PWT 差值容差 1e−6、斜率容差 1e−5。
- [x] 168 筆等權剔除結果；目標換成日本仍成立；PWT 沒有取用 WDI 的值，混合分析沒有改寫原始表。
- [x] 輸出 `report.html`、`methods.md`、`summary.en.md`、第 4 節表格與來源清單。研究頁內嵌的逐年成長率與差值有測試逐一對回 `effects.csv` 的列；排名與迴歸圖直接讀 `influence.csv`、`ranks.csv`、`regression.json`。
- [x] 離線重跑的 CSV 逐位元組相同。CI 只用自造的小檔案。
- [x] 公開資料夾通過白名單檢查。README 用一張 PWT 完整時間圖和兩個年份。

## 執行過的命令

```text
uv sync --frozen                                                                    0
uv run mt demo --out build/demo                                                     0
uv run mt fetch --config configs/asia12.yaml --snapshot study01                     0
uv run mt ingest --snapshot study01 --source weo --input local/weo/ --if-missing    0（沒有缺檔）
uv run mt validate --snapshot study01 --config configs/asia12.yaml                  0
uv run mt run --snapshot study01 --config configs/asia12.yaml --out build/study01 --offline   0
uv run mt check --run build/study01                                                 0
uv run mt export --run build/study01 --profile public --out build/public            0
uv run mt run … --profile pwt-only                                                  0
uv run mt run --snapshot study01（缺 --out）                                        2
uv run mt export … --profile all                                                    2
uv run mt validate（改動過 LP.json 的副本）                                         3
uv run mt check（改動過 effects.csv 的副本）                                        4
uv run mt check（公開資料夾裡多放一個 LP.json）                                     5
uv run pytest -q                                                                    0
uv run ruff check .                                                                 0
```

第一次抓 PWT 時，雜湊正確但解析器預期的標題寫法不對，回傳 3，原檔進隔離區。改解析器後直接重用那個檔案，沒有再下載一次。

## 瀏覽器檢查

- Chromium 系瀏覽器，1280px 與 390px：沒有橫向溢出，主控台沒有錯誤，頁面沒有發出其他網路請求。
- 鍵盤：Tab 進圖表，方向鍵移動，Enter 或空白鍵選取，Escape 關提示框。
- 選項寫進網址 `#`，重新載入後恢復；無效的選項會退回預設值。
- 降級、只跑 PWT、公開版與示範版都看過。

## 與規格不同或補充的地方

- 遇到 429 預設直接停止並記下 Retry-After，因為任務要求遇到 429 就停。把 `on_429` 改成 `wait` 就會照規格等待後再試，兩種都有測試。
- run_id 的輸入多了快照名稱與執行範圍，因為它們會改變輸出內容。
- 多了幾個輸出：`influence.csv`、`comparison.csv`、`hybrid_decomposition.csv`、`figure-deltas.svg`。
- 多了 `mt run --degraded`：次要來源失敗時標成「無法判斷」後繼續。主來源失敗一定停止。
- 公開版依來源登記的層級重新計算與繪圖。IMF 是 `derived`：放平均、差值與名次並標示來源，各經濟體的原始數值留空，由白名單檢查把關。等權結果可以用算式反推個別成長率，這一層不是保密。

## 限制與未驗證

- GitHub Actions 只在 Ubuntu 上跑合成資料；真資料驗收只在本機跑過。
- 沒有用 Safari、Firefox 或讀屏軟體測過。
- 真實的 403 與 429 沒有發生，只用模擬伺服器測過。
- WDI 五個檔案若更新日期不同，目前只會記錄各自日期，不會報錯。
- 「資料庫有代碼」和「彙總值有算進去」只查證了世界銀行的官方說明，其他來源標為沒有查證。
- 人口加權沒有做混合來源版本。
- IMF 的歷史值可能含估計，且各國開始用估計值的年份不同；DataMapper 只給整個指標的預測起年。
- CPI 只檢查可得性，沒有分析。

## 需要人決定

已決定：Johnny 於 2026-12-19 核准公開版放 IMF 的衍生結果並標示來源。

1. 這個 repo 若要公開，驗收檔 `pilot_2026-12-19.yaml` 和本報告含有少數 IMF 數值與平均，要不要保留。
2. 頁面與 README 的用語，尤其是經濟體的顯示名稱（`configs/asia12.yaml` 的 `labels`）。
