"""把原始檔變成 Observations：先展開預期格，再用實際資料去填。"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pandas as pd

from ..contracts import (
    METRIC_UNITS,
    METRICS,
    MUST_BE_POSITIVE,
    OBSERVATION_COLUMNS,
    Config,
    FileSpec,
    Observations,
    ParsedSource,
    SnapshotError,
    SourceParseError,
    Status,
    to_canonical,
)
from . import dgbas, pwt, wdi, weo

PARSERS = {"pwt": pwt, "wdi": wdi, "dgbas": dgbas, "weo": weo}


def parser_version(source: str, config: Config) -> str:
    return PARSERS[config.sources[source].kind].PARSER_VERSION


def parse_one(source: str, path: Path, file: FileSpec, config: Config) -> ParsedSource:
    """只檢查一個檔案，抓取或匯入後、改名之前使用。"""
    spec = config.sources[source]
    parsed = ParsedSource(source=source, release="", vintage="")
    PARSERS[spec.kind].parse_file(path, file, spec, config, parsed)
    return parsed


def parse_raw(source: str, files: list[Path], config: Config) -> ParsedSource:
    spec = config.sources[source]
    by_name = {path.name: path for path in files}
    missing = [file.name for file in spec.files if file.name not in by_name]
    if missing:
        raise SnapshotError(f"{source} 缺檔：{', '.join(missing)}")
    parsed = ParsedSource(source=source, release="", vintage="")
    for file in spec.files:
        PARSERS[spec.kind].parse_file(by_name[file.name], file, spec, config, parsed)
    return parsed


def parse_snapshot(
    source: str, files: list[Path], config: Config, snapshot_id: str = "adhoc"
) -> Observations:
    return to_observations(parse_raw(source, files, config), config, snapshot_id)


def _grid(source: str, config: Config) -> list[tuple[str, str, int]]:
    """(指標, 經濟體, 年)。起始年的前一年只要人口與 PWT 原值，供權重與年增率使用。"""
    years = config.years
    grid = []
    for metric in METRICS:
        span = years.with_warmup if metric == "population" else years.study
        grid += [(metric, iso3, year) for iso3 in config.economies for year in span]
    for metric in config.sources[source].auxiliary:
        grid += [(metric, iso3, year) for iso3 in config.economies for year in years.with_warmup]
    return grid


def _applicable(source: str, metric: str, iso3: str, config: Config) -> bool:
    spec = config.sources[source]
    if metric in spec.not_applicable:
        return False
    return spec.only_economies is None or iso3 in spec.only_economies


def not_applicable_reasons(config: Config) -> dict[tuple[str, str, str], str]:
    reasons = {}
    for source, spec in config.sources.items():
        for metric in METRICS:
            for iso3 in config.economies:
                if metric in spec.not_applicable:
                    reasons[(source, metric, iso3)] = spec.not_applicable[metric]
                elif not _applicable(source, metric, iso3, config):
                    reasons[(source, metric, iso3)] = "此來源只提供 " + "、".join(spec.only_economies)
    return reasons


def to_observations(parsed: ParsedSource, config: Config, snapshot_id: str) -> Observations:
    source = parsed.source
    spec = config.sources[source]
    rows = []
    for metric, iso3, year in _grid(source, config):
        metric_spec = spec.metrics.get(metric) or spec.auxiliary.get(metric)
        row = {
            "snapshot_id": snapshot_id,
            "source": source,
            "iso3": iso3,
            "year": year,
            "metric": metric,
            "source_label": parsed.labels.get(iso3, ""),
            "raw_key": metric_spec.raw_key if metric_spec else "",
            "raw_value": "",
            "raw_unit": metric_spec.raw_unit if metric_spec else "",
            "canonical_value": float("nan"),
            "canonical_unit": METRIC_UNITS[metric],
            "status": "",
            "vintage": parsed.vintage,
            "origin_file": "",
            "locator": "",
            "parent_keys": "",
        }
        if not _applicable(source, metric, iso3, config):
            row["status"] = Status.NOT_APPLICABLE
        elif metric_spec.derived:
            _fill_growth(row, parsed, metric_spec.raw_key)
        else:
            _fill_observed(row, parsed, metric_spec.scale)
        rows.append(row)
    return Observations(pd.DataFrame(rows, columns=OBSERVATION_COLUMNS))


def _fill_observed(row: dict, parsed: ParsedSource, scale: int) -> None:
    metric, iso3, year = row["metric"], row["iso3"], row["year"]
    cell = parsed.cells.get((metric, iso3, year))
    if cell is None:
        listed = iso3 in parsed.entities.get(metric, set())
        row["status"] = Status.YEAR_MISSING if listed else Status.ENTITY_ABSENT
        return
    row.update(
        source_label=cell.source_label,
        raw_value=cell.raw_value,
        origin_file=cell.origin_file,
        locator=cell.locator,
    )
    if cell.value is None:
        row["status"] = Status.YEAR_MISSING
    elif cell.forecast:
        row["status"] = Status.FORECAST_EXCLUDED
    else:
        if metric in MUST_BE_POSITIVE and cell.value <= Decimal(0):
            raise SourceParseError(
                f"{metric} 必須大於零，讀到 {cell.raw_value}", file=cell.origin_file, locator=cell.locator
            )
        row["status"] = Status.OBSERVED
        row["canonical_value"] = to_canonical(cell.value, scale)


def _fill_growth(row: dict, parsed: ParsedSource, level: str) -> None:
    """100 × [水準(t) ÷ 水準(t−1) − 1]。按年份取值，缺年就是缺值，不會誤用更早的一年。"""
    iso3, year = row["iso3"], row["year"]
    if iso3 not in parsed.entities.get(level, set()):
        row["status"] = Status.ENTITY_ABSENT
        return
    keys = [(level, iso3, year - 1), (level, iso3, year)]
    cells = [parsed.cells.get(key) for key in keys]
    row["parent_keys"] = ";".join(f"{parsed.source}|{i}|{y}|{m}" for m, i, y in keys)
    present = [c for c in cells if c is not None]
    if present:
        row["source_label"] = present[-1].source_label
        row["origin_file"] = present[-1].origin_file
        row["locator"] = " ÷ ".join(c.locator for c in reversed(present))
    if any(c is None or c.value is None or c.value <= 0 for c in cells):
        row["status"] = Status.DEPENDENCY_MISSING
        return
    before, after = float(cells[0].value), float(cells[1].value)
    row["status"] = Status.DERIVED
    row["raw_value"] = f"{cells[0].raw_value} → {cells[1].raw_value}"
    row["canonical_value"] = 100 * (after / before - 1)


def source_error_observations(source: str, config: Config, snapshot_id: str) -> Observations:
    """來源失敗時仍輸出完整的預期格，狀態是「無法判斷」，不是缺值。"""
    parsed = ParsedSource(source=source, release="", vintage="")
    rows = to_observations(parsed, config, snapshot_id).frame
    applicable = rows["status"] != str(Status.NOT_APPLICABLE)
    rows.loc[applicable, "status"] = str(Status.SOURCE_ERROR)
    rows["parent_keys"] = ""
    return Observations(rows)
