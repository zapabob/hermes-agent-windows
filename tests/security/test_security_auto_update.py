from __future__ import annotations

import time
import subprocess
from datetime import datetime, timedelta, timezone, UTC
from pathlib import Path
from unittest.mock import patch

import pytest

from hermes_cli.security.store import SecurityStore
from hermes_cli.security.updates import (
    DEFAULT_AUTO_UPDATE_INTERVAL_HOURS,
    is_auto_update_due,
    last_ok_update_time,
    maybe_auto_update,
    maybe_auto_update_all_profiles,
    sync_bundled_yara_rules,
)


def _store(tmp_path: Path) -> SecurityStore:
    return SecurityStore(tmp_path / "security")


def _config(enabled: bool = True, interval_hours: float = 24) -> dict:
    return {"security": {"malware": {"auto_update_enabled": enabled, "auto_update_interval_hours": interval_hours, "update_timeout": 300}}}


def test_no_ok_feed_is_due(tmp_path: Path) -> None:
    store = _store(tmp_path)
    assert last_ok_update_time(store) is None
    assert is_auto_update_due(store, 24) is True


def test_recent_ok_feed_is_not_due(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.upsert_feed("clamav", "v1", "ok", {})
    assert is_auto_update_due(store, 24) is False


def test_old_ok_feed_is_due(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.upsert_feed("clamav", "v1", "ok", {})
    with store.connection() as con:
        old = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
        con.execute("UPDATE feed_state SET updated_at=? WHERE name='clamav'", (old,))
    assert is_auto_update_due(store, 24) is True


def test_invalid_interval_is_not_due(tmp_path: Path) -> None:
    store = _store(tmp_path)
    assert is_auto_update_due(store, 0) is False
    assert is_auto_update_due(store, -1) is False
    assert is_auto_update_due(store, "bad") is False  # type: ignore[arg-type]


def test_maybe_auto_update_respects_disabled(tmp_path: Path) -> None:
    store = _store(tmp_path)
    result = maybe_auto_update(store, _config(enabled=False))
    assert result == {"ok": True, "skipped": "disabled"}


def test_maybe_auto_update_skips_when_not_due(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.upsert_feed("clamav", "v1", "ok", {})
    result = maybe_auto_update(store, _config())
    assert result == {"ok": True, "skipped": "not-due"}


def test_maybe_auto_update_skips_read_only(tmp_path: Path) -> None:
    store = _store(tmp_path)
    readonly = SecurityStore(store.root, read_only=False)
    # create state first, then open read-only view
    readonly.upsert_feed("clamav", "v1", "error", {})
    ro_view = SecurityStore(store.root, read_only=True)
    result = maybe_auto_update(ro_view, _config(), force=True)
    assert result == {"ok": True, "skipped": "read-only"}


def test_maybe_auto_update_runs_clamav_and_yara_when_due(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with patch("hermes_cli.security.updates.DefinitionUpdater") as updater_cls:
        updater_cls.return_value.update_clamav.return_value = {"ok": True, "state": "ok", "version": "v2"}
        result = maybe_auto_update(store, _config())
    assert result["ok"] is True
    assert result["clamav"]["state"] == "ok"
    assert result["yara"]["ok"] is True
    assert "yara" in store.feed_versions()
    # lock released
    assert not (store.root / "feeds" / "clamav" / ".auto-update.lock").exists()


def test_maybe_auto_update_never_raises_on_engine_failure(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with patch("hermes_cli.security.updates.DefinitionUpdater") as updater_cls:
        updater_cls.return_value.update_clamav.side_effect = RuntimeError("boom")
        result = maybe_auto_update(store, _config())
    assert result["ok"] is False
    assert "boom" in result["error"]


def test_concurrent_auto_update_is_suppressed_by_lock(tmp_path: Path) -> None:
    store = _store(tmp_path)
    lock = store.root / "feeds" / "clamav" / ".auto-update.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("1234", encoding="utf-8")
    result = maybe_auto_update(store, _config(), force=True)
    assert result == {"ok": True, "skipped": "locked"}


def test_stale_lock_is_recovered(tmp_path: Path) -> None:
    store = _store(tmp_path)
    lock = store.root / "feeds" / "clamav" / ".auto-update.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("99999", encoding="utf-8")
    old = time.time() - 7200.0
    import os

    os.utime(lock, (old, old))
    with patch("hermes_cli.security.updates.DefinitionUpdater") as updater_cls:
        updater_cls.return_value.update_clamav.return_value = {"ok": True, "state": "ok"}
        result = maybe_auto_update(store, _config(), force=True)
    assert result["ok"] is True


def test_sync_bundled_yara_rules_records_feed(tmp_path: Path) -> None:
    store = _store(tmp_path)
    result = sync_bundled_yara_rules(store)
    assert result["ok"] is True
    assert store.feed_versions()["yara"] == result["version"]
    assert (store.root / "feeds" / "yara").is_dir()


def test_maybe_auto_update_all_profiles_skips_empty_profiles(tmp_path: Path, monkeypatch) -> None:
    from hermes_cli.security import updates as updates_mod

    homes = {"default": tmp_path / "default", "empty": tmp_path / "profiles" / "empty"}
    homes["default"].mkdir(parents=True)
    (homes["default"] / "security").mkdir(parents=True)
    homes["empty"].mkdir(parents=True)

    monkeypatch.setattr(updates_mod, "maybe_auto_update", lambda store, config=None, force=False: {"ok": True, "skipped": "not-due"})

    from hermes_cli import profiles

    monkeypatch.setattr(profiles, "list_profile_names", lambda: ["default", "empty"])
    monkeypatch.setattr(profiles, "get_profile_dir", lambda name: homes[name])

    results = maybe_auto_update_all_profiles({})
    by_profile = {r["profile"]: r for r in results}
    assert by_profile["default"]["skipped"] == "not-due"
    assert by_profile["empty"]["skipped"] == "no-security-state"


def test_rule_sync_does_not_mask_outdated_antivirus_database(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.upsert_feed("clamav", "previous", "ok", {})
    with store.connection() as con:
        old = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
        con.execute("UPDATE feed_state SET updated_at=? WHERE name='clamav'", (old,))
    assert sync_bundled_yara_rules(store)["ok"]
    assert is_auto_update_due(store, 24)
    store.upsert_feed("clamav", "network", "error", {})
    assert store.status_summary()["last_signature_update"] is None
    assert maybe_auto_update(store, _config()).get("skipped") == "retry-later"


def test_background_check_is_profile_scoped_and_respects_opt_out(tmp_path, monkeypatch):
    from hermes_cli.security import maintenance

    owner = tmp_path / "profile"
    monkeypatch.setenv("HERMES_HOME", str(owner))
    monkeypatch.setattr(maintenance, "load_config", dict)
    assert maintenance.check_definitions() == {"skipped": "not-configured"}
    assert not (owner / "security").exists()
    store = SecurityStore(owner / "security")
    monkeypatch.setattr(maintenance, "load_config", lambda: _config(enabled=False))
    assert maintenance.check_definitions() == {"skipped": "disabled"}
    monkeypatch.setattr(maintenance, "load_config", _config)
    with patch("hermes_cli.security.updates.DefinitionUpdater") as updater:
        updater.return_value.update_clamav.return_value = {"ok": True}
        assert maintenance.check_definitions()["ok"]
        assert updater.call_args.args[0].root == store.root


@pytest.mark.platforms("windows")
def test_scanner_updates_share_cooldown_and_strip_credentials(tmp_path, monkeypatch):
    from hermes_cli.security import windows_tools as tools

    monkeypatch.setattr(tools, "get_default_hermes_root", lambda: tmp_path)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "dummy")
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    monkeypatch.setenv("CUSTOM_PRIVATE_VALUE", "dummy")
    (tmp_path / "tools" / tools.CLAM_DIR).mkdir(parents=True)
    result = subprocess.CompletedProcess([], 0, stdout=tools.CLAM_VERSION.encode())
    with patch.object(tools.importlib.metadata, "version", side_effect=["0.0.1", tools.YARA_VERSION]), \
            patch.object(tools.subprocess, "run", return_value=result) as run:
        assert tools.update_tools(automatic=True)["ok"]
        assert tools.update_tools(automatic=True) == {"skipped": "recent"}
        assert run.call_count == len(tools.COMMANDS) + 1
        for call in run.call_args_list:
            env = call.kwargs["env"]
            assert not {"TELEGRAM_BOT_TOKEN", "OPENAI_API_KEY", "CUSTOM_PRIVATE_VALUE"} & env.keys()
            assert "PATH" in env


@pytest.mark.platforms("windows")
def test_scanner_failure_keeps_definition_updates_running(tmp_path, monkeypatch):
    from hermes_cli.security import maintenance, windows_tools

    config = _config()
    monkeypatch.setattr(maintenance, "get_hermes_home", lambda: tmp_path)
    monkeypatch.setattr(maintenance, "load_config", lambda: config)
    with patch.object(windows_tools, "update_tools", side_effect=OSError("offline")) as install, \
            patch.object(maintenance, "maybe_auto_update", return_value={"ok": True}) as definitions:
        assert maintenance.check_definitions()["ok"]
        install.assert_not_called()
        config["security"]["malware"]["auto_update_tools"] = True
        assert maintenance.check_definitions()["ok"]
        install.assert_called_once_with(automatic=True)
        assert definitions.call_count == 2
