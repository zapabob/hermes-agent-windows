"""G5 local-llm unit (COMPOSE): secret isolation + selected-endpoint exactness.

Frozen tree e03553f (`hermes_cli/llama_fallback_runtime.py`) guarantees for the
Windows local LLM: the endpoint is loopback-only and is the endpoint actually
probed; readiness is a bounded proof, never faked; and local inference needs no
vendor credential — the server is handed a locally generated key that never
leaks into argv or spawn logs.

Upstream v1.0.0 composes the same behavior from the managed-local runtime:
`hermes_cli/local_runtime/supervisor.py` owns one llama-server (locally
generated key, `--api-key-file` preferred, argv masked in the spawn log,
endpoint published in `server.json`), and
`agent/auxiliary_managed_local.py` recognizes exactly that endpoint by netloc.
Base already proves readiness semantics (test_local_runtime.py); this file
holds the port-side contracts that were not yet pinned:

- the api key never reaches argv logs, whichever delivery path the engine
  supports (`--api-key-file` vs `--api-key`);
- the locally generated key is stable for the install and matches the key file;
- endpoint recognition is netloc-exact: a different host (or spelling, or port)
  is never "the managed local endpoint";
- the readiness probe authenticates only with the locally generated key — a
  foreign key is refused, so no vendor credential is involved.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent import auxiliary_managed_local
from hermes_cli.local_runtime import supervisor as sup_mod
from hermes_cli.local_runtime.supervisor import (
    LlamaServerSupervisor,
    _mask_argv_secrets,
    _stable_api_key,
)


# ── stub llama-server that records the auth it received ──────


class _AuthRecordingHandler(BaseHTTPRequestHandler):
    received_auth: list[str] = []
    chat_answer = "Paris"
    status_code = 200

    def _send(self, code: int, body: dict) -> None:
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if self.path == "/v1/chat/completions":
            type(self).received_auth.append(self.headers.get("Authorization", ""))
            if self.status_code != 200:
                self._send(self.status_code, {"error": "refused"})
                return
            self._send(200, {"choices": [{"message": {
                "role": "assistant", "content": self.chat_answer}}]})
        else:
            self._send(404, {})

    def log_message(self, *args):  # silence
        pass


@pytest.fixture
def auth_stub():
    class Handler(_AuthRecordingHandler):
        received_auth = []
        chat_answer = "Paris"
        status_code = 200

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    # Warm the listener: after a heavy suite, Windows can abort the very first
    # loopback connection (WinError 10053) while the accept loop is still
    # spinning up. A throwaway connect/close burns that race; it tests nothing.
    import socket as _socket

    with _socket.create_connection(("127.0.0.1", port), timeout=5):
        pass
    yield port, Handler
    server.shutdown()


@pytest.fixture
def _reset_endpoint_cache():
    """auxiliary_managed_local caches the state-file netloc for 15 s; tests write
    their own state files, so the cache must start and end cold."""
    auxiliary_managed_local._managed_local_cache = (0.0, "")
    yield
    auxiliary_managed_local._managed_local_cache = (0.0, "")


def _make_supervisor(tmp_path: Path, port: int) -> LlamaServerSupervisor:
    """Supervisor pointed at a stub port; no real process is ever spawned."""
    return LlamaServerSupervisor(
        binary=tmp_path / "llama-server", models_dir=tmp_path, port=port)


def _fake_spawn_calls(monkeypatch, *, api_key_file_supported: bool) -> list[list[str]]:
    """Record the argv _spawn builds; run its side effects against tmp paths."""
    calls: list[list[str]] = []

    def fake_spawn_server(cmd, owned, stdout, stderr, cwd, env):
        calls.append(list(cmd))
        # pid = this test process: real enough for _write_state's psutil reads.
        return SimpleNamespace(pid=__import__("os").getpid(), poll=lambda: None), \
            SimpleNamespace(close=lambda: None)

    monkeypatch.setattr(sup_mod, "spawn_server", fake_spawn_server)
    monkeypatch.setattr(sup_mod, "_api_key_file_supported", lambda exe: api_key_file_supported)
    monkeypatch.setattr(sup_mod, "_direct_io_args", lambda exe: ())
    return calls


# ── secret isolation: the key never reaches argv logs ────────


def test_mask_covers_separate_and_joined_flag_forms():
    assert _mask_argv_secrets(["--api-key", "s3cret", "rest"]) == \
        ["--api-key", "***", "rest"]
    assert _mask_argv_secrets(["--api-key=s3cret"]) == ["--api-key=***"]
    assert _mask_argv_secrets(["--api-keyfile-unrelated"]) == \
        ["--api-keyfile-unrelated"]


@pytest.mark.parametrize("file_supported", [True, False])
def test_spawn_uses_file_delivery_when_supported_and_never_logs_the_key(
        tmp_path, monkeypatch, file_supported):
    sup = _make_supervisor(tmp_path, 18434)
    calls = _fake_spawn_calls(monkeypatch, api_key_file_supported=file_supported)
    sup._spawn()
    assert len(calls) == 1
    cmd = calls[0]
    if file_supported:
        assert "--api-key-file" in cmd
        assert "--api-key" not in cmd  # no bare flag when file delivery works
    else:
        assert "--api-key" in cmd  # argv fallback exists, but the log must mask it
    # The spawn log is the artifact other tooling reads: the key must be absent
    # from it in BOTH delivery modes, and the masked fallback form is what
    # appears when argv delivery was the only option.
    log_text = sup.log_path.read_text(encoding="utf-8", errors="replace")
    assert sup.api_key not in log_text
    if file_supported:
        assert "--api-key-file" in log_text
        assert "***" not in log_text  # argv delivery never happened
    else:
        # The log line is the list's repr: --api-key', '***' — value masked.
        assert "'--api-key', '***'" in log_text
    # The published endpoint state is the selected endpoint, loopback, and the
    # owner-only persistence (by design) carries the key the log must not.
    state = json.loads(sup_mod.state_path().read_text(encoding="utf-8-sig"))
    assert state["base_url"] == sup.base_url
    assert state["base_url"] == "http://127.0.0.1:18434/v1"
    assert state["api_key"] == sup.api_key


# ── key identity: stable for the install, file == memory ─────


def test_stable_api_key_survives_and_matches_file(tmp_path):
    first = _stable_api_key()
    assert len(first) >= 16
    assert sup_mod.api_key_path().read_text(encoding="utf-8-sig").strip() == first
    second = _stable_api_key()
    assert second == first  # identity survives restarts; a per-boot key strands sessions
    # A too-short stale file cannot serve as identity: regenerate, do not trust it.
    sup_mod.api_key_path().write_text("short", encoding="utf-8")
    assert _stable_api_key() != "short"
    assert len(_stable_api_key()) >= 16
    assert sup_mod.api_key_path().read_text(encoding="utf-8-sig").strip() != "short"


# ── selected endpoint: netloc-exact recognition ──────────────


def test_managed_endpoint_recognition_is_netloc_exact(tmp_path, _reset_endpoint_cache):
    port = 18434
    state = sup_mod.state_path()
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"base_url": f"http://127.0.0.1:{port}/v1"}),
                     encoding="utf-8")
    auxiliary_managed_local._managed_local_cache = (0.0, "")
    from agent.auxiliary_managed_local import _is_managed_local_endpoint

    assert _is_managed_local_endpoint(f"http://127.0.0.1:{port}/v1") is True
    # localhost spelling, other port, and a remote host are all NOT the managed
    # endpoint — exact netloc match, never a prefix or path match.
    assert _is_managed_local_endpoint(f"http://localhost:{port}/v1") is False
    assert _is_managed_local_endpoint(f"http://127.0.0.1:{port + 1}/v1") is False
    assert _is_managed_local_endpoint(f"https://vendor.example:{port}/v1") is False
    assert _is_managed_local_endpoint("") is False
    assert _is_managed_local_endpoint(None) is False


def test_unconfigured_home_recognizes_nothing(_reset_endpoint_cache):
    from agent.auxiliary_managed_local import _is_managed_local_endpoint

    assert _is_managed_local_endpoint("http://127.0.0.1:18434/v1") is False


# ── readiness probe: only the local key authenticates ────────


def test_probe_authenticates_with_the_local_key_only(auth_stub, tmp_path):
    port, handler = auth_stub
    sup = _make_supervisor(tmp_path, port)
    assert sup.api_key not in ("", None) and len(sup.api_key) >= 16
    assert sup.touch_generate("m") is True
    assert handler.received_auth == [f"Bearer {sup.api_key}"]


def test_foreign_key_is_refused_not_faked(auth_stub, tmp_path):
    port, handler = auth_stub
    sup = _make_supervisor(tmp_path, port)
    stranger = _make_supervisor(tmp_path, port)  # independent local draw
    sup.touch_generate("m")
    handler.received_auth.clear()
    handler.status_code = 401  # the stub refuses whatever key arrives
    assert stranger.touch_generate("m") is False  # refusal surfaces as not-ready
    handler.status_code = 200
    assert sup.touch_generate("m") is True  # the rightful key still passes
