"""型別、狀態、設定與資料表契約。分析層只依賴這個模組，不碰網路也不碰網頁。"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Literal

import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

TOLERANCE = 1e-10

METRICS = ("real_gdp_growth_pct", "gdp_usd", "gdp_pc_usd", "cpi_avg_growth_pct", "population")
METRIC_UNITS = {
    "real_gdp_growth_pct": "%",
    "gdp_usd": "當期美元",
    "gdp_pc_usd": "當期美元／人",
    "cpi_avg_growth_pct": "%",
    "population": "人",
    "rgdpna": "百萬 2021 美元",
    "cgdpo": "百萬 2021 美元",
}
METRIC_LABELS = {
    "real_gdp_growth_pct": "實質 GDP 成長率",
    "gdp_usd": "名目 GDP",
    "gdp_pc_usd": "每人名目 GDP",
    "cpi_avg_growth_pct": "CPI 年平均變動率",
    "population": "人口",
}
MUST_BE_POSITIVE = {"gdp_usd", "gdp_pc_usd", "population", "rgdpna", "cgdpo"}


# --- 錯誤與結束碼 -----------------------------------------------------------


class MissingTaiwanError(Exception):
    exit_code = 1


class UsageError(MissingTaiwanError):
    """參數或設定檔有問題。"""

    exit_code = 2


class SnapshotError(MissingTaiwanError):
    """來源或快照無效。"""

    exit_code = 3


class SourceParseError(SnapshotError):
    """檔案讀得到，但內容不符合契約。永遠帶檔名與位置。"""

    def __init__(self, message: str, *, file: str = "", locator: str = "") -> None:
        self.file = file
        self.locator = locator
        where = " ".join(part for part in (file, locator) if part)
        super().__init__(f"{where}：{message}" if where else message)


class InvariantError(MissingTaiwanError):
    """研究不變量不成立。"""

    exit_code = 4


class PublishError(MissingTaiwanError):
    """公開輸出違反白名單。"""

    exit_code = 5


# --- 狀態 -------------------------------------------------------------------


class Status(StrEnum):
    OBSERVED = "observed"
    DERIVED = "derived"
    ENTITY_ABSENT = "entity_absent"
    YEAR_MISSING = "year_missing"
    DEPENDENCY_MISSING = "dependency_missing"
    NOT_APPLICABLE = "not_applicable"
    FORECAST_EXCLUDED = "forecast_excluded"
    SOURCE_ERROR = "source_error"


USABLE = frozenset({Status.OBSERVED, Status.DERIVED})

STATUS_LABELS = {
    "observed": "有數值",
    "derived": "由原值換算",
    "entity_absent": "檔案沒有這一列",
    "year_missing": "有這一列，該年無值",
    "dependency_missing": "缺少換算所需的輸入",
    "not_applicable": "此來源不提供",
    "forecast_excluded": "預測值，已排除",
    "source_error": "來源讀取失敗，無法判斷",
    "partial": "部分年份有值",
    "not_run": "本次未執行",
}


# --- 設定 -------------------------------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Years(_Strict):
    start: int
    end: int
    warmup: int

    @model_validator(mode="after")
    def _ordered(self) -> Years:
        if not self.warmup < self.start <= self.end:
            raise ValueError("years 必須符合 warmup < start <= end")
        if self.warmup != self.start - 1:
            raise ValueError("warmup 必須是 start 的前一年")
        return self

    @property
    def study(self) -> list[int]:
        return list(range(self.start, self.end + 1))

    @property
    def with_warmup(self) -> list[int]:
        return list(range(self.warmup, self.end + 1))


class Experiment(_Strict):
    source: str
    indicator: Literal["real_gdp_growth_pct"]
    weighting: Literal["equal", "population"]


class Label(_Strict):
    zh: str
    en: str


class Design(_Strict):
    """分析層需要知道的全部：樣本、目標與年份。"""

    economies: tuple[str, ...]
    target: str
    years: Years

    @model_validator(mode="after")
    def _sample(self) -> Design:
        if len(set(self.economies)) != len(self.economies):
            raise ValueError("economies 有重複代碼")
        if self.target not in self.economies:
            raise ValueError("target 必須在 economies 裡")
        if len(self.economies) < 3:
            raise ValueError("至少要有 3 個經濟體")
        return self


class MetricSpec(_Strict):
    raw_key: str
    raw_unit: str
    scale: int = 1
    conversion: str
    legend: str | None = None
    derived: bool = False
    note: str | None = None
    # false：公開版只列狀態與出處，不列數值（例如原始出處另有第三方條款）。
    publish_values: bool = True


class FileSpec(_Strict):
    name: str
    url: str
    key: str | None = None
    sha256: str | None = None


class License(_Strict):
    name: str
    url: str
    # values 可放數值；derived 只放算出的結果；withheld 完全不放。
    publish: Literal["values", "derived", "withheld"]
    name_en: str | None = None
    attribution: str
    attribution_en: str | None = None


class DocumentedFact(_Strict):
    """無法從下載檔看出、要靠官方文件說明的事。"""

    topic: Literal["database_code", "aggregate_inclusion"]
    text: str
    url: str
    checked_on: str


class SourceConfig(_Strict):
    kind: Literal["pwt", "wdi", "dgbas", "weo"]
    title: str
    title_en: str | None = None
    publisher: str
    release: str | None = None
    landing_url: str
    doi: str | None = None
    pinned: bool = False
    files: tuple[FileSpec, ...]
    license: License
    metrics: dict[str, MetricSpec]
    auxiliary: dict[str, MetricSpec] = Field(default_factory=dict)
    not_applicable: dict[str, str] = Field(default_factory=dict)
    control_rows: tuple[str, ...] = ()
    data_source_label: str | None = None
    only_economies: tuple[str, ...] | None = None
    historical_through: dict[str, int] = Field(default_factory=dict)
    documented: tuple[DocumentedFact, ...] = ()

    @model_validator(mode="after")
    def _covers_metrics(self) -> SourceConfig:
        declared = set(self.metrics) | set(self.not_applicable)
        if declared != set(METRICS) or set(self.metrics) & set(self.not_applicable):
            raise ValueError("每個指標都要恰好登記在 metrics 或 not_applicable 其中之一")
        return self


class HttpConfig(_Strict):
    connect_timeout: float = 10
    read_timeout: float = 90
    max_attempts: int = Field(default=3, ge=1, le=3)
    on_429: Literal["stop", "wait"] = "stop"
    max_retry_after_seconds: float = 120
    pause_seconds: float = 1.5
    max_download_mb: float = 120
    max_uncompressed_mb: float = 600


KIND_ORDER = ("pwt", "wdi", "dgbas", "weo")


class Config(_Strict):
    schema_version: Literal[1]
    experiment_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    economies: tuple[str, ...]
    target: str
    years: Years
    primary: Experiment
    replication: Experiment
    secondary: tuple[Literal["population_weighted", "hybrid_growth", "nominal_rank", "pwt_ols"], ...]
    missing_policy: Literal["strict_by_analysis"]
    language: Literal["zh-Hant"]
    sample_label: str
    sample_label_en: str
    showcase_years: tuple[int, int]
    labels: dict[str, Label]
    synthetic: bool = False
    http: HttpConfig = HttpConfig()
    sources: dict[str, SourceConfig]

    @field_validator("sources", mode="after")
    @classmethod
    def _fixed_order(cls, sources: dict[str, SourceConfig]) -> dict[str, SourceConfig]:
        """順序固定，不受 YAML 或 JSON 的鍵順序影響。"""
        return dict(sorted(sources.items(), key=lambda item: (KIND_ORDER.index(item[1].kind), item[0])))

    @model_validator(mode="after")
    def _consistent(self) -> Config:
        design = self.design  # 觸發樣本檢查
        if set(self.labels) != set(design.economies):
            raise ValueError("labels 必須剛好涵蓋 economies")
        if not set(self.showcase_years) <= set(self.years.study):
            raise ValueError("showcase_years 必須在研究期間內")
        for experiment in (self.primary, self.replication):
            if experiment.source not in self.sources:
                raise ValueError(f"沒有登記來源 {experiment.source}")
        return self

    @property
    def design(self) -> Design:
        return Design(economies=self.economies, target=self.target, years=self.years)


def load_config(path: Path, sources_path: Path | None = None) -> Config:
    """讀實驗設定，來源登記預設取同資料夾的 sources.yaml。"""
    sources_path = sources_path or path.parent / "sources.yaml"
    try:
        experiment = yaml.safe_load(path.read_text(encoding="utf-8"))
        registry = yaml.safe_load(sources_path.read_text(encoding="utf-8"))
    except OSError as error:
        raise UsageError(f"讀不到設定檔：{error.filename}") from error
    except yaml.YAMLError as error:
        raise UsageError(f"設定檔不是合法的 YAML：{error}") from error
    if not isinstance(experiment, dict) or not isinstance(registry, dict):
        raise UsageError("設定檔的最外層必須是對照表")
    if registry.pop("schema_version", None) != 1:
        raise UsageError("sources.yaml 的 schema_version 必須是 1")
    try:
        return Config.model_validate({**experiment, **registry})
    except ValidationError as error:
        raise UsageError(f"設定檔不符合契約：\n{error}") from error


# --- 數值 -------------------------------------------------------------------


def parse_number(raw: object, *, file: str, locator: str) -> Decimal | None:
    """空白回傳 None；非數字與非有限值一律帶位置報錯，不猜。"""
    if raw is None:
        return None
    text = repr(raw) if isinstance(raw, float) else str(raw).strip()
    if text == "":
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise SourceParseError(f"不是數字：{text!r}", file=file, locator=locator) from None
    if not value.is_finite():
        raise SourceParseError(f"不是有限值：{text!r}", file=file, locator=locator)
    return value


def to_canonical(value: Decimal, scale: int) -> float:
    """用十進位乘上換算倍數再轉浮點，避免 4.35 × 100 變成 434.99999999999994。"""
    return float(value * scale)


# --- 觀察值 -----------------------------------------------------------------


@dataclass(frozen=True)
class Cell:
    """來源檔裡的一格。value 為 None 表示有這一列但該年沒有數值。"""

    metric: str
    iso3: str
    year: int
    value: Decimal | None
    raw_value: str
    source_label: str
    origin_file: str
    locator: str
    forecast: bool = False


@dataclass
class ParsedSource:
    source: str
    release: str
    vintage: str
    cells: dict[tuple[str, str, int], Cell] = field(default_factory=dict)
    entities: dict[str, set[str]] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)
    updated_at: dict[str, str] = field(default_factory=dict)
    fingerprints: dict[str, str] = field(default_factory=dict)
    duplicates_merged: int = 0
    facts: dict[str, dict[str, object]] = field(default_factory=dict)

    def add(self, cell: Cell) -> None:
        """同鍵同值合併並計數，同鍵異值報錯。"""
        key = (cell.metric, cell.iso3, cell.year)
        self.entities.setdefault(cell.metric, set()).add(cell.iso3)
        previous = self.cells.get(key)
        if previous is None:
            self.cells[key] = cell
        elif previous.value == cell.value:
            self.duplicates_merged += 1
        else:
            raise SourceParseError(
                f"重複鍵 {key} 的值不同：{previous.raw_value!r}（{previous.locator}）與 {cell.raw_value!r}",
                file=cell.origin_file,
                locator=cell.locator,
            )


OBSERVATION_COLUMNS = [
    "snapshot_id",
    "source",
    "iso3",
    "year",
    "metric",
    "source_label",
    "raw_key",
    "raw_value",
    "raw_unit",
    "canonical_value",
    "canonical_unit",
    "status",
    "vintage",
    "origin_file",
    "locator",
    "parent_keys",
]
OBSERVATION_KEY = ["snapshot_id", "source", "iso3", "year", "metric"]


@dataclass(frozen=True)
class Observations:
    """長表。建構時就檢查主鍵、狀態與數值範圍，並固定排序。"""

    frame: pd.DataFrame

    def __post_init__(self) -> None:
        missing = [c for c in OBSERVATION_COLUMNS if c not in self.frame.columns]
        if missing:
            raise InvariantError(f"observations 缺欄位：{missing}")
        frame = self.frame[OBSERVATION_COLUMNS].copy()
        frame["year"] = frame["year"].astype("int64")
        frame["canonical_value"] = frame["canonical_value"].astype("float64")
        for column in OBSERVATION_COLUMNS:
            if column not in ("year", "canonical_value"):
                frame[column] = frame[column].astype("str")
        frame = frame.sort_values(OBSERVATION_KEY, kind="mergesort").reset_index(drop=True)
        duplicated = frame[frame.duplicated(OBSERVATION_KEY, keep=False)]
        if len(duplicated):
            raise InvariantError(f"主鍵重複：{duplicated[OBSERVATION_KEY].iloc[0].to_dict()}")
        unknown = set(frame["status"]) - {str(s) for s in Status}
        if unknown:
            raise InvariantError(f"未知狀態：{sorted(unknown)}")
        usable = frame["status"].isin([str(s) for s in USABLE])
        finite = frame["canonical_value"].map(math.isfinite)
        if (usable != finite).any():
            bad = frame[usable != finite].iloc[0]
            raise InvariantError(f"狀態與數值不一致：{bad[OBSERVATION_KEY].to_dict()} 狀態 {bad['status']}")
        positive = frame["metric"].isin(MUST_BE_POSITIVE) & usable
        if (frame.loc[positive, "canonical_value"] <= 0).any():
            bad = frame[positive & (frame["canonical_value"] <= 0)].iloc[0]
            raise InvariantError(f"必須大於零：{bad[OBSERVATION_KEY].to_dict()}")
        object.__setattr__(self, "frame", frame)

    @classmethod
    def concat(cls, parts: Iterable[Observations]) -> Observations:
        return cls(pd.concat([p.frame for p in parts], ignore_index=True))

    @property
    def sources(self) -> list[str]:
        return sorted(self.frame["source"].unique())

    def only(self, source: str) -> Observations:
        return Observations(self.frame[self.frame["source"] == source])

    def single_source(self) -> str:
        sources = self.sources
        if len(sources) != 1:
            raise InvariantError(f"這項分析一次只接受一個來源，收到 {sources}")
        return sources[0]

    def wide(self, metric: str, design: Design) -> tuple[pd.DataFrame, pd.DataFrame]:
        """年 × 經濟體的數值表與狀態表，欄位順序照設計。沒有的格子狀態為空字串。"""
        rows = self.frame[self.frame["metric"] == metric]
        years, economies = design.years.with_warmup, list(design.economies)
        values = rows.pivot(index="year", columns="iso3", values="canonical_value")
        status = rows.pivot(index="year", columns="iso3", values="status")
        return (
            values.reindex(index=years, columns=economies).astype("float64"),
            status.reindex(index=years, columns=economies).astype("object").fillna(""),
        )
