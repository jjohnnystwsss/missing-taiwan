from __future__ import annotations

import json

import httpx
import pytest

from conftest import edit
from missing_taiwan import snapshots, synthetic
from missing_taiwan.contracts import SnapshotError, UsageError
from missing_taiwan.snapshots import fetch, ingest, open_snapshot, validate


def quiet(_message: str) -> None:
    pass


@pytest.fixture
def inputs(tmp_path, demo):
    return synthetic.write_demo_files(tmp_path / "input", demo)


@pytest.fixture
def online(demo):
    """同樣的合成檔案，但設定成「正式」快照，用假的 HTTP 伺服器測抓取。"""
    sources = {
        name: spec.model_copy(
            update={
                "files": tuple(
                    f.model_copy(update={"url": f"https://example.test/{name}/{f.name}"}) for f in spec.files
                )
            }
        )
        for name, spec in demo.sources.items()
    }
    return demo.model_copy(update={"synthetic": False, "sources": sources})


def server(inputs, override=None):
    calls: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if override and (response := override(request, len(calls))) is not None:
            return response
        _, source, name = request.url.path.split("/")
        return httpx.Response(200, content=(inputs[source] / name).read_bytes())

    return httpx.Client(transport=httpx.MockTransport(handle), follow_redirects=True), calls


def test_fetch_validate_and_seal(tmp_path, online, inputs):
    client, calls = server(inputs)
    snapshot = open_snapshot(tmp_path / "raw", "s1", create=True)
    assert fetch(snapshot, online, client=client, sleep=lambda _: None, log=quiet) == []
    assert len(calls) == 12  # 每個檔案一次，沒有多餘請求
    assert snapshot.manifest["status"] == "draft"
    assert validate(snapshot, online, log=quiet) == {}
    again = open_snapshot(tmp_path / "raw", "s1")
    assert again.manifest["status"] == "sealed"
    entry = again.entry("wdi", "SP.POP.TOTL.zip")
    needed = {
        "source", "release", "url", "retrieved_at_utc", "source_updated_at", "sha256",
        "bytes", "license_url", "parser_version", "schema_fingerprint",
    }  # fmt: skip
    assert needed <= set(entry)
    assert not (again.directory / snapshots.STAGING).exists()
    # 封存後不再下載。
    assert fetch(again, online, client=client, sleep=lambda _: None, log=quiet) == []
    assert len(calls) == 12


def test_m10_403_stops_that_source_and_is_not_missing_taiwan(tmp_path, online, inputs):
    client, calls = server(inputs, lambda r, _: httpx.Response(403) if "/weo/" in r.url.path else None)
    snapshot = open_snapshot(tmp_path / "raw", "s1", create=True)
    failed = fetch(snapshot, online, client=client, sleep=lambda _: None, log=quiet)
    assert len(failed) == 5
    assert sum("/weo/" in c for c in calls) == 1  # 被拒絕後不再敲同一個來源
    errors = snapshot.manifest["errors"]
    assert errors["weo/NGDP_RPCH.json"]["kind"] == "http_403"
    assert errors["weo/LP.json"]["kind"] == "not_attempted"
    guide = snapshots.manual_guide(snapshot, online, failed)
    assert "https://example.test/weo/NGDP_RPCH.json" in guide
    assert "mt ingest --snapshot s1 --source weo" in guide
    problems = validate(snapshot, online, log=quiet)
    assert set(problems) == {"weo"}
    assert "http_403" in problems["weo"]
    assert snapshot.is_sealed("pwt11")
    # 其餘來源已封存，之後仍可用人工檔案補齊。
    ingest(snapshot, "weo", inputs["weo"], online, if_missing=True, log=quiet)
    assert validate(snapshot, online, log=quiet) == {}
    assert snapshot.manifest["status"] == "sealed"


def test_m10_html_with_status_200_is_quarantined(tmp_path, online, inputs):
    page = "<!DOCTYPE html><html><body>Just a moment...</body></html>"
    client, _ = server(
        inputs, lambda r, _: httpx.Response(200, text=page) if r.url.path.endswith("CD.zip") else None
    )
    snapshot = open_snapshot(tmp_path / "raw", "s1", create=True)
    failed = fetch(snapshot, online, client=client, sleep=lambda _: None, log=quiet)
    assert failed == ["wdi/NY.GDP.MKTP.CD.zip", "wdi/NY.GDP.PCAP.CD.zip"]
    assert not snapshot.path("wdi", "NY.GDP.MKTP.CD.zip").exists()
    error = snapshot.manifest["errors"]["wdi/NY.GDP.MKTP.CD.zip"]
    assert "HTML" in error["message"]
    assert (snapshot.directory / error["quarantined"]).read_text() == page


@pytest.mark.parametrize(("mode", "expected_calls"), [("stop", 1), ("wait", 2)])
def test_429_respects_retry_after(tmp_path, online, inputs, mode, expected_calls):
    config = online.model_copy(update={"http": online.http.model_copy(update={"on_429": mode})})
    waits: list[float] = []

    def limited(request, _count):
        if "/pwt11/" in request.url.path and not waits and not limited.done:
            limited.done = mode == "wait"
            return httpx.Response(429, headers={"Retry-After": "7"})
        return None

    limited.done = False
    client, calls = server(inputs, limited)
    snapshot = open_snapshot(tmp_path / "raw", "s1", create=True)
    failed = fetch(snapshot, config, sources=["pwt11"], client=client, sleep=waits.append, log=quiet)
    assert len(calls) == expected_calls
    if mode == "stop":
        assert failed == ["pwt11/pwt110.xlsx"]
        assert snapshot.manifest["errors"]["pwt11/pwt110.xlsx"]["retry_after_seconds"] == 7
        assert waits == []
    else:
        assert failed == []
        assert waits == [7.0]


def test_server_errors_back_off_three_times_at_most(tmp_path, online, inputs):
    waits: list[float] = []
    client, calls = server(inputs, lambda _r, _c: httpx.Response(503))
    snapshot = open_snapshot(tmp_path / "raw", "s1", create=True)
    failed = fetch(snapshot, online, sources=["dgbas"], client=client, sleep=waits.append, log=quiet)
    assert failed == ["dgbas/na8101a1a.xml"]
    assert len(calls) == 3
    assert waits == [2.0, 4.0]


def test_redirect_signature_is_not_recorded(tmp_path, online, inputs):
    def redirect(request, _count):
        if request.url.host == "example.test":
            return httpx.Response(
                302, headers={"location": f"https://files.test{request.url.path}?X-Amz-Signature=abc"}
            )
        return None

    client, _ = server(inputs, redirect)
    snapshot = open_snapshot(tmp_path / "raw", "s1", create=True)
    assert fetch(snapshot, online, sources=["pwt11"], client=client, sleep=lambda _: None, log=quiet) == []
    assert snapshot.entry("pwt11", "pwt110.xlsx")["final_url"] == "https://files.test/pwt11/pwt110.xlsx"


def test_pinned_version_mismatch_keeps_the_original(tmp_path, online, inputs):
    spec = online.sources["pwt11"]
    files = (spec.files[0].model_copy(update={"sha256": "0" * 64}),)
    config = edit(online, "pwt11", pinned=True, files=files)
    client, _ = server(inputs)
    snapshot = open_snapshot(tmp_path / "raw", "s1", create=True)
    assert fetch(snapshot, config, sources=["pwt11"], client=client, sleep=lambda _: None, log=quiet)
    error = snapshot.manifest["errors"]["pwt11/pwt110.xlsx"]
    assert "SHA-256" in error["message"]
    assert (snapshot.directory / error["quarantined"]).exists()
    # 登記新版雜湊後，直接重用已下載的原檔，不再發請求。
    retrieved = error["origin"]["retrieved_at_utc"]
    digest = snapshots.sha256_file(snapshot.directory / error["quarantined"])
    files = (spec.files[0].model_copy(update={"sha256": digest}),)
    client, calls = server(inputs)
    config = edit(online, "pwt11", pinned=True, files=files)
    assert fetch(snapshot, config, sources=["pwt11"], client=client, sleep=lambda _: None, log=quiet) == []
    assert calls == []
    assert snapshot.entry("pwt11", "pwt110.xlsx")["retrieved_at_utc"] == retrieved


def test_ingest_only_fills_gaps(tmp_path, demo, inputs):
    snapshot = open_snapshot(tmp_path / "raw", "s1", create=True, synthetic=True)
    (inputs["weo"] / "LP.json").rename(tmp_path / "LP.json")
    with pytest.raises(SnapshotError, match=r"還缺：LP\.json"):
        ingest(snapshot, "weo", inputs["weo"], demo, if_missing=True, log=quiet)
    before = snapshot.entry("weo", "NGDPD.json")["sha256"]
    with pytest.raises(SnapshotError, match="不可覆寫"):
        ingest(snapshot, "weo", inputs["weo"], demo, if_missing=False, log=quiet)
    (tmp_path / "LP.json").rename(inputs["weo"] / "LP.json")
    (inputs["weo"] / "NGDPD.json").write_text("{}", encoding="utf-8")  # 已有的檔案不會被換掉
    assert ingest(snapshot, "weo", inputs["weo"], demo, if_missing=True, log=quiet) == ["LP.json"]
    assert snapshot.entry("weo", "NGDPD.json")["sha256"] == before
    assert snapshot.entry("weo", "LP.json")["retrieval"] == "manual"
    # 沒有缺檔時，輸入資料夾不存在也算成功。
    assert ingest(snapshot, "weo", tmp_path / "nowhere", demo, if_missing=True, log=quiet) == []


def test_ingest_rejects_broken_files(tmp_path, demo, inputs):
    (inputs["dgbas"] / "na8101a1a.xml").write_text("<html>blocked</html>", encoding="utf-8")
    snapshot = open_snapshot(tmp_path / "raw", "s1", create=True, synthetic=True)
    with pytest.raises(SnapshotError, match="HTML"):
        ingest(snapshot, "dgbas", inputs["dgbas"], demo, if_missing=True, log=quiet)
    assert not snapshot.path("dgbas", "na8101a1a.xml").exists()


@pytest.mark.parametrize("name", ["../x", "a/b", "", ".hidden"])
def test_snapshot_names_cannot_escape_the_folder(tmp_path, name):
    with pytest.raises(UsageError):
        open_snapshot(tmp_path, name, create=True)


def test_zip_bombs_and_traversal_are_refused(tmp_path, demo):
    import zipfile

    from missing_taiwan.contracts import SourceParseError
    from missing_taiwan.ingest._files import open_zip

    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("../../evil.csv", "x")
    with pytest.raises(SourceParseError, match="不安全的路徑"):
        open_zip(bad, 1)
    with zipfile.ZipFile(bad, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("big.csv", b"0" * 3_000_000)
    with pytest.raises(SourceParseError, match="超過上限"):
        open_zip(bad, 1)


def test_manifest_has_no_local_paths(tmp_path, demo, inputs):
    snapshot = open_snapshot(tmp_path / "raw", "s1", create=True, synthetic=True)
    for source, folder in inputs.items():
        ingest(snapshot, source, folder, demo, if_missing=True, log=quiet)
    validate(snapshot, demo, log=quiet)
    assert str(tmp_path) not in json.dumps(snapshot.manifest)
