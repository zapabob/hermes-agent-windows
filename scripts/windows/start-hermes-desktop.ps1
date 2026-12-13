# Windows shortcuts created by the previous desktop installer pass these paths.
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$HermesRoot,
    [string]$Cwd,
    [string]$HermesHome = $env:HERMES_HOME,
    [switch]$ForceLocalSpawn
)
$ErrorActionPreference = 'Stop'
if (-not $HermesRoot) { $HermesRoot = Join-Path $PSScriptRoot '..\..' }
$root = (Resolve-Path -LiteralPath $HermesRoot).Path
if (-not $Cwd) { $Cwd = $root }
$working = (Resolve-Path -LiteralPath $Cwd).Path
$desktop = Join-Path $root 'apps\desktop'
$exe = Join-Path $desktop 'release-restored\win-unpacked\Hermes.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
    $exe = Join-Path $desktop 'release\win-unpacked\Hermes.exe'
}
$exe = (Resolve-Path -LiteralPath $exe).Path
if ($PSCmdlet.ShouldProcess($exe, 'Open Hermes Desktop')) {
    if ($HermesHome) { $env:HERMES_HOME = $HermesHome }
    $env:HERMES_DESKTOP_HERMES_ROOT = $root
    $env:HERMES_DESKTOP_CWD = $working
    $env:PYTHONUTF8 = '1'
    if ($ForceLocalSpawn) {
        Remove-Item Env:HERMES_DESKTOP_REMOTE_URL, Env:HERMES_DESKTOP_REMOTE_TOKEN -ErrorAction SilentlyContinue
    }
    # Leave single-instance handling and profile ownership to Electron.
    Start-Process -FilePath $exe -WorkingDirectory $root -WindowStyle Normal
}
