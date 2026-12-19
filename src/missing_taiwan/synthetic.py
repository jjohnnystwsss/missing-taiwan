"""合成資料：照四種來源的真實檔案格式寫出小檔案，給 mt demo 與 CI 用。數字全是編的。"""

from __future__ import annotations

import json
import os
import re
import zipfile
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from xml.sax.saxutils import escape

import openpyxl
import yaml

from .contracts import Config

NOTICE = "合成測試資料"
ZIP_TIME = (2026, 1, 1, 0, 0, 0)

Series = Mapping[str, Mapping[int, object]]


def config_dir() -> Path:
    """倉庫裡用 configs/；從 wheel 安裝時用打包進去的同一份。"""
    repo = Path(__file__).resolve().parents[2] / "configs"
    return repo if (repo / "sources.yaml").exists() else Path(__file__).parent / "_configs"


# --- 各來源的檔案產生器 -----------------------------------------------------


def write_wdi_zip(
    path: Path,
    code: str,
    indicator_name: str,
    data: Series,
    years: range,
    *,
    data_source: str = "World Development Indicators",
    updated: str = "2026-01-01",
    names: Mapping[str, str] | None = None,
    extra_rows: list[list[str]] | None = None,
) -> Path:
    names = names or {}

    def line(cells: list[object]) -> str:
        # 世界銀行的主檔每列都以多餘的逗號結尾。
        return ",".join('"' + str(c).replace('"', '""') + '"' for c in cells) + ","

    header = ["Country Name", "Country Code", "Indicator Name", "Indicator Code", *years]
    rows = [
        line(["Data Source", data_source]),
        "",
        line(["Last Updated Date", updated]),
        "",
        line(header),
    ]
    for iso3, series in data.items():
        cells = [series.get(year, "") for year in years]
        rows.append(line([names.get(iso3, iso3), iso3, indicator_name, code, *cells]))
    rows += [line(row) for row in extra_rows or []]
    metadata_indicator = "\n".join(
        [
            line(["INDICATOR_CODE", "INDICATOR_NAME", "SOURCE_NOTE", "SOURCE_ORGANIZATION"]),
            line([code, indicator_name, NOTICE, NOTICE]),
        ]
    )
    metadata_country = "\n".join(
        [
            line(["Country Code", "Region", "IncomeGroup", "SpecialNotes", "TableName"]),
            *(line([iso3, "", "", NOTICE, names.get(iso3, iso3)]) for iso3 in data),
        ]
    )
    members = {
        f"API_{code}_DS2_en_csv_v2_1.csv": "\r\n".join(rows) + "\r\n",
        f"Metadata_Indicator_API_{code}_DS2_en_csv_v2_1.csv": metadata_indicator,
        f"Metadata_Country_API_{code}_DS2_en_csv_v2_1.csv": metadata_country,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in members.items():
            archive.writestr(zipfile.ZipInfo(name, ZIP_TIME), b"\xef\xbb\xbf" + text.encode("utf-8"))
    return path


def write_weo_json(
    path: Path,
    code: str,
    unit: str,
    data: Series,
    *,
    release: str,
    projection_year: int | None,
    dataset: str = "WEO",
) -> Path:
    info = {
        "label": NOTICE,
        "description": NOTICE,
        "source": release,
        "unit": unit,
        "dataset": dataset,
        "last-modified": "2026-01-01 00:00:00",
    }
    if projection_year is not None:
        info["projection-year"] = projection_year
    document = {
        "indicators": {code: info},
        "values": {code: {i: {str(y): v for y, v in s.items()} for i, s in data.items()}},
        "api": {"version": "2", "output-method": "json"},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return path


def write_pwt_xlsx(
    path: Path,
    rows: list[Mapping[str, object]],
    *,
    release: str = "11.0",
    columns: tuple[str, ...] = (
        "countrycode",
        "country",
        "currency_unit",
        "year",
        "rgdpe",
        "pop",
        "cgdpo",
        "rgdpna",
    ),
) -> Path:
    book = openpyxl.Workbook()
    info = book.active
    info.title = "Info"
    info["A1"] = f"Penn World Table, version {release}"
    info["A2"] = NOTICE
    legend = book.create_sheet("Legend")
    for row in (
        ("Variable name", "Variable definition"),
        ("pop", "Population (in millions)"),
        ("cgdpo", "Output-side real GDP at current PPPs (in mil. 2021US$)"),
        ("rgdpna", "Real GDP at constant 2021 national prices (in mil. 2021US$)"),
    ):
        legend.append(row)
    data = book.create_sheet("Data")
    data.append(columns)
    for row in rows:
        data.append([row.get(column) for column in columns])
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    _freeze_xlsx(path)
    return path


def _freeze_xlsx(path: Path) -> None:
    """去掉存檔時間，同樣的內容就有同樣的雜湊。"""
    with zipfile.ZipFile(path) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}
    core = members["docProps/core.xml"].decode("utf-8")
    core = re.sub(r">\d{4}-\d\d-\d\dT[\d:.]+Z<", ">2026-01-01T00:00:00Z<", core)
    members["docProps/core.xml"] = core.encode("utf-8")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(zipfile.ZipInfo(name, ZIP_TIME), content)


def write_dgbas_xml(path: Path, observations: list[tuple[str, object, str, str, object]]) -> Path:
    """observations 的每筆是 (項目, 年, FREQ, TYPE, 值)。"""
    tags = ("Item", "TIME_PERIOD", "FREQ", "TYPE", "Item_VALUE")
    body = "".join(
        "<Obs>" + "".join(f"<{t}>{escape(str(v))}</{t}>" for t, v in zip(tags, obs, strict=True)) + "</Obs>"
        for obs in observations
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'<?xml version="1.0" encoding="utf-8"?><DataSet>{body}</DataSet>', encoding="utf-8")
    return path


# --- 示範案例 ---------------------------------------------------------------

YEARS = range(2017, 2024)
# 2023 年成長率是 1、3、8，等權平均 4；前一年人口比例 1：1：2，加權平均 5，方便手算核對。
GROWTH = {
    "AAA": {2018: 2.0, 2019: 2.5, 2020: -4.0, 2021: 5.0, 2022: 1.5, 2023: 1.0},
    "BBB": {2018: 4.0, 2019: 3.5, 2020: -1.0, 2021: 4.5, 2022: 3.0, 2023: 3.0},
    "TWN": {2018: 3.0, 2019: 3.0, 2020: 2.5, 2021: 6.5, 2022: 0.5, 2023: 8.0},
}
POPULATION = {
    "AAA": dict.fromkeys(YEARS, 1000000),
    "BBB": dict.fromkeys(YEARS, 1000000),
    "TWN": dict.fromkeys(YEARS, 2000000),
}
START_LEVEL = {"AAA": 40_000.0, "BBB": 8_000.0, "TWN": 50_000.0}
NAMES = {"AAA": "甲地", "BBB": "乙地", "TWN": "合成臺灣"}


def demo_config() -> Config:
    registry = yaml.safe_load((config_dir() / "sources.yaml").read_text(encoding="utf-8"))
    sources = registry["sources"]
    for spec in sources.values():
        spec["title"] = f"{NOTICE}／仿 {spec['title']} 格式"
        spec["title_en"] = "Synthetic test data"
        spec["pinned"] = False
        spec["landing_url"] = "synthetic:demo"
        spec.pop("documented", None)  # 官方文件的說明不適用於編造的資料
        spec["license"] = {
            "name": NOTICE,
            "url": "synthetic:demo",
            "publish": "values",
            "attribution": NOTICE,
        }
        if spec.get("control_rows"):
            spec["control_rows"] = ["AAA", "BBB"]
        for file in spec["files"]:
            file["url"] = "synthetic:demo"
            file.pop("sha256", None)
    sources["pwt11"]["release"] = "0.0-synthetic"
    sources["weo"]["release"] = "World Economic Outlook (synthetic)"
    return Config.model_validate(
        {
            "schema_version": 1,
            "experiment_id": "demo-three-places",
            "economies": ["TWN", "AAA", "BBB"],
            "target": "TWN",
            "years": {"start": 2018, "end": 2023, "warmup": 2017},
            "primary": {"source": "pwt11", "indicator": "real_gdp_growth_pct", "weighting": "equal"},
            "replication": {"source": "weo", "indicator": "real_gdp_growth_pct", "weighting": "equal"},
            "secondary": ["population_weighted", "hybrid_growth", "nominal_rank", "pwt_ols"],
            "missing_policy": "strict_by_analysis",
            "language": "zh-Hant",
            "sample_label": "三地合成樣本",
            "sample_label_en": "a synthetic three-place sample",
            "showcase_years": [2020, 2023],
            "labels": {iso3: {"zh": name, "en": f"{iso3} (synthetic)"} for iso3, name in NAMES.items()},
            "synthetic": True,
            "http": registry["http"],
            "sources": sources,
        }
    )


def _levels(iso3: str) -> dict[int, float]:
    level = {YEARS[0]: START_LEVEL[iso3]}
    for year in YEARS[1:]:
        level[year] = level[year - 1] * (1 + GROWTH[iso3][year] / 100)
    return level


def write_demo_files(root: Path, config: Config) -> dict[str, Path]:
    """寫出四個來源的檔案，並刻意留下真實世界會遇到的缺口。"""
    levels = {iso3: _levels(iso3) for iso3 in GROWTH}
    nominal = {i: {y: round(v * 1e6 * 1.1) for y, v in s.items()} for i, s in levels.items()}
    per_head = {i: {y: round(nominal[i][y] / POPULATION[i][y], 2) for y in YEARS} for i in nominal}
    prices = {i: {y: round(1.5 + 0.1 * (y - 2017), 1) for y in YEARS} for i in GROWTH}
    by_metric = {
        "real_gdp_growth_pct": GROWTH,
        "gdp_usd": nominal,
        "gdp_pc_usd": per_head,
        "cpi_avg_growth_pct": prices,
        "population": POPULATION,
    }

    pwt = config.sources["pwt11"]
    write_pwt_xlsx(
        root / "pwt11" / pwt.files[0].name,
        [
            {
                "countrycode": iso3,
                "country": NAMES[iso3],
                "year": year,
                "pop": POPULATION[iso3][year] / 1e6,
                "rgdpna": levels[iso3][year],
                "cgdpo": levels[iso3][year] * 0.9,
            }
            for iso3 in GROWTH
            for year in YEARS
        ],
        release=pwt.release,
    )

    for metric, spec in config.sources["wdi"].metrics.items():
        # 仿 WDI：檔案裡沒有 TWN 列；乙地 2019 年 CPI 空白。
        rows = {i: dict(s) for i, s in by_metric[metric].items() if i != "TWN"}
        if metric == "cpi_avg_growth_pct":
            rows["BBB"].pop(2019)
        write_wdi_zip(
            root / "wdi" / f"{spec.raw_key}.zip", spec.raw_key, spec.raw_unit, rows, YEARS, names=NAMES
        )

    for metric, spec in config.sources["weo"].metrics.items():
        # 乙地 2021 年成長率缺值，所以那一年整組不算；2024 年起是預測。
        rows = {}
        for iso3, series in by_metric[metric].items():
            rows[iso3] = {
                y: (round(v / spec.scale, 6) if spec.scale > 1 else v) for y, v in series.items()
            } | {2024: 9.9}
        if metric == "real_gdp_growth_pct":
            rows["BBB"].pop(2021)
            rows["TWN"][2022] = 3.5  # 與 PWT 版方向相反的一年
        write_weo_json(
            root / "weo" / f"{spec.raw_key}.json",
            spec.raw_key,
            spec.raw_unit,
            rows,
            release=config.sources["weo"].release,
            projection_year=2024,
        )

    items = []
    for metric, spec in config.sources["dgbas"].metrics.items():
        for year in YEARS:
            if metric == "real_gdp_growth_pct" and year not in GROWTH["TWN"]:
                items.append((spec.raw_key, year, "Y", "原始值", ""))
                continue
            value = by_metric[metric]["TWN"][year]
            if metric == "real_gdp_growth_pct":
                value = round(value + 0.12, 2)
            items.append((spec.raw_key, year, "Y", "原始值", value / spec.scale if spec.scale > 1 else value))
            items.append((spec.raw_key, year, "Y", "年增率(%)", 99))
    write_dgbas_xml(root / "dgbas" / config.sources["dgbas"].files[0].name, items)
    folders = {source: root / source for source in config.sources}
    stamp = datetime(*ZIP_TIME, tzinfo=UTC).timestamp()
    for folder in folders.values():
        for path in folder.iterdir():
            os.utime(path, (stamp, stamp))
    return folders
