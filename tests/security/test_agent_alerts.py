"""The Security Center reads profile-local evidence without exposing raw plugin data."""

import json
from datetime import UTC, datetime

from hermes_cli.security.service import SecurityService
from hermes_cli.security.store import SecurityStore


def test_agent_events_are_bounded_and_scoped_to_the_profile(tmp_path):
    store = SecurityStore(tmp_path / "alice" / "security")
    alerts = store.root / "alerts"
    alerts.mkdir()
    event = {
        "source": "delivery", "decision": "blocked", "rule": "private_attachment",
        "created_at": datetime.now(UTC).isoformat(), "raw": "DO_NOT_EXPOSE",
    }
    (alerts / "00.json").write_text(json.dumps(event))
    (alerts / "01.json").write_text("invalid JSON")
    (alerts / "02.json").write_text(json.dumps({**event, "rule": "x" * 2000}))
    alice = SecurityService(store, config={})
    bob = SecurityService(SecurityStore(tmp_path / "bob" / "security"), config={})
    assert bob.status()["recent_events"] == []
    (visible,) = alice.status()["recent_events"]
    assert visible["action"] == "blocked"
    assert "private_attachment" in visible["details_json"]
    assert "DO_NOT_EXPOSE" not in json.dumps(visible)
