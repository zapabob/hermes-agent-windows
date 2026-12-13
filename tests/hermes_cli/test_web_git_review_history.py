"""Review pane history rail: bounded list + commit-id-guarded diff (frozen-tree contract).

Ported from the frozen Windows tree's reviewHistory contracts: the limit is
NaN/0/negative-tolerant and capped, and the diff only accepts object ids the
history list itself produced — never arbitrary revision expressions.
"""

import os
import subprocess

import pytest

from hermes_cli import web_git
from hermes_cli._subprocess_compat import windows_hide_flags


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        stdin=subprocess.DEVNULL,
        creationflags=windows_hide_flags(),
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    ).stdout.strip()


@pytest.fixture
def history_repo(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith("GIT_") or key == "EMAIL":
            monkeypatch.delenv(key)
    root = tmp_path.resolve()
    config = root / "global.gitconfig"
    config.write_text(
        "[user]\n name = History Test\n email = history@example.invalid\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    for i in range(3):
        (repo / f"file{i}.txt").write_text(f"content {i}\n", encoding="utf-8")
        git(repo, "add", f"file{i}.txt")
        git(repo, "commit", "-q", "-m", f"commit {i}")
    return repo


def test_review_history_is_bounded_and_wellformed(history_repo):
    commits = web_git.review_history(str(history_repo), 2)

    assert len(commits) == 2
    assert [c["subject"] for c in commits] == ["commit 2", "commit 1"]
    for commit in commits:
        assert len(commit["sha"]) == 40
        assert commit["shortSha"]
        assert commit["authoredAt"]
        assert isinstance(commit["parents"], list)


@pytest.mark.parametrize("limit", [None, 0, -5, 10**9])
def test_review_history_limit_falls_back_and_caps(history_repo, limit):
    # Default (50) below the cap, and a larger ask clamps to the cap; a
    # degenerate limit never walks the whole history beyond the bound.
    commits = web_git.review_history(str(history_repo), limit)

    assert 1 <= len(commits) <= web_git._HISTORY_LIMIT_MAX


def test_review_history_non_repo_degrades_to_empty(tmp_path):
    assert web_git.review_history(str(tmp_path)) == []


def test_review_history_diff_accepts_listed_sha(history_repo):
    # The oldest commit in the window (last entry) is the file0 add.
    sha = web_git.review_history(str(history_repo))[-1]["sha"]
    diff = web_git.review_history_diff(str(history_repo), sha)

    assert "file0.txt" in diff


@pytest.mark.parametrize("sha", ["", "main", "HEAD~1", "release;rm", "deadbeef*"])
def test_review_history_diff_rejects_arbitrary_revisions(history_repo, sha):
    # Only object ids returned by the history list may be diffed.
    assert web_git.review_history_diff(str(history_repo), sha) == ""
