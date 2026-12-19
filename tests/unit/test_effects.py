from __future__ import annotations

import math

import pytest

from conftest import make_design, make_panel
from missing_taiwan.analysis import (
    Effects,
    build_hybrid,
    compare_targets,
    hybrid_decomposition,
    influence,
    leave_one_out,
)
from missing_taiwan.contracts import InvariantError

GROWTH = {"A": {2023: 1.0}, "B": {2023: 3.0}, "TWN": {2023: 8.0}}
PEOPLE = {"A": {2022: 1.0}, "B": {2022: 1.0}, "TWN": {2022: 2.0}}
THREE = make_design("A", "B", "TWN")


def target_row(effects: Effects, year: int = 2023, iso3: str = "TWN"):
    frame = effects.frame
    return frame[(frame["year"] == year) & (frame["omitted_iso3"] == iso3)].iloc[0]


def test_m01_equal_weight_three_places():
    effects = leave_one_out(make_panel("s", {"real_gdp_growth_pct": GROWTH}), THREE, "equal")
    row = target_row(effects)
    assert (row["full"], row["minus"], row["delta_pp"]) == (4.0, 2.0, 2.0)
    assert (row["n_full"], row["n_minus"]) == (3, 2)
    assert row["check_pp"] == pytest.approx(row["delta_pp"], abs=1e-12)
    assert math.fsum(effects.frame["delta_pp"]) == pytest.approx(0, abs=1e-12)
    assert len(effects.frame) == 3


@pytest.mark.parametrize("factor", [1.0, 1e6])
def test_m02_population_weight_is_scale_free(factor):
    people = {i: {y: v * factor for y, v in s.items()} for i, s in PEOPLE.items()}
    panel = make_panel("s", {"real_gdp_growth_pct": GROWTH, "population": people})
    row = target_row(leave_one_out(panel, THREE, "population"))
    assert (row["full"], row["minus"], row["delta_pp"]) == pytest.approx((5.0, 2.0, 3.0))
    assert row["weight"] == pytest.approx(0.5)


def test_weight_uses_previous_year_population_only():
    people = {i: {2022: v[2022], 2023: 999.0} for i, v in PEOPLE.items()}
    panel = make_panel("s", {"real_gdp_growth_pct": GROWTH, "population": people})
    assert target_row(leave_one_out(panel, THREE, "population"))["full"] == pytest.approx(5.0)


def test_missing_member_stops_the_whole_year():
    growth = {"A": {2022: 1.0, 2023: 1.0}, "B": {2022: 3.0, 2023: None}, "TWN": {2022: 8.0, 2023: 8.0}}
    design = make_design("A", "B", "TWN", start=2022)
    frame = leave_one_out(make_panel("s", {"real_gdp_growth_pct": growth}), design).frame
    gap = frame[frame["year"] == 2023]
    assert len(gap) == 1
    assert gap.iloc[0]["quality"] == "insufficient_panel"
    assert gap.iloc[0]["excluded_reason"] == "B 2023:year_missing"
    assert math.isnan(gap.iloc[0]["full"])
    assert len(frame[frame["year"] == 2022]) == 3


def test_missing_previous_population_skips_only_the_weighted_version():
    people = {"A": {2022: 1.0}, "B": {2022: None}, "TWN": {2022: 2.0}}
    panel = make_panel("s", {"real_gdp_growth_pct": GROWTH, "population": people})
    assert target_row(leave_one_out(panel, THREE, "equal"))["delta_pp"] == 2.0
    weighted = leave_one_out(panel, THREE, "population").frame
    assert list(weighted["quality"]) == ["insufficient_panel"]
    assert "B population 2022:year_missing" in weighted.iloc[0]["excluded_reason"]


def test_zero_growth_is_a_value_not_a_gap():
    growth = {"A": {2023: 0.0}, "B": {2023: -3.0}, "TWN": {2023: 3.0}}
    row = target_row(leave_one_out(make_panel("s", {"real_gdp_growth_pct": growth}), THREE))
    assert (row["full"], row["minus"]) == (0.0, -1.5)


def test_one_source_at_a_time():
    one = make_panel("a", {"real_gdp_growth_pct": GROWTH})
    two = make_panel("b", {"real_gdp_growth_pct": GROWTH})
    with pytest.raises(InvariantError, match="一次只接受一個來源"):
        leave_one_out(type(one).concat([one, two]), THREE)


def test_target_can_be_swapped():
    panel = make_panel("s", {"real_gdp_growth_pct": GROWTH})
    swapped = leave_one_out(panel, make_design("A", "B", "TWN", target="A"))
    assert swapped.frame.equals(leave_one_out(panel, THREE).frame)


def test_influence_ranking_reports_sign_peak_and_gaps():
    growth = {
        "A": {2021: 1.0, 2022: 1.0, 2023: 1.0},
        "B": {2021: 3.0, 2022: None, 2023: 3.0},
        "TWN": {2021: -8.0, 2022: 8.0, 2023: 8.0},
    }
    design = make_design("A", "B", "TWN", start=2021)
    table = influence(leave_one_out(make_panel("s", {"real_gdp_growth_pct": growth}), design), design)
    top = table.iloc[0]
    assert (top["iso3"], top["influence_rank"], top["valid_years"], top["expected_years"]) == ("TWN", 1, 2, 3)
    assert not top["period_complete"]
    assert top["max_abs_year"] == 2021
    assert top["mean_abs_delta_pp"] == pytest.approx((10 / 3 + 2) / 2)
    assert top["mean_signed_delta_pp"] == pytest.approx((-10 / 3 + 2) / 2)


def test_influence_ties_share_a_rank():
    growth = {"A": {2023: -1.0}, "B": {2023: 1.0}, "TWN": {2023: 0.0}}
    table = influence(leave_one_out(make_panel("s", {"real_gdp_growth_pct": growth}), THREE), THREE)
    assert dict(zip(table["iso3"], table["influence_rank"], strict=True)) == {"A": 1, "B": 1, "TWN": 3}


def test_compare_targets_uses_common_years_only():
    design = make_design("A", "B", "TWN", start=2020)
    a = {
        "A": dict.fromkeys(range(2020, 2024), 1.0),
        "B": dict.fromkeys(range(2020, 2024), 3.0),
        "TWN": {2020: 8.0, 2021: 8.0, 2022: 2.0, 2023: 8.0},
    }
    b = {**a, "B": {**a["B"], 2023: None}, "TWN": {**a["TWN"], 2021: 0.0}}
    effects = Effects.concat(
        [
            leave_one_out(make_panel("a", {"real_gdp_growth_pct": a}), design),
            leave_one_out(make_panel("b", {"real_gdp_growth_pct": b}), design),
        ]
    )
    table = compare_targets(effects, design, "a", "b")
    assert dict(zip(table["year"], table["direction"], strict=True)) == {
        2020: "same",
        2021: "opposite",
        2022: "near_zero",
    }


def test_hybrid_keeps_inputs_untouched_and_has_one_target():
    growth = {"A": {2023: 1.0}, "B": {2023: 3.0}, "TWN": {2023: 5.0}}
    base = make_panel("wdi", {"real_gdp_growth_pct": growth})
    before = base.frame.copy()
    donors = [
        make_panel("dgbas", {"real_gdp_growth_pct": {"TWN": {2023: 8.0}}}),
        make_panel("weo", {"real_gdp_growth_pct": {"TWN": {2023: 7.4}, "A": {2023: 99.0}}}),
    ]
    hybrids = [build_hybrid(base, donor, THREE) for donor in donors]
    assert base.frame.equals(before)
    for hybrid in hybrids:
        assert (hybrid.frame["iso3"] == "TWN").sum() == 1
        assert len(hybrid.frame) == 3
        assert set(hybrid.frame.loc[hybrid.frame["iso3"] != "TWN", "canonical_value"]) == {1.0, 3.0}
    effects = Effects.concat([leave_one_out(h, THREE) for h in hybrids])
    assert set(effects.frame["quality"]) == {"hybrid"}
    assert set(effects.frame["analysis"]) == {"hybrid_growth"}
    row = hybrid_decomposition(effects, THREE, "hybrid:wdi+dgbas", "hybrid:wdi+weo").iloc[0]
    assert row["full_gap_pp"] == pytest.approx((8.0 - 7.4) / 3, abs=1e-12)
