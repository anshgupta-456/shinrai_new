#Requires -Version 5.1
<#
.SYNOPSIS
  Logon bring-up for the SHINRAI laptop stack (survives reboots).

.DESCRIPTION
  Registered as a Scheduled Task at logon by ops/shinrai-autostart.ps1. Does the
  two things a reboot needs that the interactive path does not:

    1. WAITS for Docker Desktop + networking to settle. A logon task fires long
       before the Docker engine accepts connections; starting Factory compose
       against a cold engine fails and leaves the stack half-up.

    2. Delegates everything else to ops/shinrai-stack-up.ps1 -Up, which stays
       the single source of truth for what a healthy stack is. Nothing about
       service start-up is duplicated here.

  THE PORT RACE this exists to avoid: the local `shinrai-gbrain` container and
  the H200 SSH tunnel both want 127.0.0.1:8210. On a reboot Docker restores its
  containers before any tunnel exists, so the EMPTY local brain wins the port
  and every answer comes back ungrounded — with no error anywhere. The installer
  sets that container to restart=no so the tunnel always wins; this script also
  stops it defensively if it is holding the port when we start.

.PARAMETER DelaySeconds
  Grace period before probing Docker. Default 30.

.PARAMETER SkipDockerWait
  Skip the Docker readiness wait (for running this by hand).
#>
param(
    [int]$DelaySeconds = 30,
    [switch]$SkipDockerWait
)

$ErrorActionPreference = "Continue"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$LogDir = Join-Path $env:USERPROFILE ".shinrai\stack"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Log = Join-Path $LogDir "boot.log"

function Say($msg) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Write-Host $line
    Add-Content -Path $Log -Value $line -Encoding utf8
}

Say "==== SHINRAI boot start (repo=$Repo) ===="

if (-not $SkipDockerWait) {
    Say "waiting ${DelaySeconds}s for the desktop session to settle"
    Start-Sleep -Seconds $DelaySeconds

    $docker = (Get-Command docker.exe -ErrorAction SilentlyContinue).Source
    if ($docker) {
        $ready = $false
        for ($i = 0; $i -lt 60; $i++) {
            & $docker info 2>&1 | Out-Null
            if ($LASTEXITCODE -eq 0) { $ready = $true; break }
            Start-Sleep -Seconds 5
        }
        if ($ready) { Say "docker engine ready" }
        else { Say "WARN docker engine not ready after 5min - Factory CAD may be skipped" }
    }
    else {
        Say "WARN docker.exe not found - Factory CAD will be skipped"
    }
}

# Defensive: never let the empty local brain hold the tunnel's port.
$docker = (Get-Command docker.exe -ErrorAction SilentlyContinue).Source
if ($docker) {
    $running = (& $docker ps --filter "name=shinrai-gbrain" --format "{{.Names}}" 2>$null) -join ""
    if ($running -match "shinrai-gbrain") {
        Say "stopping local shinrai-gbrain (it would shadow the H200 brain on :8210)"
        & $docker stop shinrai-gbrain 2>&1 | Out-Null
        Start-Sleep -Seconds 2
    }
}

$stackUp = Join-Path $Repo "ops\shinrai-stack-up.ps1"
if (-not (Test-Path $stackUp)) {
    Say "FATAL missing $stackUp"
    exit 1
}

Say "delegating to shinrai-stack-up.ps1 -Up"
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $stackUp -Up *>&1 |
    ForEach-Object { Add-Content -Path $Log -Value $_ -Encoding utf8; Write-Host $_ }
$code = $LASTEXITCODE

# Prove it WORKS, not just that ports are open — an unattended boot has nobody
# watching, so the evidence has to be written down. verify-latest.log is the
# first thing to read if the app looks wrong after a restart.
$verify = Join-Path $Repo "ops\shinrai-verify.ps1"
if (Test-Path $verify) {
    Say "running post-boot verification"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $verify *>&1 |
        ForEach-Object { Add-Content -Path $Log -Value $_ -Encoding utf8; Write-Host $_ }
    $verifyCode = $LASTEXITCODE
    if ($verifyCode -ne 0) { Say "WARN verification reported failures (see verify-latest.log)" }
}

# Back up the source data. The blob store is the one thing in this system with
# no second copy and nothing to rebuild it from: code is in GitHub, weights are
# re-downloadable, the retrieval index is derived FROM these bytes. Cheap enough
# to do on every logon (a few MB, 10 kept), and the archive is verified readable
# before it counts as one.
$backup = Join-Path $Repo "ops\shinrai-backup-data.ps1"
if (Test-Path $backup) {
    Say "backing up the blob store + catalog"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $backup -ToH200 *>&1 |
        ForEach-Object { Add-Content -Path $Log -Value $_ -Encoding utf8; Write-Host $_ }
    if ($LASTEXITCODE -ne 0) { Say "WARN data backup reported a problem (see above)" }
}

Say "==== SHINRAI boot done (stack-up exit=$code) ===="
exit $code
