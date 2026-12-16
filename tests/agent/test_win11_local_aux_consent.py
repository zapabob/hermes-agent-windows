"""Local main selection must not authorize auxiliary vendor discovery."""
import socket
from unittest.mock import Mock

import pytest

from agent import auxiliary_client as aux


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args, **kwargs):
        pytest.fail("network forbidden")

    monkeypatch.setattr(socket, "getaddrinfo", deny)
    for method in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, method, deny)
    monkeypatch.setattr(aux, "_read_main_provider", lambda: "custom")
    monkeypatch.setattr(aux, "_read_main_model", lambda: "text-only")
    monkeypatch.setattr(aux, "_read_main_base_url", lambda: "http://localhost:8080/v1")
    monkeypatch.setattr(aux, "_resolve_task_provider_model", lambda task, provider, *a: (provider, None, None, None, None))
    monkeypatch.setattr(aux, "_vision_main_provider_client", lambda *a: (None, None))
    monkeypatch.setattr(aux, "_resolve_strict_vision_backend", deny)
    monkeypatch.setattr(aux, "_get_provider_chain", deny)


@pytest.mark.parametrize("runtime", [None, {"provider": "custom:lab", "base_url": "http://[::1]:9000/v1"},
                                     {"provider": "ollama", "base_url": "http://127.0.0.1:11434/v1"},
                                     {"provider": "auto", "base_url": "http://localhost:8080/v1"}])
def test_local_vision_unavailable_stops(runtime):
    assert aux.resolve_vision_provider_client("auto", main_runtime=runtime) == (None, None, None)


def test_explicit_vision_backend_kept(monkeypatch):
    backend = Mock(return_value=(Mock(), "chosen"))
    monkeypatch.setattr(aux, "_resolve_strict_vision_backend", backend)
    assert aux.resolve_vision_provider_client("openrouter")[0] == "openrouter"
    backend.assert_called_once_with("openrouter", None)


@pytest.mark.parametrize("provider", ["custom", "auto"])
def test_local_text_unavailable_stops(monkeypatch, provider):
    runtime = {"provider": provider, "model": "local", "base_url": "http://localhost:8080/v1"}
    monkeypatch.setattr(aux, "_try_main_provider_route", lambda *a: None)
    for name in ("_try_main_fallback_chain", "_try_configured_fallback_chain"):
        monkeypatch.setattr(aux, name, lambda *a, **kw: (None, None, ""))
    assert aux._resolve_auto_route(runtime, "compression") == (None, None, "")
    assert aux._try_payment_fallback("auto", "compression", main_runtime=runtime) == (None, None, "")


def test_named_endpoint_uses_provider_map(monkeypatch):
    from hermes_cli import runtime_provider

    monkeypatch.setattr(aux, "_read_main_base_url", lambda: "")
    monkeypatch.setattr(runtime_provider, "_get_named_custom_provider", lambda name, **kw: {"base_url": "http://localhost:8000"})
    assert aux.resolve_vision_provider_client("auto", main_runtime={"provider": "lab"}) == (None, None, None)


def test_configured_text_fallback_kept(monkeypatch):
    client = Mock()
    monkeypatch.setattr(aux, "_try_main_provider_route", lambda *a: None)
    monkeypatch.setattr(aux, "_try_configured_fallback_chain", lambda *a, **kw: (client, "chosen", "openrouter"))
    assert aux._resolve_auto_route({"provider": "custom"}, "compression")[:2] == (client, "chosen")


def test_cloud_session_ignores_stale_local_main(monkeypatch):
    from hermes_cli import runtime_provider

    monkeypatch.setattr(runtime_provider, "load_config", lambda: {})
    backend = Mock(return_value=(Mock(), "cloud-vision"))
    monkeypatch.setattr(aux, "_resolve_strict_vision_backend", backend)
    route = aux.resolve_vision_provider_client("auto", main_runtime={"provider": "anthropic"})
    assert route[0] == "openrouter"
    backend.assert_called_once_with("openrouter")


@pytest.mark.parametrize("name", ["strata", "custom:strata"])
def test_local_named_session_ignores_stale_cloud_main(monkeypatch, name):
    from hermes_cli import runtime_provider

    config = {"providers": {"strata": {"base_url": "http://127.0.0.1:8080/v1"}}}
    monkeypatch.setattr(runtime_provider, "load_config", lambda: config)
    monkeypatch.setattr(aux, "_read_main_base_url", lambda: "https://cloud.invalid/v1")
    assert aux.resolve_vision_provider_client("auto", main_runtime={"provider": name}) == (None, None, None)


@pytest.mark.parametrize("available", [True, False])
def test_local_vision_only_uses_declared_fallback(monkeypatch, available):
    entry = {"provider": "deepinfra", "model": "approved"}
    client = Mock() if available else None
    resolve = Mock(return_value=(client, "approved"))
    monkeypatch.setattr(aux, "_get_auxiliary_task_config", lambda task: {"fallback_chain": [entry]} if task == "vision" else {})
    monkeypatch.setattr(aux, "_resolve_fallback_entry", resolve)
    expected = ("deepinfra", client, "approved") if available else (None, None, None)
    assert aux.resolve_vision_provider_client("auto") == expected
    resolve.assert_called_once_with(entry)
