from __future__ import annotations

import json
import shutil
import socket

import pandas as pd
import pytest

from missing_taiwan import synthetic
from missing_taiwan.contracts import InvariantError, Observations, PublishError, SnapshotError, UsageError
from missing_taiwan.pipeline import analyse, no_network, run
from missing_taiwan.publish.export import export
from missing_taiwan.publish.validate import PUBLIC_FILES, check_public, check_run
from missing_taiwan.snapshots import ingest, open_snapshot, validate

TABLES = [
    "effects.csv",
    "coverage.csv",
    "influence.csv",
    "ranks.csv",
    "comparison.csv",
    "hybrid_decomposition.csv",
]


def quiet(_message: str) -> None:
    pass


def build_snapshot(root, config, name="demo", skip=()):
    snapshot = open_snapshot(root / "raw", name, create=True, synthetic=True)
    for source, folder in synthetic.write_demo_files(root / "input", config).items():
        if source not in skip:
            ingest(snapshot, source, folder, config, if_missing=True, log=quiet)
    validate(snapshot, config, log=quiet)
    return snapshot


@pytest.fixture(scope="module")
def finished(tmp_path_factory, demo):
    root = tmp_path_factory.mktemp("finished")
    snapshot = build_snapshot(root, demo)
    outcome = run(snapshot, demo, root / "out", runs_dir=root / "runs")
    return root, snapshot, outcome


@pytest.fixture
def copy(finished, tmp_path):
    shutil.copytree(finished[0] / "out", tmp_path / "out")
    return tmp_path / "out"


def test_demo_numbers_match_m01_and_m02(finished):
    effects = pd.read_csv(finished[0] / "out" / "effects.csv")
    rows = effects[
        (effects["source"] == "pwt11") & (effects["year"] == 2023) & (effects["omitted_iso3"] == "TWN")
    ]
    found = rows.set_index("analysis")[["full", "minus", "delta_pp"]]
    assert list(found.loc["equal_growth"]) == pytest.approx([4, 2, 2])
    assert list(found.loc["population_weighted"]) == pytest.approx([5, 2, 3])


def test_missing_states_survive_to_the_output(finished):
    out = finished[0] / "out"
    coverage = pd.read_csv(out / "coverage.csv").set_index(["source", "metric", "economy"])["cell_status"]
    assert coverage["wdi", "real_gdp_growth_pct", "TWN"] == "entity_absent"
    assert coverage["wdi", "cpi_avg_growth_pct", "BBB"] == "partial"
    assert coverage["dgbas", "real_gdp_growth_pct", "AAA"] == "not_applicable"
    effects = pd.read_csv(out / "effects.csv")
    gap = effects[(effects["source"] == "weo") & (effects["year"] == 2021)]
    assert set(gap["quality"]) == {"insufficient_panel"}
    assert effects[effects["source"] == "wdi"]["quality"].eq("insufficient_panel").all()


def test_m09_order_of_rows_does_not_matter(finished, demo):
    _, _, outcome = finished
    shuffled = outcome.results.observations.frame.sample(frac=1, random_state=7)
    again = analyse(Observations(shuffled), demo)
    assert again.effects.frame.equals(outcome.results.effects.frame)
    assert again.influence.equals(outcome.results.influence)
    assert again.coverage.frame.equals(outcome.results.coverage.frame)


def test_m09_rerun_is_byte_identical(finished, demo, tmp_path):
    root, snapshot, outcome = finished
    again = run(snapshot, demo, tmp_path / "again", runs_dir=root / "runs")
    assert again.run_id == outcome.run_id
    for name in TABLES:
        assert (tmp_path / "again" / name).read_bytes() == (root / "out" / name).read_bytes()
    assert (root / "runs" / outcome.run_id / "manifest.json").exists()


def test_m09_tampering_with_a_sealed_file_is_caught(tmp_path, demo):
    snapshot = build_snapshot(tmp_path, demo)
    path = snapshot.path("weo", "NGDP_RPCH.json")
    path.chmod(0o644)
    path.write_text(path.read_text().replace("8.0", "8.1"), encoding="utf-8")
    problems = validate(snapshot, demo, log=quiet)
    assert "被改動過" in problems["weo"]
    with pytest.raises(SnapshotError, match="被改動過"):
        run(snapshot, demo, tmp_path / "out", runs_dir=None)
    assert not (tmp_path / "out").exists()


def test_failed_run_keeps_the_previous_output(finished, demo, copy, monkeypatch):
    before = (copy / "manifest.json").read_bytes()

    def broken(*_args):
        raise InvariantError("故意失敗")

    monkeypatch.setattr("missing_taiwan.publish.validate.check_run", broken)
    with pytest.raises(InvariantError):
        run(finished[1], demo, copy, runs_dir=None)
    assert (copy / "manifest.json").read_bytes() == before


def test_output_folder_with_foreign_files_is_not_replaced(finished, demo, tmp_path):
    (tmp_path / "precious").mkdir()
    (tmp_path / "precious" / "thesis.docx").write_text("x")
    with pytest.raises(UsageError, match="不是先前的輸出"):
        run(finished[1], demo, tmp_path / "precious", runs_dir=None)
    assert (tmp_path / "precious" / "thesis.docx").exists()


def test_pwt_only_says_what_did_not_run(tmp_path, demo):
    snapshot = build_snapshot(tmp_path, demo, skip=("wdi", "dgbas", "weo"))
    with pytest.raises(SnapshotError, match="尚未封存"):
        run(snapshot, demo, tmp_path / "out", runs_dir=None)
    outcome = run(snapshot, demo, tmp_path / "out", profile="pwt-only", runs_dir=None)
    coverage = outcome.results.coverage.frame
    assert set(coverage.loc[coverage["source"] != "pwt11", "cell_status"]) == {"not_run"}
    skipped = {(s["analysis"], s["source"]) for s in outcome.results.audit["skipped"]}
    assert ("nominal_rank", "weo") in skipped
    assert ("hybrid_growth", "hybrid:wdi+dgbas") in skipped
    assert len(pd.read_csv(tmp_path / "out" / "ranks.csv")) == 0
    check_run(tmp_path / "out")


def test_degraded_run_marks_the_broken_source_as_unknown(tmp_path, demo):
    snapshot = build_snapshot(tmp_path, demo, skip=("weo",))
    outcome = run(snapshot, demo, tmp_path / "out", degraded=True, runs_dir=None)
    rates = outcome.results.coverage.rates(by_metric=False).set_index("source")
    assert pd.isna(rates.at["weo", "rate"])
    assert rates.at["weo", "eligible"] == 90
    assert outcome.manifest["degraded"]
    assert "weo" not in set(outcome.results.effects.frame["source"])
    check_run(tmp_path / "out")


def test_degraded_never_replaces_the_primary_source(tmp_path, demo):
    snapshot = build_snapshot(tmp_path, demo, skip=("pwt11",))
    with pytest.raises(SnapshotError):
        run(snapshot, demo, tmp_path / "out", degraded=True, runs_dir=None)


def test_synthetic_data_cannot_enter_a_real_run(tmp_path, demo, asia12):
    snapshot = build_snapshot(tmp_path, demo)
    with pytest.raises(SnapshotError, match="不可混用"):
        run(snapshot, asia12, tmp_path / "out", runs_dir=None)
    with pytest.raises(SnapshotError, match="不可混用"):
        validate(snapshot, asia12, log=quiet)


def test_no_network_blocks_sockets():
    with no_network(), pytest.raises(SnapshotError), socket.socket() as sock:
        sock.connect(("127.0.0.1", 9))


# --- 輸出檢查 ----------------------------------------------------------------


def reseal(folder):
    """改完輸出後重算雜湊，確認擋下來的是內容檢查，不只是雜湊。"""
    from missing_taiwan.pipeline import finish_manifest

    finish_manifest(folder, json.loads((folder / "manifest.json").read_text()))


def test_check_detects_edited_numbers(copy):
    text = (copy / "effects.csv").read_text()
    (copy / "effects.csv").write_text(text.replace(",2.0,", ",2.5,"))
    with pytest.raises(InvariantError, match="SHA-256"):
        check_run(copy)
    reseal(copy)
    with pytest.raises(InvariantError, match="不成立"):
        check_run(copy)


def test_check_recomputes_from_observations(copy):
    frame = pd.read_parquet(copy / "observations.parquet")
    picked = (frame["source"] == "pwt11") & (frame["iso3"] == "AAA") & (frame["year"] == 2023)
    frame.loc[picked & (frame["metric"] == "real_gdp_growth_pct"), "canonical_value"] += 0.5
    frame.to_parquet(copy / "observations.parquet", index=False)
    reseal(copy)
    with pytest.raises(InvariantError, match="等權差值與原始觀察值重算一致"):
        check_run(copy)


def publish_weo(folder, level):
    manifest = json.loads((folder / "manifest.json").read_text())
    manifest["config"]["sources"]["weo"]["license"]["publish"] = level
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False))
    reseal(folder)


def test_public_export_has_no_trace_of_withheld_values(copy, tmp_path):
    publish_weo(copy, "withheld")
    public = tmp_path / "public"
    export(copy, public)
    assert {p.name for p in public.iterdir()} == PUBLIC_FILES
    effects = pd.read_csv(public / "effects.csv")
    assert not effects["source"].str.contains("weo").any()
    coverage = pd.read_csv(public / "coverage.csv")
    assert set(coverage.loc[coverage["source"] == "weo", "cell_status"]) == {"not_run"}
    audit = json.loads((public / "audit.json").read_text())
    assert all("weo" not in (d["source_a"], d["source_b"]) for d in audit["target_source_differences"])
    assert audit["top5"] == []
    check_run(public)  # 公開資料夾會自動改走白名單檢查


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("raw.zip", "x", "不在清單上"),
        ("methods.md", "見 /Users/someone/data/raw", "本機路徑"),
        ("methods.md", "someone@example.com", "電子郵件"),
        ("summary.en.md", 'token = "abcdef123456"', "憑證"),
    ],
)
def test_public_whitelist_rejects(copy, tmp_path, name, content, message):
    public = tmp_path / "public"
    export(copy, public)
    (public / name).write_text(content, encoding="utf-8")
    reseal(public)
    with pytest.raises(PublishError, match=message) as caught:
        check_public(public)
    assert caught.value.exit_code == 5


def test_public_whitelist_rejects_withheld_rows(copy, tmp_path):
    """即使有人手動把未核准來源的表格貼回公開資料夾，也會被擋。"""
    publish_weo(copy, "withheld")
    public = tmp_path / "public"
    export(copy, public)
    for name, message in (("effects.csv", "未核准來源"), ("audit.json", "未核准來源")):
        kept = (public / name).read_bytes()
        shutil.copyfile(copy / name, public / name)
        reseal(public)
        with pytest.raises(PublishError, match=message):
            check_public(public)
        (public / name).write_bytes(kept)


def test_export_refuses_and_keeps_the_previous_public_folder(copy, tmp_path):
    public = tmp_path / "public"
    export(copy, public)
    before = (public / "manifest.json").read_bytes()
    manifest = json.loads((copy / "manifest.json").read_text())
    manifest["config"]["sources"]["pwt11"]["license"]["attribution"] = "見 /Users/someone/notes.txt"
    (copy / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False))
    reseal(copy)
    with pytest.raises(PublishError, match="本機路徑"):
        export(copy, public)
    assert (public / "manifest.json").read_bytes() == before


def test_derived_sources_publish_results_but_not_raw_values(copy, tmp_path, finished):
    publish_weo(copy, "derived")
    public = tmp_path / "public"
    export(copy, public)
    full = pd.read_csv(copy / "effects.csv")
    effects = pd.read_csv(public / "effects.csv")
    keys = ["analysis", "source", "year", "omitted_iso3"]
    both = full.merge(effects, on=keys, suffixes=("", "_public"))
    assert len(both) == len(full) == len(effects)
    complete = both["quality"] != "insufficient_panel"
    assert both.loc[complete, "delta_pp"].equals(both.loc[complete, "delta_pp_public"])  # 結果不變
    # 原始值：IMF 的全部拿掉；混合來源只拿掉取自 IMF 的目標，WDI 的成員保留。
    from_weo = (both["source"] == "weo") | (
        (both["source"] == "hybrid:wdi+weo") & (both["omitted_iso3"] == "TWN")
    )
    assert both.loc[complete & from_weo, "omitted_value_public"].isna().all()
    assert both.loc[complete & ~from_weo, "omitted_value_public"].notna().all()
    ranks = pd.read_csv(public / "ranks.csv")
    assert ranks["value"].isna().all()
    assert ranks["rank_full"].notna().any()
    coverage = pd.read_csv(public / "coverage.csv")
    assert "not_run" not in set(coverage.loc[coverage["source"] == "weo", "cell_status"])
    check_run(public)


@pytest.mark.parametrize("name", ["effects.csv", "ranks.csv", "comparison.csv", "hybrid_decomposition.csv"])
def test_raw_values_of_a_derived_source_are_caught(copy, tmp_path, name):
    publish_weo(copy, "derived")
    public = tmp_path / "public"
    export(copy, public)
    shutil.copyfile(copy / name, public / name)
    reseal(public)
    with pytest.raises(PublishError, match="的原始值"):
        check_public(public)


@pytest.mark.parametrize("name", ["report.html", "audit.json"])
def test_raw_values_inside_documents_are_caught(copy, tmp_path, name):
    publish_weo(copy, "derived")
    public = tmp_path / "public"
    export(copy, public)
    shutil.copyfile(copy / name, public / name)
    reseal(public)
    with pytest.raises(PublishError, match="的原始值"):
        check_public(public)


def test_public_folder_must_credit_every_source(copy, tmp_path):
    publish_weo(copy, "derived")
    manifest = json.loads((copy / "manifest.json").read_text())
    manifest["config"]["sources"]["weo"]["license"]["attribution"] = "Source: IMF (test credit)"
    (copy / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False))
    reseal(copy)
    public = tmp_path / "public"
    export(copy, public)
    text = (public / "methods.md").read_text(encoding="utf-8")
    (public / "methods.md").write_text(text.replace("Source: IMF (test credit)", ""), encoding="utf-8")
    reseal(public)
    with pytest.raises(PublishError, match="沒有標示來源 weo"):
        check_public(public)
