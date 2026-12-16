# Win11 portability / AUX-CONSENT-01

Base 438cb733039b44cc174f58dc399fccbde9ab742a, win11/portability. Local main selection must not imply consent to an unconfigured hosted auxiliary fallback.

Gate: home and repository AGENTS, agent/tests AGENTS, README, hermes-agent, milspec-codex-standard, Common, Implementation Start Gate, Skill Selection, Security, LLMOps, Application Development and Python SOP. CLAUDE-FABLE-5.md and .codex skill mirrors (milspec, deepresearch, self-review) unavailable; SECURITY.md tool result withheld. Applied stricter isolation: no changes to installed runtime, config or credentials, no publishing.

Evidence: VENDOR_DEPENDENCIES.yaml aux-auto-fallback-chain; hermes_cli/main_provider_setup.py custom direct URL; existing welcome trial tests do not exercise failed local vision. In agent/auxiliary_client.py local endpoint detection now stops implicit vision discovery, auto text discovery and payment recovery. Keep explicit vision choice and configured text chains ahead of discovery. No config edits.

Tests: tests/agent/test_win11_local_aux_consent.py blocks DNS/connect/connect_ex/sendto and fails on discovery attempts; fake clients only. Initial 5 failed / 2 passed at discovery guards, not actual network transmissions. Final run with clean env, scratch HOME/USERPROFILE, existing venv HERMES_PYTHON:

    bash scripts/run_tests.sh tests/agent/test_win11_local_aux_consent.py tests/agent/test_auxiliary_auto_never_guesses_provider.py tests/hermes_cli/test_vendor_consent_contracts.py tests/agent/test_auxiliary_ollama_local_provider.py

21 passed / 0 failed, including 9 new. git diff --check clean. Expanded run including test_auxiliary_client.py exceeded 300s; rerun that file separately before integration. No live model, Desktop E2E or OS-wide packet capture. Test scope is routing, not a system firewall. Self-review: preserve opt-in providers rather than deleting vendors; no shared policy edits.

## AUX-CONSENT-02 / follow-up review

Reproduced 3 failures (11 passed): a live Anthropic selection inherited the saved localhost URL; unavailable local vision skipped both usable and exhausted declared chains. The named endpoint lookup now uses only its own URL, without credential resolution. Bare custom/auto retain saved URL handling. Real providers-map resolution covers strata and custom:strata against a stale cloud URL. Local auto vision tries only auxiliary.vision.fallback_chain before stopping; no implicit hosted discovery on exhaustion. Existing explicit provider paths unchanged.

Re-ran the four files above: 26 passed (14 offline consent cases). Split `bash scripts/run_tests.sh tests/agent/test_auxiliary_client.py -k EXPR` with separate scratch homes and repository network fence:

- `Vision or Custom or AutoRouted`: 33 passed
- `Fallback and not (Vision or Custom or AutoRouted)`: 29 passed
- `not (Vision or Custom or AutoRouted or Fallback)`: 156 passed

244 passed, 0 failed. This supersedes the earlier timeout. No live services tested. Review scope: route ownership and consent, not provider API availability. Portable diff limited to this log, agent/auxiliary_client.py and tests/agent/test_win11_local_aux_consent.py; validate with git apply --check at the base before integration.
