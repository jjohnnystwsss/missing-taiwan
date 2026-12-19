from __future__ import annotations

import pytest

from conftest import make_design, make_panel
from missing_taiwan.analysis import fit_growth_model, ols, rank_changes, top_n_changes

FOUR = make_design("TWN", "B", "C", "D")


def ranks_for(values, design=FOUR):
    return rank_changes(
        make_panel("weo", {"gdp_usd": {k: {2023: v} for k, v in values.items()}}), design, "gdp_usd"
    )


def test_m07_competition_rank_with_ties():
    table = ranks_for({"TWN": 8.0, "B": 8.0, "C": 6.0, "D": 4.0}).set_index("iso3")
    assert [int(table.at[i, "rank_full"]) for i in ("TWN", "B", "C", "D")] == [1, 1, 3, 4]
    assert [int(table.at[i, "rank_minus"]) for i in ("B", "C", "D")] == [1, 2, 3]
    assert table["rank_minus"].isna()["TWN"]
    assert [int(table.at[i, "tie_count"]) for i in ("TWN", "B", "C", "D")] == [2, 2, 1, 1]


def test_rank_needs_the_complete_year():
    table = ranks_for({"TWN": 8.0, "B": None, "C": 6.0, "D": 4.0})
    assert set(table["status"]) == {"insufficient_panel"}
    assert table["rank_full"].isna().all()


def test_top_n_reports_who_enters():
    table = ranks_for({"TWN": 8.0, "B": 9.0, "C": 6.0, "D": 4.0})
    (row,) = top_n_changes(table, FOUR, n=2)
    assert (row["full"], row["minus"]) == (["B", "TWN"], ["B", "C"])
    assert (row["entered"], row["left"], row["changed"], row["has_ties"]) == (["C"], ["TWN"], True, False)


def test_m08_ols_recovers_a_line():
    x = [1.0, 2.0, 3.0, 4.0]
    y = [7 - 2 * v for v in x]
    full = ols(x, y)
    assert full.slope == pytest.approx(-2, abs=1e-12)
    assert full.intercept == pytest.approx(7, abs=1e-12)
    for i in range(4):
        fit = ols(x[:i] + x[i + 1 :], y[:i] + y[i + 1 :])
        assert full.slope - fit.slope == pytest.approx(0, abs=1e-12)


@pytest.mark.parametrize("x", [[2.0] * 4, [0.1 + 0.2, 0.3, 0.3, 0.3], [1e9] * 4])
def test_m08_identical_x_is_not_estimable(x):
    fit = ols(x, [1.0, 2.0, 3.0, 4.0])
    assert fit.status == "not_estimable"
    assert fit.slope is None


def growth_panel(people_2010_b=1e6):
    design = make_design("A", "B", "C", "TWN", start=2010)
    start = {"A": 1000.0, "B": 2000.0, "C": 4000.0, "TWN": 8000.0}
    return design, make_panel(
        "pwt11",
        {
            "cgdpo": {i: {2010: v} for i, v in start.items()},
            "rgdpna": {i: {2010: v, 2023: v * 2} for i, v in start.items()},
            "population": {i: {2010: people_2010_b if i == "B" else 1e6, 2023: 1e6} for i in start},
        },
    )


def test_growth_model_has_one_point_per_economy():
    design, panel = growth_panel()
    report = fit_growth_model(panel, design)
    assert (report.start_year, report.end_year) == (2010, 2023)
    assert [p.iso3 for p in report.points] == list(design.economies)
    assert report.points[0].y == pytest.approx(100 * (2 ** (1 / 13) - 1))
    assert report.full.n == 4
    assert [f.n for f in report.leave_one_out] == [3] * 4


def test_growth_model_is_not_estimated_with_a_gap():
    design, panel = growth_panel(people_2010_b=None)
    report = fit_growth_model(panel, design)
    assert report.full.status == "not_estimable"
    assert "B population 2010" in report.full.reason
    assert report.points == []
