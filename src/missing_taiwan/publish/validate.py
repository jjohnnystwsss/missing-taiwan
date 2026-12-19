"""輸出檢查。研究不變量用 SQL 從 observations 重算一次，不沿用分析程式的結果。"""

from __future__ import annotations

import csv
import html
import io
import json
import re
from pathlib import Path

import duckdb

from ..contracts import TOLERANCE, InvariantError, PublishError, UsageError
from ..ingest._files import sha256_file
from .redact import CSV_NAMES, raw_values

RUN_FILES = {
    "manifest.json",
    "observations.parquet",
    "coverage.csv",
    "effects.csv",
    "influence.csv",
    "comparison.csv",
    "hybrid_decomposition.csv",
    "ranks.csv",
    "regression.json",
    "audit.json",
    "report.html",
    "methods.md",
    "summary.en.md",
    "index.html",
    "figure-deltas.svg",
    "figure-deltas.en.svg",
    "figure-ranking.svg",
    "figure-ranking.en.svg",
}
PUBLIC_FILES = frozenset(
    {
        "manifest.json",
        "coverage.csv",
        "effects.csv",
        "influence.csv",
        "comparison.csv",
        "hybrid_decomposition.csv",
        "ranks.csv",
        "regression.json",
        "audit.json",
        "report.html",
        "methods.md",
        "summary.en.md",
        "index.html",
        "figure-deltas.svg",
        "figure-deltas.en.svg",
        "figure-ranking.svg",
        "figure-ranking.en.svg",
    }
)
SYNTHETIC_MARKS = {"report.html": "合成測試資料", "index.html": "Synthetic test data"}
SOURCE_FIELDS = ("source", "source_a", "source_b")


def read_manifest(folder: Path) -> dict:
    path = folder / "manifest.json"
    if not path.exists():
        raise UsageError(f"{folder} 沒有 manifest.json，不是本工具的輸出")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise InvariantError(f"manifest.json 損壞：{error}") from error


def _check_outputs(folder: Path, manifest: dict, expected: frozenset[str] | set[str], error: type) -> None:
    present = {p.name for p in folder.iterdir()}
    if extra := sorted(present - expected):
        raise error(f"出現不在清單上的檔案：{', '.join(extra)}")
    if lost := sorted(expected - present):
        raise error(f"缺輸出檔：{', '.join(lost)}")
    recorded = {o["file"]: o["sha256"] for o in manifest["outputs"]}
    if set(recorded) != expected - {"manifest.json"}:
        raise error("manifest 的輸出清單與實際檔案不同")
    for name, digest in recorded.items():
        if sha256_file(folder / name) != digest:
            raise error(f"{name} 與 manifest 記錄的 SHA-256 不同，輸出被改動過")


# 每一條都回傳違反的列數；0 才算通過。
CHECKS = {
    "observations 主鍵不重複": """
        select count(*) from (
            select 1 from obs group by snapshot_id, source, iso3, year, metric having count(*) > 1)""",
    "可用狀態必有有限值，其他狀態必為空": """
        select count(*) from obs
        where (status in ('observed', 'derived'))
           <> (canonical_value is not null and isfinite(canonical_value))""",
    "人口與金額大於零": """
        select count(*) from obs
        where metric not like '%growth_pct' and canonical_value is not null and canonical_value <= 0""",
    "每個完整年度剛好有 N 筆剔除結果": """
        select count(*) from (
            select 1 from eff where quality <> 'insufficient_panel'
            group by analysis, source, year
            having count(*) <> $n or count(distinct omitted_iso3) <> $n or min(n_full) <> $n
                or max(n_minus) <> $n - 1)""",
    "缺值年度只留一列且沒有數字": """
        select count(*) from (
            select 1 from eff where quality = 'insufficient_panel'
            group by analysis, source, year
            having count(*) <> 1 or count(delta_pp) > 0 or min(length(excluded_reason)) = 0)""",
    "每項分析涵蓋整段研究期間": """
        select count(*) from (
            select 1 from eff group by analysis, source having count(distinct year) <> $years)""",
    "等權差值與原始觀察值重算一致": """
        with g as (
            select source, iso3, year, canonical_value as v from obs
            where metric = 'real_gdp_growth_pct' and year between $start and $end),
        t as (select source, year, sum(v) as s, count(v) as n from g group by source, year)
        select count(*) from eff e
        left join g on g.source = e.source and g.iso3 = e.omitted_iso3 and g.year = e.year
        left join t on t.source = e.source and t.year = e.year
        where e.analysis = 'equal_growth' and e.quality = 'complete'
          and (t.n is distinct from $n
               or coalesce(abs(e.delta_pp - (t.s / t.n - (t.s - g.v) / (t.n - 1))), 1) >= $tol)""",
    "人口加權平均與原始觀察值重算一致": """
        with g as (
            select o.source, o.iso3, o.year, o.canonical_value as v, p.canonical_value as w
            from obs o join obs p
              on p.source = o.source and p.iso3 = o.iso3 and p.year = o.year - 1 and p.metric = 'population'
            where o.metric = 'real_gdp_growth_pct'),
        t as (select source, year, sum(v * w) as s, sum(w) as w from g group by source, year)
        select count(*) from eff e
        left join g on g.source = e.source and g.iso3 = e.omitted_iso3 and g.year = e.year
        left join t on t.source = e.source and t.year = e.year
        where e.analysis = 'population_weighted' and e.quality = 'complete'
          and coalesce(abs(e.delta_pp - (t.s / t.w - (t.s - g.v * g.w) / (t.w - g.w))), 1) >= $tol""",
    "混合來源的非目標成員等於 WDI 原值": """
        select count(*) from eff e left join obs o
          on o.source = 'wdi' and o.metric = 'real_gdp_growth_pct'
         and o.iso3 = e.omitted_iso3 and o.year = e.year
        where e.analysis = 'hybrid_growth' and e.quality = 'hybrid' and e.omitted_iso3 <> $target
          and o.canonical_value is distinct from e.omitted_value""",
    "差值等於驗算值": """
        select count(*) from eff
        where quality <> 'insufficient_panel'
          and (abs(delta_pp - check_pp) >= $tol or abs(delta_pp - ("full" - minus)) >= $tol)""",
    "差值加總為零（加權時以 1 − w 加權）": """
        select count(*) from (
            select 1 from eff where quality <> 'insufficient_panel'
            group by analysis, source, year
            having abs(sum(delta_pp * case when analysis in ('equal_growth', 'hybrid_growth')
                                           then 1 else 1 - weight end)) >= $tol)""",
    "影響力表與差值表一致": """
        with again as (
            select analysis, source, omitted_iso3 as iso3, avg(abs(delta_pp)) as a, avg(delta_pp) as s,
                   max(abs(delta_pp)) as m, count(*) as c
            from eff where quality <> 'insufficient_panel' group by all)
        select count(*) from again full join inf using (analysis, source, iso3)
        where coalesce(abs(a - mean_abs_delta_pp), 1) >= $tol
           or coalesce(abs(s - mean_signed_delta_pp), 1) >= $tol
           or coalesce(abs(m - max_abs_delta_pp), 1) >= $tol or c is distinct from valid_years""",
    "排名移動只有 0 或 1，目標的剔除後名次留空": """
        select count(*) from rnk where status = 'complete'
          and case when iso3 = $target then rank_minus is not null
                   else rank_full - rank_minus not in (0, 1) or rank_minus is null end""",
    "涵蓋率分子與觀察值一致": """
        with c as (
            select source, metric, iso3 as economy,
                   count(*) filter (where status in ('observed', 'derived')) as n
            from obs where year between $start and $end group by all)
        select count(*) from cov left join c using (source, metric, economy)
        where observed_years is not null and n is distinct from observed_years""",
}


def check_run(folder: Path) -> list[str]:
    """通過就回傳檢查項目名稱；任何一項不成立都丟出 InvariantError。"""
    manifest = read_manifest(folder)
    if "public_note" in manifest:
        return check_public(folder)
    _check_outputs(folder, manifest, RUN_FILES, InvariantError)
    config = manifest["config"]
    values = {
        "n": len(config["economies"]),
        "start": config["years"]["start"],
        "end": config["years"]["end"],
        "years": config["years"]["end"] - config["years"]["start"] + 1,
        "target": config["target"],
        "tol": TOLERANCE,
    }
    passed = []
    with duckdb.connect(":memory:", config={"threads": 2}) as database:
        sources = {
            "obs": f"read_parquet('{_sql(folder / 'observations.parquet')}')",
            "eff": f"read_csv('{_sql(folder / 'effects.csv')}', types={{'excluded_reason': 'VARCHAR', "
            "'omitted_iso3': 'VARCHAR', 'omitted_value': 'DOUBLE', 'full': 'DOUBLE', 'minus': 'DOUBLE', "
            "'delta_pp': 'DOUBLE', 'check_pp': 'DOUBLE', 'weight': 'DOUBLE'})",
            "inf": f"read_csv('{_sql(folder / 'influence.csv')}')",
            "rnk": f"read_csv('{_sql(folder / 'ranks.csv')}', all_varchar=true)",
            "cov": f"read_csv('{_sql(folder / 'coverage.csv')}', types={{'missing_years': 'VARCHAR', "
            "'reason': 'VARCHAR', 'observed_years': 'BIGINT'})",
        }
        for name, relation in sources.items():
            columns = "*"
            if name == "rnk":
                columns = (
                    "iso3, status, try_cast(rank_full as bigint) as rank_full, "
                    "try_cast(rank_minus as bigint) as rank_minus"
                )
            if name == "obs":
                columns = "* replace (nullif(canonical_value, 'nan'::double) as canonical_value)"
            database.execute(f"create table {name} as select {columns} from {relation}")
        for title, query in CHECKS.items():
            used = {key: value for key, value in values.items() if re.search(rf"\${key}\b", query)}
            (violations,) = database.execute(query, used or None).fetchone()
            if violations:
                raise InvariantError(f"「{title}」不成立，違反 {violations} 列")
            passed.append(title)
    _check_regression(folder, values["n"])
    _check_page(folder, manifest, InvariantError)
    return [*passed, "迴歸每個經濟體只有一點", "頁面自包含，合成標記正確"]


def _sql(path: Path) -> str:
    return str(path).replace("'", "''")


def _check_regression(folder: Path, economies: int) -> None:
    report = json.loads((folder / "regression.json").read_text(encoding="utf-8"))
    points = report.get("points", [])
    if points and len(points) != economies:
        raise InvariantError(f"迴歸有 {len(points)} 點，應為 {economies}")


def _check_page(folder: Path, manifest: dict, error: type) -> None:
    for name, mark in SYNTHETIC_MARKS.items():
        page = (folder / name).read_text(encoding="utf-8")
        external = re.search(
            r"""<(?:script|link|img|iframe|source|video|audio)\b[^>]*\b(?:src|href)\s*=\s*["']?\s*(?:https?:)?//""",
            page,
            re.IGNORECASE,
        ) or re.search(r"(?:@import|url\()\s*[\"']?\s*(?:https?:)?//", page, re.IGNORECASE)
        if external:
            raise error(f"{name} 會向外部載入資源")
        if manifest["contains_synthetic"] != (f'data-synthetic="true">{mark}' in page):
            raise error(f"{name} 的合成資料標記與 manifest 不一致")
        for target in re.findall(r"""\bhref\s*=\s*["']([^"'#:]+)["']""", page):
            if not (folder / target).is_file():
                raise error(f"{name} 連到不存在的檔案 {target}")


# --- 公開輸出 ---------------------------------------------------------------

FORBIDDEN = {
    "本機路徑": re.compile(
        # 前面接著網域字元的是網址路徑，不是本機路徑。
        r"(?<![\w.-])/(?:Users|home|private|var/folders)/\w|[A-Z]:\\{1,2}Users|file://",
        re.I,
    ),
    "電子郵件": re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}"),
    "疑似憑證": re.compile(
        r"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|xox[abp]-|"
        r"-----BEGIN|X-Amz-Signature|(?:api[_-]?key|password|secret|token)[\"']?\s*[:=]\s*[\"'][^\"']{6,}",
        re.I,
    ),
}


def check_public(folder: Path) -> list[str]:
    """公開資料夾的最後一道檢查：只看白名單檔名與內容，違反就丟出 PublishError。"""
    manifest = read_manifest(folder)
    if "public_note" not in manifest:
        raise PublishError("這不是 mt export 產生的公開資料夾")
    _check_outputs(folder, manifest, PUBLIC_FILES, PublishError)
    levels = {s: spec["license"]["publish"] for s, spec in manifest["config"]["sources"].items()}
    withheld = sorted(s for s, level in levels.items() if level == "withheld")
    derived = sorted(s for s, level in levels.items() if level == "derived")
    for name in sorted(PUBLIC_FILES):
        text = (folder / name).read_text(encoding="utf-8")
        for label, pattern in FORBIDDEN.items():
            if found := pattern.search(text):
                raise PublishError(f"{name} 含有{label}：{found.group(0)[:40]!r}")
        if name.endswith(".csv"):
            _no_withheld_rows(name, text, withheld)
    documents = _documents(folder)
    _no_withheld_json(documents, withheld)
    _only_results(folder, documents, derived, manifest["config"]["target"])
    _credits_present(folder, manifest)
    _check_page(folder, manifest, PublishError)
    return [
        "檔名都在白名單上，雜湊一致",
        "沒有本機路徑、電子郵件或憑證",
        f"沒有不公開來源的數值（{', '.join(withheld) or '無'}）",
        f"只放算出結果的來源沒有個別原始值（{', '.join(derived) or '無'}）",
        "每個用到的來源都有標示",
        "頁面自包含，合成標記正確",
    ]


def _no_withheld_rows(name: str, text: str, withheld: list[str]) -> None:
    if not withheld:
        return
    for row in csv.DictReader(io.StringIO(text)):
        tokens = {t for k in SOURCE_FIELDS for t in re.split(r"[:+]", row.get(k) or "")}
        if not tokens & set(withheld):
            continue
        if name == "coverage.csv" and row["cell_status"] == "not_run" and not row["observed_years"]:
            continue
        raise PublishError(f"{name} 含有不公開來源 {', '.join(sorted(tokens & set(withheld)))} 的資料列")


def _documents(folder: Path) -> dict[str, dict]:
    page = (folder / "report.html").read_text(encoding="utf-8")
    match = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.DOTALL)
    if not match:
        raise PublishError("report.html 找不到內嵌資料")
    return {
        "report.html": json.loads(match.group(1)),
        "audit.json": json.loads((folder / "audit.json").read_text(encoding="utf-8")),
        "regression.json": json.loads((folder / "regression.json").read_text(encoding="utf-8")),
    }


def _only_results(folder: Path, documents: dict[str, dict], derived: list[str], target: str) -> None:
    """derived 來源可以有平均、差值與名次，但不能有任何個別經濟體的原始值。"""
    if not derived:
        return

    def require(name: str, table: str, rows: list[dict]) -> None:
        if leaks := raw_values(table, rows, derived, target):
            raise PublishError(f"{name} 含有只能放算出結果的來源的原始值：欄位 {leaks[0][1]}")

    for table, name in CSV_NAMES.items():
        text = (folder / name).read_text(encoding="utf-8")
        require(name, table, list(csv.DictReader(io.StringIO(text))))
    page, audit = documents["report.html"], documents["audit.json"]
    require("audit.json", "target_differences", audit["target_source_differences"])
    for name, flagged in (("audit.json", audit["flagged_values"]), ("report.html", page["flagged"])):
        require(name, "large_growth", flagged["large_growth"])
        if any(row["values"].get(s) is not None for row in flagged["source_spread"] for s in derived):
            raise PublishError(f"{name} 含有只能放算出結果的來源的原始值：source_spread")
    for table in ("ranks", "comparison", "decomposition", "target_differences"):
        require("report.html", table, page[table])
    effects = [
        {"source": key.split("|", 1)[1], "omitted_iso3": iso3, "omitted_value": value}
        for key, years in page["effects"].items()
        for entry in years.values()
        for iso3, value in entry.get("value", {}).items()
    ]
    require("report.html", "effects", effects)
    for source in derived:
        for metric in page["cells"].get(source, {}).values():
            if any(c[1] or c[2] is not None for row in metric["cells"].values() for c in row):
                raise PublishError(f"report.html 的逐年狀態含有 {source} 的原始值")


def _credits_present(folder: Path, manifest: dict) -> None:
    """有數字就要有出處：頁面、方法與英文摘要都必須帶授權標示。"""
    for source, spec in manifest["config"]["sources"].items():
        if manifest["sources"][source]["state"] != "ok":
            continue
        for name in ("report.html", "methods.md", "summary.en.md", "index.html"):
            text = html.unescape((folder / name).read_text(encoding="utf-8"))
            credit = spec["license"]["attribution"]
            if name in ("summary.en.md", "index.html"):
                credit = spec["license"].get("attribution_en") or credit
            if credit not in text:
                raise PublishError(f"{name} 沒有標示來源 {source}")


def _no_withheld_json(documents: dict[str, dict], withheld: list[str]) -> None:
    """頁面內嵌資料與 JSON 檔裡，不公開來源只能出現在「未納入」的說明。"""
    metadata = {"sources", "config", "files"}  # 出處與授權說明本來就要列出來

    def has_number(node: object) -> bool:
        if isinstance(node, dict):
            return any(has_number(child) for child in node.values())
        if isinstance(node, list):
            return any(has_number(child) for child in node)
        return isinstance(node, (int, float)) and not isinstance(node, bool)

    numeric = {
        "value",
        "value_a",
        "value_b",
        "delta_pp",
        "delta_a_pp",
        "delta_b_pp",
        "full",
        "minus",
        "v",
        "gap_pp",
    }

    def walk(node: object, name: str) -> None:
        if isinstance(node, dict):
            owners = {str(node.get(k, "")) for k in ("source", "source_a", "source_b")}
            tokens = {t for owner in owners for t in re.split(r"[:+]", owner)}
            values = node.get("values")
            if isinstance(values, dict):
                tokens |= set(values) & set(withheld)
            carries = any(isinstance(node.get(k), (int, float)) for k in numeric) or isinstance(values, dict)
            if carries and tokens & set(withheld):
                raise PublishError(f"{name} 含有不公開來源的數值")
            for key, child in node.items():
                if key in metadata:
                    continue
                if set(re.split(r"[:+|]", key)) & set(withheld) and has_number(child):
                    raise PublishError(f"{name} 含有不公開來源 {key} 的數值")
                walk(child, name)
        elif isinstance(node, list):
            for child in node:
                walk(child, name)

    for name, document in documents.items():
        walk(document, name)
