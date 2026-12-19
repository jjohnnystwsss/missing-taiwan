from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import REPO
from missing_taiwan import synthetic
from missing_taiwan.cli import app
from missing_taiwan.snapshots import ingest, open_snapshot, validate

runner = CliRunner()


def invoke(*args: object):
    return runner.invoke(app, [str(a) for a in args])


@pytest.fixture(scope="module")
def demo_out(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("cli") / "demo"
    result = invoke("demo", "--out", out)
    assert result.exit_code == 0, result.output
    assert "合成測試資料" in result.output
    assert "差 +2.000000 個百分點" in result.output
    return out


def test_exit_0_check_and_export(demo_out, tmp_path):
    assert invoke("check", "--run", demo_out).exit_code == 0
    assert invoke("export", "--run", demo_out, "--profile", "public", "--out", tmp_path / "p").exit_code == 0
    assert invoke("check", "--run", tmp_path / "p").exit_code == 0


def test_demo_is_deterministic(demo_out, tmp_path):
    invoke("demo", "--out", tmp_path / "again")
    for name in ("effects.csv", "observations.parquet", "report.html"):
        assert (tmp_path / "again" / name).read_bytes() == (demo_out / name).read_bytes()


def test_exit_2_bad_arguments(demo_out, tmp_path):
    assert invoke("run", "--snapshot", "x").exit_code == 2
    assert (
        invoke("export", "--run", demo_out, "--profile", "everything", "--out", tmp_path / "p").exit_code == 2
    )
    assert invoke("fetch", "--snapshot", "x", "--source", "nope", "--data-root", tmp_path).exit_code == 2
    bad = tmp_path / "bad.yaml"
    bad.write_text("schema_version: 1\n", encoding="utf-8")
    (tmp_path / "sources.yaml").write_text(
        (REPO / "configs/sources.yaml").read_text(encoding="utf-8"), "utf-8"
    )
    assert invoke("validate", "--snapshot", "x", "--config", bad).exit_code == 2
    assert invoke("check", "--run", tmp_path).exit_code == 2


def test_exit_3_unusable_snapshot(tmp_path):
    config = REPO / "configs" / "asia12.yaml"
    result = invoke("validate", "--snapshot", "absent", "--config", config, "--data-root", tmp_path)
    assert result.exit_code == 3
    snapshot = open_snapshot(tmp_path, "partial", create=True)
    snapshot.save()
    out = tmp_path / "out"
    result = invoke(
        "run", "--snapshot", "partial", "--config", config, "--data-root", tmp_path, "--out", out, "--offline"
    )
    assert result.exit_code == 3
    assert not out.exists()


def test_exit_4_broken_invariant(demo_out, tmp_path):
    import shutil

    shutil.copytree(demo_out, tmp_path / "run")
    (tmp_path / "run" / "effects.csv").write_text("broken")
    assert invoke("check", "--run", tmp_path / "run").exit_code == 4


def test_exit_5_public_folder_with_a_stray_file(demo_out, tmp_path):
    assert invoke("export", "--run", demo_out, "--out", tmp_path / "p").exit_code == 0
    (tmp_path / "p" / "NGDP_RPCH.json").write_text("{}")
    result = invoke("check", "--run", tmp_path / "p")
    assert result.exit_code == 5


def test_demo_works_from_any_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert invoke("demo", "--out", "here").exit_code == 0
    manifest = json.loads((tmp_path / "here" / "manifest.json").read_text())
    assert manifest["contains_synthetic"] is True


def test_synthetic_snapshot_is_refused_by_the_real_config(tmp_path, demo):
    snapshot = open_snapshot(tmp_path / "raw", "fake", create=True, synthetic=True)
    for source, folder in synthetic.write_demo_files(tmp_path / "in", demo).items():
        ingest(snapshot, source, folder, demo, if_missing=True, log=lambda _: None)
    validate(snapshot, demo, log=lambda _: None)
    result = invoke(
        "run", "--snapshot", "fake", "--config", REPO / "configs" / "asia12.yaml",
        "--data-root", tmp_path / "raw", "--out", tmp_path / "out", "--runs-dir", tmp_path / "runs",
    )  # fmt: skip
    assert result.exit_code == 3
