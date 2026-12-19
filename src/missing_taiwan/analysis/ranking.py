"""同年度由高到低的 competition rank（1、2、2、4），以及拿掉目標後的名次。"""

from __future__ import annotations

import math

import pandas as pd

from ..contracts import USABLE, Design, InvariantError, Observations

RANK_COLUMNS = [
    "source",
    "year",
    "iso3",
    "metric",
    "value",
    "rank_full",
    "rank_minus",
    "tie_count",
    "n_full",
    "status",
]


def competition_rank(values: dict[str, float]) -> dict[str, int]:
    return {key: 1 + sum(other > value for other in values.values()) for key, value in values.items()}


def rank_changes(panel: Observations, design: Design, metric: str) -> pd.DataFrame:
    """tie_count 含自己，1 表示沒有同分。目標的 rank_minus 留空。"""
    source = panel.single_source()
    values, status = panel.wide(metric, design)
    rows = []
    for year in design.years.study:
        complete = all(status.at[year, iso3] in USABLE for iso3 in design.economies)
        if not complete:
            rows.extend(
                {
                    "source": source,
                    "year": year,
                    "iso3": iso3,
                    "metric": metric,
                    "value": values.at[year, iso3],
                    "rank_full": None,
                    "rank_minus": None,
                    "tie_count": None,
                    "n_full": len(design.economies),
                    "status": "insufficient_panel",
                }
                for iso3 in design.economies
            )
            continue
        current = {iso3: float(values.at[year, iso3]) for iso3 in design.economies}
        full = competition_rank(current)
        minus = competition_rank({k: v for k, v in current.items() if k != design.target})
        for iso3, value in current.items():
            if iso3 != design.target and full[iso3] - minus[iso3] not in (0, 1):
                raise InvariantError(f"{metric} {year} {iso3} 名次移動了 {full[iso3] - minus[iso3]} 名")
            rows.append(
                {
                    "source": source,
                    "year": year,
                    "iso3": iso3,
                    "metric": metric,
                    "value": value,
                    "rank_full": full[iso3],
                    "rank_minus": minus.get(iso3),
                    "tie_count": sum(other == value for other in current.values()),
                    "n_full": len(current),
                    "status": "complete",
                }
            )
    frame = pd.DataFrame(rows, columns=RANK_COLUMNS)
    for column in ("rank_full", "rank_minus", "tie_count"):
        frame[column] = frame[column].astype("Int64")
    frame["_rank"] = frame["rank_full"].astype("float64").fillna(math.inf)
    frame = frame.sort_values(["metric", "source", "year", "_rank", "iso3"], kind="mergesort")
    return frame.drop(columns="_rank").reset_index(drop=True)


def top_n_changes(ranks: pd.DataFrame, design: Design, n: int = 5) -> list[dict[str, object]]:
    """前 n 名的名單是否因為拿掉目標而改變。名次同分時一起列入，所以人數可能超過 n。"""
    result = []
    complete = ranks[ranks["status"] == "complete"]
    for (metric, source, year), group in complete.groupby(["metric", "source", "year"], sort=True):
        full = group[group["rank_full"] <= n]
        minus = group[group["rank_minus"].notna() & (group["rank_minus"] <= n)]
        before, after = set(full["iso3"]), set(minus["iso3"])
        result.append(
            {
                "metric": metric,
                "source": source,
                "year": int(year),
                "n": n,
                "target_rank": int(group.loc[group["iso3"] == design.target, "rank_full"].iloc[0]),
                "full": list(full["iso3"]),
                "minus": list(minus["iso3"]),
                "entered": sorted(after - before),
                "left": sorted(before - after),
                "changed": before != after,
                "has_ties": bool((full["tie_count"] > 1).any() or (minus["tie_count"] > 1).any()),
            }
        )
    return result
