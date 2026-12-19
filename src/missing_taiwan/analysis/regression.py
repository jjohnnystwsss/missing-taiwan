"""起始所得與後續成長的描述性 OLS。每個經濟體一點，不做推論統計。"""

from __future__ import annotations

import math
from typing import Literal

import numpy as np
from pydantic import BaseModel

from ..contracts import USABLE, Design, Observations

FORMULA = "y_i = a + b·x_i + e_i"


class Fit(BaseModel):
    status: Literal["ok", "not_estimable"]
    n: int
    intercept: float | None = None
    slope: float | None = None
    reason: str = ""


class LeaveOneOutFit(Fit):
    omitted_iso3: str
    slope_delta: float | None = None
    intercept_delta: float | None = None


class Point(BaseModel):
    iso3: str
    x: float
    y: float
    inputs: dict[str, float]


class ModelReport(BaseModel):
    formula: str = FORMULA
    x_definition: str
    y_definition: str
    slope_unit: str = "每增加 1 單位的 ln(起始每人所得)，對應的年均成長率差（百分點）"
    source: str
    start_year: int
    end_year: int
    sample: list[str]
    full: Fit
    leave_one_out: list[LeaveOneOutFit]
    points: list[Point]


def ols(x: list[float], y: list[float]) -> Fit:
    """含截距的最小平方法。設計矩陣不滿秩或不足三點就回傳不可估。"""
    n = len(x)
    if n != len(y):
        raise ValueError("x 與 y 長度不同")
    if n < 3:
        return Fit(status="not_estimable", n=n, reason="樣本少於 3 點")
    design = np.column_stack([np.ones(n), np.asarray(x, dtype=float)])
    # 先置中判斷秩：x 全部相同時，浮點誤差可能讓原矩陣看起來滿秩。
    spread = float(np.ptp(design[:, 1]))
    if spread <= 1e-12 * max(1.0, float(np.abs(design[:, 1]).max())):
        return Fit(status="not_estimable", n=n, reason="所有 x 相同，設計矩陣不滿秩")
    solution, _, rank, _ = np.linalg.lstsq(design, np.asarray(y, dtype=float), rcond=None)
    if rank < 2:
        return Fit(status="not_estimable", n=n, reason="設計矩陣不滿秩")
    return Fit(status="ok", n=n, intercept=float(solution[0]), slope=float(solution[1]))


def fit_growth_model(panel: Observations, design: Design) -> ModelReport:
    source = panel.single_source()
    start, end = design.years.start, design.years.end
    tables = {metric: panel.wide(metric, design) for metric in ("cgdpo", "rgdpna", "population")}
    needed = [
        ("cgdpo", start),
        ("population", start),
        ("population", end),
        ("rgdpna", start),
        ("rgdpna", end),
    ]
    gaps = [
        f"{iso3} {metric} {year}:{tables[metric][1].at[year, iso3] or 'no_row'}"
        for iso3 in design.economies
        for metric, year in needed
        if tables[metric][1].at[year, iso3] not in USABLE
    ]
    report = {
        "source": source,
        "start_year": start,
        "end_year": end,
        "sample": list(design.economies),
        "x_definition": f"ln(cgdpo[{start}] ÷ pop[{start}])，2021 美元／人",
        "y_definition": f"100 × [(z[{end}] ÷ z[{start}])^(1/{end - start}) − 1]，z = rgdpna ÷ pop，%",
    }
    if gaps:
        reason = "缺少成員資料：" + "; ".join(gaps)
        n = len(design.economies) - len({gap.split()[0] for gap in gaps})
        return ModelReport(
            **report,
            full=Fit(status="not_estimable", n=n, reason=reason),
            leave_one_out=[],
            points=[],
        )

    points = []
    for iso3 in design.economies:
        inputs = {f"{m}_{y}": float(tables[m][0].at[y, iso3]) for m, y in needed}
        # cgdpo、rgdpna 單位是百萬美元，人口已換成人，所以分子乘 10⁶。
        x = math.log(inputs[f"cgdpo_{start}"] * 1e6 / inputs[f"population_{start}"])
        z_start = inputs[f"rgdpna_{start}"] * 1e6 / inputs[f"population_{start}"]
        z_end = inputs[f"rgdpna_{end}"] * 1e6 / inputs[f"population_{end}"]
        y = 100 * ((z_end / z_start) ** (1 / (end - start)) - 1)
        points.append(Point(iso3=iso3, x=x, y=y, inputs=inputs))

    full = ols([p.x for p in points], [p.y for p in points])
    drops = []
    for omitted in design.economies:
        kept = [p for p in points if p.iso3 != omitted]
        fit = ols([p.x for p in kept], [p.y for p in kept])
        both = full.status == "ok" and fit.status == "ok"
        drops.append(
            LeaveOneOutFit(
                **fit.model_dump(),
                omitted_iso3=omitted,
                slope_delta=full.slope - fit.slope if both else None,
                intercept_delta=full.intercept - fit.intercept if both else None,
            )
        )
    return ModelReport(**report, full=full, leave_one_out=drops, points=points)
