"""Review pane SCM rail: branches / tags / stashes CRUD + fetch/pull (frozen-tree contract).

Mirror of the frozen Windows tree's Electron git-ref-ops contracts: names are
validated with git's own ref grammar (`check-ref-format`) at the boundary, ref
arguments are option-like/whitespace-proof, and stash indexes stay in range.
"""

import os
import subprocess

import pytest

from hermes_cli import web_git
from hermes_cli._subprocess_compat import windows_hide_flags


def git(repo, *args, env=None):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        stdin=subprocess.DEVNULL,
        creationflags=windows_hide_flags(),
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
        env={**os.environ, **(env or {})},
    ).stdout.strip()


def commit(repo, message, date):
    stamp = f"{date}T12:00:00+00:00"
    stamp_env = {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
    (repo / f"{message}.txt").write_text(f"{message}\n", encoding="utf-8")
    git(repo, "add", "-A", env=stamp_env)
    git(repo, "commit", "-q", "-m", message, env=stamp_env)


@pytest.fixture
def scm_repo(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith("GIT_") or key == "EMAIL":
            monkeypatch.delenv(key)
    root = tmp_path.resolve()
    config = root / "global.gitconfig"
    config.write_text(
        "[user]\n name = Scm Test\n email = scm@example.invalid\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "base", "2026-01-01")
    return repo


# ── listings ─────────────────────────────────────────────────────────────────


def test_branch_list_carries_sha_for_ref_pills(scm_repo):
    branches = web_git.branch_list(str(scm_repo))
    trunk = [b for b in branches if b["name"] == "main"]

    assert len(trunk) == 1
    assert trunk[0]["sha"] == git(scm_repo, "rev-parse", "main")
    assert trunk[0]["isDefault"] is True
    assert trunk[0]["checkedOut"] is True
    assert trunk[0]["isRemote"] is False


def test_tag_list_orders_annotated_and_lightweight_tags(scm_repo):
    commit(scm_repo, "second", "2026-06-01")
    second = git(scm_repo, "rev-parse", "HEAD")
    git(scm_repo, "tag", "-a", "ann", "-m", "annotated", second, env={"GIT_COMMITTER_DATE": "2026-06-02T00:00:00+00:00"})
    git(scm_repo, "tag", "lw", "main")

    tags = web_git.tag_list(str(scm_repo))

    assert [t["name"] for t in tags] == ["ann", "lw"]
    # Annotated tags report the peeled commit; lightweight tags the commit itself.
    assert tags[0]["sha"] == second
    assert tags[1]["sha"] == git(scm_repo, "rev-parse", "main")
    for entry in tags:
        assert entry["shortSha"] == entry["sha"][:7]
        assert entry["subject"]


def test_tag_list_non_repo_degrades_to_empty(tmp_path):
    assert web_git.tag_list(str(tmp_path)) == []


def test_stash_list_roundtrip_with_untracked(scm_repo):
    (scm_repo / "tracked.txt").write_text("base\n", encoding="utf-8")
    git(scm_repo, "add", "tracked.txt")
    git(scm_repo, "commit", "-q", "-m", "tracked file")
    (scm_repo / "tracked.txt").write_text("dirty\n", encoding="utf-8")
    (scm_repo / "untracked.txt").write_text("new\n", encoding="utf-8")

    assert web_git.stash_create(str(scm_repo), "wip note", True) == {"ok": True}

    stashes = web_git.stash_list(str(scm_repo))

    assert len(stashes) == 1
    row = stashes[0]
    assert row["index"] == 0
    assert row["id"] == "stash@{0}"
    assert "wip note" in row["message"]
    assert len(row["sha"]) == 40
    assert row["shortSha"] == row["sha"][:7]
    assert row["date"]

    assert web_git.stash_apply(str(scm_repo), 0) == {"ok": True}
    assert (scm_repo / "tracked.txt").read_text(encoding="utf-8") == "dirty\n"
    assert (scm_repo / "untracked.txt").read_text(encoding="utf-8") == "new\n"

    assert web_git.stash_drop(str(scm_repo), 0) == {"ok": True}
    assert web_git.stash_list(str(scm_repo)) == []


def test_stash_list_non_repo_degrades_to_empty(tmp_path):
    assert web_git.stash_list(str(tmp_path)) == []


# ── name validation (git's own grammar) ──────────────────────────────────────


@pytest.mark.parametrize("name", ["", "  "])
def test_branch_create_rejects_empty_name(scm_repo, name):
    with pytest.raises(RuntimeError, match="Branch name is required"):
        web_git.branch_create(str(scm_repo), name, None)


@pytest.mark.parametrize("name", ["-rf", "a b", "foo/../bar"])
def test_branch_create_rejects_invalid_names(scm_repo, name):
    with pytest.raises(RuntimeError, match="Invalid branch name"):
        web_git.branch_create(str(scm_repo), name, None)


def test_branch_create_uses_base_sha(scm_repo):
    base = git(scm_repo, "rev-parse", "main")

    assert web_git.branch_create(str(scm_repo), "topic", base) == {"ok": True}
    assert git(scm_repo, "rev-parse", "topic") == base


@pytest.mark.parametrize("base", ["--force", "a b", "-x"])
def test_branch_create_rejects_option_like_base(scm_repo, base):
    with pytest.raises(RuntimeError, match="Invalid branch base"):
        web_git.branch_create(str(scm_repo), "topic", base)


def test_branch_rename_moves_the_ref(scm_repo):
    web_git.branch_create(str(scm_repo), "topic", None)

    assert web_git.branch_rename(str(scm_repo), "topic", "topic2") == {"ok": True}
    assert "topic" not in {b["name"] for b in web_git.branch_list(str(scm_repo))}
    assert "topic2" in {b["name"] for b in web_git.branch_list(str(scm_repo))}


def test_branch_rename_rejects_invalid_new_name(scm_repo):
    web_git.branch_create(str(scm_repo), "topic", None)

    with pytest.raises(RuntimeError, match="Invalid branch name"):
        web_git.branch_rename(str(scm_repo), "topic", "a b")

    assert "topic" in {b["name"] for b in web_git.branch_list(str(scm_repo))}


@pytest.mark.parametrize("name", ["-x", "a b"])
def test_branch_delete_rejects_option_like_name(scm_repo, name):
    with pytest.raises(RuntimeError, match="Invalid branch"):
        web_git.branch_delete(str(scm_repo), name, False)


def test_branch_delete_d_refuses_unmerged_force_deletes(scm_repo):
    web_git.branch_create(str(scm_repo), "merged", None)
    assert web_git.branch_delete(str(scm_repo), "merged", False) == {"ok": True}

    # A branch with its own extra commit cannot be deleted with `-d`.
    git(scm_repo, "checkout", "-q", "-b", "diverged")
    commit(scm_repo, "orphan", "2026-02-01")
    git(scm_repo, "checkout", "-q", "main")

    with pytest.raises(RuntimeError):
        web_git.branch_delete(str(scm_repo), "diverged", False)

    assert web_git.branch_delete(str(scm_repo), "diverged", True) == {"ok": True}


# ── tag mutations ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", ["", "  "])
def test_tag_create_rejects_empty_name(scm_repo, name):
    with pytest.raises(RuntimeError, match="Tag name is required"):
        web_git.tag_create(str(scm_repo), name, None)


@pytest.mark.parametrize("name", ["a b", "..", "v~1"])
def test_tag_create_rejects_invalid_names(scm_repo, name):
    with pytest.raises(RuntimeError, match="Invalid tag name"):
        web_git.tag_create(str(scm_repo), name, None)


def test_tag_create_accepts_listed_target_sha(scm_repo):
    sha = git(scm_repo, "rev-parse", "main")

    assert web_git.tag_create(str(scm_repo), "v1.0", sha) == {"ok": True}
    assert git(scm_repo, "rev-parse", "v1.0") == sha


@pytest.mark.parametrize("target", ["--foo", "a b"])
def test_tag_create_rejects_option_like_target(scm_repo, target):
    with pytest.raises(RuntimeError, match="Invalid tag target"):
        web_git.tag_create(str(scm_repo), "v1.0", target)


def test_tag_delete_removes_the_tag(scm_repo):
    git(scm_repo, "tag", "v1.0")

    assert web_git.tag_delete(str(scm_repo), "v1.0") == {"ok": True}
    assert web_git.tag_list(str(scm_repo)) == []


def test_tag_delete_unknown_tag_fails(scm_repo):
    with pytest.raises(RuntimeError):
        web_git.tag_delete(str(scm_repo), "missing")


# ── stash index bounds ───────────────────────────────────────────────────────


@pytest.mark.parametrize("index", [-1, 100_001, "x", None])
def test_stash_index_out_of_range_rejected(scm_repo, index):
    with pytest.raises(RuntimeError, match="Invalid stash index"):
        web_git.stash_apply(str(scm_repo), index)

    with pytest.raises(RuntimeError, match="Invalid stash index"):
        web_git.stash_drop(str(scm_repo), index)


def test_stash_apply_missing_index_fails(scm_repo):
    (scm_repo / "t.txt").write_text("a\n", encoding="utf-8")
    git(scm_repo, "add", "t.txt")
    git(scm_repo, "commit", "-q", "-m", "t")
    (scm_repo / "t.txt").write_text("b\n", encoding="utf-8")
    git(scm_repo, "stash", "push")

    assert web_git.stash_drop(str(scm_repo), 0) == {"ok": True}

    with pytest.raises(RuntimeError):
        web_git.stash_apply(str(scm_repo), 0)


# ── fetch / pull ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("remote", ["-x", "a b", "bad/remote"])
def test_fetch_rejects_invalid_remote_names(scm_repo, remote):
    with pytest.raises(RuntimeError, match="Invalid remote name"):
        web_git.git_fetch(str(scm_repo), remote)


def test_fetch_all_then_remote_roundtrip(scm_repo, tmp_path):
    origin = tmp_path / "origin.git"
    subprocess.run(
        ["git", "init", "-q", "--bare", str(origin)], check=True, timeout=10, capture_output=True,
        stdin=subprocess.DEVNULL, creationflags=windows_hide_flags(),
    )
    git(scm_repo, "remote", "add", "origin", str(origin))
    git(scm_repo, "push", "-q", "-u", "origin", "main")

    assert web_git.git_fetch(str(scm_repo), None) == {"ok": True}
    assert web_git.git_fetch(str(scm_repo), "origin") == {"ok": True}
    assert web_git.git_pull(str(scm_repo), False) == {"ok": True}
    assert web_git.git_pull(str(scm_repo), True) == {"ok": True}
