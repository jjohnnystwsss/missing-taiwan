from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from missing_taiwan.contracts import (
    METRIC_UNITS,
    OBSERVATION_COLUMNS,
    Config,
    Design,
    Observations,
    load_config,
)
from missing_taiwan.synthetic import demo_config

REPO = Path(__file__).resolve().parents[1]


def make_panel(source: str, tables: dict[str, dict[str, dict[int, float | None]]]) -> Observations:
    """tables[指標][經濟體][年] = 值；None 代表該年缺值。"""
    rows = []
    for metric, economies in tables.items():
        for iso3, series in economies.items():
            for year, value in series.items():
                row = dict.fromkeys(OBSERVATION_COLUMNS, "")
                row.update(
                    snapshot_id="test",
                    source=source,
                    iso3=iso3,
                    year=year,
                    metric=metric,
                    raw_value="" if value is None else str(value),
                    canonical_value=float("nan") if value is None else value,
                    canonical_unit=METRIC_UNITS[metric],
                    status="year_missing" if value is None else "observed",
                )
                rows.append(row)
    return Observations(pd.DataFrame(rows))


def make_design(*economies: str, start: int = 2023, end: int = 2023, target: str = "TWN") -> Design:
    return Design(economies=economies, target=target, years={"start": start, "end": end, "warmup": start - 1})


@pytest.fixture(scope="session")
def demo() -> Config:
    return demo_config()


@pytest.fixture(scope="session")
def asia12() -> Config:
    return load_config(REPO / "configs" / "asia12.yaml")


def edit(config: Config, source: str, **changes) -> Config:
    """回傳改過某個來源設定的 Config。"""
    sources = dict(config.sources)
    sources[source] = sources[source].model_copy(update=changes)
    return config.model_copy(update={"sources": sources})
