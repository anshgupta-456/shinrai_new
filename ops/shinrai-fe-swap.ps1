<#
.SYNOPSIS
  Swap the page server's build for a staged one (built on the GPU box) and start it through the one command.
  Producer: SHRISTYVERSE G.K (JAPAN) / Shristyverse G.K.

.DESCRIPTION
  Called by ops/shinrai-fe-build-on-box.sh after it has fetched the box's build into frontend/.next-box.
  Stops only the :3137 process tree, keeps the current build at %USERPROFILE%\.shinrai\stack\next-previous (outside
  the repo), moves the staged build in, and starts what is down with ops/shinrai-start.ps1 -Mode up -NoRemote,
  detached (WMI), so the page server does not die with the calling session. If /login does not answer within three
  minutes, the previous build is put back and started again.
  Moves are retried: a freshly extracted folder can be held open for a moment (2026-11-26: a rename failed once and
  left no build in place).
#>
param([switch]$Restore)

$ErrorActionPreference = "Stop"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Fe = Join-Path $Repo "projects\shinrai\frontend"
$Live = Join-Path $Fe ".next"
$Staged = Join-Path $Fe ".next-box"
$Previous = Join-Path $env:USERPROFILE ".shinrai\stack\next-previous"

function Stop-PageServer {
    $l = Get-NetTCPConnection -LocalPort 3137 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $l) { return }
    $cur = Get-CimInstance Win32_Process -Filter "ProcessId=$($l.OwningProcess)"
    while ($true) {
        $par = Get-CimInstance Win32_Process -Filter "ProcessId=$($cur.ParentProcessId)" -ErrorAction SilentlyContinue
        if (-not $par -or $par.CommandLine -notmatch 'next|node|npx|nohup|start-fe') { break }
        $cur = $par
    }
    taskkill /T /F /PID $cur.ProcessId | Out-Null
    Start-Sleep 3
}

function Move-WithRetry([string]$From, [string]$To) {
    for ($i = 0; $i -lt 20; $i++) {
        try { Move-Item -LiteralPath $From -Destination $To -Force; return }
        catch { Start-Sleep -Milliseconds 750 }
    }
    throw "could not move $From to $To"
}

function Start-Plane {
    $su = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow=[uint16]0}
    $start = Join-Path $Repo "ops\shinrai-start.ps1"
    Invoke-CimMethod Win32_Process -MethodName Create -Arguments @{
        CommandLine = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$start`" -Mode up -NoRemote"
        CurrentDirectory = $Repo
        ProcessStartupInformation = $su
    } | Out-Null
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep 3
        try { if ((Invoke-WebRequest http://127.0.0.1:3137/login -UseBasicParsing -TimeoutSec 4).StatusCode -eq 200) { return $true } } catch { }
    }
    return $false
}

if ($Restore) {
    if (-not (Test-Path (Join-Path $Previous "BUILD_ID"))) { Write-Host "no previous build at $Previous"; exit 1 }
    Stop-PageServer
    if (Test-Path $Live) { Remove-Item -LiteralPath $Live -Recurse -Force }
    Move-WithRetry $Previous $Live
    if (Start-Plane) { Write-Host "previous build restored and serving"; exit 0 }
    Write-Host "previous build restored but the page server does not answer"; exit 1
}

if (-not (Test-Path (Join-Path $Staged "BUILD_ID"))) { Write-Host "no staged build at $Staged"; exit 1 }
$new = (Get-Content (Join-Path $Staged "BUILD_ID") -Raw).Trim()
Stop-PageServer
if (Test-Path $Previous) { Remove-Item -LiteralPath $Previous -Recurse -Force }
New-Item -ItemType Directory -Force -Path (Split-Path $Previous) | Out-Null
if (Test-Path $Live) { Move-WithRetry $Live $Previous }
Move-WithRetry $Staged $Live
if (Start-Plane) { Write-Host "box build $new serving on :3137 (previous build kept at $Previous)"; exit 0 }

Write-Host "box build $new does not answer - putting the previous build back"
Stop-PageServer
Remove-Item -LiteralPath $Live -Recurse -Force
Move-WithRetry $Previous $Live
if (Start-Plane) { Write-Host "previous build restored and serving" } else { Write-Host "previous build restored but the page server does not answer" }
exit 1
