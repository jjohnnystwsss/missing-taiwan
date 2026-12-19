"""IMF DataMapper v2 的 JSON。伺服器可能忽略查詢條件，所以一律自行過濾。"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from ..contracts import Cell, Config, FileSpec, ParsedSource, SourceConfig, SourceParseError, parse_number
from ._files import fingerprint, reject_html

PARSER_VERSION = "weo-1"


def _load(path: Path) -> dict:
    reject_html(path)

    def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result and result[key] != value:
                raise SourceParseError(f"JSON 重複鍵 {key!r} 的值不同", file=path.name)
            result[key] = value
        return result

    def non_finite(token: str) -> None:
        raise SourceParseError(f"不是有限值：{token}", file=path.name)

    try:
        document = json.loads(
            path.read_text(encoding="utf-8-sig"),
            parse_float=Decimal,  # 保留來源寫出的精度
            parse_constant=non_finite,
            object_pairs_hook=unique,
        )
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise SourceParseError(f"不是有效的 JSON：{error}", file=path.name) from error
    if not isinstance(document, dict):
        raise SourceParseError("最外層不是物件", file=path.name)
    return document


def _year(value: object) -> int | None:
    text = str(value).strip() if value is not None else ""
    return int(text) if text.isdigit() and len(text) == 4 else None


def parse_file(path: Path, file: FileSpec, spec: SourceConfig, config: Config, into: ParsedSource) -> None:
    metric, metric_spec = next((m, s) for m, s in spec.metrics.items() if s.raw_key == file.key)
    code, name = file.key, path.name
    document = _load(path)
    info = (document.get("indicators") or {}).get(code)
    values = (document.get("values") or {}).get(code)
    if not isinstance(info, dict) or not isinstance(values, dict):
        raise SourceParseError(f"回應裡沒有指標 {code}", file=name)

    if info.get("dataset") != "WEO":
        raise SourceParseError(f"dataset 是 {info.get('dataset')!r}，不是 WEO", file=name)
    release = str(info.get("source") or "").strip()
    if release != spec.release:
        raise SourceParseError(f"版本是 {release!r}，設定登記的是 {spec.release!r}，不可混用", file=name)
    if into.release and into.release != release:
        raise SourceParseError(f"五份檔案版本不同：{into.release!r} 與 {release!r}", file=name)
    unit = str(info.get("unit") or "").strip()
    if unit != metric_spec.raw_unit:
        raise SourceParseError(f"單位是 {unit!r}，設定登記的是 {metric_spec.raw_unit!r}", file=name)

    projection = _year(info.get("projection-year"))
    if projection is None:
        through = spec.historical_through.get(release)
        if through is None:
            raise SourceParseError(
                "無法辨認預測起年，先隔離。核對後在 sources.yaml 的 historical_through 登記才放行", file=name
            )
        projection = through + 1

    controls: set[str] = set()
    for iso3 in sorted(set(config.economies) | set(spec.control_rows)):
        series = values.get(iso3)
        if series is None:
            continue
        if not isinstance(series, dict):
            raise SourceParseError("年度資料不是物件", file=name, locator=f"values.{code}.{iso3}")
        if iso3 in config.economies:
            into.entities.setdefault(metric, set()).add(iso3)
            into.labels.setdefault(iso3, iso3)
        for year in config.years.with_warmup:
            locator = f"values.{code}.{iso3}.{year}"
            raw = series.get(str(year))
            if isinstance(raw, (bool, dict, list)):
                raise SourceParseError("不是數字", file=name, locator=locator)
            value = parse_number(raw, file=name, locator=locator)
            forecast = year >= projection
            if value is not None and not forecast and year >= config.years.start:
                controls.add(iso3)
            if iso3 in config.economies:
                text = "" if raw is None else str(raw)
                into.add(Cell(metric, iso3, year, value, text, iso3, name, locator, forecast))
    lost = sorted(set(spec.control_rows) - controls)
    if lost:
        raise SourceParseError(f"控制列 {lost} 不存在或沒有有效歷史值，這個檔案不可信", file=name)

    into.release = release
    into.vintage = release
    into.updated_at[name] = str(info.get("last-modified") or "")
    into.fingerprints[name] = fingerprint([sorted(document), sorted(info)])
    into.facts[metric] = {
        "projection_year": projection,
        "unit": unit,
        "target_row_in_file": config.target in into.entities.get(metric, set()),
        "economies_in_response": len(values),
    }
