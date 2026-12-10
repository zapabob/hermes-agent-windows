"""G4 vendor-consent behaviour contracts (freeze-port plan, semantic-port branch).

Contracts from ``VENDOR_DEPENDENCIES.yaml`` (rows marked ``remove_lockin_target``):

1. On a fresh install with nothing configured and no operator consent recorded,
   no vendor may be contacted and no vendor account may be created. The desktop's
   local backend auto-claiming the welcome trial mints an anonymous vendor account
   (``POST /api/anonymous/create``) that carries the deployment secret header
   (``x-anonymous-api-secret`` from ``HERMES_ANON_API_SECRET``) — undeclared
   vendor egress with zero operator action.

2. With no provider configured and no trial claimed, basic function must not
   depend on any vendor: model resolution lands on "no provider configured",
   never on a vendor rung.

Tests 1 and 4 are observed FAILING on base ``2e0157dd930767521e3f9ed1a7f61a7b59a0576d``
(vendor-neutral port input: upstream v1.0.0); tests 2 and 3 observed PASSING there.
The minimal consent-gating change in ``hermes_cli/welcome_trial.py`` (``G4 welcome-trial
mint consent row``) is expected to turn 1 and 4 green without touching the free-tier
resolver rung that upstream tests pin.
"""

from __future__ import annotations

import pytest

from tests.hermes_cli.anon_portal import (
    as_local_desktop_backend,
    install_portal,
    record_consent,
)


@pytest.fixture
def portal(monkeypatch, tmp_path):
    return install_portal(monkeypatch, tmp_path)


def test_no_undeclared_fallback_or_auxiliary_egress(monkeypatch, portal, tmp_path):
    """Fresh install, desktop's local backend, zero operator consent → zero vendor requests.

    ``VENDOR_DEPENDENCIES.yaml`` row ``aux-auto-fallback-chain``: the operator's consent
    boundary must gate every vendor lane, including the welcome-trial mint. Observed on
    base: the desktop surface auto-claims, which mints an anonymous vendor account over
    the network with the deployment secret header attached.
    """
    as_local_desktop_backend(monkeypatch)
    from hermes_cli import welcome_trial

    state = welcome_trial.claim_desktop_free_tier(assume_fresh=True)

    assert portal.calls == [], (
        "undeclared vendor egress on a fresh install: "
        f"{portal.calls} — a vendor account was created without operator consent "
        f"(claim result: {state!r})"
    )
    assert state is None, (
        "the welcome trial must not be claimed without explicit operator consent"
    )


def test_basic_inference_rides_no_undeclared_vendor_without_consent(portal):
    """No provider configured, no trial claimed → basic function names no vendor rung.

    The resolver must answer ``no_provider_configured`` rather than silently routing a
    first chat through a vendor the operator never set up.
    """
    from hermes_cli import anon_auth
    from hermes_cli.auth import resolve_provider
    from hermes_cli.auth_constants import AuthError

    assert anon_auth.free_inference_active() is False
    assert anon_auth.trial_model() == ""
    with pytest.raises(AuthError):
        resolve_provider("auto")


def test_recorded_consent_mints_the_welcome_trial(monkeypatch, portal):
    """The permitted half of the same boundary: with the operator's ``onboarding.welcome_trial:
    true`` recorded, the desktop surface mints exactly once."""
    record_consent(monkeypatch)
    as_local_desktop_backend(monkeypatch)
    from hermes_cli import anon_auth, welcome_trial

    state = welcome_trial.claim_desktop_free_tier()

    assert state is not None, welcome_trial.claim_blocker()
    assert state[anon_auth.WELCOME_CLAIM_FLAG] is True
    assert portal.creates() == 1


def test_recorded_refusal_never_mints(monkeypatch, portal):
    """``onboarding.welcome_trial: false`` is an explicit refusal: the desktop surface mints nothing."""
    record_consent(monkeypatch, refuse=True)
    as_local_desktop_backend(monkeypatch)
    from hermes_cli import welcome_trial

    assert welcome_trial.claim_desktop_free_tier() is None
    assert welcome_trial.claim_blocker() == "no operator consent recorded"
    assert portal.calls == []
