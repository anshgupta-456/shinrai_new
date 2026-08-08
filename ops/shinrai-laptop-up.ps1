#Requires -Version 5.1
param(
  [switch]$Status,
  [switch]$DownFactory,
  [switch]$WithQwen,
  [string]$H200Host = ""
)

$ErrorActionPreference = "Stop"
if (-not $H200Host) {
  if ($env:H200_SSH_HOST) { $H200Host = $env:H200_SSH_HOST }
  else { $H200Host = "anshgupta456ansh@192.168.2.69" }
}

$stack = Join-Path $PSScriptRoot "shinrai-stack-up.ps1"
if (-not (Test-Path $stack)) { throw "missing $stack" }

Write-Host "SHINRAI LAPTOP UP - one command" -ForegroundColor Cyan
Write-Host "  tunnels + Core/FE/Hermes/GBrain + Factory CAD" -ForegroundColor DarkGray
Write-Host "  Qwen auto-warm agent :8098 (starts H200 :8009 when VLM needed)" -ForegroundColor DarkGray
Write-Host "  H200 first: bash ops/shinrai-h200-up.sh" -ForegroundColor DarkGray
Write-Host ""

$argList = @()
if ($DownFactory) { $argList += "-DownFactory" }
elseif ($Status) { $argList += "-Status" }
else { $argList += "-Up" }
# WithQwen kept for back-compat; stack always enables auto-warm + :8009 tunnel.
if ($WithQwen) { $argList += "-WithQwen" }
$argList += "-H200Host"
$argList += $H200Host

& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $stack @argList
exit $LASTEXITCODE
