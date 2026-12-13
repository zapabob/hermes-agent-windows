"""Runtime contracts for offline helpers and profile-owned tools."""

import sys

import pytest

from agent import terminal_env_registry
from hermes_cli.llama_fallback_runtime import _server_env
from hermes_cli.security.bounded_process import run_bounded
from terminal_backends.local import _make_run_env, build_subprocess_env
from tools.code_execution_env import _probe_python, _scrub_child_env


@pytest.mark.parametrize("helper", ["interpreter", "scanner"])
def test_offline_helpers_get_runtime_paths_only(monkeypatch, helper):
    monkeypatch.setenv("SAMPLE_SERVICE_SETTING", "parent-only")
    code = (
        "import os,sys;"
        "print(bool(os.getenv('PATH')), 'SAMPLE_SERVICE_SETTING' in os.environ, sys.version_info.major)"
    )
    if helper == "interpreter":
        result = _probe_python(sys.executable, code, text=True)
    else:
        result = run_bounded([sys.executable, "-c", code], timeout=20)
    assert result is not None
    assert result.returncode == 0
    assert result.stdout.strip() == "True False 3"


def test_backend_reserved_names_stay_with_the_provider(monkeypatch):
    monkeypatch.setattr(terminal_env_registry, "plugin_strip_env_keys", lambda: frozenset({"SAMPLE_SETTING"}))
    monkeypatch.setenv("SAMPLE_SETTING", "parent-only")
    extra = {"PROJECT_LABEL": "example"}
    for child in (
        _make_run_env(extra),
        build_subprocess_env(extra=extra),
        _scrub_child_env({**extra, "SAMPLE_SETTING": "parent-only"}, is_passthrough=lambda _: True),
    ):
        assert "SAMPLE_SETTING" not in child
        assert child["PROJECT_LABEL"] == "example"


def test_offline_server_retains_device_choice_without_ambient_settings(monkeypatch):
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0")
    monkeypatch.setenv("SAMPLE_SERVICE_SETTING", "parent-only")
    monkeypatch.setenv("PYTHONPATH", "parent-only")
    env = _server_env()
    assert env["CUDA_VISIBLE_DEVICES"] == "0"
    assert "SAMPLE_SERVICE_SETTING" not in env
    assert "PYTHONPATH" not in env
