"""「只放算出的結果」：哪些欄位是來源的個別原始值，以及怎麼拿掉。

公開層級登記在 sources.yaml 的 license.publish：
values 可放數值，derived 只放平均、差值、名次等算出的結果，withheld 完全不放。
"""

from __future__ import annotations

import copy
import dataclasses
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING

from ..analysis.effects import HYBRID_PREFIX
from ..contracts import Config

if TYPE_CHECKING:
    from ..pipeline import Results

# (表格, 來源欄, 原始值欄, 經濟體欄)；經濟體欄為 None 表示那一列講的是目標經濟體。
RAW_FIELDS = (
    ("effects", "source", "omitted_value", "omitted_iso3"),
    ("ranks", "source", "value", "iso3"),
    ("comparison", "source_a", "value_a", None),
    ("comparison", "source_b", "value_b", None),
    ("decomposition", "source_a", "target_a", None),
    ("decomposition", "source_b", "target_b", None),
    ("target_differences", "source_a", "value_a", None),
    ("target_differences", "source_b", "value_b", None),
    ("large_growth", "source", "value", "iso3"),
)
CSV_NAMES = {
    "effects": "effects.csv",
    "ranks": "ranks.csv",
    "comparison": "comparison.csv",
    "decomposition": "hybrid_decomposition.csv",
}


def sources_at(config: Config, level: str) -> list[str]:
    return [s for s, spec in config.sources.items() if spec.license.publish == level]


def owner(source: str, iso3: str, target: str) -> str:
    """某個值實際來自哪個來源。混合來源裡只有目標經濟體取自補值的那一家。"""
    if not source.startswith(HYBRID_PREFIX):
        return source
    base, donor = source.removeprefix(HYBRID_PREFIX).split("+")
    return donor if iso3 == target else base


def raw_values(
    table: str, rows: Iterable[Mapping[str, object]], derived: Iterable[str], target: str
) -> list[tuple[Mapping[str, object], str]]:
    """列出屬於 derived 來源、而且還留著原始值的 (列, 欄位)。"""
    hidden = set(derived)
    found = []
    for name, source_field, value_field, economy_field in RAW_FIELDS:
        if name != table:
            continue
        for row in rows:
            iso3 = str(row[economy_field]) if economy_field else target
            value = row.get(value_field)
            empty = value is None or value == "" or value != value
            if not empty and owner(str(row[source_field]), iso3, target) in hidden:
                found.append((row, value_field))
    return found


def redact(results: Results, config: Config) -> Results:
    """回傳拿掉原始值的副本；平均、差值、權重與名次不變。"""
    derived, target = sources_at(config, "derived"), config.target
    if not derived:
        return results

    def blank(table: str, frame):
        frame = frame.copy()
        for name, source_field, value_field, economy_field in RAW_FIELDS:
            if name == table and len(frame):
                iso3 = frame[economy_field] if economy_field else [target] * len(frame)
                hide = [
                    owner(source, code, target) in derived
                    for source, code in zip(frame[source_field], iso3, strict=True)
                ]
                frame.loc[hide, value_field] = None
        return frame

    audit = copy.deepcopy(results.audit)
    flagged = audit["flagged_values"]
    for table, rows in (
        ("target_differences", audit["target_source_differences"]),
        ("large_growth", flagged["large_growth"]),
    ):
        for row, field in raw_values(table, rows, derived, target):
            row[field] = None
    for row in flagged["source_spread"]:
        row["values"] = {s: None if s in derived else v for s, v in row["values"].items()}
    return dataclasses.replace(
        results,
        effects=dataclasses.replace(results.effects, frame=blank("effects", results.effects.frame)),
        ranks=blank("ranks", results.ranks),
        comparison=blank("comparison", results.comparison),
        decomposition=blank("decomposition", results.decomposition),
        audit=audit,
    )
