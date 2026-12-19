"""逐一剔除：每年拿掉一個經濟體後，平均成長率差多少。"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import pandas as pd

from ..contracts import TOLERANCE, USABLE, Design, InvariantError, Observations

GROWTH = "real_gdp_growth_pct"
HYBRID_PREFIX = "hybrid:"

EFFECT_COLUMNS = [
    "analysis",
    "source",
    "year",
    "omitted_iso3",
    "omitted_value",
    "n_full",
    "n_minus",
    "full",
    "minus",
    "delta_pp",
    "check_pp",
    "weight_rule",
    "weight",
    "quality",
    "excluded_reason",
]
WEIGHT_RULES = {"equal": "等權", "population": "前一年人口，保留組重新正規化"}

Weight = Literal["equal", "population"]


@dataclass(frozen=True)
class Effects:
    frame: pd.DataFrame

    def __post_init__(self) -> None:
        frame = self.frame[EFFECT_COLUMNS].copy()
        for column in ("year", "n_full", "n_minus"):
            frame[column] = frame[column].astype("int64")
        for column in ("omitted_value", "full", "minus", "delta_pp", "check_pp", "weight"):
            frame[column] = frame[column].astype("float64")
        frame = frame.sort_values(["analysis", "source", "year", "omitted_iso3"], kind="mergesort")
        object.__setattr__(self, "frame", frame.reset_index(drop=True))

    @property
    def complete(self) -> pd.DataFrame:
        return self.frame[self.frame["quality"] != "insufficient_panel"]

    @classmethod
    def concat(cls, parts: list[Effects]) -> Effects:
        frames = [p.frame for p in parts if len(p.frame)]
        # pandas 不再讓全空欄位參與型別推斷，先轉成物件再合併，由 __post_init__ 統一型別。
        return cls(pd.concat([f.astype("object") for f in frames], ignore_index=True))


def _analysis_name(source: str, weight: Weight) -> str:
    if source.startswith(HYBRID_PREFIX):
        return "hybrid_growth" if weight == "equal" else "hybrid_population_weighted"
    return "equal_growth" if weight == "equal" else "population_weighted"


def leave_one_out(panel: Observations, design: Design, weight: Weight = "equal") -> Effects:
    """對單一來源逐年逐一剔除。任何成員缺值，該年只輸出一列 insufficient_panel。"""
    source = panel.single_source()
    growth, growth_status = panel.wide(GROWTH, design)
    population, population_status = panel.wide("population", design)
    members = list(design.economies)
    analysis = _analysis_name(source, weight)
    ok = "hybrid" if source.startswith(HYBRID_PREFIX) else "complete"
    rows: list[dict[str, object]] = []

    for year in design.years.study:
        base = {"analysis": analysis, "source": source, "year": year, "weight_rule": WEIGHT_RULES[weight]}
        gaps = [
            f"{iso3} {year}:{growth_status.at[year, iso3] or 'no_row'}"
            for iso3 in members
            if growth_status.at[year, iso3] not in USABLE
        ]
        if weight == "population":
            gaps += [
                f"{iso3} population {year - 1}:{population_status.at[year - 1, iso3] or 'no_row'}"
                for iso3 in members
                if population_status.at[year - 1, iso3] not in USABLE
            ]
        if gaps:
            rows.append(
                {
                    **base,
                    "omitted_iso3": "",
                    "omitted_value": math.nan,
                    "n_full": len(members) - len({gap.split()[0] for gap in gaps}),
                    "n_minus": 0,
                    "full": math.nan,
                    "minus": math.nan,
                    "delta_pp": math.nan,
                    "check_pp": math.nan,
                    "weight": math.nan,
                    "quality": "insufficient_panel",
                    "excluded_reason": "; ".join(gaps),
                }
            )
            continue

        g = {iso3: float(growth.at[year, iso3]) for iso3 in members}
        w = {iso3: 1.0 if weight == "equal" else float(population.at[year - 1, iso3]) for iso3 in members}
        total_weight = math.fsum(w.values())
        full = math.fsum(w[i] * g[i] for i in members) / total_weight
        year_rows = []
        for omitted in members:
            kept = [i for i in members if i != omitted]
            kept_weight = math.fsum(w[i] for i in kept)
            minus = math.fsum(w[i] * g[i] for i in kept) / kept_weight
            delta = full - minus
            check = w[omitted] * (g[omitted] - full) / kept_weight
            if abs(delta - check) >= TOLERANCE:
                raise InvariantError(
                    f"{analysis} {source} {year} 剔除 {omitted}：差值 {delta!r} 與驗算 {check!r} 不符"
                )
            year_rows.append(
                {
                    **base,
                    "omitted_iso3": omitted,
                    "omitted_value": g[omitted],
                    "n_full": len(members),
                    "n_minus": len(kept),
                    "full": full,
                    "minus": minus,
                    "delta_pp": delta,
                    "check_pp": check,
                    "weight": w[omitted] / total_weight,
                    "quality": ok,
                    "excluded_reason": "",
                }
            )
        # 等權時 Σδ = 0；加權時對應的恆等式是 Σ(1 − w_j)·δ_j = 0。
        balance = math.fsum(
            row["delta_pp"] * (1.0 if weight == "equal" else 1.0 - row["weight"]) for row in year_rows
        )
        if abs(balance) >= TOLERANCE:
            raise InvariantError(f"{analysis} {source} {year}：各成員差值加總 {balance!r}，應為零")
        rows.extend(year_rows)

    return Effects(pd.DataFrame(rows, columns=EFFECT_COLUMNS))


INFLUENCE_COLUMNS = [
    "analysis",
    "source",
    "iso3",
    "influence_rank",
    "mean_abs_delta_pp",
    "mean_signed_delta_pp",
    "max_abs_delta_pp",
    "max_abs_year",
    "valid_years",
    "expected_years",
    "period_complete",
]


def influence(effects: Effects, design: Design) -> pd.DataFrame:
    """每個經濟體的平均絕對差，與同分同名次的由大到小排序。"""
    rows = []
    expected = len(design.years.study)
    for (analysis, source), group in effects.complete.groupby(["analysis", "source"], sort=True):
        stats = []
        for iso3 in design.economies:
            own = group[group["omitted_iso3"] == iso3].sort_values("year")
            absolute = own["delta_pp"].abs()
            peak = absolute.idxmax()
            stats.append(
                {
                    "analysis": analysis,
                    "source": source,
                    "iso3": iso3,
                    "mean_abs_delta_pp": math.fsum(absolute) / len(own),
                    "mean_signed_delta_pp": math.fsum(own["delta_pp"]) / len(own),
                    "max_abs_delta_pp": float(absolute.loc[peak]),
                    "max_abs_year": int(own.loc[peak, "year"]),
                    "valid_years": len(own),
                    "expected_years": expected,
                    "period_complete": len(own) == expected,
                }
            )
        for row in stats:
            row["influence_rank"] = 1 + sum(
                other["mean_abs_delta_pp"] > row["mean_abs_delta_pp"] for other in stats
            )
        rows.extend(sorted(stats, key=lambda r: (r["influence_rank"], r["iso3"])))
    return pd.DataFrame(rows, columns=INFLUENCE_COLUMNS)


def _direction(value: float) -> int:
    return 0 if abs(value) <= TOLERANCE else (1 if value > 0 else -1)


COMPARISON_COLUMNS = [
    "year",
    "source_a",
    "source_b",
    "value_a",
    "value_b",
    "delta_a_pp",
    "delta_b_pp",
    "delta_gap_pp",
    "direction",
]


def compare_targets(effects: Effects, design: Design, source_a: str, source_b: str) -> pd.DataFrame:
    """目標經濟體在兩個來源的差值方向。只比較雙方都可用的共同年。"""
    frame = effects.complete
    frame = frame[(frame["analysis"] == "equal_growth") & (frame["omitted_iso3"] == design.target)]
    a = frame[frame["source"] == source_a].set_index("year")
    b = frame[frame["source"] == source_b].set_index("year")
    rows = []
    for year in sorted(set(a.index) & set(b.index)):
        da, db = float(a.at[year, "delta_pp"]), float(b.at[year, "delta_pp"])
        sa, sb = _direction(da), _direction(db)
        direction = "near_zero" if 0 in (sa, sb) else ("same" if sa == sb else "opposite")
        rows.append(
            {
                "year": year,
                "source_a": source_a,
                "source_b": source_b,
                "value_a": float(a.at[year, "omitted_value"]),
                "value_b": float(b.at[year, "omitted_value"]),
                "delta_a_pp": da,
                "delta_b_pp": db,
                "delta_gap_pp": da - db,
                "direction": direction,
            }
        )
    return pd.DataFrame(rows, columns=COMPARISON_COLUMNS)


def hybrid_name(base: str, donor: str) -> str:
    return f"{HYBRID_PREFIX}{base}+{donor}"


def build_hybrid(base: Observations, donor: Observations, design: Design) -> Observations:
    """固定 base 的非目標成員，只從 donor 取目標經濟體的成長率。回傳新表，不改動輸入。"""
    base_name, donor_name = base.single_source(), donor.single_source()
    keep = base.frame[
        (base.frame["metric"] == GROWTH)
        & base.frame["iso3"].isin(design.economies)
        & (base.frame["iso3"] != design.target)
    ]
    fill = donor.frame[(donor.frame["metric"] == GROWTH) & (donor.frame["iso3"] == design.target)]
    frame = pd.concat([keep, fill], ignore_index=True)
    frame["parent_keys"] = (
        frame["source"] + "|" + frame["iso3"] + "|" + frame["year"].astype(str) + "|" + frame["metric"]
    )
    frame["source"] = hybrid_name(base_name, donor_name)
    return Observations(frame)


DECOMPOSITION_COLUMNS = [
    "year",
    "source_a",
    "source_b",
    "target_a",
    "target_b",
    "full_a",
    "full_b",
    "full_gap_pp",
    "expected_gap_pp",
]


def hybrid_decomposition(effects: Effects, design: Design, source_a: str, source_b: str) -> pd.DataFrame:
    """其他成員相同時，兩種補入版本的等權平均差應等於兩筆目標值之差除以 N。"""
    frame = effects.complete
    frame = frame[(frame["analysis"] == "hybrid_growth") & (frame["omitted_iso3"] == design.target)]
    a = frame[frame["source"] == source_a].set_index("year")
    b = frame[frame["source"] == source_b].set_index("year")
    rows = []
    for year in sorted(set(a.index) & set(b.index)):
        gap = float(a.at[year, "full"] - b.at[year, "full"])
        expected = float(a.at[year, "omitted_value"] - b.at[year, "omitted_value"]) / len(design.economies)
        if abs(gap - expected) >= TOLERANCE:
            raise InvariantError(f"混合來源分解 {year}：{gap!r} 與 {expected!r} 不符")
        rows.append(
            {
                "year": year,
                "source_a": source_a,
                "source_b": source_b,
                "target_a": float(a.at[year, "omitted_value"]),
                "target_b": float(b.at[year, "omitted_value"]),
                "full_a": float(a.at[year, "full"]),
                "full_b": float(b.at[year, "full"]),
                "full_gap_pp": gap,
                "expected_gap_pp": expected,
            }
        )
    return pd.DataFrame(rows, columns=DECOMPOSITION_COLUMNS)
