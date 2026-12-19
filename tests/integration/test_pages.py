from __future__ import annotations

import re
import subprocess

import pytest
from typer.testing import CliRunner

import pages
from conftest import REPO
from missing_taiwan.cli import app
from missing_taiwan.publish.validate import PUBLIC_FILES


def git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


@pytest.fixture(scope="module")
def public(tmp_path_factory):
    root = tmp_path_factory.mktemp("pages")
    for args in (["demo", "--out", "demo"], ["export", "--run", "demo", "--out", "public"]):
        args = [str(root / a) if a in ("demo", "public") and i else a for i, a in enumerate(args)]
        result = CliRunner().invoke(app, args)
        assert result.exit_code == 0, result.output
    return root / "public"


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "tester")
    git(tmp_path, "config", "user.email", "tester@example.invalid")
    (tmp_path / "a.txt").write_text("a")
    git(tmp_path, "add", "a.txt")
    git(tmp_path, "commit", "-q", "-m", "first")
    return tmp_path


def test_every_link_works_under_the_subpath(public):
    assert pages.check_links(public) >= len(PUBLIC_FILES) + 1


def test_broken_links_are_reported(public, tmp_path):
    import shutil

    shutil.copytree(public, tmp_path / "site")
    page = tmp_path / "site" / "index.html"
    page.write_text(page.read_text(encoding="utf-8") + '<a href="/elsewhere.csv">x</a>', encoding="utf-8")
    with pytest.raises(SystemExit, match=r"/elsewhere\.csv"):
        pages.check_links(tmp_path / "site")


def test_branch_holds_only_the_public_files(public, repo):
    first = pages.write_branch(public, repo, "gh-pages", allow_synthetic=True)
    names = set(git(repo, "ls-tree", "--name-only", "gh-pages").splitlines())
    assert names == PUBLIC_FILES | {".nojekyll"}
    assert git(repo, "show", "gh-pages:effects.csv") == (public / "effects.csv").read_text("utf-8").strip()
    # 工作目錄、目前分支與 index 都沒有被動到。
    assert git(repo, "branch", "--show-current") == "main"
    assert git(repo, "status", "--porcelain") == ""
    assert pages.write_branch(public, repo, "gh-pages", allow_synthetic=True) == first  # 沒變就不加 commit


def test_synthetic_pages_are_refused(public, repo):
    with pytest.raises(SystemExit, match="合成資料"):
        pages.write_branch(public, repo, "gh-pages")


@pytest.mark.parametrize("name", ["README.md", "README.zh-TW.md"])
def test_readme_links_point_to_existing_files(name):
    text = (REPO / name).read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)#]+)\)", text):
        if not target.startswith("http"):
            assert (REPO / target).exists(), target


def test_both_readmes_show_the_same_numbers():
    pattern = re.compile(r"[+−-]?\d+\.\d{3}%?")
    english, chinese = (
        pattern.findall((REPO / name).read_text(encoding="utf-8"))
        for name in ("README.md", "README.zh-TW.md")
    )
    assert sorted(english) == sorted(chinese)
