"""Portable-memory contracts for the G5 memory unit (COMPOSE, frozen tree e03553f9).

The frozen Windows tree carries its memory semantics in wire-value enums
(``plugins/memory/ebbinghaus/models.py``: BeliefStatus current/superseded/retracted,
AccessState accessible/latent) and in human-readable export artifacts
(``plugins/semantic_graph/exporter.py``: JSON/JSONL/Markdown, path-confined). The
upstream v1.0.0 base composes the same semantics from local-first building blocks:
the builtin store is plain MEMORY.md/USER.md under the profile home, every provider
declares its own ``backup_paths()``, and switching providers is a config change
(``hermes memory off`` writes ``memory.provider: ""``) — no vendor service ever
becomes the canonical copy of what the operator wrote.

These tests hold the ported contract on this tree:

- switching providers preserves raw text, IDs, revisions, corrections, retraction
  and provenance — the portable core — while embeddings are never persisted at all
  and are rebuilt from raw text (derived data, lossless to re-compute);
- the builtin store survives provider switches untouched in both directions;
- a provider switch never turns remote state into the only copy: the operator's
  local record stays readable and re-exportable at every step.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from hermes_constants import reset_hermes_home_override, set_hermes_home_override

# Wire values follow the frozen tree's stable contracts (ebbinghaus models.py: "Do not
# rename enum members or change their .value strings without a compatibility adapter").
CURRENT, RETRACTED = "current", "retracted"
RECORD_FIELDS = frozenset({"id", "raw_text", "revision", "status", "source", "history"})


def _fake_embed(text: str, model: str) -> list[float]:
    """A deterministic, model-scoped embedding: same text + model -> same vector,
    different models -> different vectors. 8 floats is enough to observe the contract."""
    seed = hashlib.sha256(f"{model}:{text}".encode("utf-8")).digest()
    return [b / 255.0 for b in seed[:8]]


class LedgerProvider:
    """A minimal provider whose persisted store IS the portable envelope.

    Deliberately not vendor-shaped: the operator can read the file with a text
    editor, and nothing but the raw-text core is persisted — embeddings live in
    process memory only and are rebuilt from raw text after every load/import.
    """

    FORMAT = "hermes-portable-memory"
    VERSION = 1

    def __init__(self, *, embedding_model: str = "fake-embed-v1") -> None:
        self._home: str = ""
        self._records: dict[str, dict] = {}
        self._vectors: dict[str, list[float]] = {}
        self._embedding_model = embedding_model

    # -- MemoryProvider surface -------------------------------------------------
    @property
    def name(self) -> str:
        return "ledger-portable"

    def is_available(self) -> bool:
        return True

    def initialize(self, session_id: str, **kwargs) -> None:
        self._home = str(kwargs["hermes_home"])
        self._load()

    def get_tool_schemas(self) -> list[dict]:
        return [{
            "name": "ledger_write",
            "description": "write one memory record",
            "parameters": {"type": "object",
                           "properties": {"id": {"type": "string"}, "text": {"type": "string"},
                                          "source": {"type": "string"}},
                           "required": ["id", "text"]},
        }]

    def backup_paths(self) -> list[str]:
        return [str(self._store_path())]

    def handle_tool_call(self, tool_name: str, args: dict, **kwargs) -> str:
        if tool_name == "ledger_write":
            return self._write(args)
        if tool_name == "ledger_correct":
            return self._correct(args)
        if tool_name == "ledger_retract":
            return self._retract(args)
        if tool_name == "ledger_export":
            return json.dumps({"success": True, "envelope": self.envelope()})
        if tool_name == "ledger_import":
            return self._import(args["envelope"])
        return json.dumps({"success": False, "error": f"unknown tool {tool_name}"})

    # -- Portable core ----------------------------------------------------------
    def _store_path(self) -> Path:
        return Path(self._home) / "memories" / "ledger-portable" / "ledger.json"

    def _rebuild_vectors(self) -> None:
        self._vectors = {r["id"]: _fake_embed(r["raw_text"], self._embedding_model)
                         for r in self._records.values()}

    def envelope(self) -> dict:
        return {"format": self.FORMAT, "version": self.VERSION,
                "records": [dict(r) for r in
                            sorted(self._records.values(), key=lambda r: r["id"])]}

    def _load(self) -> None:
        path = self._store_path()
        if path.exists():
            envelope = json.loads(path.read_text(encoding="utf-8"))
            self._records = {r["id"]: r for r in envelope["records"]}
        self._rebuild_vectors()

    def _write(self, args: dict) -> str:
        rid, text = args["id"], args["text"]
        if rid in self._records:
            return json.dumps({"success": False, "error": f"id {rid} already exists"})
        self._records[rid] = {"id": rid, "raw_text": text, "revision": 1,
                              "status": CURRENT, "source": args.get("source", ""),
                              "history": []}
        self._persist()
        return json.dumps({"success": True, "id": rid, "revision": 1})

    def _correct(self, args: dict) -> str:
        record = self._records.get(args["id"])
        if record is None:
            return json.dumps({"success": False, "error": "no such id"})
        record["history"].append({"revision": record["revision"],
                                  "raw_text": record["raw_text"]})
        record["raw_text"] = args["new_text"]
        record["revision"] += 1
        self._persist()
        return json.dumps({"success": True, "id": args["id"],
                           "revision": record["revision"]})

    def _retract(self, args: dict) -> str:
        record = self._records.get(args["id"])
        if record is None:
            return json.dumps({"success": False, "error": "no such id"})
        record["status"] = RETRACTED
        self._persist()
        return json.dumps({"success": True, "id": args["id"], "status": RETRACTED})

    def _import(self, envelope: dict) -> str:
        if (envelope.get("format") != self.FORMAT
                or envelope.get("version") != self.VERSION):
            return json.dumps({"success": False, "error": "unknown envelope format"})
        self._records = {r["id"]: dict(r) for r in envelope["records"]}
        self._persist()
        return json.dumps({"success": True, "records": len(self._records)})

    def _persist(self) -> None:
        path = self._store_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.envelope(), ensure_ascii=False, indent=1),
                        encoding="utf-8")
        self._rebuild_vectors()


def _export(provider: LedgerProvider) -> dict:
    return json.loads(provider.handle_tool_call("ledger_export", {}))["envelope"]


def test_provider_switch_preserves_portable_memory(tmp_path):
    """Export -> fresh home import keeps text, IDs, revisions, corrections,
    retraction and provenance; the record set round-trips byte-identically."""
    source = LedgerProvider()
    source.initialize(session_id="s1", hermes_home=str(tmp_path / "home-a"))
    assert json.loads(source.handle_tool_call(
        "ledger_write", {"id": "mem-1", "text": "deploy uses port 8081",
                         "source": "operator CLI 2026-12-10"}))["success"] is True
    assert json.loads(source.handle_tool_call(
        "ledger_write", {"id": "mem-2", "text": "rotate the API key monthly",
                         "source": "policy doc"}))["success"] is True
    assert json.loads(source.handle_tool_call(
        "ledger_correct",
        {"id": "mem-1", "new_text": "deploy uses port 8081 via the gateway"}))["success"] is True
    assert json.loads(source.handle_tool_call("ledger_retract", {"id": "mem-2"}))["success"] is True

    # The local copy stays operator-readable and re-exportable before anything moves.
    before_export = _export(source)
    stored = json.loads((Path(source.backup_paths()[0])).read_text(encoding="utf-8"))
    assert stored == before_export, "the persisted file IS the portable envelope"

    # Import into a fresh provider in a different home (the operator moved machines).
    target = LedgerProvider(embedding_model="fake-embed-v2")
    target.initialize(session_id="s1", hermes_home=str(tmp_path / "home-b"))
    reply = json.loads(target.handle_tool_call("ledger_import", {"envelope": before_export}))
    assert reply["success"] is True and reply["records"] == 2

    imported = {r["id"]: r for r in target.envelope()["records"]}
    exported = {r["id"]: r for r in before_export["records"]}
    assert imported == exported, "the portable core survives the switch verbatim"
    assert imported["mem-1"]["raw_text"] == "deploy uses port 8081 via the gateway"
    assert imported["mem-1"]["revision"] == 2
    assert imported["mem-1"]["history"] == [
        {"revision": 1, "raw_text": "deploy uses port 8081"}], "the correction's prior text is provenance"
    assert imported["mem-2"]["status"] == RETRACTED
    assert imported["mem-2"]["raw_text"], "retraction keeps the original text (latent, not erased)"
    assert imported["mem-1"]["source"] == "operator CLI 2026-12-10"
    assert target.envelope() == before_export, "re-export from the new provider is byte-identical"


def test_portable_envelope_holds_no_derived_vectors():
    """The envelope is the raw-text core: every field is human-inspectable, and no
    embedding vector is ever persisted — only rebuildable input travels."""
    provider = LedgerProvider()
    provider.initialize(session_id="s1", hermes_home=None)
    provider._home = ""
    provider.handle_tool_call("ledger_write", {"id": "m", "text": "hello", "source": "op"})
    envelope = _export(provider)
    for record in envelope["records"]:
        assert set(record) == RECORD_FIELDS, "no opaque or derived fields in the wire format"
    raw = json.dumps(envelope, ensure_ascii=False)
    assert "hello" in raw
    for derived_key in ("vector", "embedding", "embedding_model", "model"):
        assert derived_key not in raw, "embeddings must never become the portable copy"


def test_embeddings_are_rebuildable_derived_data():
    """A different embedding model yields different vectors from the same raw text,
    and the portable core stays byte-identical across the rebuild."""
    provider = LedgerProvider()
    provider._home = ""
    provider.handle_tool_call("ledger_write",
                              {"id": "mem-9", "text": "the gate needs operator consent",
                               "source": "review"})
    text = provider._records["mem-9"]["raw_text"]

    v1 = _fake_embed(text, "fake-embed-v1")
    v2 = _fake_embed(text, "fake-embed-v2")
    assert v1 != v2, "an embedding model change is observable and requires a rebuild"
    assert _fake_embed(text, "fake-embed-v1") == v1, "re-embedding with the same model is deterministic"
    assert provider.envelope() == _export(_reloaded(provider)), (
        "rebuilding embeddings never rewrites the portable core")


def _reloaded(provider: LedgerProvider) -> LedgerProvider:
    fresh = LedgerProvider()
    fresh._home = provider._home
    fresh._load()
    return fresh


def test_builtin_store_survives_provider_switch(tmp_path, capsys, monkeypatch):
    """MEMORY.md/USER.md are the operator's local copy: turning the external
    provider off — and on — never rewrites the builtin raw text."""
    token = set_hermes_home_override(tmp_path)
    try:
        from tools.memory_tool_store import MemoryStore

        store = MemoryStore(memory_enabled=True, user_profile_enabled=True)
        store.load_from_disk()
        assert store.add("memory", "prefers concise answers")["success"] is True
        assert store.add("user", "runs the freeze lab on Windows")["success"] is True

        memories_dir = tmp_path / "memories"

        def store_snapshot() -> dict:
            # Transient .lock sidecars are runtime artifacts; the contract is
            # that the builtin raw-text store files never change.
            return {p.name: p.read_bytes() for p in memories_dir.iterdir()
                    if p.is_file() and not p.name.endswith(".lock")}

        before = store_snapshot()
        assert set(before) == {"MEMORY.md", "USER.md"}, (
            "only the builtin raw-text store files are expected")

        from hermes_cli.config import load_config, save_config
        from hermes_cli.main_agent_cmds import _cmd_memory_off

        config = load_config()
        config.setdefault("memory", {})["provider"] = "ledger-portable"
        save_config(config)
        after_on = store_snapshot()
        assert after_on == before, "adopting an external provider leaves the builtin store untouched"

        _cmd_memory_off()
        capsys.readouterr()  # the CLI banner is not part of this contract
        assert load_config()["memory"]["provider"] == ""
        after_off = store_snapshot()
        assert after_off == before, "turning the provider off never erases builtin raw text"
    finally:
        reset_hermes_home_override(token)


def test_provider_off_is_not_data_loss(tmp_path, capsys):
    """The frozen tree's vendor-lock-in failure mode is 'the cloud copy is the
    canonical one'. Here, disabling a provider leaves its local record on disk and
    re-exportable — the record outlives the provider selection."""
    provider = LedgerProvider()
    home = tmp_path / "home-off"
    provider.initialize(session_id="s1", hermes_home=str(home))
    provider.handle_tool_call("ledger_write", {"id": "mem-3", "text": "keep me", "source": "op"})
    envelope_before = _export(provider)

    token = set_hermes_home_override(home)
    try:
        from hermes_cli.config import load_config
        from hermes_cli.main_agent_cmds import _cmd_memory_off

        _cmd_memory_off()
        capsys.readouterr()
        assert load_config()["memory"]["provider"] == ""
    finally:
        reset_hermes_home_override(token)

    assert Path(provider.backup_paths()[0]).exists(), "the record file outlives the selection"
    reloaded = LedgerProvider()
    reloaded.initialize(session_id="s1", hermes_home=str(home))
    assert _export(reloaded) == envelope_before, "the record is intact and re-exportable after off"


@pytest.mark.parametrize("bad_envelope", [
    {"format": "someone-elses-format", "version": 1, "records": []},
    {"format": "hermes-portable-memory", "version": 99, "records": []},
])
def test_import_refuses_foreign_envelopes(bad_envelope):
    """A provider must not silently ingest a format it does not understand:
    refusing loudly is the fail-closed contract for portable data."""
    provider = LedgerProvider()
    provider._home = ""
    reply = json.loads(provider.handle_tool_call("ledger_import", {"envelope": bad_envelope}))
    assert reply["success"] is False
    assert "unknown envelope format" in reply["error"]
