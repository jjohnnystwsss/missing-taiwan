from __future__ import annotations

import pytest

from conftest import edit
from missing_taiwan import synthetic
from missing_taiwan.analysis import audit
from missing_taiwan.contracts import InvariantError, SourceParseError
from missing_taiwan.ingest import parse_snapshot, source_error_observations

YEARS = range(2017, 2024)
FULL = dict.fromkeys(YEARS, 2.0)


def cell(observations, metric, iso3, year):
    frame = observations.frame
    rows = frame[(frame["metric"] == metric) & (frame["iso3"] == iso3) & (frame["year"] == year)]
    assert len(rows) == 1
    return rows.iloc[0]


# --- WDI ---------------------------------------------------------------------


def wdi_files(tmp_path, demo, growth, **options):
    files = []
    for metric, spec in demo.sources["wdi"].metrics.items():
        data = growth if metric == "real_gdp_growth_pct" else {"AAA": FULL, "BBB": FULL}
        extra = options if metric == "real_gdp_growth_pct" else {}
        files.append(
            synthetic.write_wdi_zip(
                tmp_path / f"{spec.raw_key}.zip", spec.raw_key, spec.raw_unit, data, YEARS, **extra
            )
        )
    return files


def test_m03_blank_year_and_absent_row_are_different(tmp_path, demo):
    blank = {"AAA": FULL, "BBB": FULL, "TWN": {**FULL, 2020: ""}}
    observations = parse_snapshot("wdi", wdi_files(tmp_path / "a", demo, blank), demo)
    assert cell(observations, "real_gdp_growth_pct", "TWN", 2020)["status"] == "year_missing"
    assert cell(observations, "real_gdp_growth_pct", "TWN", 2021)["status"] == "observed"

    absent = parse_snapshot("wdi", wdi_files(tmp_path / "b", demo, {"AAA": FULL, "BBB": FULL}), demo)
    assert cell(absent, "real_gdp_growth_pct", "TWN", 2020)["status"] == "entity_absent"

    coverage = audit(absent, demo.design).frame
    row = coverage[(coverage["metric"] == "real_gdp_growth_pct") & (coverage["economy"] == "TWN")].iloc[0]
    assert (row["cell_status"], row["eligible_years"], row["observed_years"]) == ("entity_absent", 6, 0)


def test_m03_lost_control_rows_mean_source_error(tmp_path, demo):
    with pytest.raises(SourceParseError, match="控制列"):
        parse_snapshot("wdi", wdi_files(tmp_path, demo, {"TWN": FULL}), demo)
    broken = source_error_observations("wdi", demo, "s")
    coverage = audit(broken, demo.design)
    assert set(coverage.frame["cell_status"]) == {"source_error"}
    assert coverage.frame["observed_years"].isna().all()
    assert coverage.rates()["rate"].isna().all()  # 無法判斷，不是 0%


def test_wdi_rejects_wrong_database(tmp_path, demo):
    files = wdi_files(tmp_path, demo, {"AAA": FULL, "BBB": FULL}, data_source="Global Findex")
    with pytest.raises(SourceParseError, match="不是 WDI"):
        parse_snapshot("wdi", files, demo)


def test_wdi_missing_year_column_fails_the_file(tmp_path, demo):
    spec = demo.sources["wdi"].metrics["real_gdp_growth_pct"]
    files = wdi_files(tmp_path, demo, {"AAA": FULL, "BBB": FULL})
    synthetic.write_wdi_zip(
        files[0], spec.raw_key, spec.raw_unit, {"AAA": FULL, "BBB": FULL}, range(2017, 2023)
    )
    with pytest.raises(SourceParseError, match=r"缺年份欄：\[2023\]"):
        parse_snapshot("wdi", files, demo)


def test_wdi_duplicate_rows(tmp_path, demo):
    spec = demo.sources["wdi"].metrics["real_gdp_growth_pct"]
    same = ["甲地", "AAA", spec.raw_unit, spec.raw_key, *["2.0"] * len(YEARS)]
    data = {"AAA": FULL, "BBB": FULL}
    observations = parse_snapshot("wdi", wdi_files(tmp_path / "a", demo, data, extra_rows=[same]), demo)
    assert cell(observations, "real_gdp_growth_pct", "AAA", 2023)["canonical_value"] == 2.0
    other = [*same[:-1], "2.5"]
    with pytest.raises(SourceParseError, match=r"第 8 行, 2023 欄：重複鍵"):
        parse_snapshot("wdi", wdi_files(tmp_path / "b", demo, data, extra_rows=[other]), demo)


@pytest.mark.parametrize("bad", ["n/a", "NaN", "Infinity", "1,2"])
def test_wdi_illegal_numbers_report_the_line(tmp_path, demo, bad):
    data = {"AAA": FULL, "BBB": {**FULL, 2022: bad}}
    with pytest.raises(SourceParseError, match="第 7 行, 2022 欄"):
        parse_snapshot("wdi", wdi_files(tmp_path, demo, data), demo)


def test_negative_growth_is_kept_but_population_must_be_positive(tmp_path, demo):
    data = {"AAA": {**FULL, 2020: -4.5}, "BBB": {**FULL, 2020: 0}}
    observations = parse_snapshot("wdi", wdi_files(tmp_path, demo, data), demo)
    assert cell(observations, "real_gdp_growth_pct", "AAA", 2020)["canonical_value"] == -4.5
    assert cell(observations, "real_gdp_growth_pct", "BBB", 2020)["status"] == "observed"
    spec = demo.sources["wdi"].metrics["population"]
    files = wdi_files(tmp_path, demo, data)
    synthetic.write_wdi_zip(
        tmp_path / "SP.POP.TOTL.zip",
        spec.raw_key,
        spec.raw_unit,
        {"AAA": {**FULL, 2020: 0}, "BBB": FULL},
        YEARS,
    )
    with pytest.raises(SourceParseError, match="必須大於零"):
        parse_snapshot("wdi", files, demo)


# --- IMF ---------------------------------------------------------------------


def weo_files(tmp_path, demo, overrides=None, **options):
    source = demo.sources["weo"]
    files = []
    for metric, spec in source.metrics.items():
        data = {"AAA": FULL, "BBB": FULL, "TWN": FULL, **(overrides or {}).get(metric, {})}
        arguments = {"release": source.release, "projection_year": 2024, **options}
        files.append(
            synthetic.write_weo_json(
                tmp_path / f"{spec.raw_key}.json", spec.raw_key, spec.raw_unit, data, **arguments
            )
        )
    return files


def test_m04_weo_filters_and_scales(tmp_path, demo):
    extra = {
        "gdp_usd": {"TWN": {**FULL, 2023: 2.5}, "WEOWORLD": {2023: 105000}, "ZZZ": {2023: 1}},
        "gdp_pc_usd": {"TWN": {**FULL, 2023: 2.5}},
        "real_gdp_growth_pct": {"TWN": {**FULL, 2024: 3.0}},
    }
    observations = parse_snapshot("weo", weo_files(tmp_path, demo, extra), demo)
    assert cell(observations, "gdp_usd", "TWN", 2023)["canonical_value"] == 2_500_000_000
    assert cell(observations, "gdp_pc_usd", "TWN", 2023)["canonical_value"] == 2.5
    assert cell(observations, "population", "TWN", 2023)["canonical_value"] == 2_000_000
    assert set(observations.frame["iso3"]) == {"AAA", "BBB", "TWN"}
    assert observations.frame["year"].max() == 2023


def test_weo_forecasts_inside_the_study_period_are_excluded(tmp_path, demo):
    observations = parse_snapshot("weo", weo_files(tmp_path, demo, projection_year=2023), demo)
    row = cell(observations, "real_gdp_growth_pct", "TWN", 2023)
    assert row["status"] == "forecast_excluded"
    assert row["raw_value"] == "2.0"
    assert row["canonical_value"] != row["canonical_value"]
    coverage = audit(observations, demo.design).frame
    assert set(coverage["cell_status"]) == {"partial"}


def test_weo_without_projection_year_is_quarantined_until_registered(tmp_path, demo):
    files = weo_files(tmp_path, demo, projection_year=None)
    with pytest.raises(SourceParseError, match="先隔離"):
        parse_snapshot("weo", files, demo)
    release = demo.sources["weo"].release
    registered = edit(demo, "weo", historical_through={release: 2022})
    observations = parse_snapshot("weo", files, registered)
    assert cell(observations, "population", "TWN", 2022)["status"] == "observed"
    assert cell(observations, "population", "TWN", 2023)["status"] == "forecast_excluded"


@pytest.mark.parametrize(
    ("options", "message"),
    [({"release": "World Economic Outlook (April 2026)"}, "不可混用"), ({"dataset": "FM"}, "不是 WEO")],
)
def test_weo_rejects_other_versions(tmp_path, demo, options, message):
    with pytest.raises(SourceParseError, match=message):
        parse_snapshot("weo", weo_files(tmp_path, demo, **options), demo)


def test_weo_rejects_unknown_unit_and_bad_json(tmp_path, demo):
    files = weo_files(tmp_path, demo)
    source = demo.sources["weo"]
    synthetic.write_weo_json(
        files[1],
        "NGDPD",
        "Trillions",
        {"AAA": FULL, "BBB": FULL},
        release=source.release,
        projection_year=2024,
    )
    with pytest.raises(SourceParseError, match="單位是 'Trillions'"):
        parse_snapshot("weo", files, demo)
    files[1].write_text('{"values": {"NGDPD": {"TWN": {"2023": NaN}}}}', encoding="utf-8")
    with pytest.raises(SourceParseError, match="不是有限值"):
        parse_snapshot("weo", files, demo)
    files[1].write_text('{"a": 1, "a": 2}', encoding="utf-8")
    with pytest.raises(SourceParseError, match="重複鍵"):
        parse_snapshot("weo", files, demo)


# --- PWT ---------------------------------------------------------------------


def pwt_file(tmp_path, demo, levels, **options):
    rows = [
        {"countrycode": iso3, "country": iso3, "year": year, "pop": 1.5, "rgdpna": value, "cgdpo": 50.0}
        for iso3, series in levels.items()
        for year, value in series.items()
    ]
    spec = demo.sources["pwt11"]
    return synthetic.write_pwt_xlsx(
        tmp_path / spec.files[0].name, rows, **{"release": spec.release, **options}
    )


def test_m05_growth_needs_two_adjacent_years_of_the_same_place(tmp_path, demo):
    steady = dict.fromkeys(YEARS, 100.0)
    gap = {year: 100.0 + year - 2017 for year in YEARS if year != 2020}
    levels = {"AAA": {**steady, 2023: 103.0}, "BBB": gap, "TWN": steady}
    observations = parse_snapshot("pwt11", [pwt_file(tmp_path, demo, levels)], demo)
    growth = "real_gdp_growth_pct"
    assert cell(observations, growth, "AAA", 2023)["canonical_value"] == pytest.approx(3.0)
    assert cell(observations, growth, "AAA", 2023)["status"] == "derived"
    assert cell(observations, growth, "AAA", 2022)["canonical_value"] == 0.0
    assert cell(observations, growth, "BBB", 2020)["status"] == "dependency_missing"
    assert cell(observations, growth, "BBB", 2021)["status"] == "dependency_missing"  # 不跨過缺年
    assert cell(observations, growth, "BBB", 2022)["status"] == "derived"
    # 乙地第一年緊接在甲地最後一年之後，不可以拿甲地當前一年。
    assert cell(observations, growth, "BBB", 2018)["canonical_value"] == pytest.approx(1.0)
    parents = cell(observations, growth, "TWN", 2018)["parent_keys"]
    assert parents == "pwt11|TWN|2017|rgdpna;pwt11|TWN|2018|rgdpna"


def test_pwt_units_and_columns(tmp_path, demo):
    steady = {i: dict.fromkeys(YEARS, 100.0) for i in ("AAA", "BBB", "TWN")}
    observations = parse_snapshot("pwt11", [pwt_file(tmp_path, demo, steady)], demo)
    assert cell(observations, "population", "TWN", 2017)["canonical_value"] == 1_500_000
    assert cell(observations, "gdp_usd", "TWN", 2023)["status"] == "not_applicable"
    with pytest.raises(SourceParseError, match=r"缺欄位 \['rgdpna'\]"):
        path = pwt_file(tmp_path, demo, steady, columns=("countrycode", "country", "year", "pop", "cgdpo"))
        parse_snapshot("pwt11", [path], demo)
    with pytest.raises(SourceParseError, match="不是 PWT"):
        parse_snapshot("pwt11", [pwt_file(tmp_path, demo, steady, release="10.01")], demo)


# --- 主計總處 ----------------------------------------------------------------


def dgbas_rows(demo, **growth):
    specs = demo.sources["dgbas"].metrics
    rows = [
        (s.raw_key, y, "Y", "原始值", 5)
        for m, s in specs.items()
        if m != "real_gdp_growth_pct"
        for y in YEARS
    ]
    return rows + [
        (specs["real_gdp_growth_pct"].raw_key, y, "Y", "原始值", growth.get(f"y{y}", 1.5)) for y in YEARS
    ]


def test_m06_only_the_exact_item_frequency_and_type(tmp_path, demo):
    path = tmp_path / demo.sources["dgbas"].files[0].name
    rows = dgbas_rows(demo, y2023="", y2022=-1.2)
    noise = [
        ("經濟成長率(%)", 2022, "Y", "年增率(%)", 77),
        ("經濟成長率(%)", 2022, "Q", "原始值", 88),
        ("國民所得毛額GNI(名目值，百萬美元)", 2022, "Y", "原始值", 99),
    ]
    synthetic.write_dgbas_xml(path, [*noise, *rows])
    observations = parse_snapshot("dgbas", [path], demo)
    growth = "real_gdp_growth_pct"
    assert cell(observations, growth, "TWN", 2022)["canonical_value"] == -1.2
    assert cell(observations, growth, "TWN", 2023)["status"] == "year_missing"
    assert cell(observations, "gdp_usd", "TWN", 2022)["canonical_value"] == 5_000_000
    assert cell(observations, growth, "AAA", 2022)["status"] == "not_applicable"
    assert cell(observations, "cpi_avg_growth_pct", "TWN", 2022)["status"] == "not_applicable"
    applicable = audit(observations, demo.design).rates(by_metric=False).iloc[0]
    assert (applicable["observed"], applicable["eligible"]) == (23, 24)


def test_m06_similar_item_name_is_not_a_substitute(tmp_path, demo):
    path = tmp_path / demo.sources["dgbas"].files[0].name
    rows = [("經濟成長率（%）" if r[0] == "經濟成長率(%)" else r[0], *r[1:]) for r in dgbas_rows(demo)]
    synthetic.write_dgbas_xml(path, rows)
    with pytest.raises(SourceParseError, match="不以相似名稱替代"):
        parse_snapshot("dgbas", [path], demo)


def test_xml_entities_are_refused(tmp_path, demo):
    path = tmp_path / demo.sources["dgbas"].files[0].name
    path.write_text(
        '<!DOCTYPE d [<!ENTITY a "b">]><DataSet><Obs><Item>&a;</Item></Obs></DataSet>', encoding="utf-8"
    )
    with pytest.raises(SourceParseError, match="XML 無法解析"):
        parse_snapshot("dgbas", [path], demo)


def test_observations_refuse_duplicate_keys(tmp_path, demo):
    path = tmp_path / demo.sources["dgbas"].files[0].name
    synthetic.write_dgbas_xml(path, dgbas_rows(demo))
    observations = parse_snapshot("dgbas", [path], demo)
    with pytest.raises(InvariantError, match="主鍵重複"):
        type(observations).concat([observations, observations])
