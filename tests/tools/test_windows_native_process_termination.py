"""Real-effect contract for the Windows-native process ownership unit (G5 compose).

Frozen-source contract (`downstream/platform/windows/process.py` at
zapabob/hermes-agent-windows ``e03553f9``): a legitimate stop kills a whole
process tree through the official kill, with native child flags built without
assuming the constants exist, and a non-positive PID refuses to signal.

The upstream v1.0.0 base composes that behavior natively:

- ``ProcessRegistry._terminate_host_pid`` revalidates the kernel start time
  before touching a host PID (a recycled number is refused outright) and on
  Windows terminates with ``taskkill /T /F`` (``os.kill`` as the fallback);
- ``agent.deadline.kill_process_tree`` keeps the same refuse-when-non-positive
  delegate contract;
- ``hermes_cli._subprocess_compat`` owns the Windows creation-flag bundles and
  deliberately retired DETACHED_PROCESS (the per-descendant console-flash
  footgun, regressions #54220/#56747).

These tests assert effects on this machine: a real spawned child actually
stops, a mismatched start time leaves it untouched, and the flag bundles never
reintroduce the retired DETACHED_PROCESS bit.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from agent.deadline import kill_process_tree
from hermes_cli._subprocess_compat import (
    windows_detach_flags,
    windows_hide_flags,
)
from terminal_backends.process_registry import ProcessRegistry
from tests.waiting import wait_until

_DETACHED_PROCESS = 0x00000008
_CREATE_NO_WINDOW = 0x08000000
_CREATE_NEW_PROCESS_GROUP = 0x00000200


def _spawn_sleeper() -> subprocess.Popen:
    """Spawn a real, harmless child that sleeps until it is signalled."""
    return subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _terminate_and_confirm_exit(pid: int) -> None:
    """Signal the tree through the registry and require the process to die."""
    start = ProcessRegistry._safe_host_start_time(pid)
    assert start is not None, "a live child must expose its kernel start time"
    ProcessRegistry._terminate_host_pid(pid, expected_start=start)
    assert wait_until(lambda: ProcessRegistry._is_host_pid_alive(pid) is False,
                      timeout=10.0, what="terminated child to die"), (
        "the registry must actually stop a host PID it owns")


def test_terminate_host_pid_stops_a_real_child(monkeypatch):
    """A spawned child is genuinely stopped, not merely reported killed."""
    monkeypatch.setattr(ProcessRegistry, "_daemon_term_grace_seconds",
                        staticmethod(lambda: 0.0))
    proc = _spawn_sleeper()
    try:
        assert wait_until(lambda: ProcessRegistry._is_host_pid_alive(proc.pid),
                          timeout=5.0, what="spawned child to come up")
        _terminate_and_confirm_exit(proc.pid)
        assert proc.poll() is not None, "the OS-level child must have exited"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_terminate_host_pid_refuses_a_recycled_start_time(monkeypatch):
    """A mismatched start time refuses to signal: the PID may name a stranger."""
    monkeypatch.setattr(ProcessRegistry, "_daemon_term_grace_seconds",
                        staticmethod(lambda: 0.0))
    proc = _spawn_sleeper()
    try:
        assert wait_until(lambda: ProcessRegistry._is_host_pid_alive(proc.pid),
                          timeout=5.0, what="spawned child to come up")
        ProcessRegistry._terminate_host_pid(proc.pid, expected_start=1.0)
        assert proc.poll() is None, "a refused kill must leave the child running"
        # The child stays legitimately stoppable once the real start time is used.
        _terminate_and_confirm_exit(proc.pid)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_kill_process_tree_refuses_non_positive_pids():
    """The official kill keeps the frozen delegate's non-positive refusal."""
    assert kill_process_tree(0) is False
    assert kill_process_tree(-1) is False


@pytest.mark.skipif(sys.platform != "win32",
                    reason="the creation-flag bundles exist only on Windows")
def test_windows_flag_bundles_never_reintroduce_detached_process():
    """Hide/detach flags keep the retired DETACHED_PROCESS bit out (see module docstring)."""
    hide = windows_hide_flags()
    assert hide & _DETACHED_PROCESS == 0
    assert hide & _CREATE_NO_WINDOW == _CREATE_NO_WINDOW
    detach = windows_detach_flags()
    assert detach & _DETACHED_PROCESS == 0
    assert detach & _CREATE_NO_WINDOW == _CREATE_NO_WINDOW
    assert detach & _CREATE_NEW_PROCESS_GROUP == _CREATE_NEW_PROCESS_GROUP


@pytest.mark.skipif(sys.platform == "win32",
                    reason="the flag helpers return 0 off Windows by design")
def test_flag_helpers_are_zero_off_windows():
    assert windows_hide_flags() == 0
    assert windows_detach_flags() == 0
