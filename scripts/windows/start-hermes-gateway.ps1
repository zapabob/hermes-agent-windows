[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$HermesRoot,
    [string]$HermesHome = $env:HERMES_HOME
)
$ErrorActionPreference = 'Stop'
if (-not $HermesRoot) { $HermesRoot = Join-Path $PSScriptRoot '..\..' }
$root = (Resolve-Path -LiteralPath $HermesRoot).Path
$launcher = (Resolve-Path -LiteralPath (Join-Path $root '.hermes\bin\hermes.exe')).Path
if ($PSCmdlet.ShouldProcess($launcher, 'Start Hermes gateway')) {
    if ($HermesHome) { $env:HERMES_HOME = $HermesHome }
    Start-Process -FilePath $launcher -WorkingDirectory $root -ArgumentList @('gateway', 'run') -WindowStyle Hidden
}
