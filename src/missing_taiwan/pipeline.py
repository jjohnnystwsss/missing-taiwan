"""從封存快照到完整輸出。全程離線；結果只由輸入決定，不含時鐘。"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import socket
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

import pandas as pd

from . import __version__
from .analysis import (
    Coverage,
    Effects,
    ModelReport,
    audit,
    build_hybrid,
    compare_targets,
    fit_growth_model,
    hybrid_decomposition,
    influence,
    leave_one_out,
    rank_changes,
    top_n_changes,
)
from .analysis.coverage import merge, not_run
from .analysis.crosscheck import flagged_values, target_differences
from .analysis.effects import COMPARISON_COLUMNS, DECOMPOSITION_COLUMNS, hybrid_name
from .analysis.ranking import RANK_COLUMNS
from .contracts import (
    Config,
    InvariantError,
    MissingTaiwanError,
    Observations,
    SnapshotError,
    UsageError,
)
from .ingest import not_applicable_reasons, source_error_observations, to_observations
from .ingest._files import sha256_file
from .snapshots import Snapshot, load_source, write_json

PACKAGE = Path(__file__).resolve().parent
PROFILES = ("full", "pwt-only")
RANK_METRICS = ("gdp_usd", "gdp_pc_usd")
HYBRID_BASE, HYBRID_DONORS = "wdi", ("dgbas", "weo")


# --- 分析 -------------------------------------------------------------------


@dataclass
class Results:
    observations: Observations
    coverage: Coverage
    effects: Effects
    influence: pd.DataFrame
    comparison: pd.DataFrame
    decomposition: pd.DataFrame
    ranks: pd.DataFrame
    regression: ModelReport | None
    audit: dict[str, object]


def analyse(
    panel: Observations,
    config: Config,
    *,
    failed: dict[str, str] | None = None,
    absent: dict[str, str] | None = None,
) -> Results:
    """failed：讀取失敗的來源與原因。absent：本次沒有納入的來源與原因。"""
    failed, absent = failed or {}, absent or {}
    design = config.design
    ready = [s for s in config.sources if s in panel.sources and s not in failed]
    skipped: list[dict[str, str]] = []

    def unavailable(source: str) -> str:
        return f"{config.sources[source].title}：{failed.get(source) or absent.get(source) or '沒有資料'}"

    def skip(analysis: str, source: str, reason: str) -> None:
        skipped.append({"analysis": analysis, "source": source, "reason": reason})

    parts: list[Effects] = []
    for source in config.sources:
        if config.sources[source].only_economies is not None:
            skip("equal_growth", source, "此來源只有部分經濟體，不能單獨組成樣本")
            continue
        if source not in ready:
            skip("equal_growth", source, unavailable(source))
            continue
        own = panel.only(source)
        parts.append(leave_one_out(own, design, "equal"))
        if "population_weighted" in config.secondary:
            parts.append(leave_one_out(own, design, "population"))

    hybrids = []
    if "hybrid_growth" in config.secondary:
        for donor in HYBRID_DONORS:
            name = hybrid_name(HYBRID_BASE, donor)
            lacking = [s for s in (HYBRID_BASE, donor) if s not in ready]
            if lacking:
                skip("hybrid_growth", name, "；".join(unavailable(s) for s in lacking))
                continue
            mixed = build_hybrid(panel.only(HYBRID_BASE), panel.only(donor), design)
            parts.append(leave_one_out(mixed, design, "equal"))
            hybrids.append(name)
    if not parts:
        raise InvariantError("沒有任何來源可以執行主實驗")
    effects = Effects.concat(parts)

    primary, replication = config.primary.source, config.replication.source
    if primary in ready and replication in ready:
        comparison = compare_targets(effects, design, primary, replication)
    else:
        comparison = pd.DataFrame(columns=COMPARISON_COLUMNS)
        skip("comparison", f"{primary}+{replication}", "兩個來源沒有都可用")
    if len(hybrids) == 2:
        decomposition = hybrid_decomposition(effects, design, *hybrids)
    else:
        decomposition = pd.DataFrame(columns=DECOMPOSITION_COLUMNS)

    ranks, top5 = pd.DataFrame(columns=RANK_COLUMNS), []
    if "nominal_rank" in config.secondary:
        if "weo" in ready:
            tables = [rank_changes(panel.only("weo"), design, metric) for metric in RANK_METRICS]
            ranks = pd.concat(tables, ignore_index=True)
            top5 = top_n_changes(ranks, design)
        else:
            skip("nominal_rank", "weo", unavailable("weo"))

    regression = None
    if "pwt_ols" in config.secondary:
        if "pwt11" in ready:
            regression = fit_growth_model(panel.only("pwt11"), design)
        else:
            skip("pwt_ols", "pwt11", unavailable("pwt11"))

    coverage = merge(
        [
            audit(panel.only(s), design, not_applicable_reasons(config))
            if s in panel.sources
            else not_run(s, design, absent.get(s, "沒有資料"))
            for s in config.sources
        ]
    )
    gaps = effects.frame[effects.frame["quality"] == "insufficient_panel"]
    usable = Observations.concat([panel.only(s) for s in ready])
    report = {
        "contains_synthetic": config.synthetic,
        "target": design.target,
        "target_source_differences": target_differences(usable, design),
        "flagged_values": flagged_values(usable, design),
        "missing": [
            {k: row[k] for k in ("source", "metric", "economy", "missing_years", "cell_status", "reason")}
            for row in coverage.frame.to_dict("records")
            if row["cell_status"] not in ("observed", "derived", "not_applicable", "not_run")
        ],
        "coverage_rates": _records(coverage.rates()),
        "coverage_by_source": _records(coverage.rates(by_metric=False)),
        "insufficient_years": [
            {k: row[k] for k in ("analysis", "source", "year", "excluded_reason")}
            for row in gaps.to_dict("records")
        ],
        "skipped": skipped,
        "top5": top5,
    }
    return Results(
        observations=panel,
        coverage=coverage,
        effects=effects,
        influence=influence(effects, design),
        comparison=comparison,
        decomposition=decomposition,
        ranks=ranks,
        regression=regression,
        audit=report,
    )


def _records(frame: pd.DataFrame) -> list[dict[str, object]]:
    return [
        {k: (None if pd.isna(v) else (v.item() if hasattr(v, "item") else v)) for k, v in row.items()}
        for row in frame.to_dict("records")
    ]


# --- 寫檔 -------------------------------------------------------------------


def write_tables(results: Results, folder: Path) -> None:
    results.observations.frame.to_parquet(folder / "observations.parquet", index=False)
    tables = {
        "coverage.csv": results.coverage.frame,
        "effects.csv": results.effects.frame,
        "influence.csv": results.influence,
        "comparison.csv": results.comparison,
        "hybrid_decomposition.csv": results.decomposition,
        "ranks.csv": results.ranks,
    }
    for name, frame in tables.items():
        frame.to_csv(folder / name, index=False, lineterminator="\n")
    regression = results.regression.model_dump() if results.regression else {"status": "not_run"}
    write_json(folder / "regression.json", regression)
    write_json(folder / "audit.json", results.audit)


def finish_manifest(folder: Path, manifest: dict) -> None:
    """最後才寫 manifest，內含其他每個輸出檔的雜湊。"""
    manifest["outputs"] = [
        {"file": p.name, "sha256": sha256_file(p), "bytes": p.stat().st_size}
        for p in sorted(folder.iterdir())
        if p.name != "manifest.json"
    ]
    write_json(folder / "manifest.json", manifest)


def replace_directory(staged: Path, target: Path, marker: str = "manifest.json") -> None:
    """整個資料夾一次換上。目標若不是本工具的輸出就拒絕，不清掉別人的檔案。"""
    if target.exists():
        if not target.is_dir():
            raise UsageError(f"{target} 不是資料夾")
        if any(target.iterdir()) and not (target / marker).exists():
            raise UsageError(f"{target} 不是空的，也不是先前的輸出，請換一個位置")
    target.parent.mkdir(parents=True, exist_ok=True)
    fresh = Path(tempfile.mkdtemp(prefix=f".{target.name}-", dir=target.parent)) / "new"
    old = fresh.with_name("old")
    try:
        shutil.copytree(staged, fresh)
        if target.exists():
            target.rename(old)
        fresh.rename(target)
    finally:
        shutil.rmtree(fresh.parent, ignore_errors=True)


# --- 執行紀錄 ---------------------------------------------------------------


def _digest(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def code_hash() -> str:
    files = sorted(p for p in PACKAGE.rglob("*") if p.suffix in {".py", ".j2", ".css", ".js"})
    return _digest(*(f"{p.relative_to(PACKAGE).as_posix()}:{sha256_file(p)}" for p in files))


def lock_hash() -> str:
    """倉庫裡用 uv.lock；裝成套件時改用實際安裝的相依版本。"""
    lock = PACKAGE.parents[1] / "uv.lock"
    if lock.exists():
        return sha256_file(lock)
    names = ("duckdb", "numpy", "openpyxl", "pandas", "pyarrow", "pydantic")
    return _digest(*(f"{name}=={metadata.version(name)}" for name in names))


def _git() -> dict[str, object]:
    def ask(*args: str) -> str | None:
        try:
            done = subprocess.run(
                ["git", *args], cwd=PACKAGE, capture_output=True, text=True, timeout=10, check=True
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout.strip()

    commit = ask("rev-parse", "HEAD")
    changes = ask("status", "--porcelain")
    return {"git_commit": commit, "git_dirty": None if changes is None else bool(changes)}


@contextmanager
def no_network() -> Iterator[None]:
    """離線模式：任何連線嘗試都直接失敗。"""

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise SnapshotError("離線模式不允許連線")

    original = socket.socket.connect
    socket.socket.connect = refuse
    try:
        yield
    finally:
        socket.socket.connect = original


@dataclass
class RunOutcome:
    run_id: str
    folder: Path
    results: Results
    manifest: dict = field(repr=False)


def _load(
    snapshot: Snapshot, config: Config, sources: list[str], degraded: bool
) -> tuple[Observations, dict[str, dict], dict[str, str]]:
    parts, info, failed = [], {}, {}
    for source in sources:
        try:
            if not snapshot.is_sealed(source):
                detail = snapshot.source_state(source).get("error") or "尚未驗證"
                raise SnapshotError(f"{source} 尚未封存（{detail}），請先執行 mt validate")
            parsed = load_source(snapshot, source, config)
            parts.append(to_observations(parsed, config, snapshot.snapshot_id))
            info[source] = {
                "state": "ok",
                "release": parsed.release,
                "vintage": parsed.vintage,
                "duplicates_merged": parsed.duplicates_merged,
                "facts": parsed.facts,
            }
        except MissingTaiwanError as error:
            if not degraded or source == config.primary.source:
                raise
            failed[source] = str(error)
            parts.append(source_error_observations(source, config, snapshot.snapshot_id))
            info[source] = {"state": "source_error", "error": str(error)}
    return Observations.concat(parts), info, failed


def run(
    snapshot: Snapshot,
    config: Config,
    out: Path,
    *,
    profile: str = "full",
    degraded: bool = False,
    runs_dir: Path | None = Path("runs"),
) -> RunOutcome:
    """算完、畫完、檢查完才換掉 out。中途失敗時上一次的輸出原封不動。"""
    from .publish.render import render
    from .publish.validate import check_run

    if profile not in PROFILES:
        raise UsageError(f"profile 只能是 {' 或 '.join(PROFILES)}")
    if bool(snapshot.manifest["synthetic"]) != config.synthetic:
        raise SnapshotError("合成資料與正式設定不可混用")
    sources = list(config.sources) if profile == "full" else [config.primary.source]
    absent = {s: f"本次使用 --profile {profile}，沒有執行" for s in config.sources if s not in sources}
    panel, info, failed = _load(snapshot, config, sources, degraded)
    results = analyse(panel, config, failed=failed, absent=absent)

    files = [
        entry
        for key, entry in sorted(snapshot.manifest["files"].items())
        if key.split("/", 1)[0] in sources and key.split("/", 1)[0] not in failed
    ]
    config_hash = _digest(json.dumps(config.model_dump(mode="json"), ensure_ascii=False, sort_keys=True))
    identity = {"config_hash": config_hash, "lock_hash": lock_hash(), "code_hash": code_hash()}
    run_id = _digest(
        snapshot.snapshot_id,
        *(f"{entry['source']}/{entry['file']}:{entry['sha256']}" for entry in files),
        __version__,
        *identity.values(),
        profile,
        *sorted(failed),
    )[:16]
    manifest = {
        "schema_version": 1,
        "run_id": run_id,
        "package_version": __version__,
        "snapshot_id": snapshot.snapshot_id,
        "profile": profile,
        "degraded": bool(failed),
        "contains_synthetic": config.synthetic,
        "files": files,
        "sources": {**info, **{s: {"state": "not_run", "reason": r} for s, r in absent.items()}},
        "config": config.model_dump(mode="json"),
        **identity,
        **_git(),
    }

    with tempfile.TemporaryDirectory(prefix="missing-taiwan-") as workspace:
        staged = Path(workspace) / run_id
        staged.mkdir()
        write_tables(results, staged)
        write_json(staged / "manifest.json", manifest)
        render(staged, "full")
        finish_manifest(staged, manifest)
        check_run(staged)
        if runs_dir is not None:
            archive = runs_dir / run_id
            _require_same_result(archive, manifest)
            replace_directory(staged, archive)
        replace_directory(staged, out)
    return RunOutcome(run_id, out, results, manifest)


def _require_same_result(archive: Path, manifest: dict) -> None:
    """同一個 run_id 代表輸入相同，輸出就必須逐位元組相同。"""
    previous = archive / "manifest.json"
    if not previous.exists():
        return
    before = {o["file"]: o["sha256"] for o in json.loads(previous.read_text("utf-8"))["outputs"]}
    after = {o["file"]: o["sha256"] for o in manifest["outputs"]}
    changed = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    if changed:
        raise InvariantError(f"相同輸入得到不同結果：{', '.join(changed)}（run_id {archive.name}）")


# --- 終端機摘要 -------------------------------------------------------------


def describe(results: Results, config: Config, year: int | None = None) -> str:
    """一年的逐一剔除比較，給終端機讀。"""
    design, source = config.design, config.primary.source
    year = year or config.showcase_years[-1]
    name = {iso3: label.zh for iso3, label in config.labels.items()}
    lines = []
    if config.synthetic:
        lines.append("※ 合成測試資料，所有數字都是編的")
    lines.append(f"{config.sample_label}，{year} 年實質 GDP 成長率，來源 {config.sources[source].title}")
    frame = results.effects.frame
    for analysis, title in (("equal_growth", "等權平均"), ("population_weighted", "人口加權平均")):
        rows = frame[(frame["analysis"] == analysis) & (frame["source"] == source) & (frame["year"] == year)]
        if rows.empty:
            continue
        if rows.iloc[0]["quality"] == "insufficient_panel":
            lines.append(f"\n{title}：無法計算，{rows.iloc[0]['excluded_reason']}")
            continue
        rows = rows.sort_values("delta_pp", key=lambda s: -s.abs())
        lines.append(f"\n{title}：全部 {int(rows.iloc[0]['n_full'])} 個成員 {rows.iloc[0]['full']:.6f}%")
        for row in rows.itertuples():
            mark = "◀" if row.omitted_iso3 == design.target else ""
            lines.append(
                f"  拿掉 {name[row.omitted_iso3]}（{row.omitted_value:+.4f}%）"
                f"→ {row.minus:.6f}%，差 {row.delta_pp:+.6f} 個百分點 {mark}".rstrip()
            )
    table = results.influence
    table = table[(table["analysis"] == "equal_growth") & (table["source"] == source)]
    if len(table):
        own = table[table["iso3"] == design.target].iloc[0]
        lines.append(
            f"\n{design.years.start}–{design.years.end} 年平均絕對差：{name[design.target]} "
            f"{own['mean_abs_delta_pp']:.6f} 個百分點，在 {len(table)} 個經濟體中排第 {own['influence_rank']}"
            f"（有效 {own['valid_years']}／{own['expected_years']} 年）"
        )
    if results.regression and results.regression.full.slope is not None:
        own = next(f for f in results.regression.leave_one_out if f.omitted_iso3 == design.target)
        if own.slope is not None and math.isfinite(own.slope):
            lines.append(
                f"OLS 斜率：全樣本 {results.regression.full.slope:.7f}，"
                f"拿掉{name[design.target]} {own.slope:.7f}，差 {own.slope_delta:+.7f}"
            )
    return "\n".join(lines)
