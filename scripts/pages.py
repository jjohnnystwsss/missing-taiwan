"""把公開資料夾放上 GitHub Pages 的本機工具。

CI 沒有真實資料，不能重建頁面，所以由本機把 mt export 的結果寫成 gh-pages 分支。
這支程式只讀寫本機：不推送，也不改 GitHub 設定。

  uv run python scripts/pages.py check     在子路徑下逐一檢查檔案與連結
  uv run python scripts/pages.py preview   在子路徑下開伺服器，用瀏覽器看
  uv run python scripts/pages.py branch    寫成本機的 gh-pages 分支
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from missing_taiwan.contracts import MissingTaiwanError
from missing_taiwan.publish.validate import PUBLIC_FILES, check_public

PREFIX = "/missing-taiwan/"
PAGES = ("index.html", "report.html")


class SubpathHandler(SimpleHTTPRequestHandler):
    """只回應子路徑底下的請求，模擬專案型 GitHub Pages；其他路徑一律 404。"""

    def __init__(self, *args, prefix: str, quiet: bool, **kwargs) -> None:
        self.prefix, self.quiet = prefix, quiet
        super().__init__(*args, **kwargs)

    def send_head(self):
        if not self.path.startswith(self.prefix):
            self.send_error(404)
            return None
        self.path = "/" + self.path[len(self.prefix) :]
        return super().send_head()

    def log_message(self, *args) -> None:
        if not self.quiet:
            super().log_message(*args)


def serve(folder: Path, port: int, prefix: str, quiet: bool) -> ThreadingHTTPServer:
    handler = functools.partial(SubpathHandler, directory=str(folder), prefix=prefix, quiet=quiet)
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def check_links(folder: Path, prefix: str = PREFIX) -> int:
    """抓子路徑下的每個檔案，以及兩個頁面裡的每個站內連結。回傳檢查過的網址數。"""
    server = serve(folder, 0, prefix, quiet=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}{prefix}"
    try:
        wanted = {base, *(base + name for name in PUBLIC_FILES)}
        for page in PAGES:
            text = (folder / page).read_text(encoding="utf-8")
            for link in re.findall(r"""\b(?:href|src)=["']([^"']+)["']""", text):
                address = urljoin(base + page, link)
                if address.startswith("http://127.0.0.1"):
                    wanted.add(address.split("#")[0])
        broken = []
        for address in sorted(wanted):
            try:
                with urllib.request.urlopen(address, timeout=10) as response:
                    response.read()
            except urllib.error.HTTPError as error:
                broken.append(f"{urlsplit(address).path}（HTTP {error.code}）")
    finally:
        server.shutdown()
        server.server_close()
    if broken:
        raise SystemExit("連結失效：" + "、".join(broken))
    return len(wanted)


def _git(repo: Path, *args: str, index: Path | None = None, stdin: str | None = None) -> str:
    environment = {**os.environ, "GIT_INDEX_FILE": str(index)} if index else None
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, input=stdin, env=environment
    )
    if done.returncode:
        raise SystemExit(f"git {args[0]} 失敗：{done.stderr.strip()}")
    return done.stdout.strip()


def write_branch(folder: Path, repo: Path, branch: str, allow_synthetic: bool = False) -> str:
    """把資料夾內容寫成分支上的一個 commit。用暫時的 index，不動工作目錄與目前分支。"""
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if manifest["contains_synthetic"] and not allow_synthetic:
        raise SystemExit("這是合成資料的示範，不能放上正式網站")
    if manifest["git_dirty"] and not allow_synthetic:
        raise SystemExit("這份結果是在有未提交改動時產生的，請先 commit，再重跑 mt run 與 mt export")
    if _git(repo, "branch", "--show-current") == branch:
        raise SystemExit(f"目前就在 {branch} 分支上，請先切回 main")
    with tempfile.TemporaryDirectory() as workspace:
        index = Path(workspace) / "index"
        names = {**{name: folder / name for name in sorted(PUBLIC_FILES)}}
        entries = []
        for name, path in names.items():
            blob = _git(repo, "hash-object", "-w", "--no-filters", str(path.resolve()))
            entries.append(f"100644 {blob}\t{name}")
        # 沒有 .nojekyll 時，GitHub 會用 Jekyll 改寫 .md 檔。
        empty = _git(repo, "hash-object", "-w", "--stdin", stdin="")
        entries.append(f"100644 {empty}\t.nojekyll")
        _git(repo, "update-index", "--add", "--index-info", index=index, stdin="\n".join(entries) + "\n")
        tree = _git(repo, "write-tree", index=index)
    known = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "-q", "--verify", f"refs/heads/{branch}"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    if known and _git(repo, "rev-parse", f"{known}^{{tree}}") == tree:
        return known
    parent = ["-p", known] if known else []
    commit = _git(repo, "commit-tree", tree, *parent, "-m", f"Publish run {manifest['run_id']}")
    _git(repo, "update-ref", f"refs/heads/{branch}", commit)
    return commit


def main() -> None:
    parser = argparse.ArgumentParser(description="準備 GitHub Pages 內容，只在本機動作")
    parser.add_argument("action", choices=("check", "preview", "branch"))
    parser.add_argument("--dir", type=Path, default=Path("build/public"), help="mt export 的輸出")
    parser.add_argument("--prefix", default=PREFIX, help="網站子路徑")
    parser.add_argument("--port", type=int, default=5240)
    parser.add_argument("--branch", default="gh-pages")
    options = parser.parse_args()
    try:
        check_public(options.dir)
    except MissingTaiwanError as error:
        print(f"錯誤：{error}", file=sys.stderr)
        raise SystemExit(error.exit_code) from error
    count = check_links(options.dir, options.prefix)
    print(f"✓ 白名單檢查通過，子路徑 {options.prefix} 下 {count} 個網址都正常")
    if options.action == "preview":
        print(f"http://127.0.0.1:{options.port}{options.prefix}（Ctrl-C 結束）")
        with serve(options.dir, options.port, options.prefix, quiet=False) as server:
            server.serve_forever()
    elif options.action == "branch":
        commit = write_branch(options.dir, Path.cwd(), options.branch)
        print(f"✓ 已寫入本機分支 {options.branch}（{commit[:7]}），還沒有推送")


if __name__ == "__main__":
    main()
