"""報告輸出（階段一先放占位頁，階段四換成研究頁）。"""

from __future__ import annotations

import json
from pathlib import Path


def render(run_dir: Path, profile: str) -> Path:
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    mark = '<p data-synthetic="true">合成測試資料</p>' if manifest["contains_synthetic"] else ""
    page = run_dir / "report.html"
    page.write_text(
        f'<!doctype html><meta charset="utf-8">{mark}<script type="application/json" id="data">{{}}</script>',
        encoding="utf-8",
    )
    (run_dir / "methods.md").write_text("# 方法\n", encoding="utf-8")
    (run_dir / "summary.en.md").write_text("# Summary\n", encoding="utf-8")
    return page
