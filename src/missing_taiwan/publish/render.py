"""把一次執行的表格變成自包含的研究頁、方法說明與英文摘要。所有數字都從執行結果讀取。"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd
from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape

from .. import REPOSITORY_URL
from ..analysis.effects import HYBRID_PREFIX, hybrid_name
from ..contracts import METRIC_LABELS, METRIC_UNITS, METRICS, STATUS_LABELS, TOLERANCE, Config
from .figure import deltas_svg, html_bars, ranking_svg, signed

ENGLISH_DOWNLOADS = ("effects.csv", "influence.csv", "coverage.csv", "regression.json", "manifest.json")
WEIGHT_OF = {"equal_growth": "equal", "hybrid_growth": "equal", "population_weighted": "population"}


def _environment() -> Environment:
    environment = Environment(
        loader=PackageLoader("missing_taiwan", "templates"),
        autoescape=select_autoescape(["html", "html.j2"], default_for_string=True),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    environment.filters["pp"] = signed
    environment.filters["pct"] = lambda v, digits=3: f"{v:.{digits}f}".replace("-", "−")
    return environment


def embed_json(payload: object) -> str:
    """放進 <script> 的 JSON：跳脫會提早結束標籤或被當成換行的字元。"""
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    for character in ("<", ">", "&", "\u2028", "\u2029"):
        text = text.replace(character, f"\\u{ord(character):04x}")
    return text


def _clean(value: object) -> object:
    """pandas 的缺值變成 None，numpy 純量變成 Python 型別。"""
    if value is None or value is pd.NA or (isinstance(value, float) and math.isnan(value)):
        return None
    return value.item() if hasattr(value, "item") else value


def _records(frame: pd.DataFrame) -> list[dict[str, object]]:
    return [{k: _clean(v) for k, v in row.items()} for row in frame.to_dict("records")]


def _read_csv(folder: Path, name: str) -> pd.DataFrame:
    return pd.read_csv(folder / name, keep_default_na=False, na_values=[""])


# --- 頁面資料 ---------------------------------------------------------------


NAMES_ZH = {"pwt": "PWT", "wdi": "WDI", "dgbas": "主計總處", "weo": "IMF"}
NAMES_EN = {"pwt": "PWT", "wdi": "WDI", "dgbas": "DGBAS", "weo": "IMF WEO"}


ANALYSIS_ZH = {
    "equal_growth": "單一來源的逐一剔除",
    "hybrid_growth": "混合來源",
    "comparison": "兩個來源的方向比較",
    "nominal_rank": "名目 GDP 名次",
    "pwt_ols": "起始所得與後續成長的迴歸",
}


def _skipped_source(source: str, names: dict[str, str], target: str) -> str:
    if source.startswith(HYBRID_PREFIX):
        return _series_label(source, names, target)
    return "與".join(names.get(part, part) for part in source.split("+"))


def _source_names(config: Config, names: dict[str, str] = NAMES_ZH) -> dict[str, str]:
    return {key: names[spec.kind] for key, spec in config.sources.items()}


def _series_label(source: str, names: dict[str, str], target: str) -> str:
    if source.startswith(HYBRID_PREFIX):
        base, donor = source.removeprefix(HYBRID_PREFIX).split("+")
        return f"{names[base]} 補上{_names([names[donor]]).replace('IMF', ' IMF')}的{target}"
    return names[source]


def _series_label_en(source: str, names: dict[str, str], target: str) -> str:
    if source.startswith(HYBRID_PREFIX):
        base, donor = source.removeprefix(HYBRID_PREFIX).split("+")
        return f"Hybrid: {names[base]} plus {target} from {names[donor]}"
    return names[source]


def _effects(frame: pd.DataFrame) -> dict[str, dict[str, object]]:
    """series[「分析|來源」][年] → 完整年的數列，或無法計算的原因。"""
    series: dict[str, dict[str, object]] = {}
    for (analysis, source, year), group in frame.groupby(["analysis", "source", "year"], sort=True):
        years = series.setdefault(f"{analysis}|{source}", {})
        first = group.iloc[0]
        if first["quality"] == "insufficient_panel":
            years[str(year)] = {"missing": first["excluded_reason"]}
            continue
        rows = group.set_index("omitted_iso3")
        years[str(year)] = {
            "full": float(first["full"]),
            "n": int(first["n_full"]),
            "value": {i: _clean(v) for i, v in rows["omitted_value"].items()},
            "minus": {i: float(v) for i, v in rows["minus"].items()},
            "delta": {i: float(v) for i, v in rows["delta_pp"].items()},
            "weight": {i: float(v) for i, v in rows["weight"].items()},
        }
    return series


def _cells(observations: pd.DataFrame, config: Config, profile: str) -> dict[str, dict[str, object]]:
    """每個來源、指標、經濟體的逐年狀態與出處；未獲准公開數值的指標只留狀態。"""
    study = observations[observations["metric"].isin(METRICS) & observations["year"].isin(config.years.study)]
    result: dict[str, dict[str, object]] = {}
    for (source, metric), group in study.groupby(["source", "metric"], sort=True):
        spec = config.sources[source].metrics.get(metric)
        if spec is None:
            continue
        publish = config.sources[source].license.publish
        show = profile != "public" or (spec.publish_values and publish == "values")
        table = {}
        for iso3, own in group.groupby("iso3", sort=True):
            table[iso3] = [
                [
                    row.status,
                    row.raw_value if show else "",
                    _clean(row.canonical_value) if show else None,
                    row.origin_file,
                    row.locator,
                ]
                for row in own.sort_values("year").itertuples(index=False)
            ]
        labels = group[group["source_label"] != ""].drop_duplicates("iso3")
        result.setdefault(source, {})[metric] = {
            "raw_key": spec.raw_key,
            "raw_unit": spec.raw_unit,
            "unit": METRIC_UNITS[metric],
            "conversion": spec.conversion,
            "note": spec.note or "",
            "values_shown": show,
            "labels": dict(zip(labels["iso3"], labels["source_label"], strict=True)),
            "cells": table,
        }
    return result


def _presence(config: Config, manifest: dict, coverage: pd.DataFrame) -> list[dict[str, object]]:
    """資料庫代碼、檔案資料列、年度數值、彙總納入是四件事，分開寫。"""
    rows = []
    for source, spec in config.sources.items():
        state = manifest["sources"][source]["state"]
        own = coverage[(coverage["source"] == source) & (coverage["economy"] == config.target)]
        listed = own[~own["cell_status"].isin(["not_applicable", "not_run", "source_error"])]
        absent = (listed["cell_status"] == "entity_absent").sum()
        observed, eligible = listed["observed_years"].sum(), listed["eligible_years"].sum()
        facts = {f.topic: f.model_dump() for f in spec.documented}
        known = state == "ok" and len(listed) > 0
        rows.append(
            {
                "source": source,
                "state": state,
                "row_in_file": None if not known else f"{len(listed) - absent}／{len(listed)} 個指標有這一列",
                "has_row": None if not known else bool(absent < len(listed)),
                "observed": int(observed) if known else None,
                "eligible": int(eligible) if known else None,
                "database_code": facts.get("database_code"),
                "aggregate_inclusion": facts.get("aggregate_inclusion"),
            }
        )
    return rows


def build_payload(folder: Path, profile: str) -> dict[str, object]:
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    audit = json.loads((folder / "audit.json").read_text(encoding="utf-8"))
    regression = json.loads((folder / "regression.json").read_text(encoding="utf-8"))
    config = Config.model_validate(manifest["config"])
    names = _source_names(config)
    target = config.labels[config.target].zh
    effects = _read_csv(folder, "effects.csv")
    influence = _read_csv(folder, "influence.csv")
    coverage = _read_csv(folder, "coverage.csv")
    observations = pd.read_parquet(folder / "observations.parquet")

    series = []
    for analysis, source in dict.fromkeys(zip(effects["analysis"], effects["source"], strict=True)):
        own = effects[(effects["analysis"] == analysis) & (effects["source"] == source)]
        usable = own[own["quality"] != "insufficient_panel"]["year"].nunique()
        series.append(
            {
                "key": f"{analysis}|{source}",
                "source": source,
                "weight": WEIGHT_OF[analysis],
                "label": _series_label(source, names, target),
                "hybrid": source.startswith(HYBRID_PREFIX),
                "usable_years": usable,
            }
        )
    order = [config.primary.source, config.replication.source]
    series.sort(
        key=lambda s: (s["hybrid"], order.index(s["source"]) if s["source"] in order else 9, s["key"])
    )

    files: dict[str, list[dict[str, object]]] = {}
    for entry in manifest["files"]:
        kept = (
            "file",
            "url",
            "sha256",
            "bytes",
            "retrieved_at_utc",
            "retrieval",
            "source_updated_at",
            "release",
        )
        files.setdefault(entry["source"], []).append({k: entry.get(k) for k in kept})
    return {
        "meta": {
            "run_id": manifest["run_id"],
            "version": manifest["package_version"],
            "experiment_id": config.experiment_id,
            "snapshot_id": manifest["snapshot_id"],
            "run_profile": manifest["profile"],
            "degraded": manifest["degraded"],
            "profile": profile,
            "synthetic": manifest["contains_synthetic"],
            "sample_label": config.sample_label,
            "sample_label_en": config.sample_label_en,
            "target": config.target,
            "years": config.years.study,
            "showcase": list(config.showcase_years),
            "primary": config.primary.source,
            "replication": config.replication.source,
        },
        "economies": [
            {"iso3": i, "zh": config.labels[i].zh, "en": config.labels[i].en} for i in config.economies
        ],
        "metrics": [{"key": m, "zh": METRIC_LABELS[m], "unit": METRIC_UNITS[m]} for m in METRICS],
        "status_labels": STATUS_LABELS,
        "sources": {
            key: {
                "name": names[key],
                "title": spec.title,
                "title_en": spec.title_en or spec.title,
                "publisher": spec.publisher,
                "landing_url": spec.landing_url,
                "license": spec.license.model_dump(),
                "state": manifest["sources"][key]["state"],
                "reason": manifest["sources"][key].get("reason")
                or manifest["sources"][key].get("error")
                or "",
                "release": manifest["sources"][key].get("release") or "",
                "files": files.get(key, []),
            }
            for key, spec in config.sources.items()
        },
        "series": series,
        "effects": _effects(effects),
        "influence": _records(influence),
        "coverage": _records(coverage),
        "rates": audit["coverage_rates"],
        "cells": _cells(observations, config, profile),
        "presence": _presence(config, manifest, coverage),
        "comparison": _records(_read_csv(folder, "comparison.csv")),
        "decomposition": _records(_read_csv(folder, "hybrid_decomposition.csv")),
        "target_differences": audit["target_source_differences"],
        "ranks": _records(_read_csv(folder, "ranks.csv")),
        "top5": audit["top5"],
        "regression": regression,
        "flagged": audit["flagged_values"],
        "skipped": [
            {
                **item,
                "label": f"{ANALYSIS_ZH[item['analysis']]}，{_skipped_source(item['source'], names, target)}",
            }
            for item in audit["skipped"]
        ],
        "insufficient": audit["insufficient_years"],
    }


# --- 文字摘要 ---------------------------------------------------------------


def _names(items: list[str]) -> str:
    """頓號相連；結尾是英數字時補一個空格，接中文比較好讀。"""
    text = "、".join(items)
    return f"{text} " if text and text[-1].isascii() else text


def build_facts(payload: dict[str, object], config: Config) -> dict[str, object]:
    """開頭三個問題的答案。文字隨資料改變，不預設結論。"""
    meta = payload["meta"]
    target = meta["target"]
    zh = {e["iso3"]: e["zh"] for e in payload["economies"]}
    en = {e["iso3"]: e["en"] for e in payload["economies"]}
    key = f"equal_growth|{meta['primary']}"
    years = payload["effects"][key]
    deltas = {int(y): v["delta"][target] for y, v in years.items() if "delta" in v}
    table = [
        r for r in payload["influence"] if r["analysis"] == "equal_growth" and r["source"] == meta["primary"]
    ]
    own = next((r for r in table if r["iso3"] == target), None)
    names_en = _source_names(config, NAMES_EN)
    groups: dict[str, list[str]] = {"listed": [], "unlisted": [], "unknown": []}
    for row in payload["presence"]:
        group = "unknown" if row["has_row"] is None else "listed" if row["has_row"] else "unlisted"
        groups[group].append(row["source"])
    peak = own["max_abs_year"] if own else None
    facts: dict[str, object] = {
        **{g: [payload["sources"][k]["name"] for k in keys] for g, keys in groups.items()},
        **{f"{g}_en": [names_en[k] for k in keys] for g, keys in groups.items()},
        "unlisted_long_en": [
            f"{payload['sources'][k]['title_en']} ({names_en[k]})" for k in groups["unlisted"]
        ],
        "abbreviations": [
            (names_en[k], s["title_en"]) for k, s in payload["sources"].items() if s["state"] == "ok"
        ],
        "target_zh": zh[target],
        "target_en": en[target],
        "deltas": deltas,
        "own": own,
        "n": len(payload["economies"]),
        "peak_delta": deltas.get(peak),
        "positive": sum(v > TOLERANCE for v in deltas.values()),
        "negative": sum(v < -TOLERANCE for v in deltas.values()),
        "flat": sum(abs(v) <= TOLERANCE for v in deltas.values()),
        "top": table[0] if table else None,
        "zh": zh,
        "en": en,
        "influence": table,
        **{
            key: [
                names[r["iso3"]] for r in table if own and r["mean_abs_delta_pp"] > own["mean_abs_delta_pp"]
            ]
            for key, names in (("bigger", zh), ("bigger_en", en))
        },
        "by_year": {
            int(y): {
                "full": v["full"],
                "minus": v["minus"][target],
                "delta": v["delta"][target],
                "value": v["value"][target],
            }
            for y, v in years.items()
            if "delta" in v
        },
        "missing_years": {int(y): v["missing"] for y, v in years.items() if "missing" in v},
        "other_ranks": [
            {**r, "label_en": _series_label_en(r["source"], names_en, en[target])}
            for r in payload["influence"]
            if r["iso3"] == target
            and not (r["analysis"] == "equal_growth" and r["source"] == meta["primary"])
        ],
    }
    return facts


def render(run_dir: Path, profile: str) -> Path:
    """寫出互動頁、英文頁、方法、英文摘要與靜態圖，回傳互動頁路徑。"""
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    config = Config.model_validate(manifest["config"])
    payload = build_payload(run_dir, profile)
    facts = build_facts(payload, config)
    environment = _environment()
    templates = Path(__file__).resolve().parent.parent / "templates"
    context = {
        "payload": payload,
        "meta": payload["meta"],
        "sources": payload["sources"],
        "facts": facts,
        "config": config,
        "manifest": manifest,
        "names": _names,
        "hybrid_name": hybrid_name,
    }
    css = (templates / "report.css").read_text(encoding="utf-8")
    names_en = _source_names(config, NAMES_EN)
    (run_dir / "index.html").write_text(
        environment.get_template("index.html.j2").render(
            **context,
            css=css,
            chart=html_bars(payload, facts),
            repository=REPOSITORY_URL,
            downloads=ENGLISH_DOWNLOADS,
            results_only=[
                names_en[key]
                for key, source in payload["sources"].items()
                if profile == "public"
                and source["state"] == "ok"
                and source["license"]["publish"] == "derived"
            ],
        ),
        encoding="utf-8",
    )
    page = run_dir / "report.html"
    page.write_text(
        environment.get_template("report.html.j2").render(
            **context,
            data=embed_json(payload),
            css=css,
            js=(templates / "report.js").read_text(encoding="utf-8"),
        ),
        encoding="utf-8",
    )
    # Markdown 不做 HTML 跳脫，但來源文字裡的角括號仍要處理。
    plain = environment.overlay(autoescape=False)
    for name in ("methods.md", "summary.en.md"):
        text = plain.get_template(f"{name}.j2").render(**context)
        (run_dir / name).write_text(text.replace("<", "&lt;").rstrip() + "\n", encoding="utf-8")
    for name, draw in (("deltas", deltas_svg), ("ranking", ranking_svg)):
        for lang, suffix in (("zh", ""), ("en", ".en")):
            figure = run_dir / f"figure-{name}{suffix}.svg"
            figure.write_text(draw(payload, facts, lang), encoding="utf-8")
    return page
