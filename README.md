# Hermes Agent Windows Workstation Edition

**Built on upstream Hermes Agent v1.0.0 for native Windows 11 operation,
with freedom to choose your model provider and stronger consent and process-management safeguards.**

An independently maintained Windows downstream of
[Hermes Agent](https://github.com/NousResearch/hermes-agent), bringing the
upstream 1.0.0 foundation together with the Windows behaviour contracts from
our frozen workstation edition. CLI, TUI, Electron Desktop and the messaging
gateway share one agent core, with capabilities extended through plugins,
skills and MCP.

**Downstream release:**
[v2026.12.10](https://github.com/zapabob/hermes-agent-windows/releases/tag/v2026.12.10)
· **Upstream foundation:** v1.0.0 · **Primary platform:** Windows 11 x64

[Get started](#get-started-on-windows-11) ·
[Provider choice](#provider-choice-without-vendor-lock-in) ·
[Security](#security-and-data-ownership) ·
[Migration](#moving-from-the-frozen-edition) ·
[Acknowledgements](#acknowledgements) ·
[日本語](#日本語での概要)

Maintained at
[zapabob/hermes-agent-windows](https://github.com/zapabob/hermes-agent-windows).
This is an independent, unofficial downstream; it is not affiliated with or
endorsed by Nous Research. The original attribution, contributor history and
[MIT licence](LICENSE) are retained.

## The upstream 1.0.0 refactor

The current main line adopts upstream **v1.0.0** as its foundation and carries
forward the Windows edition's terminal, process, desktop and data-ownership
contracts. Existing upstream implementations are reused where they satisfy
those contracts; targeted Windows changes and explicit account consent are
applied at the relevant integration points.

The result focuses on three practical goals:

- **Provider independence:** start the core without a mandatory vendor account,
  select your own model or endpoint, and approve local plugins yourself.
- **Native Windows operation:** PowerShell setup, ConPTY terminal handling,
  Windows process identity and a single Desktop backend lifecycle owner.
- **Safer everyday operation:** explicit welcome-trial consent, local-runtime
  credential handling, profile-aware state and controlled process termination.

The [port map](PORT_MAP.yaml) records which behaviours were retained, ported,
composed with upstream or retired. The
[vendor-dependency ledger](VENDOR_DEPENDENCIES.yaml) records the account,
approval, distribution and network dependencies examined during the refactor.

## Get started on Windows 11

Use **native PowerShell** with **Git for Windows** installed. WSL is not
required. The source setup provisions the pinned Python 3.14 runtime and
dependencies through Hermes' package manager, PM.

> **Upgrading an existing profile?** Make a backup before the first start.
> The new line upgrades the profile database; see
> [Moving from the frozen edition](#moving-from-the-frozen-edition).

Clone this repository and prepare its environment:

```powershell
git clone https://github.com/zapabob/hermes-agent-windows.git
Set-Location hermes-agent-windows

# Choose a dedicated data directory for this checkout.
$env:HERMES_HOME = Join-Path $env:LOCALAPPDATA 'hermes-windows-workstation'
$env:HERMES_RUNTIME_DIR = Join-Path $env:HERMES_HOME 'tools'

.\setup-hermes.ps1
. .\activate.ps1
hermes --version
hermes setup
hermes
```

Dot-source `. .\activate.ps1` in the same PowerShell session to activate this
checkout. Activation selects this checkout's tools and defines its `hermes`
command in that session. First-time provisioning downloads dependencies and
takes longer than subsequent starts.

In a new terminal, enter the same checkout, restore the same `HERMES_HOME` and
`HERMES_RUNTIME_DIR` values, and run `. .\activate.ps1` again. Run `deactivate`
to leave the activated environment. A checkout activation does not redirect
an already installed Desktop application to this source tree.

See the [PM workflow](website/docs/reference/package-management.md#developer-workflow)
for environment management and [CONTRIBUTING.md](CONTRIBUTING.md) for Desktop
development and separate test environments. PM owns dependency installation
and updates; use its documented commands for this checkout.

### Updating: overwrite install

An update is an **overwrite install**: it replaces the program files in place
and keeps your data. Everything under `HERMES_HOME` - configuration, secrets,
sessions, profiles, plugins - is preserved; only the checkout and its tools are
replaced.

```powershell
# In an activated session of the same checkout:
hermes update

# Or re-run the bootstrap installer over the existing install:
.\setup-hermes.ps1
```

The Desktop application updates itself through its own updater (MSIX /
App Installer) from the same product-owned release channel; it is an overwrite
install too. Releases are published at
[zapabob/hermes-agent-windows/releases](https://github.com/zapabob/hermes-agent-windows/releases).

> **Before a major-version update** (for example, from the frozen edition) take
> a backup: the profile database is upgraded in place and does not roll back by
> itself. See [Moving from the frozen edition](#moving-from-the-frozen-edition).

### Everyday commands

| Task | Command |
| --- | --- |
| Start a conversation | `hermes` |
| Choose a model or provider | `hermes model` |
| Configure tools | `hermes tools` |
| Run the setup wizard | `hermes setup` |
| Start the messaging gateway | `hermes gateway` |
| Diagnose configuration issues | `hermes doctor` |
| Update this installation | `hermes update` |

Use this repository's [releases](https://github.com/zapabob/hermes-agent-windows/releases)
and installation instructions for the Windows edition. Upstream installers
and packaged releases have their own distribution and update configuration.

## Provider choice without vendor lock-in

**The core does not require a particular vendor account or subscription.**
Choose a supported hosted API, a self-hosted compatible endpoint or a local
model service. Inference uses the provider and credentials you configure.

Run `hermes model` to choose a provider. For a self-hosted service, select
**Custom endpoint (self-hosted / VLLM / etc.)** and supply its URL, model name
and API key where required. The
[provider guide](website/docs/integrations/providers.md) also covers local
services such as LM Studio, Ollama and llama.cpp.

| Choice | Behaviour |
| --- | --- |
| Model and endpoint | Manual configuration remains available when the online model catalogue cannot be reached. |
| Vendor accounts | Desktop welcome-trial account creation requires your recorded opt-in. An unset or declined choice does not create an account. |
| Plugins | Optional plugins can be absent without blocking core startup. Local plugin capability approval belongs to the operator and does not require a vendor approval service. |
| Built-in memory | Local `MEMORY.md` and `USER.md` records remain readable and survive enabling or disabling an external memory provider. |
| Distribution | Core startup is independent of optional Desktop update channels; distribution settings belong to the product being installed. |

Hosted services keep their own access requirements and pricing. Network use
also depends on auxiliary-task routes, model metadata lookups and the tools
you enable. Configure those routes explicitly when using a local model for
private work.

Passive update checks are enabled by default and can be disabled in the active
profile's `config.yaml`:

```yaml
updates:
  check: false
```

The [vendor-dependency ledger](VENDOR_DEPENDENCIES.yaml) documents these paths
and their scope. Provider choice is available without making HikarinCloud,
Nous Portal or any other hosted service a required dependency.

## Windows 11 native operation

The Windows edition runs directly on Windows and carries forward the frozen
edition's behaviour contracts on the upstream 1.0.0 architecture.

| Area | What this means in practice |
| --- | --- |
| PowerShell and runtime setup | Native setup and activation prepare this checkout's PM-managed environment. |
| ConPTY terminals | Attach-time input handling and EOF delivery fixes improve terminal startup and shutdown reliability. |
| Process ownership | Termination checks include process identity and start time, preventing a stale record from targeting a reused PID. |
| Desktop lifecycle | Electron owns the Desktop backend lifecycle. Reconnects, cancellation and replacement generations use the same owner. |
| Profile paths | Windows drive aliases such as `/c/`, `/mnt/c/` and `/cygdrive/c/` are normalised for Desktop profile identity. |
| Git review | Desktop review history and pasted PR-comment context use the existing Desktop bridge. |

Windows-specific contract tests and the adoption decisions are linked from
[PORT_MAP.yaml](PORT_MAP.yaml). The retired watchdog-owned Desktop prewarm
path remains retired, preserving the single-owner lifecycle.

## Security and data ownership

The refactor strengthens account consent and preserves concrete Windows
safety boundaries. Its security story is grounded in specific behaviours:

- **Account creation asks first.** Welcome-trial onboarding requires an
  explicit choice before creating an anonymous vendor account.
- **Plugin approval stays with you.** Capability consent remains part of
  installing and enabling external plugins.
- **Local inference has local authentication.** The managed local runtime
  uses loopback endpoints and a locally generated key, prefers key-file
  delivery where supported, and masks key values in spawn logs.
- **Lifecycle actions respect ownership.** Process identity checks and
  Desktop generation guards constrain which process an owner may replace
  or stop.
- **State stays profile-aware.** Profile-aware paths keep configuration and
  built-in memory tied to the selected profile. Built-in memory is preserved
  when an external memory provider is enabled or disabled; migration support
  for external stores depends on the chosen provider.
- **Provisioning uses recorded dependencies.** PM and the lockfiles control
  the toolchain and dependency versions; the Windows bootstrap verifies the
  pinned download before installing it.

Native execution runs with your Windows account's permissions. Review plugin
capabilities and command approvals accordingly. For the trust model,
OS-level isolation options and vulnerability reporting, read
[SECURITY.md](SECURITY.md).

## One core, several interfaces

| Interface | Role |
| --- | --- |
| CLI and TUI | Interactive conversations, model selection, skills, tools and session management. |
| Electron Desktop | Desktop conversations, profiles and Git/review workflows. |
| Messaging gateway | Long-running conversations through configured messaging integrations. |
| Web dashboard | Browser access to the running agent's interface. |

Skills, MCP, delegation, scheduling and optional plugins extend the same
agent foundation. Additional services and integrations are enabled according
to the selected profile and their own configuration requirements.

## Moving from the frozen edition

The previous workstation line is preserved in
[hermes-agent-windows-freeze-20261203](https://github.com/zapabob/hermes-agent-windows-freeze-20261203).
Its original product overview is available in the
[frozen README](https://github.com/zapabob/hermes-agent-windows-freeze-20261203/blob/windows-freeze-20261203/README.md).

**Back up an existing profile before switching it to this line.** Stop the
processes using that profile and preserve its configuration, secrets, memory
and database together. The profile database gains tables during the upgrade;
returning to the frozen edition requires restoring a backup taken before
the switch, as documented in the
[release notes](https://github.com/zapabob/hermes-agent-windows/releases/tag/v2026.12.10).

Use the [port map](PORT_MAP.yaml) to check which frozen behaviours were
carried forward. Historical integration lists and installation commands in
the frozen README describe that earlier tree.

## Version, provenance and verification

| Reference | Value |
| --- | --- |
| Current downstream release | [v2026.12.10](https://github.com/zapabob/hermes-agent-windows/releases/tag/v2026.12.10) |
| Upstream foundation | Hermes Agent v1.0.0 at [`2e0157dd9307`](https://github.com/NousResearch/hermes-agent/commit/2e0157dd930767521e3f9ed1a7f61a7b59a0576d) |
| Adoption into this repository's main line | [`65be77083558`](https://github.com/zapabob/hermes-agent-windows/commit/65be77083558ecd30b6ce06922208e2297b10f4f) |
| Frozen Windows source | [`e03553f99955`](https://github.com/zapabob/hermes-agent-windows/commit/e03553f99955bdd6539cff0ffd93c4b2e1919dd1), preserved as `windows-freeze-20261203` in the freeze repository |
| Behaviour adoption record | [PORT_MAP.yaml](PORT_MAP.yaml) |
| Vendor-dependency review | [VENDOR_DEPENDENCIES.yaml](VENDOR_DEPENDENCIES.yaml) |

The published records describe scoped contract checks and Windows runs,
including inherited test failures and host-tooling limitations. Consult those
records for the evidence behind each feature and the limits of verification.
The downstream release identifier and the upstream v1.0.0 foundation identify
different parts of this project's provenance.

## Documentation and contributing

| Document | Purpose |
| --- | --- |
| [Package management](website/docs/reference/package-management.md) | PM, activation, dependency ownership and source environments. |
| [Providers](website/docs/integrations/providers.md) | Hosted APIs, custom endpoints and local model configuration. |
| [Security policy](SECURITY.md) | Trust boundaries and vulnerability reporting. |
| [Contribution guide](CONTRIBUTING.md) | Development, Desktop builds and verification workflows. |
| [Engineering guide](AGENTS.md) | Core invariants and area-specific development rules. |
| [Port map](PORT_MAP.yaml) | Frozen-to-upstream behaviour adoption and evidence. |

Report Windows-edition bugs in
[this repository's issue tracker](https://github.com/zapabob/hermes-agent-windows/issues).
Include the release or commit, Windows version, affected interface and
reproduction steps. Follow [SECURITY.md](SECURITY.md) for security reports.

The [upstream documentation](https://hermes-agent.nousresearch.com/docs/)
provides broader Hermes guidance; its installers, release channels and
support claims refer to the upstream distribution.

## Acknowledgements

Our sincere thanks to **HikarinCloud** and **Hikari07** for generously
providing **GLM-5.3-Flash API hosting free of charge for this project's
development**, and for their cooperation and support during the refactoring.
Their contribution supported the work of rebuilding this Windows edition
around upstream Hermes Agent v1.0.0. We deeply appreciate their generosity
and collaboration.

**HikarinCloud および Hikari07 氏へ、心より感謝申し上げます。**
本プロジェクトの開発にあたり、GLM-5.3-Flash の API ホスティングを無償で
ご提供いただきました。上流 Hermes Agent v1.0.0 を基盤とする Windows 版への
リファクタリングを支えてくださったこと、そして開発へのご協力とご支援に、
深く感謝いたします。

We also thank **Nous Research** and the Hermes Agent contributors for the
upstream project, and everyone helping improve the Windows edition.

## 日本語での概要

Hermes Agent Windows Workstation Edition は、**公式 Hermes Agent v1.0.0
を基盤に、Windows 11 でのネイティブ動作、モデル選択の自由、運用時の安全性を
重視して再構成した独立派生版**です。Nous Research とは独立して保守しています。

- **ベンダーロックインを避ける設計:** core の起動に特定ベンダーのアカウントや
  サブスクリプションを必須とせず、利用する API、独自エンドポイント、ローカル
  推論環境を選べます。外部サービスを利用する場合は、そのサービスの認証や
  料金条件が適用されます。
- **Windows 11 ネイティブ:** WSL を必須とせず、PowerShell、ConPTY、Windows の
  プロセス識別、Desktop の起動・停止管理、プロファイルのパス処理に対応します。
- **安全性の強化:** お試し用アカウント作成前の明示的な同意、利用者自身による
  プラグイン権限の承認、ローカル推論の認証情報の扱い、プロセスの取り違えを
  防ぐ管理を重視しています。
- **データを手元に保持:** 標準の記憶ファイルはローカルで読める状態を保ち、
  外部の記憶プロバイダーを有効・無効にしても保持します。

導入には、このページの [Windows 向け手順](#get-started-on-windows-11)を
使用してください。凍結版から既存プロファイルを移行する場合は、先にバックアップを
取得してください。旧版へ戻す際には、移行前のプロファイルの復元が必要です。

## Licence and attribution

Hermes Agent is developed by **Nous Research** and its contributors under the
MIT Licence. This downstream retains the original attribution, copyright and
contributor history, and is distributed under the same [MIT licence](LICENSE).

Windows-edition changes, releases and maintenance are managed independently
in this repository.
