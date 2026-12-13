"""Recovery refuses corrupted metadata and never overwrites unrelated config."""
import json
import os

import pytest

from pm.environments import install_state_dir
from hermes_cli.runtime_state import recover_publication, runtime_lock


def test_invalid_journal_cannot_write_outside_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))
    repo = tmp_path / "repo"
    outside = tmp_path / "outside" / "config.yaml"
    outside.parent.mkdir()
    outside.write_text("untouched")
    state = install_state_dir(repo)
    state.mkdir(parents=True)
    journal = state / "publication.json"
    journal.write_text(json.dumps({"config": str(outside), "previous": "eA==", "facts_before": None}))
    with runtime_lock(repo), pytest.raises(RuntimeError, match="outside Hermes state"):
        recover_publication(repo)
    assert outside.read_text() == "untouched"
    assert journal.exists()


def test_unpublished_selection_does_not_replace_the_unchanged_file(tmp_path, monkeypatch):
    """If publication failed before replacing config, recovery needs no write access."""
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    repo = tmp_path / "repo"
    state = install_state_dir(repo)
    state.mkdir(parents=True)
    config = tmp_path / "config.yaml"
    config.write_bytes(b"x")
    journal = state / "publication.json"
    journal.write_text(json.dumps({"config": str(config), "previous": "eA==", "facts_before": None}))
    with runtime_lock(repo), config.open("rb") as original:
        recover_publication(repo)
        assert original.read() == b"x"
        assert os.path.samestat(config.stat(), os.fstat(original.fileno()))
    assert not journal.exists()
