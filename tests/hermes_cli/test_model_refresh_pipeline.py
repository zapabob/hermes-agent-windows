"""Regression tests for the explicit model-catalog refresh pipeline.

The refresh path has to do two things before rebuilding provider rows: update the
models.dev registry (so a newly published model is not invisible until the next
release) and clear the per-provider disk cache (so live /models is re-probed).
"""

from __future__ import annotations

import pytest

from agent import models_dev
from hermes_cli import model_catalog
from hermes_cli import models as models_mod


def test_refresh_models_dev_catalog_forces_a_network_fetch(monkeypatch):
    calls: list[bool] = []

    def fake_fetch(force_refresh: bool = False, **kwargs):
        calls.append(force_refresh)
        return {"openai": {"models": {}}}

    monkeypatch.setattr(models_dev, "fetch_models_dev", fake_fetch)

    assert models_mod.refresh_models_dev_catalog() is True
    assert calls == [True]


def test_refresh_catalogs_clears_provider_cache_and_refreshes_models_dev(monkeypatch):
    calls: list[str] = []

    monkeypatch.setattr(
        models_mod, "clear_provider_models_cache", lambda: calls.append("clear")
    )
    monkeypatch.setattr(
        models_mod, "refresh_models_dev_catalog", lambda: calls.append("mdev") or True
    )
    monkeypatch.setattr(
        model_catalog,
        "get_catalog",
        lambda force_refresh=False: calls.append(f"manifest:{force_refresh}") or {},
    )

    assert model_catalog.refresh_catalogs() is False
    # Provider cache first, then the registry, then the manifest — an explicit
    # refresh must not leave any of the three serving stale data.
    assert calls == ["clear", "mdev", "manifest:True"]


def test_openai_catalog_includes_models_dev_only_model_and_hides_noise(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(
        models_mod,
        "_openai_discovery_base_url",
        lambda provider: "https://api.openai.com/v1",
    )
    monkeypatch.setattr(
        models_mod,
        "fetch_api_models",
        lambda api_key, base_url, **kwargs: [
            "gpt-5.4",
            "gpt-new-agent",
            "text-embedding-3-small",
        ],
    )
    monkeypatch.setattr(
        models_dev,
        "fetch_models_dev",
        lambda force_refresh=False, **kwargs: {
            "openai": {
                "models": {
                    "gpt-new-agent": {"tool_call": True},
                }
            }
        },
    )

    result = models_mod._openai_catalog("openai-api", force_refresh=True)

    assert result is not None
    assert "gpt-new-agent" in result
    assert "gpt-5.4" in result
    # A live-only embedding is not an agentic model and must not enter the picker.
    assert "text-embedding-3-small" not in result
