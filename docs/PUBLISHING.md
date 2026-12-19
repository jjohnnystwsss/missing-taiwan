# 發布說明

網站內容就是 `mt export` 產生的 `build/public`：`index.html` 是英文頁，`report.html` 是繁體中文互動頁，其餘是可下載的結果檔。

## 為什麼不在 CI 重建

原始資料不在倉庫裡，CI 只有合成資料，重建出來的會是示範頁。所以由有真實快照的電腦產生頁面，通過檢查後寫成 `gh-pages` 分支，GitHub Pages 直接提供這個分支的檔案。`gh-pages` 只放產出檔，與 `main` 沒有共同歷史。

## 準備

先把改動 commit，再重跑。頁面會記錄產生時的 commit，有未提交的改動時 `branch` 會拒絕執行。

```bash
uv run mt run --snapshot study01 --config configs/asia12.yaml --out build/study01 --offline
uv run mt export --run build/study01 --profile public --out build/public
```

檢查白名單，並在與 GitHub Pages 相同的子路徑 `/missing-taiwan/` 下抓過每個檔案和站內連結：

```bash
uv run python scripts/pages.py check
```

用瀏覽器看一次，網址是 <http://127.0.0.1:5240/missing-taiwan/>：

```bash
uv run python scripts/pages.py preview
```

寫成本機的 `gh-pages` 分支。這一步不會推送，也不會切換分支：

```bash
uv run python scripts/pages.py branch
```

## 上線

以下步驟會讓內容公開，確定要公開時才做：

1. 把 repo 改成公開。免費方案的私有 repo 不能使用 Pages。
2. 推送分支：`git push origin gh-pages`
3. 在 GitHub 的 Settings → Pages，Source 選 Deploy from a branch，分支選 `gh-pages`，資料夾選 `/ (root)`。
4. 幾分鐘後打開 `https://<帳號>.github.io/missing-taiwan/`，確認兩個頁面與下載連結。

## 更新與下架

- 更新：重做「準備」的步驟，再推送 `gh-pages`。每次更新是一個新 commit，訊息帶 run_id。
- 下架：在 Settings → Pages 取消發布，再刪除遠端的 `gh-pages` 分支。別人已經下載或快取的內容收不回來。
