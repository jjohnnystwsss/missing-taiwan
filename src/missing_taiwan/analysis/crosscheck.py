"""來源之間的差異與需要人看一眼的數值。只列出來，不剔除也不修正。"""

from __future__ import annotations

from itertools import combinations

from ..contracts import USABLE, Design, Observations
from .effects import GROWTH

LARGE_GROWTH_PCT = 10.0
LARGE_SPREAD_PP = 1.0


def _growth(panel: Observations, design: Design) -> dict[tuple[str, str, int], float]:
    frame = panel.frame[
        (panel.frame["metric"] == GROWTH)
        & panel.frame["status"].isin([str(s) for s in USABLE])
        & panel.frame["iso3"].isin(design.economies)
        & panel.frame["year"].isin(design.years.study)
    ]
    return {
        (row.source, row.iso3, int(row.year)): float(row.canonical_value)
        for row in frame.itertuples(index=False)
    }


def target_differences(panel: Observations, design: Design) -> list[dict[str, object]]:
    """目標經濟體同年成長率在各來源之間的兩兩差值（百分點）。成因要查修訂紀錄，這裡不判斷誰對。"""
    values = _growth(panel, design)
    rows = []
    for a, b in combinations(panel.sources, 2):
        for year in design.years.study:
            left, right = values.get((a, design.target, year)), values.get((b, design.target, year))
            if left is not None and right is not None:
                rows.append(
                    {
                        "year": year,
                        "source_a": a,
                        "source_b": b,
                        "value_a": left,
                        "value_b": right,
                        "gap_pp": left - right,
                    }
                )
    return rows


def flagged_values(panel: Observations, design: Design) -> dict[str, object]:
    values = _growth(panel, design)
    large = [
        {"source": s, "iso3": i, "year": y, "value": v}
        for (s, i, y), v in sorted(values.items())
        if abs(v) >= LARGE_GROWTH_PCT
    ]
    spreads = []
    for iso3 in design.economies:
        for year in design.years.study:
            own = {s: values[(s, iso3, year)] for s in panel.sources if (s, iso3, year) in values}
            if len(own) > 1 and (spread := max(own.values()) - min(own.values())) >= LARGE_SPREAD_PP:
                spreads.append({"iso3": iso3, "year": year, "spread_pp": spread, "values": own})
    return {
        "rule": (
            f"成長率絕對值 ≥ {LARGE_GROWTH_PCT:g}%，或同一格在不同來源相差 ≥ {LARGE_SPREAD_PP:g} 個百分點。"
            "只標示，不剔除。"
        ),
        "large_growth": large,
        "source_spread": sorted(spreads, key=lambda r: (-r["spread_pp"], r["iso3"], r["year"])),
    }
