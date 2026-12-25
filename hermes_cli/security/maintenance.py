"""Run periodic checks in the backend owner's profile, without blocking boot."""

from __future__ import annotations

import logging
import sys
import threading

from hermes_cli.config import load_config
from hermes_constants import get_hermes_home

from .store import SecurityStore
from .updates import maybe_auto_update

logger = logging.getLogger(__name__)
CHECK_SECONDS = 15 * 60


def check_definitions() -> dict:
    config = load_config()
    settings = (config.get("security") or {}).get("malware") or {}
    root = get_hermes_home() / "security"
    # Do not opt an unused profile into background network activity.
    if not settings.get("enabled", True) or not settings.get("auto_update_enabled", True):
        return {"skipped": "disabled"}
    if not (root / "security.db").is_file() and settings.get("auto_update_enabled") is not True:
        return {"skipped": "not-configured"}
    if sys.platform == "win32" and settings.get("auto_update_tools") is True:
        from .windows_tools import update_tools

        try:
            update_tools(automatic=True)
        except Exception:
            # Existing scanners can still use fresh definitions after an installer failure.
            logger.exception("Security scanner update failed")
    return maybe_auto_update(SecurityStore(root), config)


def maintain_definitions(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            result = check_definitions()
            if result.get("ok") is False:
                logger.warning("Security definition refresh failed. See Security Center for the feed status.")
        except Exception:
            logger.exception("Security definition check failed")
        if stop.wait(CHECK_SECONDS):
            return
