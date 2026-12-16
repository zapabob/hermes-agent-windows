from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from hermes_cli.web_routers import security as web_server
from hermes_cli import web_server_profiles, web_server_app
from hermes_cli.web_server import app


def test_security_routes_are_registered() -> None:
    routes = {
        (method, route.path)
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }
    assert ("GET", "/api/security/status") in routes
    assert ("POST", "/api/security/posture") in routes
    assert ("POST", "/api/security/scan") in routes
    assert ("POST", "/api/security/update") in routes
    assert ("DELETE", "/api/security/quarantine/{item_id}") in routes


def test_all_security_routes_accept_profile_and_remain_authenticated() -> None:
    from hermes_cli.dashboard_auth.public_paths import PUBLIC_API_PATHS

    security_routes = [
        route
        for route in app.routes
        if isinstance(route, APIRoute) and route.path.startswith("/api/security/")
    ]

    assert security_routes
    assert all(
        "profile" in {parameter.name for parameter in route.dependant.query_params}
        for route in security_routes
    )
    assert not any(path.startswith("/api/security/") for path in PUBLIC_API_PATHS)


def test_security_status_rejects_unauthenticated_http_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app.state, "auth_required", False, raising=False)
    monkeypatch.setattr(app.state, "bound_host", None, raising=False)
    monkeypatch.setattr(
        web_server,
        "_security_service",
        lambda **kwargs: pytest.fail("unauthenticated request reached Security Center"),
    )

    response = TestClient(app).get("/api/security/status")

    assert response.status_code == 401


def test_backend_startup_resumes_only_its_own_watch(monkeypatch, tmp_path):
    from hermes_cli.security import cli
    from hermes_constants import get_hermes_home

    home = get_hermes_home()
    resumed = []
    monkeypatch.setattr(cli, "resume_watch_if_enabled", resumed.append)
    web_server_app._resume_security_watch_on_startup()
    assert resumed == []
    (home / "security").mkdir(exist_ok=True)
    (home / "security" / "watch-state.json").write_text('{"enabled":true}')
    web_server_app._resume_security_watch_on_startup()
    assert resumed == [home]


def test_scan_with_quarantine_requires_explicit_confirmation() -> None:
    body = web_server.SecurityScanRequest(scope="quick", quarantine=True, confirmed=False)
    with pytest.raises(web_server.HTTPException) as caught:
        asyncio.run(web_server.security_scan(body))
    assert caught.value.status_code == 409


def test_feed_update_requires_explicit_confirmation() -> None:
    body = web_server.SecurityMutationRequest(confirmed=False)
    with pytest.raises(web_server.HTTPException) as caught:
        asyncio.run(web_server.security_update(body))
    assert caught.value.status_code == 409


def test_watch_mutation_requires_explicit_confirmation() -> None:
    body = web_server.SecurityWatchRequest(action="disable", confirmed=False)
    with pytest.raises(web_server.HTTPException) as caught:
        asyncio.run(web_server.security_watch(body))
    assert caught.value.status_code == 409


def test_security_status_uses_requested_profile(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    requested_home = tmp_path / "profiles" / "research"
    requested_home.mkdir(parents=True)
    observed: list[Path] = []

    monkeypatch.setattr(web_server_profiles, "_resolve_profile_dir", lambda name: requested_home)

    class FakeService:
        def __init__(self, read_only: bool = False) -> None:
            from hermes_constants import get_hermes_home

            assert read_only is True
            observed.append(get_hermes_home())

        def status(self) -> dict[str, object]:
            return {"profile_home": str(observed[-1])}

    monkeypatch.setitem(__import__("sys").modules, "hermes_cli.security.service", SimpleNamespace(SecurityService=FakeService))

    result = asyncio.run(web_server.security_status(profile="research"))

    assert observed == [requested_home]
    assert result == {"profile_home": str(requested_home)}


def test_security_posture_is_profile_scoped_and_read_only(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from hermes_cli.security import posture

    requested_home = tmp_path / "profiles" / "research"
    requested_home.mkdir(parents=True)
    observed: list[tuple[Path, bool]] = []
    host_collections: list[tuple[dict[str, object], int | None]] = []
    monkeypatch.setattr(web_server_profiles, "_resolve_profile_dir", lambda _name: requested_home)
    monkeypatch.setattr(web_server, "load_config", lambda: {"approvals": {"mode": "smart"}})
    monkeypatch.setattr(web_server, "get_running_pid", lambda: 4242)
    monkeypatch.setattr(
        posture,
        "collect_host_evidence",
        lambda config, *, expected_api_pid=None: host_collections.append((config, expected_api_pid)) or {},
    )

    class FakeService:
        def __init__(self, read_only: bool = False) -> None:
            from hermes_constants import get_hermes_home

            observed.append((get_hermes_home(), read_only))

        def status(self) -> dict[str, object]:
            return {"watch": {}, "engines": {}}

    monkeypatch.setitem(__import__("sys").modules, "hermes_cli.security.service", SimpleNamespace(SecurityService=FakeService))
    def _run_posture_audit(**kwargs):
        kwargs["host_collector"](kwargs["config"])
        return {
            "config": kwargs["config"],
            "include_supply_chain": kwargs["include_supply_chain"],
            "status": kwargs["security_status"],
        }

    monkeypatch.setattr(posture, "run_posture_audit", _run_posture_audit)

    result = asyncio.run(
        web_server.security_posture(
            web_server.SecurityPostureRequest(include_supply_chain=False),
            profile="research",
        )
    )

    assert observed == [(requested_home, True)]
    assert host_collections == [({"approvals": {"mode": "smart"}}, 4242)]
    assert result == {
        "config": {"approvals": {"mode": "smart"}},
        "include_supply_chain": False,
        "status": {"watch": {}, "engines": {}},
    }


def test_security_gets_do_not_materialize_named_profile_state(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    requested_home = tmp_path / "profiles" / "research"
    requested_home.mkdir(parents=True)
    monkeypatch.setattr(web_server_profiles, "_resolve_profile_dir", lambda name: requested_home)

    status = asyncio.run(web_server.security_status(profile="research"))
    quarantine = asyncio.run(web_server.security_quarantine_list(profile="research"))

    assert status["summary"]["files_scanned"] == 0
    assert quarantine == {"items": []}
    assert not (requested_home / "security").exists()


def test_security_status_does_not_create_vault_for_existing_profile_state(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from hermes_cli.security.store import SecurityStore

    requested_home = tmp_path / "profiles" / "research"
    requested_home.mkdir(parents=True)
    root = requested_home / "security"
    SecurityStore(root)
    monkeypatch.setattr(web_server_profiles, "_resolve_profile_dir", lambda _name: requested_home)

    status = asyncio.run(web_server.security_status(profile="research"))

    assert status["summary"]["files_scanned"] == 0
    assert not (root / "quarantine").exists()
    assert not (root / "vault-key.dpapi").exists()


def test_security_status_rejects_invalid_profile_before_service_creation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = False

    def _unexpected_service(*, read_only: bool = False):
        nonlocal created
        created = True
        raise AssertionError("service must not be created")

    monkeypatch.setattr(web_server, "_security_service", _unexpected_service)

    with pytest.raises(web_server.HTTPException) as caught:
        asyncio.run(web_server.security_status(profile="../escape"))

    assert caught.value.status_code == 400
    assert created is False


def test_security_quarantine_delete_uses_requested_profile(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    requested_home = tmp_path / "profiles" / "research"
    requested_home.mkdir(parents=True)
    observed: list[tuple[Path, str]] = []

    monkeypatch.setattr(web_server_profiles, "_resolve_profile_dir", lambda name: requested_home)

    class FakeVault:
        def delete(self, item_id: str) -> None:
            from hermes_constants import get_hermes_home

            observed.append((get_hermes_home(), item_id))

    class FakeService:
        vault = FakeVault()

        def __init__(self, read_only: bool = False) -> None:
            assert read_only is False

    monkeypatch.setitem(__import__("sys").modules, "hermes_cli.security.service", SimpleNamespace(SecurityService=FakeService))

    result = asyncio.run(
        web_server.security_quarantine_delete("item-7", confirmed=True, profile="research")
    )

    assert observed == [(requested_home, "item-7")]
    assert result == {"ok": True, "id": "item-7", "deleted": True}


def test_quarantine_reads_authenticated_http(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from hermes_cli import web_server as dashboard
    from hermes_cli.security.store import SecurityStore

    profile = tmp_path / "profiles" / "fixture"
    store = SecurityStore(profile / "security")
    with store.connection() as db:
        db.executemany(
            "INSERT INTO quarantine_items (id, blob_name, original_path, original_filename, "
            "sha256, size, verdict, findings_json, created_at) VALUES (?, ?, ?, ?, ?, 0, 'UNKNOWN', '[]', ?)",
            [(str(i), f"dummy-{i}", f"dummy-{i}.txt", f"dummy-{i}.txt", "0" * 64,
              f"2026-01-{i:02d}T00:00:00Z") for i in range(1, 31)],
        )
    monkeypatch.setattr(web_server_profiles, "_resolve_profile_dir", lambda name: profile if name == "fixture" else None)
    monkeypatch.setattr(app.state, "bound_host", None, raising=False)
    monkeypatch.setattr(dashboard, "_SESSION_TOKEN", "fixture-only")
    client = TestClient(app)
    base = "/api/security/quarantine"
    params = {"profile": "fixture"}
    for path in (base, base + "/1"):
        assert client.get(path, params=params).status_code == 401
    client.headers.update({"Authorization": "Bearer fixture-only"})
    listing = client.get(base, params=params)
    assert listing.status_code == 200
    assert {row["id"] for row in listing.json()["items"]} == {str(i) for i in range(1, 31)}
    detail = client.get(base + "/1", params=params)
    assert detail.status_code == 200
    assert detail.json()["original_filename"] == "dummy-1.txt"
    assert detail.json()["findings"] == []
    assert detail.json()["blob_present"] is False
    assert client.get(base + "/missing", params=params).status_code == 404
    assert len(store.status_rows("quarantine_items", 200)) == 30
    first = client.get(base, params={**params, "offset": 0, "limit": 20}).json()
    last = client.get(base, params={**params, "offset": 20, "limit": 20}).json()
    assert first["has_more"] and not last["has_more"]
    assert [row["id"] for row in first["items"] + last["items"]] == [str(i) for i in range(30, 0, -1)]
    assert client.get(base, params={**params, "limit": 201}).status_code == 422
