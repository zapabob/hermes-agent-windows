# Builds the full Windows release locally (CLI/gateway payload + desktop bundle)
# and publishes it as a GitHub Release, or leaves it staged.
#
# Overwrite install: the release is an in-place update. An existing user updates
# by re-running scripts/install.ps1 over the checkout (or `hermes update`), or
# through the desktop's own MSIX / Update.appinstaller updater. ~/.hermes config,
# secrets and data are kept; only the program files are replaced.
#
# The drivers are the same ones CI runs -- this script only sequences them:
#   scripts/bundles/native_build.py   the CLI/gateway payload
#   scripts/bundles/desktop.py        the desktop bundle (win: --win msix)
#
# Usage (from a PowerShell that ran `. .\activate.ps1`):
#   pwsh -File scripts/release/fork-release.ps1 -Tag v1.0.0 -Draft
#   pwsh -File scripts/release/fork-release.ps1 -Tag v1.0.0 -NoUpload
#   pwsh -File scripts/release/fork-release.ps1 -Tag v1.0.0 -SkipPayload -SkipDesktop   # stage only
param(
    [Parameter(Mandatory)]
    [string] $Tag,
    [switch] $Draft,
    [switch] $NoUpload,
    [switch] $SkipPayload,
    [switch] $SkipDesktop
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$work = Join-Path $env:TEMP 'hermes-fork-release-work'
$cache = Join-Path $repo '.cache\fork-release'
$staging = Join-Path $repo 'build\fork-release'

if (-not $Tag) {
    throw 'Pass -Tag (the release tag the updater parses, e.g. v1.0.1).'
}

# The updater's grammar (hermes_cli/update_channel.py _VERSION_CORE): vX.Y.Z
# with a major of at most three digits. A date tag like v2026.12.17 is NOT a
# release tag -- fail here, not inside the desktop bundle.
if ($Tag -notmatch '^v(?:0|[1-9]\d{0,2})\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)$') {
    throw "Not a release tag: '$Tag'. The updater parses release tags as vX.Y.Z (e.g. v1.0.1)."
}

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw 'python not found -- run `. .\activate.ps1` first (the pm-locked toolchain).'
}

# A stable desktop build must name its claim: an annotated rc.<N>-vX.Y.Z tag
# on the release commit (scripts/releases/versioning.py parse_attempt_ref),
# plus that tag OBJECT's sha so the build reads its immutable tagger
# timestamp (scripts/bundles/desktop_prepare.py).
$claim = "rc.1-$Tag"

if (-not (git rev-parse -q --verify "refs/tags/$claim")) {
    git tag -a $claim -m "Release claim $claim" "$Tag^{commit}"
    if ($LASTEXITCODE -ne 0) { throw "could not create claim tag $claim" }
}

$env:RELEASE_CLAIM_TAG = $claim
$env:RELEASE_CLAIM_OBJECT = (git rev-parse "refs/tags/$claim")

Push-Location $repo

try {
    if (-not $SkipPayload) {
        Write-Host '== Preparing the CLI/gateway payload' -ForegroundColor Cyan
        python -S -B scripts/bundles/native_build.py --prepare-only `
            --source $repo --work (Join-Path $work 'payload') --cache (Join-Path $work 'payload-cache') `
            --out (Join-Path $repo 'build\agent-payload') --ref HEAD
        if ($LASTEXITCODE -ne 0) { throw 'payload prepare failed' }

        Write-Host '== Building the CLI/gateway payload' -ForegroundColor Cyan
        python -S -B scripts/bundles/native_build.py --prepared (Join-Path $repo 'build\agent-payload.prepared.json')
        if ($LASTEXITCODE -ne 0) { throw 'payload build failed' }
    }

    if (-not $SkipDesktop) {
        Write-Host '== Preparing the desktop bundle' -ForegroundColor Cyan
        python scripts/bundles/desktop.py --tag $Tag --variant bundled --prepare-only `
            --work (Join-Path $work 'desktop') --cache $cache
        if ($LASTEXITCODE -ne 0) { throw 'desktop prepare failed' }

        # Exports HERMES_PYTHON / HERMES_NODE / HERMES_HOME for this process.
        python -m scripts.ci.desktop_commands (Join-Path $work 'desktop\prepared.json')
        if ($LASTEXITCODE -ne 0) { throw 'desktop_commands failed' }

        Write-Host '== Building the desktop bundle' -ForegroundColor Cyan
        python scripts/bundles/desktop.py --prepared (Join-Path $work 'desktop\prepared.json') --variant bundled
        if ($LASTEXITCODE -ne 0) { throw 'desktop build failed' }
    }

    Write-Host '== Staging the release artifacts' -ForegroundColor Cyan
    New-Item -ItemType Directory -Force $staging | Out-Null
    # electron-builder writes installers to release/ TOP LEVEL; dist/ holds
    # unpacked helper binaries, which are not installable artifacts.
    $extensions = @('.msix', '.msixbundle', '.appinstaller', '.exe')
    $files = Get-ChildItem -Path (Join-Path $repo 'apps\desktop\release') -File -ErrorAction SilentlyContinue |
        Where-Object { $extensions -contains $_.Extension.ToLowerInvariant() }

    if (-not $files) {
        throw 'No installer artifacts found at the top level of apps/desktop/release.'
    }

    foreach ($f in $files) {
        Copy-Item $f.FullName -Destination $staging -Force
        Write-Host ("staged: {0} ({1} MB)" -f $f.Name, [math]::Round($f.Length / 1MB))
    }

    # GitHub caps ONE release asset at 2 GiB; split anything larger into
    # ordered parts. Joining restores the exact bytes, so the MSIX signature
    # stays valid.
    $limit = 2147483648
    $partBudget = 1900MB
    $bufferSize = 64MB

    foreach ($f in (Get-ChildItem $staging -File | Where-Object { $_.Length -ge $limit })) {
        $source = [IO.File]::OpenRead($f.FullName)
        $buffer = New-Object byte[] $bufferSize

        try {
            $part = 1

            do {
                $target = [IO.File]::Create((Join-Path $staging ('{0}.part{1:00}' -f $f.Name, $part)))

                try {
                    $written = 0L

                    while ($written -lt $partBudget -and $source.Position -lt $source.Length) {
                        $want = [Math]::Min($buffer.Length, $partBudget - $written)
                        $read = $source.Read($buffer, 0, [int]$want)

                        if ($read -le 0) { break }

                        $target.Write($buffer, 0, $read)
                        $written += $read
                    }
                } finally {
                    $target.Dispose()
                }

                $part += 1
            } while ($source.Position -lt $source.Length)
        } finally {
            $source.Dispose()
        }

        Remove-Item $f.FullName -Force
        Write-Host ("split: {0} into {1} parts" -f $f.Name, ($part - 1))
    }

    Get-ChildItem $staging -File | Where-Object { $_.Name -notin @('SHA256SUMS.txt', 'join-parts.ps1') } |
        ForEach-Object { "$((Get-FileHash -Algorithm SHA256 $_.FullName).Hash.ToLower())  $($_.Name)" } |
        Set-Content -Path (Join-Path $staging 'SHA256SUMS.txt') -Encoding utf8

    if ($NoUpload) {
        Write-Host "Artifacts staged in $staging (no upload: -NoUpload)." -ForegroundColor Yellow
        return
    }

    Write-Host "== Publishing $Tag to $(gh repo view --json nameWithOwner -q .nameWithOwner)" -ForegroundColor Cyan
    $notes = @"
Full Windows release of the fork (CLI/gateway + desktop).

Overwrite install (in place, keeps your config and data):
  - CLI/gateway: re-run the bootstrap installer over the existing checkout, or ``hermes update``
  - Desktop: the app's own updater (MSIX / Update.appinstaller)
"@
    # The staged tree, not the pre-split file list: oversized installers were
    # replaced by their parts (plus the manifest) above.
    $upload = Get-ChildItem $staging -File | ForEach-Object { $_.FullName }

    gh release view $Tag *> $null

    if ($LASTEXITCODE -eq 0) {
        gh release upload $Tag --clobber $upload
        if ($LASTEXITCODE -ne 0) { throw 'gh release upload failed' }
    } else {
        $ghArgs = @('release', 'create', $Tag, '--title', "Hermes $Tag", '--notes', $notes)

        if ($Draft) { $ghArgs += '--draft' }

        $ghArgs += $upload
        gh @ghArgs
        if ($LASTEXITCODE -ne 0) { throw 'gh release create failed' }
    }
} finally {
    Pop-Location
}
