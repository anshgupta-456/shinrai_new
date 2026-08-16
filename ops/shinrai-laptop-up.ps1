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

Write-Host "SHINRAI STEP 2 - LAPTOP UP" -ForegroundColor Cyan
Write-Host "  [1] SSH tunnels to H200 (Spark/OCR/ASR + :8009/:8005)" -ForegroundColor DarkGray
Write-Host "  [2] VLM auto-warm agent :8098 (/warm + /warm-12b)" -ForegroundColor DarkGray
Write-Host "  [3] Core/FE/Hermes/GBrain + Factory CAD" -ForegroundColor DarkGray
Write-Host "  Prerequisite: STEP 1 on H200 -> bash ops/shinrai-h200-up.sh" -ForegroundColor DarkGray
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
