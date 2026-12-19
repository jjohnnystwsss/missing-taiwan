"""涵蓋稽核：預期的每一格都要有交代，缺席的經濟體也要留列。"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..contracts import METRICS, USABLE, Design, Observations, Status

COVERAGE_COLUMNS = [
    "source",
    "metric",
    "economy",
    "eligible_years",
    "observed_years",
    "missing_years",
    "cell_status",
    "reason",
]


@dataclass(frozen=True)
class Coverage:
    frame: pd.DataFrame

    def rates(self, by_metric: bool = True) -> pd.DataFrame:
        """分子 ÷ 分母。來源失敗或未執行時分子未知，比率留空，不寫成 0%。"""
        keys = ["source", "metric"] if by_metric else ["source"]
        rows = []
        for key, group in self.frame.groupby(keys, sort=False):
            names = key if isinstance(key, tuple) else (key,)
            unknown = group["cell_status"].isin(["source_error", "not_run"]).any()
            eligible = int(group["eligible_years"].sum())
            observed = None if unknown else int(group["observed_years"].sum())
            rate = None if unknown or eligible == 0 else observed / eligible
            rows.append(
                {
                    **dict(zip(keys, names, strict=True)),
                    "observed": observed,
                    "eligible": eligible,
                    "rate": rate,
                }
            )
        return pd.DataFrame(rows).astype({"observed": "Int64", "rate": "float64"})


def _summarise(statuses: pd.Series) -> dict[str, object]:
    """statuses 以年份為索引，只含研究期間。"""
    kinds = set(statuses)
    if kinds == {str(Status.NOT_APPLICABLE)}:
        return {
            "eligible_years": 0,
            "observed_years": 0,
            "missing_years": "",
            "cell_status": "not_applicable",
        }
    eligible = len(statuses)
    if str(Status.SOURCE_ERROR) in kinds:
        return {
            "eligible_years": eligible,
            "observed_years": None,
            "missing_years": "",
            "cell_status": "source_error",
        }
    missing = [int(year) for year, status in statuses.items() if status not in USABLE]
    observed = eligible - len(missing)
    if not missing:
        cell = "derived" if kinds == {str(Status.DERIVED)} else "observed"
    elif observed:
        cell = "partial"
    else:
        # 全缺時沿用唯一的缺漏原因；混合原因時取最先出現的年份，細節在 reason。
        cell = str(statuses.iloc[0])
    return {
        "eligible_years": eligible,
        "observed_years": observed,
        "missing_years": ";".join(map(str, missing)),
        "cell_status": cell,
    }


def audit(
    panel: Observations, design: Design, reasons: dict[tuple[str, str, str], str] | None = None
) -> Coverage:
    """reasons 以 (source, metric, iso3) 為鍵，補充「為什麼不適用」之類的說明。"""
    reasons = reasons or {}
    study = panel.frame[panel.frame["metric"].isin(METRICS) & panel.frame["year"].isin(design.years.study)]
    rows = []
    for source in panel.sources:
        for metric in METRICS:
            for iso3 in design.economies:
                own = study[
                    (study["source"] == source) & (study["metric"] == metric) & (study["iso3"] == iso3)
                ].set_index("year")["status"]
                summary = _summarise(own)
                detail = ""
                if summary["cell_status"] not in ("observed", "derived"):
                    counts = own[~own.isin([str(s) for s in USABLE])].value_counts()
                    detail = "; ".join(f"{name}×{counts[name]}" for name in sorted(counts.index))
                note = reasons.get((source, metric, iso3), "")
                rows.append(
                    {
                        "source": source,
                        "metric": metric,
                        "economy": iso3,
                        **summary,
                        "reason": "；".join(part for part in (detail, note) if part),
                    }
                )
    return _coverage(rows)


def not_run(source: str, design: Design, reason: str) -> Coverage:
    """本次沒有執行的來源：留列，但不宣稱有或沒有資料。"""
    return _coverage(
        [
            {
                "source": source,
                "metric": metric,
                "economy": iso3,
                "eligible_years": len(design.years.study),
                "observed_years": None,
                "missing_years": "",
                "cell_status": "not_run",
                "reason": reason,
            }
            for metric in METRICS
            for iso3 in design.economies
        ]
    )


def _coverage(rows: list[dict[str, object]]) -> Coverage:
    frame = pd.DataFrame(rows, columns=COVERAGE_COLUMNS)
    frame["eligible_years"] = frame["eligible_years"].astype("int64")
    frame["observed_years"] = frame["observed_years"].astype("Int64")
    return Coverage(frame)


def merge(parts: list[Coverage]) -> Coverage:
    return _coverage([row for part in parts for row in part.frame.to_dict("records")])
