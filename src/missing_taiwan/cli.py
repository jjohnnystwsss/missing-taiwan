"""命令列。結束碼：0 成功、2 參數錯、3 來源或快照無效、4 研究不變量失敗、5 公開輸出違反白名單。"""

from __future__ import annotations

import functools
import tempfile
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path
from typing import Annotated

import typer

from . import __version__
from .contracts import MissingTaiwanError, SnapshotError, load_config
from .snapshots import DEFAULT_ROOT, fetch, ingest, manual_guide, open_snapshot, validate

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    help="Missing Taiwan：跨國統計加入或移除臺灣的敏感度實驗。",
)

ConfigOption = Annotated[Path, typer.Option("--config", help="實驗設定檔")]
SnapshotOption = Annotated[str, typer.Option("--snapshot", help="快照名稱")]
RootOption = Annotated[Path, typer.Option("--data-root", help="本機快照的根目錄")]
DEFAULT_CONFIG = Path("configs/asia12.yaml")


def _command(function: Callable) -> Callable:
    """把可預期的錯誤變成訊息與結束碼，其他例外照常拋出。"""

    @functools.wraps(function)
    def wrapper(*args: object, **kwargs: object) -> object:
        try:
            return function(*args, **kwargs)
        except MissingTaiwanError as error:
            typer.echo(f"錯誤：{error}", err=True)
            raise typer.Exit(error.exit_code) from error

    return wrapper


@app.command("version")
def version_command() -> None:
    """印出版本。"""
    typer.echo(__version__)


@app.command("demo")
@_command
def demo_command(out: Annotated[Path, typer.Option("--out", help="輸出資料夾")] = Path("build/demo")) -> None:
    """用合成的三地資料跑完整流程。不需要網路、憑證或真實資料。"""
    from .pipeline import describe, no_network, run
    from .synthetic import demo_config, write_demo_files

    config = demo_config()
    with tempfile.TemporaryDirectory(prefix="missing-taiwan-demo-") as workspace, no_network():
        root = Path(workspace)
        snapshot = open_snapshot(root / "raw", "demo", create=True, synthetic=True)
        for source, folder in write_demo_files(root / "input", config).items():
            ingest(snapshot, source, folder, config, if_missing=True, log=lambda _: None)
        problems = validate(snapshot, config, log=lambda _: None)
        if problems:
            raise SnapshotError("；".join(problems.values()))
        outcome = run(snapshot, config, out, runs_dir=None)
    typer.echo(describe(outcome.results, config))
    typer.echo(f"\n報告：{out / 'report.html'}（run_id {outcome.run_id}）")


@app.command("fetch")
@_command
def fetch_command(
    snapshot: SnapshotOption,
    config: ConfigOption = DEFAULT_CONFIG,
    source: Annotated[list[str] | None, typer.Option("--source", help="只抓指定來源，可重複")] = None,
    data_root: RootOption = DEFAULT_ROOT,
) -> None:
    """從官方端點下載缺少的檔案，存成未封存的快照。"""
    settings = load_config(config)
    if unknown := sorted(set(source or []) - set(settings.sources)):
        raise typer.BadParameter(f"未知來源 {', '.join(unknown)}", param_hint="--source")
    target = open_snapshot(data_root, snapshot, create=True)
    failed = fetch(target, settings, sources=source, log=typer.echo)
    if failed:
        typer.echo("\n" + manual_guide(target, settings, failed), err=True)
        raise SnapshotError(f"{len(failed)} 個檔案沒有取得。這是來源錯誤，不代表來源沒有臺灣資料")
    if target.manifest["status"] == "sealed":
        typer.echo("快照已封存，沒有需要下載的檔案。")
    else:
        typer.echo(f"檔案齊全。下一步：uv run mt validate --snapshot {snapshot}")


@app.command("ingest")
@_command
def ingest_command(
    snapshot: SnapshotOption,
    source: Annotated[str, typer.Option("--source", help="來源代號：pwt11、wdi、dgbas、weo")],
    folder: Annotated[Path, typer.Option("--input", help="放人工下載檔案的資料夾")],
    if_missing: Annotated[bool, typer.Option("--if-missing", help="只補缺檔，已有的略過")] = False,
    config: ConfigOption = DEFAULT_CONFIG,
    data_root: RootOption = DEFAULT_ROOT,
) -> None:
    """匯入人工下載的檔案。已封存的檔案不會被換掉。"""
    settings = load_config(config)
    target = open_snapshot(data_root, snapshot, create=True)
    ingest(target, source, folder, settings, if_missing=if_missing, log=typer.echo)


@app.command("validate")
@_command
def validate_command(
    snapshot: SnapshotOption, config: ConfigOption = DEFAULT_CONFIG, data_root: RootOption = DEFAULT_ROOT
) -> None:
    """檢查雜湊、格式、版本與控制列，通過的來源就封存。"""
    settings = load_config(config)
    problems = validate(open_snapshot(data_root, snapshot), settings, log=typer.echo)
    if problems:
        raise SnapshotError(f"未通過：{', '.join(problems)}。其餘來源已封存")
    typer.echo("四個來源都已封存。")


@app.command("run")
@_command
def run_command(
    snapshot: SnapshotOption,
    out: Annotated[Path, typer.Option("--out", help="輸出資料夾")],
    config: ConfigOption = DEFAULT_CONFIG,
    offline: Annotated[bool, typer.Option("--offline", help="阻擋任何連線嘗試")] = False,
    profile: Annotated[str, typer.Option("--profile", help="full 或 pwt-only")] = "full",
    degraded: Annotated[
        bool, typer.Option("--degraded", help="次要來源失敗時標成「無法判斷」並繼續")
    ] = False,
    data_root: RootOption = DEFAULT_ROOT,
    runs_dir: Annotated[Path, typer.Option("--runs-dir", help="依 run_id 保存每次輸出的位置")] = Path("runs"),
) -> None:
    """用封存的快照重算全部表格與報告。"""
    from .pipeline import describe, no_network, run

    settings = load_config(config)
    with no_network() if offline else nullcontext():
        outcome = run(
            open_snapshot(data_root, snapshot),
            settings,
            out,
            profile=profile,
            degraded=degraded,
            runs_dir=runs_dir,
        )
    for year in settings.showcase_years:
        typer.echo(describe(outcome.results, settings, year) + "\n")
    not_done = [s for s, info in outcome.manifest["sources"].items() if info["state"] != "ok"]
    if not_done:
        typer.echo(f"注意：{', '.join(not_done)} 沒有納入，這不是完整的四來源版本。")
    typer.echo(f"報告：{out / 'report.html'}（run_id {outcome.run_id}）")


@app.command("check")
@_command
def check_command(run: Annotated[Path, typer.Option("--run", help="mt run 或 mt export 的輸出")]) -> None:
    """重新驗證一次輸出：雜湊、研究不變量；公開資料夾則檢查白名單。"""
    from .publish.validate import check_run

    for title in check_run(run):
        typer.echo(f"✓ {title}")


@app.command("export")
@_command
def export_command(
    run: Annotated[Path, typer.Option("--run", help="mt run 的輸出")],
    out: Annotated[Path, typer.Option("--out", help="公開輸出資料夾")],
    profile: Annotated[str, typer.Option("--profile", help="目前只有 public")] = "public",
) -> None:
    """只用有明確發布許可的來源重算，並輸出白名單檔案。"""
    from .publish.export import export

    if profile != "public":
        raise typer.BadParameter("目前只支援 public", param_hint="--profile")
    for title in export(run, out):
        typer.echo(f"✓ {title}")
    typer.echo(f"公開版：{out / 'report.html'}")


def main() -> None:
    app()
