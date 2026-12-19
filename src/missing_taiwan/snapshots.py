"""不可覆寫的本機快照：抓取、人工匯入、驗證、封存。只有這個模組會連網。"""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx

from .contracts import (
    Config,
    FileSpec,
    MissingTaiwanError,
    ParsedSource,
    SnapshotError,
    SourceParseError,
    UsageError,
)
from .ingest import parse_one, parse_raw, parser_version
from .ingest._files import sha256_file

DEFAULT_ROOT = Path("data/raw")
QUARANTINE = "_quarantine"
STAGING = "_staging"  # 下載中與待檢查的檔案；通過檢查才搬進來源資料夾

Log = Callable[[str], None]


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def write_json(path: Path, payload: object) -> None:
    """先寫暫存再改名，避免留下寫到一半的檔案。"""
    temporary = path.with_name(path.name + ".part")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n", "utf-8"
    )
    temporary.replace(path)


@dataclass
class Snapshot:
    root: Path
    snapshot_id: str
    manifest: dict = field(default_factory=dict)

    @property
    def directory(self) -> Path:
        return self.root / self.snapshot_id

    def path(self, source: str, name: str) -> Path:
        return self.directory / source / name

    def staging(self, source: str) -> Path:
        folder = self.directory / STAGING / source
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def clear_staging(self) -> None:
        shutil.rmtree(self.directory / STAGING, ignore_errors=True)

    def files(self, source: str, config: Config) -> list[Path]:
        return [p for f in config.sources[source].files if (p := self.path(source, f.name)).exists()]

    def entry(self, source: str, name: str) -> dict | None:
        return self.manifest["files"].get(f"{source}/{name}")

    def source_state(self, source: str) -> dict:
        return self.manifest["sources"].setdefault(source, {"state": "draft", "error": None})

    def is_sealed(self, source: str) -> bool:
        return self.manifest["sources"].get(source, {}).get("state") == "sealed"

    def save(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        write_json(self.directory / "manifest.json", self.manifest)

    def record_file(self, source: str, file: FileSpec, config: Config, parsed: ParsedSource, **extra) -> None:
        path = self.path(source, file.name)
        self.manifest["files"][f"{source}/{file.name}"] = {
            "source": source,
            "file": file.name,
            "release": parsed.release,
            "url": file.url,
            "source_updated_at": parsed.updated_at.get(file.name, ""),
            "sha256": sha256_file(path),
            "bytes": path.stat().st_size,
            "license_url": config.sources[source].license.url,
            "parser_version": parser_version(source, config),
            "schema_fingerprint": parsed.fingerprints.get(file.name, ""),
            **extra,
        }
        self.manifest["errors"].pop(f"{source}/{file.name}", None)

    def record_error(self, source: str, name: str, kind: str, message: str, **extra) -> None:
        self.manifest["errors"][f"{source}/{name}"] = {
            "kind": kind,
            "message": message,
            "at_utc": _now(),
            **extra,
        }


def open_snapshot(root: Path, snapshot_id: str, *, create: bool = False, synthetic: bool = False) -> Snapshot:
    if not snapshot_id or not snapshot_id.replace("-", "").replace("_", "").isalnum():
        raise UsageError("snapshot 名稱只能用英數字、- 與 _")
    snapshot = Snapshot(root, snapshot_id)
    path = snapshot.directory / "manifest.json"
    if path.exists():
        try:
            snapshot.manifest = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise SnapshotError(f"快照的 manifest.json 損壞：{error}") from error
        if snapshot.manifest.get("snapshot_id") != snapshot_id:
            raise SnapshotError("manifest.json 的 snapshot_id 與資料夾名稱不同")
        return snapshot
    if not create:
        raise SnapshotError(f"找不到快照 {snapshot_id}，請先執行 mt fetch 或 mt ingest")
    snapshot.manifest = {
        "schema_version": 1,
        "snapshot_id": snapshot_id,
        "status": "draft",
        "synthetic": synthetic,
        "created_at_utc": _now(),
        "files": {},
        "errors": {},
        "sources": {},
    }
    return snapshot


# --- 抓取 -------------------------------------------------------------------


class _Blocked(Exception):
    """伺服器拒絕，這個來源剩下的檔案也不再試。"""

    def __init__(self, kind: str, message: str, **extra) -> None:
        super().__init__(message)
        self.kind, self.extra = kind, extra


def _public_url(url: str) -> str:
    """轉址後的網址可能帶暫時簽章，記錄時去掉查詢字串。"""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def _retry_after(response: httpx.Response) -> float | None:
    raw = response.headers.get("retry-after", "").strip()
    if raw.isdigit():
        return float(raw)
    if raw:
        try:
            return max(0.0, (parsedate_to_datetime(raw) - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError):
            return None
    return None


def _download(
    client: httpx.Client, file: FileSpec, target: Path, config: Config, sleep: Callable[[float], None]
) -> tuple[str, int]:
    """下載到暫存位置。回傳最終網址與嘗試次數。"""
    http = config.http
    limit = http.max_download_mb * 1024 * 1024
    last = ""
    for attempt in range(1, http.max_attempts + 1):
        more = attempt < http.max_attempts
        try:
            with client.stream("GET", file.url) as response:
                code = response.status_code
                if code in (401, 403):
                    raise _Blocked("http_403", f"伺服器回 {code}，請改用人工下載", http_status=code)
                if code == 429:
                    wait = _retry_after(response)
                    allowed = (
                        http.on_429 == "wait" and wait is not None and wait <= http.max_retry_after_seconds
                    )
                    if not (allowed and more):
                        raise _Blocked(
                            "http_429", "伺服器限流，已停止", http_status=429, retry_after_seconds=wait
                        )
                    last = f"HTTP 429，等待 {wait:g} 秒"
                    sleep(wait)
                    continue
                if code >= 500:
                    last = f"HTTP {code}"
                    if more:
                        sleep(2.0**attempt)
                    continue
                if code != 200:
                    raise SourceParseError(f"HTTP {code}", file=file.name)
                size = 0
                with target.open("wb") as handle:
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > limit:
                            raise SourceParseError(f"超過下載上限 {http.max_download_mb} MB", file=file.name)
                        handle.write(chunk)
                if size == 0:
                    raise SourceParseError("回應是空的", file=file.name)
                return _public_url(str(response.url)), attempt
        except httpx.TransportError as error:
            last = f"{type(error).__name__}"
            if more:
                sleep(2.0**attempt)
    raise _Blocked("network", f"嘗試 {http.max_attempts} 次仍失敗：{last}")


def _accept(snapshot: Snapshot, source: str, file: FileSpec, staged: Path, config: Config, **extra) -> None:
    """檢查暫存檔，通過才改成正式檔名。"""
    spec = config.sources[source]
    digest = sha256_file(staged)
    if spec.pinned and file.sha256 and digest != file.sha256:
        raise SourceParseError(
            f"SHA-256 是 {digest}，與登記的 {file.sha256} 不同。原檔已保留；要用新版請另外登記版本",
            file=file.name,
        )
    parsed = parse_one(source, staged, file, config)
    target = snapshot.path(source, file.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise SnapshotError(f"{source}/{file.name} 已存在，快照檔不可覆寫；換版請開新快照")
    staged.replace(target)
    snapshot.record_file(source, file, config, parsed, **extra)


def _quarantine(snapshot: Snapshot, source: str, name: str, staged: Path) -> str | None:
    """把不合格的回應留下來供人檢查，不放進正式資料夾。"""
    if not staged.exists():
        return None
    folder = snapshot.directory / QUARANTINE / source
    folder.mkdir(parents=True, exist_ok=True)
    staged.replace(folder / name)
    return f"{QUARANTINE}/{source}/{name}"


def _reuse_quarantined(snapshot: Snapshot, source: str, file: FileSpec, config: Config) -> bool:
    """解析器或設定修正後，先重新檢查已下載的原檔，省下一次請求。"""
    error = snapshot.manifest["errors"].get(f"{source}/{file.name}", {})
    kept = error.get("quarantined")
    if not kept or not (snapshot.directory / kept).exists():
        return False
    staged = snapshot.staging(source) / file.name
    shutil.copyfile(snapshot.directory / kept, staged)
    origin = error.get("origin") or {"retrieval": "http", "retrieved_at_utc": error["at_utc"]}
    try:
        _accept(snapshot, source, file, staged, config, **origin)
    except SourceParseError:
        staged.unlink(missing_ok=True)
        return False
    (snapshot.directory / kept).unlink()
    return True


def fetch(
    snapshot: Snapshot,
    config: Config,
    *,
    sources: list[str] | None = None,
    client: httpx.Client | None = None,
    sleep: Callable[[float], None] = time.sleep,
    log: Log = print,
) -> list[str]:
    """抓缺少的檔案。回傳失敗的 source/file 清單；一個來源失敗不影響其他來源。"""
    if config.synthetic or snapshot.manifest["synthetic"]:
        raise UsageError("合成資料快照不能抓取正式資料")
    http = config.http
    timeout = httpx.Timeout(http.read_timeout, connect=http.connect_timeout)
    own_client = client is None
    client = client or httpx.Client(timeout=timeout, follow_redirects=True)
    failed: list[str] = []
    first = True
    try:
        for source in sources or list(config.sources):
            if snapshot.is_sealed(source):
                log(f"{source}：已封存，不重新抓取")
                continue
            blocked: _Blocked | None = None
            for file in config.sources[source].files:
                key = f"{source}/{file.name}"
                if snapshot.path(source, file.name).exists() and snapshot.entry(source, file.name):
                    log(f"{key}：已存在，略過")
                    continue
                if _reuse_quarantined(snapshot, source, file, config):
                    log(f"{key}：先前隔離的原檔已通過檢查，不重新下載")
                    snapshot.save()
                    continue
                if blocked:
                    snapshot.record_error(
                        source, file.name, "not_attempted", f"同來源已被拒絕（{blocked.kind}）"
                    )
                    failed.append(key)
                    continue
                if not first:
                    sleep(http.pause_seconds)
                first = False
                staged = snapshot.staging(source) / file.name
                origin: dict[str, object] = {}
                try:
                    final_url, attempts = _download(client, file, staged, config, sleep)
                    origin = {
                        "retrieval": "http",
                        "final_url": final_url,
                        "attempts": attempts,
                        "retrieved_at_utc": _now(),
                    }
                    _accept(snapshot, source, file, staged, config, **origin)
                    log(f"{key}：完成")
                except _Blocked as error:
                    blocked = error
                    staged.unlink(missing_ok=True)
                    snapshot.record_error(source, file.name, error.kind, str(error), **error.extra)
                    failed.append(key)
                    log(f"{key}：{error}")
                except SourceParseError as error:
                    kept = _quarantine(snapshot, source, file.name, staged)
                    snapshot.record_error(
                        source, file.name, "schema", str(error), quarantined=kept, origin=origin
                    )
                    failed.append(key)
                    log(f"{key}：{error}")
                finally:
                    snapshot.save()
    finally:
        snapshot.clear_staging()
        if own_client:
            client.close()
    return failed


def manual_guide(snapshot: Snapshot, config: Config, failed: list[str]) -> str:
    """列出要人工下載的網址、檔名與匯入命令。"""
    lines = ["以下檔案需要人工下載。用瀏覽器打開網址，另存成指定檔名："]
    by_source: dict[str, list[FileSpec]] = {}
    for key in failed:
        source, name = key.split("/", 1)
        file = next(f for f in config.sources[source].files if f.name == name)
        by_source.setdefault(source, []).append(file)
    for source, files in by_source.items():
        lines.append(f"\n[{source}] {config.sources[source].title}，存到 local/{source}/")
        lines += [f"  {file.name}  ←  {file.url}" for file in files]
        lines.append(
            f"  匯入：uv run mt ingest --snapshot {snapshot.snapshot_id} "
            f"--source {source} --input local/{source}/ --if-missing"
        )
    return "\n".join(lines)


# --- 人工匯入 ---------------------------------------------------------------


def ingest(
    snapshot: Snapshot, source: str, folder: Path, config: Config, *, if_missing: bool, log: Log = print
) -> list[str]:
    """從資料夾補進缺檔。已封存或已存在的檔案不會被換掉。"""
    if source not in config.sources:
        raise UsageError(f"未知來源 {source}，可用：{', '.join(config.sources)}")
    files = config.sources[source].files
    missing = [
        f for f in files if not (snapshot.path(source, f.name).exists() and snapshot.entry(source, f.name))
    ]
    if not missing and if_missing:
        log(f"{source}：沒有缺檔，不需要匯入")
        return []
    if snapshot.is_sealed(source) or (not if_missing and len(missing) < len(files)):
        raise SnapshotError(f"{source} 已有檔案，快照不可覆寫。只補缺檔請加 --if-missing；換版請開新快照")
    if not folder.is_dir():
        raise UsageError(f"找不到匯入資料夾 {folder}")

    absent = [f.name for f in missing if not (folder / f.name).is_file()]
    added = []
    errors = []
    for file in missing:
        original = folder / file.name
        if file.name in absent:
            continue
        staged = snapshot.staging(source) / file.name
        shutil.copyfile(original, staged)
        saved_at = datetime.fromtimestamp(original.stat().st_mtime, UTC).replace(microsecond=0).isoformat()
        try:
            _accept(
                snapshot,
                source,
                file,
                staged,
                config,
                retrieval="manual",
                final_url=None,
                retrieved_at_utc=saved_at,
            )
            added.append(file.name)
            log(f"{source}/{file.name}：已匯入")
        except SourceParseError as error:
            staged.unlink(missing_ok=True)
            snapshot.record_error(source, file.name, "schema", str(error))
            errors.append(str(error))
    snapshot.clear_staging()
    snapshot.save()
    if errors:
        raise SnapshotError("匯入失敗：\n  " + "\n  ".join(errors))
    if absent:
        raise SnapshotError(f"{folder} 還缺：{', '.join(absent)}")
    return added


# --- 驗證與封存 -------------------------------------------------------------


def verify_hashes(snapshot: Snapshot, source: str, config: Config) -> None:
    """檔案必須與 manifest 記錄完全一致。"""
    spec = config.sources[source]
    for file in spec.files:
        path, entry = snapshot.path(source, file.name), snapshot.entry(source, file.name)
        if entry is None or not path.exists():
            known = snapshot.manifest["errors"].get(f"{source}/{file.name}")
            why = f"（{known['kind']}：{known['message']}）" if known else ""
            raise SnapshotError(f"{source} 缺檔 {file.name}{why}")
        digest = sha256_file(path)
        if digest != entry["sha256"]:
            raise SnapshotError(f"{source}/{file.name} 內容與記錄的 SHA-256 不同，檔案被改動過")
        if spec.pinned and file.sha256 and digest != file.sha256:
            raise SnapshotError(f"{source}/{file.name} 不是登記的版本")


def load_source(snapshot: Snapshot, source: str, config: Config) -> ParsedSource:
    verify_hashes(snapshot, source, config)
    return parse_raw(source, snapshot.files(source, config), config)


def validate(
    snapshot: Snapshot, config: Config, *, sources: list[str] | None = None, log: Log = print
) -> dict[str, str]:
    """逐一驗證來源，通過就封存。回傳失敗的來源與原因；未通過的來源仍可補檔。"""
    if bool(snapshot.manifest["synthetic"]) != config.synthetic:
        raise SnapshotError("合成資料與正式設定不可混用")
    problems: dict[str, str] = {}
    for source in sources or list(config.sources):
        state = snapshot.source_state(source)
        try:
            parsed = load_source(snapshot, source, config)
        except MissingTaiwanError as error:
            problems[source] = str(error)
            state["error"] = str(error)
            log(f"{source}：未通過。{error}")
            continue
        if state["state"] != "sealed":
            state.update(state="sealed", error=None, sealed_at_utc=_now())
            for file in config.sources[source].files:
                snapshot.path(source, file.name).chmod(0o444)
        state["error"] = None
        state["release"] = parsed.release
        log(f"{source}：通過並封存（{parsed.release}）")
    everything = all(snapshot.is_sealed(s) for s in config.sources)
    snapshot.manifest["status"] = "sealed" if everything and not problems else "draft"
    snapshot.save()
    return problems
