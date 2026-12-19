"""世界銀行 WDI 單一指標 CSV ZIP。"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from ..contracts import Cell, Config, FileSpec, ParsedSource, SourceConfig, SourceParseError, parse_number
from ._files import fingerprint, open_zip

PARSER_VERSION = "wdi-1"


def _rows(archive, name: str):
    with archive.open(name) as handle:
        reader = csv.reader(io.TextIOWrapper(handle, encoding="utf-8-sig", newline=""))
        for row in reader:
            yield reader.line_num, row


def parse_file(path: Path, file: FileSpec, spec: SourceConfig, config: Config, into: ParsedSource) -> None:
    metric, metric_spec = next((m, s) for m, s in spec.metrics.items() if s.raw_key == file.key)
    with open_zip(path, config.http.max_uncompressed_mb) as archive:
        mains = [n for n in archive.namelist() if re.fullmatch(r"API_[^/]*\.csv", n)]
        if len(mains) != 1:
            raise SourceParseError(f"應該只有一個 API_*.csv，找到 {len(mains)} 個", file=path.name)
        try:
            _parse_main(_rows(archive, mains[0]), path.name, metric, metric_spec, spec, config, into)
            facts = into.facts.setdefault(metric, {})
            facts["indicator_metadata"] = _indicator_metadata(archive, file.key)
            facts["target_in_country_metadata"] = _in_country_metadata(archive, config.target)
        except (UnicodeDecodeError, csv.Error) as error:
            raise SourceParseError(f"CSV 無法解析：{error}", file=path.name) from error


def _parse_main(rows, name, metric, metric_spec, spec, config, into) -> None:
    preamble: dict[str, str] = {}
    header: list[str] | None = None
    for _, row in rows:
        cells = [c.strip() for c in row]
        if "Country Code" in cells and "Indicator Code" in cells:
            header = cells
            break
        if len(cells) >= 2 and cells[0]:
            preamble[cells[0]] = cells[1]
    if header is None:
        raise SourceParseError("找不到含 Country Code 與 Indicator Code 的表頭", file=name)
    if preamble.get("Data Source") != spec.data_source_label:
        raise SourceParseError(f"Data Source 是 {preamble.get('Data Source')!r}，不是 WDI", file=name)
    updated = preamble.get("Last Updated Date")
    if not updated:
        raise SourceParseError("前言沒有 Last Updated Date", file=name)

    column = {label: i for i, label in enumerate(header) if label}
    missing_years = [y for y in config.years.with_warmup if str(y) not in column]
    if missing_years:
        raise SourceParseError(f"缺年份欄：{missing_years}", file=name)
    for label in ("Country Name", "Indicator Name"):
        if label not in column:
            raise SourceParseError(f"缺欄位 {label}", file=name)

    wanted = set(config.economies) | set(spec.control_rows)
    controls: set[str] = set()
    total_rows = 0
    for line, row in rows:
        if not any(c.strip() for c in row):
            continue
        total_rows += 1
        where = f"第 {line} 行"
        if any(c.strip() for c in row[len(header) :]):
            raise SourceParseError("資料列比表頭多出非空欄位", file=name, locator=where)
        if len(row) <= max(column[str(y)] for y in config.years.with_warmup):
            raise SourceParseError("資料列欄數不足，檔案可能被截斷", file=name, locator=where)
        code = row[column["Indicator Code"]].strip()
        if code != metric_spec.raw_key:
            raise SourceParseError(f"指標碼是 {code!r}，應為 {metric_spec.raw_key}", file=name, locator=where)
        unit = row[column["Indicator Name"]].strip()
        if unit != metric_spec.raw_unit:
            raise SourceParseError(f"指標名稱／單位未登記：{unit!r}", file=name, locator=where)
        iso3 = row[column["Country Code"]].strip()
        if iso3 not in wanted:
            continue
        label = row[column["Country Name"]].strip()
        for year in config.years.with_warmup:
            raw = row[column[str(year)]].strip()
            locator = f"{where}, {year} 欄"
            value = parse_number(raw, file=name, locator=locator)
            if iso3 in spec.control_rows and value is not None and year >= config.years.start:
                controls.add(iso3)
            if iso3 in config.economies:
                into.labels.setdefault(iso3, label)
                into.add(Cell(metric, iso3, year, value, raw, label, name, locator))
    lost = sorted(set(spec.control_rows) - controls)
    if lost:
        raise SourceParseError(f"控制列 {lost} 不存在或沒有有效值，這個檔案不可信", file=name)

    into.vintage = into.vintage or updated
    into.release = into.release or f"WDI（Last Updated {updated}）"
    into.updated_at[name] = updated
    into.fingerprints[name] = fingerprint(header)
    into.facts.setdefault(metric, {}).update(
        {"rows_in_file": total_rows, "target_row_in_file": config.target in into.entities.get(metric, set())}
    )


def _find(archive, prefix: str) -> str | None:
    return next((n for n in archive.namelist() if n.startswith(prefix) and n.endswith(".csv")), None)


def _indicator_metadata(archive, code: str) -> dict[str, str]:
    name = _find(archive, "Metadata_Indicator")
    if not name:
        return {}
    table = [row for _, row in _rows(archive, name)]
    for row in table[1:]:
        record = {k.strip(): v.strip() for k, v in zip(table[0], row, strict=False) if k.strip()}
        if record.get("INDICATOR_CODE") == code:
            return {
                "name": record.get("INDICATOR_NAME", ""),
                "source_organization": record.get("SOURCE_ORGANIZATION", "")[:600],
            }
    return {}


def _in_country_metadata(archive, iso3: str) -> bool | None:
    name = _find(archive, "Metadata_Country")
    if not name:
        return None
    return any(iso3 in (c.strip() for c in row) for _, row in _rows(archive, name))
