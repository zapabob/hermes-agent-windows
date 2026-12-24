"""Profile-scoped, authenticated operations for the workstation Security Center."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import Any, Callable, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from gateway.status import get_running_pid
from hermes_cli.config import load_config
from hermes_cli.web_server_profiles import _config_profile_scope

router = APIRouter()


class SecurityScanRequest(BaseModel):
    path: Optional[str] = None
    scope: Literal["custom", "quick", "full"] = "custom"
    quarantine: bool = True
    confirmed: bool = False


class SecurityPostureRequest(BaseModel):
    include_supply_chain: bool = True


class SecurityMutationRequest(BaseModel):
    confirmed: bool = False


class SecurityWatchRequest(BaseModel):
    action: Literal["enable", "disable"]
    confirmed: bool = False


class SecurityRestoreRequest(BaseModel):
    destination: Optional[str] = None
    force: bool = False
    confirmed: bool = False


def _security_service(*, read_only: bool = False):
    from hermes_cli.security.service import SecurityService

    return SecurityService(read_only=read_only)


def _call_security_for_profile(
    profile: Optional[str],
    operation: Callable[[Any], Any],
    *,
    read_only: bool = False,
) -> Any:
    """Run one Security Center operation inside the requested profile home."""
    with _config_profile_scope(profile):
        return operation(_security_service(read_only=read_only))


@router.get("/api/security/status")
async def security_status(profile: Optional[str] = None):
    return await asyncio.to_thread(
        _call_security_for_profile,
        profile,
        lambda service: service.status(),
        read_only=True,
    )


@router.post("/api/security/posture")
async def security_posture(body: SecurityPostureRequest, profile: Optional[str] = None):
    def _run(service):
        from hermes_cli.security.posture import collect_host_evidence, run_posture_audit

        return run_posture_audit(
            config=load_config(),
            security_status=service.status(),
            host_collector=lambda config: collect_host_evidence(
                config,
                expected_api_pid=get_running_pid(),
            ),
            include_supply_chain=body.include_supply_chain,
        )

    return await asyncio.to_thread(
        _call_security_for_profile,
        profile,
        _run,
        read_only=True,
    )


@router.post("/api/security/scan")
async def security_scan(body: SecurityScanRequest, profile: Optional[str] = None):
    if body.quarantine and not body.confirmed:
        raise HTTPException(status_code=409, detail="confirmed=true is required when quarantine is enabled")

    def _run():
        def _scan(service):
            if body.scope == "quick":
                paths = service.quick_paths()
            elif body.scope == "full":
                paths = service.full_paths()
            else:
                if not body.path:
                    raise ValueError("path is required for a custom scan")
                paths = [Path(body.path)]
            return {"results": [item.to_dict() for item in service.scan_paths(paths, quarantine=body.quarantine)]}

        return _call_security_for_profile(profile, _scan)

    try:
        return await asyncio.to_thread(_run)
    except (FileNotFoundError, PermissionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/security/tools/update")
async def security_tools_update(body: SecurityMutationRequest, profile: Optional[str] = None):
    if not body.confirmed:
        raise HTTPException(status_code=409, detail="confirmed=true is required")

    def install():
        from hermes_cli.security.windows_tools import update_tools

        with _config_profile_scope(profile):
            return update_tools()

    try:
        return await asyncio.to_thread(install)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(status_code=503, detail=f"Scanner update failed: {exc}") from exc


@router.post("/api/security/update")
async def security_update(body: SecurityMutationRequest, profile: Optional[str] = None):
    if not body.confirmed:
        raise HTTPException(status_code=409, detail="confirmed=true is required")
    return await asyncio.to_thread(_call_security_for_profile, profile, lambda service: service.update())


@router.post("/api/security/watch")
async def security_watch(body: SecurityWatchRequest, profile: Optional[str] = None):
    if not body.confirmed:
        raise HTTPException(status_code=409, detail="confirmed=true is required")

    def _run():
        from hermes_cli.security.cli import _watch_disable, _watch_enable

        return _call_security_for_profile(
            profile,
            lambda service: _watch_enable(service) if body.action == "enable" else _watch_disable(service),
        )

    return await asyncio.to_thread(_run)


@router.get("/api/security/quarantine")
async def security_quarantine_list(
    profile: Optional[str] = None, offset: int = 0, limit: Optional[int] = None,
):
    # Preserve the legacy unpaged response for existing callers.
    if limit is not None or offset:
        if limit is None or not 1 <= limit <= 200 or not 0 <= offset <= 2**31 - 1:
            raise HTTPException(status_code=422, detail="Invalid quarantine page")
        return await asyncio.to_thread(
            _call_security_for_profile, profile,
            lambda service: service.store.quarantine_page(offset, limit), read_only=True,
        )
    items = await asyncio.to_thread(
        _call_security_for_profile,
        profile,
        lambda service: service.store.status_rows("quarantine_items", 200),
        read_only=True,
    )
    return {"items": items}


@router.get("/api/security/quarantine/{item_id}")
async def security_quarantine_inspect(item_id: str, profile: Optional[str] = None):
    try:
        return await asyncio.to_thread(
            _call_security_for_profile,
            profile,
            lambda service: service.vault.inspect(item_id),
            read_only=True,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Quarantine item not found") from exc


@router.post("/api/security/quarantine/{item_id}/restore")
async def security_quarantine_restore(
    item_id: str,
    body: SecurityRestoreRequest,
    profile: Optional[str] = None,
):
    if not body.confirmed:
        raise HTTPException(status_code=409, detail="confirmed=true is required")

    def _run():
        def _restore(service):
            destination = Path(body.destination).resolve() if body.destination else None
            restored = service.vault.restore(
                item_id,
                lambda path: service.scan_file(path, quarantine=False, use_cache=False),
                destination,
                body.force,
            )
            return {"ok": True, "path": str(restored)}

        return _call_security_for_profile(profile, _restore)

    try:
        return await asyncio.to_thread(_run)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Quarantine item not found") from exc
    except (FileExistsError, PermissionError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.delete("/api/security/quarantine/{item_id}")
async def security_quarantine_delete(
    item_id: str,
    confirmed: bool = False,
    profile: Optional[str] = None,
):
    if not confirmed:
        raise HTTPException(status_code=409, detail="confirmed=true is required")
    try:
        await asyncio.to_thread(
            _call_security_for_profile,
            profile,
            lambda service: service.vault.delete(item_id),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Quarantine item not found") from exc
    return {"ok": True, "id": item_id, "deleted": True}
