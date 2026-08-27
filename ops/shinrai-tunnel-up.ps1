#Requires -Version 5.1
<#
.SYNOPSIS
  STEP 2 — SSH tunnel laptop ↔ H200 (1-GPU plane). Reconnects with -Watch.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File ops\shinrai-tunnel-up.ps1
  powershell -ExecutionPolicy Bypass -File ops\shinrai-tunnel-up.ps1 -Watch
  powershell -ExecutionPolicy Bypass -File ops\shinrai-tunnel-up.ps1 -Stop
#>
param(
  [switch]$Watch,
  [switch]$Stop,
  [switch]$ExtraGpu,
  [string]$H200Host = ""
)

$ErrorActionPreference = "Stop"
$tunnel = Join-Path $PSScriptRoot "h200-spark-laptop-tunnel.ps1"
if (-not (Test-Path $tunnel)) { throw "missing $tunnel" }

$argList = @()
if ($Stop) { $argList += "-Stop" }
elseif ($Watch) { $argList += "-Watch" }
if ($ExtraGpu) { $argList += "-ExtraGpu" }
if ($H200Host) { $argList += @("-H200Host", $H200Host) }

Write-Host "SHINRAI STEP 2 - TUNNEL" -ForegroundColor Cyan
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $tunnel @argList
exit $LASTEXITCODE
