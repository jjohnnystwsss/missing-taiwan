"""真資料驗收。需要本機已封存的快照；CI 沒有資料時整份略過。

用 MT_SNAPSHOT 指定快照名稱，預設 study01。
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import pandas as pd
import pytest
import yaml

from conftest import REPO
from missing_taiwan.analysis import leave_one_out
from missing_taiwan.contracts import Config, Observations
from missing_taiwan.pipeline import no_network, run
from missing_taiwan.publish.export import export
from missing_taiwan.publish.validate import PUBLIC_FILES, check_run
from missing_taiwan.snapshots import Snapshot, open_snapshot

pytestmark = pytest.mark.realdata

ROOT = REPO / "data" / "raw"
NAME = os.environ.get("MT_SNAPSHOT", "study01")
REFERENCE = yaml.safe_load((REPO / "tests/acceptance/reference_2026-12-19.yaml").read_text(encoding="utf-8"))


@dataclass
class Finished:
    snapshot: Snapshot
    out: object
    effects: pd.DataFrame
    observations: pd.DataFrame
    run_id: str


@pytest.fixture(scope="module")
def full(tmp_path_factory, asia12: Config) -> Finished:
    if not (ROOT / NAME / "manifest.json").exists():
        pytest.skip(f"沒有本機快照 {NAME}")
    snapshot = open_snapshot(ROOT, NAME)
    if snapshot.manifest["status"] != "sealed":
        pytest.skip(f"快照 {NAME} 還沒有四個來源都封存")
    out = tmp_path_factory.mktemp("real") / "run"
    with no_network():
        outcome = run(snapshot, asia12, out, runs_dir=None)
    return Finished(
        snapshot, out, outcome.results.effects.frame, outcome.results.observations.frame, outcome.run_id
    )


def same_file(full: Finished, key: str) -> None:
    source, name = key.split("/")
    if full.snapshot.entry(source, name)["sha256"] != REFERENCE["files"][key]:
        pytest.skip(f"{key} 與參考值的快照不同版本，另行檢閱差異")


def target(full: Finished, analysis: str, source: str, year: int) -> pd.Series:
    frame = full.effects
    rows = frame[
        (frame["analysis"] == analysis)
        & (frame["source"] == source)
        & (frame["year"] == year)
        & (frame["omitted_iso3"] == "TWN")
    ]
    assert len(rows) == 1
    return rows.iloc[0]


def value(full: Finished, source: str, metric: str, year: int, iso3: str = "TWN") -> float:
    frame = full.observations
    rows = frame[
        (frame["source"] == source)
        & (frame["metric"] == metric)
        & (frame["year"] == year)
        & (frame["iso3"] == iso3)
    ]
    assert len(rows) == 1
    return float(rows.iloc[0]["canonical_value"])


@pytest.mark.parametrize("source", ["pwt11", "weo"])
@pytest.mark.parametrize("year", [2020, 2023])
def test_reference_effects(full, source, year):
    if source == "pwt11":
        same_file(full, "pwt11/pwt110.xlsx")
    expected = REFERENCE["equal_growth"][source][year]
    row = target(full, "equal_growth", source, year)
    for key, column in (("full", "full"), ("minus", "minus"), ("delta", "delta_pp")):
        assert row[column] == pytest.approx(expected[key], abs=1e-6)


def test_reference_influence_and_regression(full):
    same_file(full, "pwt11/pwt110.xlsx")
    influence = pd.read_csv(full.out / "influence.csv")
    own = influence[
        (influence["analysis"] == "equal_growth")
        & (influence["source"] == "pwt11")
        & (influence["iso3"] == "TWN")
    ].iloc[0]
    assert own["mean_abs_delta_pp"] == pytest.approx(REFERENCE["pwt_influence"]["mean_abs"], abs=1e-6)
    assert own["mean_signed_delta_pp"] == pytest.approx(REFERENCE["pwt_influence"]["mean_signed"], abs=1e-6)
    assert own["max_abs_year"] == REFERENCE["pwt_influence"]["max_abs_year"]
    import json

    report = json.loads((full.out / "regression.json").read_text(encoding="utf-8"))
    drop = next(f for f in report["leave_one_out"] if f["omitted_iso3"] == "TWN")
    assert report["full"]["slope"] == pytest.approx(REFERENCE["regression"]["full"], abs=1e-5)
    assert drop["slope"] == pytest.approx(REFERENCE["regression"]["minus"], abs=1e-5)
    assert drop["slope_delta"] == pytest.approx(REFERENCE["regression"]["delta"], abs=1e-5)
    assert len(report["points"]) == 12


def test_raw_values(full):
    same_file(full, "pwt11/pwt110.xlsx")
    raw = REFERENCE["pwt_raw"]
    assert value(full, "pwt11", "rgdpna", 2022) == raw["rgdpna_2022"]
    assert value(full, "pwt11", "rgdpna", 2023) == raw["rgdpna_2023"]
    assert value(full, "pwt11", "population", 2023) == pytest.approx(raw["pop_2023"] * 1e6)
    assert value(full, "pwt11", "real_gdp_growth_pct", 2023) == pytest.approx(raw["growth_2023"], abs=1e-8)
    for metric, expected in REFERENCE["dgbas_2023"].items():
        assert value(full, "dgbas", metric, 2023) == pytest.approx(expected, rel=1e-12)


def test_weo_values_match_the_local_json(full, asia12):
    """不經過解析器，直接讀快照裡的 JSON，逐格核對數值與換算倍數。"""
    import json

    factors = {"NGDP_RPCH": 1, "NGDPD": 10**9, "NGDPDPC": 1, "PCPIPCH": 1, "LP": 10**6}
    compared = 0
    for metric, spec in asia12.sources["weo"].metrics.items():
        code = spec.raw_key
        document = json.loads(full.snapshot.path("weo", f"{code}.json").read_text(encoding="utf-8"))
        for iso3 in asia12.economies:
            for year in asia12.years.study:
                expected = document["values"][code][iso3][str(year)] * factors[code]
                assert value(full, "weo", metric, year, iso3) == pytest.approx(expected, rel=1e-12)
                compared += 1
    assert compared == 840


@pytest.mark.parametrize("year", [2020, 2023])
def test_reference_hybrid(full, year):
    same_file(full, "wdi/NY.GDP.MKTP.KD.ZG.zip")
    same_file(full, "dgbas/na8101a1a.xml")
    row = target(full, "hybrid_growth", "hybrid:wdi+dgbas", year)
    assert row["delta_pp"] == pytest.approx(REFERENCE["hybrid_wdi_dgbas"][year], abs=1e-6)


def test_reference_coverage(full):
    coverage = pd.read_csv(full.out / "coverage.csv")
    totals = coverage.groupby("source")[["observed_years", "eligible_years"]].sum()
    for source, (observed, eligible) in REFERENCE["coverage"].items():
        assert tuple(totals.loc[source].astype(int)) == (observed, eligible)


def test_168_rows_for_any_target(full, asia12):
    rows = full.effects[(full.effects["analysis"] == "equal_growth") & (full.effects["source"] == "pwt11")]
    assert len(rows) == 14 * 12
    panel = Observations(full.observations[full.observations["source"] == "pwt11"])
    japan = asia12.design.model_copy(update={"target": "JPN"})
    assert len(leave_one_out(panel, japan).frame) == 168


def test_sources_are_not_mixed(full):
    frame = full.observations
    pwt = frame[frame["source"] == "pwt11"]
    assert set(pwt["origin_file"]) <= {"pwt110.xlsx", ""}
    assert not frame["source"].str.startswith("hybrid").any()
    wdi = frame[(frame["source"] == "wdi") & (frame["iso3"] == "TWN")]
    assert wdi["canonical_value"].isna().all()


def test_offline_rerun_is_identical(full, asia12, tmp_path):
    with no_network():
        again = run(full.snapshot, asia12, tmp_path / "again", runs_dir=None)
    assert again.run_id == full.run_id
    for path in sorted(full.out.glob("*.csv")):
        assert (tmp_path / "again" / path.name).read_bytes() == path.read_bytes()


def test_outputs_and_wording(full):
    check_run(full.out)
    for name in ("report.html", "methods.md", "summary.en.md", "manifest.json"):
        assert (full.out / name).stat().st_size > 0
    page = (full.out / "report.html").read_text(encoding="utf-8")
    for phrase in ("亞洲經濟成長率", "亞洲平均成長率", "亞洲整體成長", "顯著性檢定通過"):
        assert phrase not in page


def test_public_folder(full, tmp_path):
    """IMF 只放算出的結果並標示來源；各經濟體的原始數值不放。"""
    public = tmp_path / "public"
    export(full.out, public)
    assert {p.name for p in public.iterdir()} == PUBLIC_FILES
    effects = pd.read_csv(public / "effects.csv")
    assert {"weo", "hybrid:wdi+weo"} <= set(effects["source"])
    weo = effects[(effects["source"] == "weo") & (effects["analysis"] == "equal_growth")]
    assert len(weo) == 168
    assert weo["delta_pp"].notna().all()
    assert weo["omitted_value"].isna().all()
    ranks = pd.read_csv(public / "ranks.csv")
    assert ranks["rank_full"].notna().all()
    assert ranks["value"].isna().all()
    for name in ("report.html", "methods.md", "summary.en.md"):
        text = (public / name).read_text(encoding="utf-8")
        assert "Source: International Monetary Fund, World Economic Outlook Database, October 2026" in text
