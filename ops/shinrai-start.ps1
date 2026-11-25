#Requires -Version 5.1
<#
.SYNOPSIS
  Start (or check, or stop) the whole SHINRAI stack by hand, with the progress on screen.

.DESCRIPTION
  The front door for a person: SHINRAI-START.cmd in the repo root runs this. It adds nothing of its own to
  what "up" means. It runs THE one command, ops/shinrai-laptop-plane-up.sh, which

    * brings the GPU box's model plane up and warms it (models, embed, rerank, OCR, parsing, speech-to-text),
    * starts the agent runtimes on the box (the Hermes runtimes, and the Shinrai Harness gateway when Core's
      Corporate runtime URL names :8811),
    * opens the self-healing tunnel to the box (every forward, and the reverse forward for the read channel),
    * starts what holds the data here (GBrain, Core) and the web UI,

  and ends with one table of every port. A port that already answers is left alone, so running it again is
  always safe and is the fix for a half-started stack.

  The unattended twin is the logon task (ops/shinrai-autostart.ps1 -Install): same command, plus retries
  until the VPN is up, verification and the data backup. This file is for when someone is watching.

  The bring-up runs through Invoke-ShinraiBash (ops/shinrai-common.ps1): output to files, wait for the
  launcher only. Never through a PowerShell pipeline - the servers it starts inherit the pipe and the
  pipeline never ends.

  Keep every string literal in this file ASCII: Windows PowerShell 5.1 reads a BOM-less file as ANSI.

.PARAMETER Mode
  up (default) | status | stop.  stop ends the laptop side only; the GPU box is left running.

.PARAMETER ModelHost
  user@host of the GPU box. Default: $env:SHINRAI_MODEL_HOST, then %USERPROFILE%\.shinrai\model-host.

.PARAMETER NoRemote
  Do not touch the box's model plane (it is already up, or it is not ours to start).
#>
param(
    [ValidateSet("up", "status", "stop")][string]$Mode = "up",
    [string]$ModelHost = "",
    [switch]$NoRemote
)

$ErrorActionPreference = "Continue"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$LogDir = Join-Path $env:USERPROFILE ".shinrai\stack"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

try { . (Join-Path $PSScriptRoot "shinrai-common.ps1") }
catch { Write-Host ("FATAL cannot load ops\shinrai-common.ps1 - " + $_.Exception.Message) -ForegroundColor Red; exit 1 }

try {
    $ModelHost = Get-ShinraiModelHost -Explicit $ModelHost
    [void](Get-ShinraiGitBash)
}
catch { Write-Host ("FATAL " + $_.Exception.Message) -ForegroundColor Red; exit 1 }

$planeScript = Join-Path $Repo "ops\shinrai-laptop-plane-up.sh"
if (-not (Test-Path -LiteralPath $planeScript)) { Write-Host "FATAL missing $planeScript" -ForegroundColor Red; exit 1 }

$planeArgs = @()
switch ($Mode) {
    "status" { $planeArgs += "--status" }
    "stop"   { $planeArgs += "--stop" }
    default {
        if (-not $ModelHost) {
            Write-Host "FATAL no GPU box configured. Set it once with:" -ForegroundColor Red
            Write-Host "      powershell -File ops\shinrai-autostart.ps1 -Install -ModelHost user@host"
            Write-Host "      (or set SHINRAI_MODEL_HOST for this window)"
            exit 1
        }
        if ($NoRemote) { $planeArgs += "--no-remote" }
    }
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$out = Join-Path $LogDir "start-$stamp.out.log"
$err = Join-Path $LogDir "start-$stamp.err.log"

Write-Host ""
Write-Host "==== SHINRAI $Mode ====" -ForegroundColor Cyan
if ($ModelHost) { Write-Host "  GPU box : $ModelHost" }
Write-Host "  log     : $out"
Write-Host ""

# Print what the one command has written since the last look. The files are still being written, so read
# them shared and remember how far we got.
$script:shown = 0
function Show-NewLines {
    $lines = @(Get-ShinraiTail -Path $out -Lines 100000)
    for ($i = $script:shown; $i -lt $lines.Count; $i++) {
        $line = $lines[$i]
        if ($line -match '\[FAIL\]| DOWN\s*$') { Write-Host $line -ForegroundColor Red }
        elseif ($line -match '\[WARN\]|\[warn\]') { Write-Host $line -ForegroundColor Yellow }
        elseif ($line -match '\[ok\]| UP\s*$') { Write-Host $line -ForegroundColor Green }
        else { Write-Host $line }
    }
    $script:shown = $lines.Count
}

$envForPlane = @{}
if ($ModelHost) { $envForPlane["SHINRAI_MODEL_HOST"] = $ModelHost }

$r = Invoke-ShinraiBash -Script $planeScript -ScriptArgs $planeArgs -WorkDir $Repo `
    -OutFile $out -ErrFile $err -Environment $envForPlane `
    -TimeoutMinutes 30 -HeartbeatSeconds 2 -OnHeartbeat { param($elapsed) Show-NewLines }
Show-NewLines

$errLines = @(Get-ShinraiTail -Path $err -Lines 40)
if ($errLines.Count -gt 0) {
    Write-Host ""
    Write-Host "---- messages ----" -ForegroundColor Yellow
    $errLines | ForEach-Object { Write-Host $_ -ForegroundColor Yellow }
}

Write-Host ""
if ($r.TimedOut) {
    Write-Host "Still running after 30 minutes (did the laptop sleep?). Run this again: healthy ports are skipped." -ForegroundColor Yellow
    exit 2
}
if ($Mode -eq "up") {
    if ($r.ExitCode -eq 0) {
        Write-Host "SHINRAI is up.  Open http://127.0.0.1:3137/login" -ForegroundColor Green
    }
    else {
        Write-Host "Some ports are DOWN (see the table above). Check the VPN to the GPU box, then run this again:" -ForegroundColor Yellow
        Write-Host "healthy ports are skipped, so a second run only starts what is missing." -ForegroundColor Yellow
    }
}
exit ([int]$r.ExitCode)
