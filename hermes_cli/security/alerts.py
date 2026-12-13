"""Import metadata-only alerts from the active profile without executing extension code."""

from __future__ import annotations

import json
import re
import stat
from datetime import UTC, datetime
from pathlib import Path

from .bounded_walk import ReparsePathError, absolute_path_without_reparse

_LABEL = re.compile(r"[a-z][a-z0-9_]{0,47}")


def _read_marker(path: Path, slot: int) -> dict | None:
    try:
        source = absolute_path_without_reparse(path)
        info = source.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 1024:
            return None
        with source.open("rb") as stream:
            data = json.loads(stream.read(1025))
        if not isinstance(data, dict):
            return None
        labels = [data[key] for key in ("source", "decision", "rule")]
        if not all(isinstance(value, str) and _LABEL.fullmatch(value) for value in labels):
            return None
        channel, decision, rule = labels
        timestamp = datetime.fromisoformat(data["created_at"])
        if timestamp.tzinfo is None or timestamp > datetime.now(UTC):
            return None
    except (OSError, ValueError, OverflowError, TypeError, KeyError, ReparsePathError):
        return None
    return {
        "id": -slot - 1, "subject": "Agent / " + channel, "event_type": "agent",
        "action": decision, "verdict": "SUSPICIOUS", "created_at": timestamp.astimezone(UTC).isoformat(),
        "details_json": json.dumps({"findings": [{"source": decision, "name": rule}]}),
    }


def recent_events(root: Path, events: list[dict], limit: int = 25) -> list[dict]:
    folder = root / "alerts"
    if not folder.is_dir():
        return events[:limit]
    combined = list(events)
    for slot in range(40):
        marker = _read_marker(folder / f"{slot:02}.json", slot)
        if marker is not None:
            combined.append(marker)
    return sorted(combined, key=lambda item: item["created_at"], reverse=True)[:limit]
