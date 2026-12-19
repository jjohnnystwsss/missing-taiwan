"""公開版：從觀察值重新篩選來源、重算、重畫，再用白名單複製。未核准的來源從一開始就不進來。"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pandas as pd

from ..contracts import Config, Observations
from .redact import redact, sources_at
from .validate import PUBLIC_FILES, check_public, check_run, read_manifest

WITHHELD = "授權條件尚未核准公開，公開版不含此來源的數值"


def export(run_dir: Path, out: Path) -> list[str]:
    from ..pipeline import analyse, finish_manifest, replace_directory, write_json, write_tables
    from .render import render

    check_run(run_dir)
    manifest = read_manifest(run_dir)
    config = Config.model_validate(manifest["config"])
    withheld = sources_at(config, "withheld")
    panel = Observations(pd.read_parquet(run_dir / "observations.parquet"))
    kept = panel.frame[~panel.frame["source"].isin(withheld)]
    failed = {
        s: info["error"]
        for s, info in manifest["sources"].items()
        if info["state"] == "source_error" and s not in withheld
    }
    absent = {s: i["reason"] for s, i in manifest["sources"].items() if i["state"] == "not_run"}
    absent |= dict.fromkeys(withheld, WITHHELD)
    results = redact(analyse(Observations(kept), config, failed=failed, absent=absent), config)

    public = {
        **manifest,
        "public_note": (
            "公開版依 sources.yaml 的 publish 層級輸出："
            "values 可放數值，derived 只放算出的結果，withheld 不放。"
        ),
        "derived_only_sources": sources_at(config, "derived"),
        "withheld_sources": withheld,
        "sources": {
            s: {"state": "withheld", "reason": WITHHELD} if s in withheld else info
            for s, info in manifest["sources"].items()
        },
    }
    with tempfile.TemporaryDirectory(prefix="missing-taiwan-public-") as workspace:
        full, staged = Path(workspace) / "full", Path(workspace) / "public"
        full.mkdir()
        staged.mkdir()
        write_tables(results, full)
        write_json(full / "manifest.json", public)
        render(full, "public")
        for name in PUBLIC_FILES - {"manifest.json"}:
            shutil.copyfile(full / name, staged / name)
        finish_manifest(staged, public)
        passed = check_public(staged)
        replace_directory(staged, out)
    return passed
