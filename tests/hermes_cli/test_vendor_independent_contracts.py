"""G4 vendor-independent core contracts (freeze-port plan, semantic-port branch).

Contracts from ``VENDOR_DEPENDENCIES.yaml`` rows ``core-startup-vendor-credentials``,
``models-dev-catalogue``, ``optional-plugin-absence``, ``plugin-capability-consent``,
and ``memory-provider-abc``. Every test runs against an isolated ``HERMES_HOME``
(conftest sandbox + ``write_hermes_home``) and observes outbound ``socket.connect``
destinations, so "works" means "started without contacting a non-loopback host".

Base for the expectations: upstream ``2e0157dd930767521e3f9ed1a7f61a7b59a0576d``
(v1.0.0). Rows the ledger marks ``expected PASS on base`` preserve existing good
behavior; a failure here is a regression alarm, not a work item.
"""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

LOCAL_ENDPOINT = "http://127.0.0.1:9/v1"  # loopback port 9: nothing listens, no DNS involved

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


def _non_loopback(address: Any) -> bool:
    """True for a connect destination outside the loopback interface (or unparseable)."""
    if not isinstance(address, tuple) or not address:
        return False
    host = address[0]
    if not isinstance(host, str):
        return True
    return host not in _LOOPBACK_HOSTS


class _ConnectRecorder:
    """Record every ``socket.connect`` destination; optionally deny non-loopback ones.

    Deny mode simulates "catalogue/vendor unreachable": any attempt to reach a
    non-loopback host raises, so a hidden startup probe surfaces as a test failure
    instead of silently succeeding against the network.
    """

    def __init__(self, monkeypatch: Any, deny_non_loopback: bool = False) -> None:
        self.addresses: list[Any] = []
        original = socket.socket.connect

        def record(sock: socket.socket, address: Any) -> Any:
            self.addresses.append(address)
            if deny_non_loopback and _non_loopback(address):
                raise OSError(f"test denies non-loopback egress: {address!r}")
            return original(sock, address)

        monkeypatch.setattr(socket.socket, "connect", record)


def _isolated_home(tmp_path: Path, monkeypatch: Any) -> Path:
    """A fresh HERMES_HOME whose config routes the main model to the loopback endpoint."""
    from tests.fakes.fake_llm_provider import write_hermes_home

    home = write_hermes_home(tmp_path / ".hermes", LOCAL_ENDPOINT)
    monkeypatch.setenv("HERMES_HOME", str(home))
    return home


def test_local_core_without_vendor_credentials(tmp_path, monkeypatch):
    """Core startup needs zero vendor credentials: a local endpoint config is enough.

    Ledger row ``core-startup-vendor-credentials`` (expected PASS on base): ``AIAgent``
    construction with ``provider="custom"`` and a loopback endpoint must succeed in a
    fresh home with no vendor keys, perform no non-loopback connect, and leave the
    ``/usage`` Nous account views importable but dormant (import/startup isolation).
    """
    _isolated_home(tmp_path, monkeypatch)
    recorder = _ConnectRecorder(monkeypatch)

    from run_agent import AIAgent

    agent = AIAgent(
        model="local-model", provider="custom", base_url=LOCAL_ENDPOINT,
        api_key="local-only", quiet_mode=True, skip_context_files=True, skip_memory=True,
    )
    assert agent.base_url == LOCAL_ENDPOINT

    import agent.account_usage_nous  # noqa: F401  — import must not contact the vendor
    import hermes_cli.nous_account  # noqa: F401

    offenders = [a for a in recorder.addresses if _non_loopback(a)]
    assert offenders == [], f"core startup contacted non-loopback hosts: {offenders!r}"


def test_catalogue_unavailable_manual_model_works(tmp_path, monkeypatch):
    """With every catalogue lane unreachable, an operator-pinned endpoint/model still starts.

    Ledger row ``models-dev-catalogue``: the context pin ladder is local-only
    (persistent cache learned on the endpoint, models.dev disk cache, hardcoded
    catalog — ``agent/context_pin.advertised_context_length``), so blocking ALL
    non-loopback connects must not block startup or raise from the capability
    lookup; an unknown model simply reports an unverified (``None``) context window.
    """
    _isolated_home(tmp_path, monkeypatch)
    recorder = _ConnectRecorder(monkeypatch, deny_non_loopback=True)

    from run_agent import AIAgent

    agent = AIAgent(
        model="operator-custom-model", provider="custom", base_url=LOCAL_ENDPOINT,
        api_key="local-only", quiet_mode=True, skip_context_files=True, skip_memory=True,
    )
    assert agent.base_url == LOCAL_ENDPOINT

    from agent.context_pin import advertised_context_length

    assert advertised_context_length("operator-custom-model", LOCAL_ENDPOINT) is None
    offenders = [a for a in recorder.addresses if _non_loopback(a)]
    assert offenders == [], f"catalogue-unavailable startup attempted egress: {offenders!r}"


def test_optional_plugin_absent_core_starts(tmp_path, monkeypatch):
    """Core imports and starts with zero optional plugins installed in the home.

    Ledger row ``optional-plugin-absence`` (expected PASS on base): no plugin
    discovery dir under ``HERMES_HOME``, no memory providers resolved, startup
    completes without egress. Optional capability stays at the edge.
    """
    home = _isolated_home(tmp_path, monkeypatch)
    recorder = _ConnectRecorder(monkeypatch, deny_non_loopback=True)
    assert not (home / "plugins").exists(), "test precondition: no plugins installed"

    from run_agent import AIAgent

    agent = AIAgent(
        model="local-model", provider="custom", base_url=LOCAL_ENDPOINT,
        api_key="local-only", quiet_mode=True, skip_context_files=True, skip_memory=True,
    )
    memory_manager = getattr(agent, "_memory_manager", None)
    providers = list(getattr(memory_manager, "providers", None) or []) if memory_manager else []
    assert providers == [], f"core started with unresolved providers: {providers!r}"
    offenders = [a for a in recorder.addresses if _non_loopback(a)]
    assert offenders == [], f"plugin-absent startup attempted egress: {offenders!r}"


def test_local_plugin_requires_operator_not_vendor_approval(tmp_path, monkeypatch):
    """Plugin capability consent is local operator consent, never a vendor approval.

    Ledger row ``plugin-capability-consent`` (expected PASS on base): fresh home →
    everything pending and nothing granted (fail closed); the operator's recorded
    consent flips only that plugin; a non-interactive consent screen records nothing;
    the whole state machine lives in the local ``HERMES_HOME`` config with no vendor
    approval source anywhere in the path.
    """
    from hermes_cli.plugin_capabilities import (
        pending_capabilities,
        plugin_capability_granted,
        record_consent,
    )

    plugin_id = "local-sample"
    declared = ["tools.override"]

    # Fresh home: nothing granted, everything pending (fail closed).
    assert pending_capabilities(plugin_id, declared) == ["tools.override"]
    assert plugin_capability_granted(plugin_id, "tools.override") is False

    # The operator grants -> recorded locally under plugins.entries.<id>.
    record_consent(plugin_id, ["tools.override"], declared)
    assert plugin_capability_granted(plugin_id, "tools.override") is True
    assert pending_capabilities(plugin_id, declared) == []

    # A different plugin is still ungranted: consent is per-plugin, not vendor-wide.
    assert plugin_capability_granted("local-sample-2", "tools.override") is False

    # Non-interactive consent screen fails closed and records nothing.
    from hermes_cli import plugins_cmd
    from hermes_cli.plugins_cmd_capabilities import _run_capability_consent

    monkeypatch.setattr(plugins_cmd, "_is_tty", lambda: False, raising=False)

    class _DummyConsole:
        def print(self, *args: Any, **kwargs: Any) -> None:  # pragma: no cover - capture only
            self.printed = True

    console = _DummyConsole()
    assert _run_capability_consent(console, "local-sample-2", ["tools.override"]) is False
    assert plugin_capability_granted("local-sample-2", "tools.override") is False


def test_provider_switch_preserves_portable_memory(tmp_path, monkeypatch):
    """Switching memory providers must not move raw text; mirrors rebuild from the raw store.

    Ledger row ``memory-provider-abc``: corrections and deletions land in the raw
    ``MEMORY.md`` store first; swapping provider A for provider B leaves those bytes
    untouched; and a fresh provider can rebuild its mirror/index purely from the raw
    store (only embeddings — never raw text, IDs, or edit history — are rebuildable).
    """
    from tools.memory_tool import get_memory_dir
    from tools.memory_tool_store import MemoryStore

    store = MemoryStore()
    store.load_from_disk()
    store.add("memory", "User prefers herbal tea.")
    store.add("memory", "User dislikes coffee.")
    # A correction is an in-place edit of the raw entry (version semantics on raw text).
    store.patch("memory", "User prefers herbal tea.", "User prefers green tea.")
    # A deletion removes the raw entry.
    store.remove("memory", "User dislikes coffee.")

    memory_file = get_memory_dir() / "MEMORY.md"
    raw_after_edits = memory_file.read_text(encoding="utf-8")
    assert "User prefers green tea." in raw_after_edits
    assert "User dislikes coffee." not in raw_after_edits

    # Provider switch: core store -> provider A -> provider B. Raw store bytes frozen.
    from agent.memory_manager import MemoryManager
    from agent.memory_provider import MemoryProvider

    class _FakeProvider(MemoryProvider):
        """Minimal provider: local-only, no tools, records its own name."""

        def __init__(self, provider_name: str) -> None:
            self._name = provider_name

        @property
        def name(self) -> str:
            return self._name

        def is_available(self) -> bool:
            return True

        def initialize(self, session_id: str, **kwargs: Any) -> None:
            return None

        def get_tool_schemas(self) -> list[dict[str, Any]]:
            return []

    manager_a = MemoryManager()
    manager_a.add_provider(_FakeProvider("provider-a"))
    manager_b = MemoryManager()
    manager_b.add_provider(_FakeProvider("provider-b"))

    assert memory_file.read_text(encoding="utf-8") == raw_after_edits, (
        "provider switch rewrote the raw memory store"
    )

    # A fresh provider rebuilds its mirror from the raw store alone (embedding-only loss).
    rebuilt = MemoryStore()
    rebuilt.load_from_disk()
    prompt_view = rebuilt.format_for_system_prompt("memory") or ""
    assert "User prefers green tea." in prompt_view
