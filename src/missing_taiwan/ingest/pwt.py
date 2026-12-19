"""Penn World Table Excel。成長率由 rgdpna 換算，只認同經濟體的相鄰兩年。"""

from __future__ import annotations

import re
import warnings
from pathlib import Path

import openpyxl

from ..contracts import Cell, Config, FileSpec, ParsedSource, SourceConfig, SourceParseError, parse_number
from ._files import fingerprint, open_zip

PARSER_VERSION = "pwt-1"
REQUIRED = ("countrycode", "country", "year", "pop", "rgdpna", "cgdpo")


def parse_file(path: Path, file: FileSpec, spec: SourceConfig, config: Config, into: ParsedSource) -> None:
    name = path.name
    open_zip(path, config.http.max_uncompressed_mb).close()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # openpyxl 對未支援樣式的提醒與資料無關
        try:
            book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        except Exception as error:
            raise SourceParseError(f"Excel 無法開啟：{error}", file=name) from error
        try:
            _parse_book(book, name, spec, config, into)
        finally:
            book.close()


def _sheet(book, title: str, name: str):
    if title not in book.sheetnames:
        raise SourceParseError(f"缺工作表 {title}", file=name)
    sheet = book[title]
    sheet.reset_dimensions()  # 宣告範圍可達 1,048,576 列
    return sheet


def _parse_book(book, name: str, spec: SourceConfig, config: Config, into: ParsedSource) -> None:
    title = next(_sheet(book, "Info", name).iter_rows(max_row=1, max_col=1, values_only=True), (None,))[0]
    if not re.fullmatch(rf"Penn World Table, version {re.escape(spec.release)}", str(title).strip()):
        raise SourceParseError(f"Info!A1 是 {title!r}，不是 PWT {spec.release}", file=name)

    raw_specs = {
        s.raw_key: (m, s) for m, s in [*spec.auxiliary.items(), *spec.metrics.items()] if not s.derived
    }
    legend = {
        str(row[0]).strip(): str(row[1] or "").strip()
        for row in _sheet(book, "Legend", name).iter_rows(max_col=2, values_only=True)
        if row and row[0]
    }
    for raw_key, (_, metric_spec) in raw_specs.items():
        if metric_spec.legend and metric_spec.legend not in legend.get(raw_key, ""):
            raise SourceParseError(
                f"Legend 對 {raw_key} 的說明是 {legend.get(raw_key)!r}，"
                f"沒有登記的單位 {metric_spec.legend!r}",
                file=name,
            )

    rows = _sheet(book, "Data", name).iter_rows(values_only=True)
    header = [str(c).strip() if c is not None else "" for c in next(rows, ())]
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        raise SourceParseError(f"Data 缺欄位 {missing}", file=name)
    column = {label: header.index(label) for label in REQUIRED}
    wanted_years = set(config.years.with_warmup)
    wanted = set(config.economies) | set(spec.control_rows)
    controls: set[str] = set()
    economies: set[str] = set()

    for number, row in enumerate(rows, start=2):
        if not row or all(c is None for c in row):
            continue
        iso3 = str(row[column["countrycode"]] or "").strip()
        economies.add(iso3)
        if iso3 not in wanted:
            continue
        where = f"Data 第 {number} 列"
        year_value = parse_number(row[column["year"]], file=name, locator=f"{where} year")
        if year_value is None or year_value != int(year_value):
            raise SourceParseError(f"年份不合法：{row[column['year']]!r}", file=name, locator=where)
        label = str(row[column["country"]] or "").strip()
        if iso3 in config.economies:
            into.labels.setdefault(iso3, label)
            for metric, _ in raw_specs.values():
                into.entities.setdefault(metric, set()).add(iso3)
        year = int(year_value)
        if year not in wanted_years:
            continue
        for raw_key, (metric, _) in raw_specs.items():
            raw = row[column[raw_key]]
            locator = f"{where} {raw_key} 欄"
            value = parse_number(raw, file=name, locator=locator)
            if iso3 in spec.control_rows and value is not None:
                controls.add(iso3)
            if iso3 in config.economies:
                text = "" if value is None else str(raw).strip()
                into.add(Cell(metric, iso3, year, value, text, label, name, locator))
    lost = sorted(set(spec.control_rows) - controls)
    if lost:
        raise SourceParseError(f"控制列 {lost} 不存在或沒有有效值，這個檔案不可信", file=name)

    into.release = f"PWT {spec.release}"
    into.vintage = str(title).strip()
    into.updated_at[name] = ""
    into.fingerprints[name] = fingerprint(header)
    into.facts["population"] = {
        "economies_in_file": len(economies),
        "target_row_in_file": config.target in economies,
    }
