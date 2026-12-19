from __future__ import annotations

import json
import re

import pytest

from missing_taiwan import synthetic
from missing_taiwan.pipeline import run
from missing_taiwan.publish.render import embed_json, render
from missing_taiwan.snapshots import ingest, open_snapshot, validate

EVIL = '</script><img src=x onerror="alert(1)">&\u2028'


def quiet(_message: str) -> None:
    pass


@pytest.fixture(scope="module")
def page(tmp_path_factory, demo):
    """名稱裡帶 HTML 的資料集，從原始檔一路走到研究頁。"""
    root = tmp_path_factory.mktemp("evil")
    labels = {**demo.labels, "AAA": demo.labels["AAA"].model_copy(update={"zh": EVIL, "en": EVIL})}
    config = demo.model_copy(update={"labels": labels})
    folders = synthetic.write_demo_files(root / "input", config)
    spec = config.sources["wdi"].metrics["real_gdp_growth_pct"]
    rows = {i: s for i, s in synthetic.GROWTH.items() if i != "TWN"}
    synthetic.write_wdi_zip(
        folders["wdi"] / f"{spec.raw_key}.zip",
        spec.raw_key,
        spec.raw_unit,
        rows,
        synthetic.YEARS,
        names={"AAA": EVIL},
    )
    snapshot = open_snapshot(root / "raw", "evil", create=True, synthetic=True)
    for source, folder in folders.items():
        ingest(snapshot, source, folder, config, if_missing=True, log=quiet)
    assert validate(snapshot, config, log=quiet) == {}
    run(snapshot, config, root / "out", runs_dir=None)
    return root / "out"


def embedded(folder) -> dict:
    html = (folder / "report.html").read_text(encoding="utf-8")
    return json.loads(re.search(r'id="data">(.*?)</script>', html, re.DOTALL).group(1))


def test_m10_special_characters_are_escaped(page):
    html = (page / "report.html").read_text(encoding="utf-8")
    assert "<img" not in html
    assert html.count("</script>") == 2  # 只有頁面自己的兩個 script
    assert "&lt;img" in html
    data = embedded(page)
    assert data["economies"][1]["zh"] == EVIL  # 資料本身沒有被改壞
    assert data["cells"]["wdi"]["real_gdp_growth_pct"]["labels"]["AAA"] == EVIL.strip()
    assert "<img" not in (page / "methods.md").read_text(encoding="utf-8")
    assert "<img" not in (page / "figure-deltas.svg").read_text(encoding="utf-8")


def test_embed_json_never_closes_the_script():
    assert "<" not in embed_json({"x": EVIL})
    assert json.loads(embed_json({"x": EVIL})) == {"x": EVIL}


def test_page_is_light_only_and_self_contained(page):
    html = (page / "report.html").read_text(encoding="utf-8")
    assert "color-scheme: light" in html
    assert "prefers-color-scheme" not in html
    assert "data-theme" not in html
    assert not re.search(r"""(?:src|@import|url\()\s*=?\s*["']?https?:""", html)
    assert "default-src 'none'" in html
    script = html.split('id="data">')[1].split("<script>")[1]
    assert "innerHTML" not in script
    assert "fetch(" not in script


def test_synthetic_mark_is_permanent(page):
    assert 'data-synthetic="true">合成測試資料' in (page / "report.html").read_text(encoding="utf-8")
    assert "合成測試資料" in (page / "methods.md").read_text(encoding="utf-8")
    assert "SYNTHETIC TEST DATA" in (page / "summary.en.md").read_text(encoding="utf-8")
    assert "合成測試資料" in (page / "figure-deltas.svg").read_text(encoding="utf-8")


def test_every_number_traces_back_to_effects(page):
    import pandas as pd

    effects = pd.read_csv(page / "effects.csv")
    data = embedded(page)
    complete = effects[effects["quality"] != "insufficient_panel"]
    for row in complete.itertuples():
        entry = data["effects"][f"{row.analysis}|{row.source}"][str(row.year)]
        assert entry["delta"][row.omitted_iso3] == row.delta_pp
        assert entry["value"][row.omitted_iso3] == row.omitted_value
    gaps = effects[effects["quality"] == "insufficient_panel"]
    for row in gaps.itertuples():
        assert data["effects"][f"{row.analysis}|{row.source}"][str(row.year)] == {
            "missing": row.excluded_reason
        }


def test_render_is_repeatable(page):
    before = (page / "report.html").read_bytes()
    render(page, "full")
    assert (page / "report.html").read_bytes() == before
