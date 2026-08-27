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

Write-Host "SHINRAI STEP 3 - LAPTOP PRODUCT PLANE" -ForegroundColor Cyan
Write-Host "  Core :3001 · FE :3137 (all 3 SKUs) · Factory CAD" -ForegroundColor DarkGray
Write-Host "  Hermes/GBrain/Spark/OCR via tunnel (H200). No second GPU." -ForegroundColor DarkGray
Write-Host "  Prerequisite: STEP 1 bash ops/shinrai-h200-up.sh" -ForegroundColor DarkGray
Write-Host "                STEP 2 powershell -File ops/shinrai-tunnel-up.ps1" -ForegroundColor DarkGray
Write-Host ""

$argList = @()
if ($DownFactory) { $argList += "-DownFactory" }
elseif ($Status) { $argList += "-Status" }
else { $argList += "-Up" }
if ($WithQwen) { $argList += "-WithQwen" }
$argList += "-H200Host"
$argList += $H200Host

& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $stack @argList
exit $LASTEXITCODE
