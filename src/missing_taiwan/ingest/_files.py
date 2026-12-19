"""開檔前的安全檢查，各來源共用。"""

from __future__ import annotations

import hashlib
import json
import zipfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from ..contracts import SourceParseError


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fingerprint(parts: Iterable[object]) -> str:
    """欄位結構的摘要，用來發現上游悄悄改了格式。"""
    text = json.dumps(list(parts), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def reject_html(path: Path) -> None:
    """錯誤頁常以 HTTP 200 回傳 HTML，開檔前先擋下。"""
    with path.open("rb") as handle:
        head = handle.read(512).lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if head.startswith((b"<!doctype html", b"<html")):
        raise SourceParseError("內容是 HTML 網頁，不是資料檔", file=path.name)


def open_zip(path: Path, max_uncompressed_mb: float) -> zipfile.ZipFile:
    """檢查成員路徑與解壓後大小，通過才回傳。呼叫端負責關檔。"""
    reject_html(path)
    if not zipfile.is_zipfile(path):
        raise SourceParseError("不是有效的 ZIP 檔", file=path.name)
    archive = zipfile.ZipFile(path)
    total = 0
    for info in archive.infolist():
        member = PurePosixPath(info.filename.replace("\\", "/"))
        if member.is_absolute() or ".." in member.parts:
            archive.close()
            raise SourceParseError(f"ZIP 內有不安全的路徑：{info.filename!r}", file=path.name)
        total += info.file_size
    if total > max_uncompressed_mb * 1024 * 1024:
        archive.close()
        raise SourceParseError(f"解壓後 {total} bytes，超過上限 {max_uncompressed_mb} MB", file=path.name)
    return archive
