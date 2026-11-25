#Requires -Version 5.1
<#
.SYNOPSIS
  Logon bring-up for the SHINRAI laptop stack (survives reboots).

.DESCRIPTION
  Registered as a Scheduled Task at logon by ops/shinrai-autostart.ps1. A thin wrapper around THE one
  command, ops/shinrai-laptop-plane-up.sh, which starts the GPU box's model plane, the tunnel, every
  sidecar, the three Hermes runtimes, Core, the Factory docker stack and the FE, and ends by asking the
  Factory container whether every port it calls answers. What "healthy" means lives THERE and nowhere
  else; nothing about service start-up is duplicated here.

  What this adds is what only a reboot needs:

    1. Waits for Docker Desktop - but only when something is starting it. A logon task fires long before
       the engine accepts connections; when Docker Desktop does not start at sign-in at all (its own setting),
       there is nothing to wait for, and the Factory stack is reported DOWN until it runs (-StartDocker
       launches it instead).
    2. RETRIES the one command until it reports a complete plane. The VPN to the GPU box is usually not
       up the moment the desktop appears. The command is idempotent (a healthy port is skipped), so
       running it again is safe, and it is what finishes the job once the VPN arrives. An attempt that
       overruns (a laptop that slept mid-attempt) has its own process tree stopped and is retried; the
       servers it started run outside that tree.

  First real reboot, 2026-10-06: Docker Desktop did not start, the laptop slept three minutes into the first
  attempt, and the wrapper of that day gave up after the one overrunning attempt - Corporate came back without
  its FE or Hermes. Each of those three is handled above, and the one command now starts the FE before the
  Factory stack and skips that stack at once when the engine is unreachable.
    3. Verifies (ops/shinrai-verify.ps1) and backs up the blob store (ops/shinrai-backup-data.ps1).
       An unattended boot has nobody watching, so all of it is written to
       %USERPROFILE%\.shinrai\stack\boot.log - read that first when the app looks wrong after a restart.

  The bring-up is launched by Invoke-ShinraiBash (ops/shinrai-common.ps1): output to files, wait for the
  launcher only. Never pipe it through a PowerShell pipeline. Its servers inherit the pipe, the pipeline
  never ends, and the task sits in "Running" while verification and backup silently never run. That
  happened for four hours on 2026-10-04, and the newest data backup was then five weeks old.

  The GPU box comes from -ModelHost, $env:SHINRAI_MODEL_HOST, or %USERPROFILE%\.shinrai\model-host.

.PARAMETER DelaySeconds
  Grace period before probing Docker. Default 30.

.PARAMETER SkipDockerWait
  Skip the Docker readiness wait (for running this by hand).

.PARAMETER ModelHost
  user@host of the GPU box. Default: see above.

.PARAMETER MaxAttempts
  How many times to run the one command before giving up. Default 40, with -RetrySeconds between
  (about an hour). It is cheap: a healthy port is skipped, and a dead box fails an ssh in ten seconds.

.PARAMETER RetrySeconds
  Pause between attempts. Default 90.

.PARAMETER AttemptTimeoutMinutes
  An attempt still running after this long has its own process tree stopped (its servers run outside it and
  are untouched) and the loop retries. Default 30. Usually it means the laptop slept: Modern Standby pauses the
  attempt while the wall clock runs on.

.PARAMETER StartDocker
  Launch Docker Desktop when it is not running. Off by default: on a machine where Docker Desktop does not
  start at sign-in, that is the operator's choice. Without it the Factory stack is reported DOWN until Docker
  Desktop runs, and the rest of the plane comes up regardless.
#>
param(
    [int]$DelaySeconds = 30,
    [switch]$SkipDockerWait,
    [switch]$StartDocker,
    [string]$ModelHost = "",
    [int]$MaxAttempts = 40,
    [int]$RetrySeconds = 90,
    [int]$AttemptTimeoutMinutes = 30,
    # Run even when this boot's plane was already brought up (the task's delayed second trigger skips it otherwise).
    [switch]$Force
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

try { . (Join-Path $PSScriptRoot "shinrai-common.ps1") }
catch { Say "FATAL cannot load ops\shinrai-common.ps1: $($_.Exception.Message)"; exit 1 }

try {
    $ModelHost = Get-ShinraiModelHost -Explicit $ModelHost
    [void](Get-ShinraiGitBash)
}
catch { Say "FATAL $($_.Exception.Message)"; exit 1 }
if (-not $ModelHost) {
    Say "FATAL no GPU box configured. Run: powershell -File ops\shinrai-autostart.ps1 -Install -ModelHost user@host   (or set SHINRAI_MODEL_HOST)"
    exit 1
}
Say "model host: $ModelHost"

$planeScript = Join-Path $Repo "ops\shinrai-laptop-plane-up.sh"
if (-not (Test-Path -LiteralPath $planeScript)) { Say "FATAL missing $planeScript"; exit 1 }

# The task has a second logon trigger five minutes later, for a first run that was killed before it could start
# (2026-11-25: PowerShell died at 10:02:57 before writing a line, nothing retried, and the stack stayed down until
# 15:05). When the first run already brought the plane up for this boot, the second has nothing to do.
$bootMarker = Get-ShinraiBootMarker
if (-not $Force -and (Test-Path -LiteralPath $bootMarker)) {
    Say ("this boot's plane was already brought up at {0} - nothing to do (ops\shinrai-autostart.ps1 -RunNow runs it again)" -f (Get-Item -LiteralPath $bootMarker).LastWriteTime)
    exit 0
}

# -- 1. Docker ---------------------------------------------------------------------------------
if (-not $SkipDockerWait) {
    Say "waiting ${DelaySeconds}s for the desktop session to settle"
    Start-Sleep -Seconds $DelaySeconds

    if (-not (Get-Command docker.exe -ErrorAction SilentlyContinue)) {
        Say "WARN docker.exe not found - the Factory stack will be reported DOWN"
    }
    else {
        if ($StartDocker -and -not (Test-ShinraiDockerDesktopRunning)) {
            $app = Get-ShinraiDockerDesktop
            if ($app) { Say "starting Docker Desktop ($app) - this task was installed with -StartDocker"; Start-Process -FilePath $app | Out-Null }
            else { Say "WARN -StartDocker: the Docker Desktop app was not found" }
        }
        # Only wait for an engine that something is starting. MEASURED 2026-10-06: Docker Desktop does not start
        # at sign-in on this machine (its own setting), and the old unconditional 5-minute wait only delayed
        # everything else.
        $seen = $false
        for ($i = 0; $i -lt 12 -and -not $seen; $i++) {
            if (Test-ShinraiDockerDesktopRunning) { $seen = $true } else { Start-Sleep -Seconds 5 }
        }
        if (-not $seen) {
            Say "Docker Desktop is not running and nothing started it at sign-in - not waiting for it. The Factory stack is reported DOWN until it runs; the rest comes up regardless."
        }
        else {
            $ready = $false
            for ($i = 0; $i -lt 30 -and -not $ready; $i++) {
                if (Test-ShinraiDockerEngine) { $ready = $true } else { Start-Sleep -Seconds 5 }
            }
            if ($ready) { Say "docker engine ready" }
            else { Say "WARN docker engine not ready yet - the Factory stack will be reported DOWN and retried" }
        }
    }
}

# Defensive: a leftover local `shinrai-gbrain` container answers /health on :8210 with an EMPTY brain, and
# the one command would then skip starting the real GBrain ("already healthy"). Answers come back
# ungrounded, with no error anywhere. The installer sets its restart policy to "no"; this covers a
# container that is already running.
$docker = (Get-Command docker.exe -ErrorAction SilentlyContinue).Source
if ($docker -and (Test-ShinraiDockerEngine)) {
    $running = (& $docker ps --filter "name=shinrai-gbrain" --format "{{.Names}}" 2>$null) -join ""
    if ($running -match "shinrai-gbrain") {
        Say "stopping the leftover shinrai-gbrain container (it would shadow the real GBrain on :8210)"
        & $docker stop shinrai-gbrain 2>&1 | Out-Null
        Start-Sleep -Seconds 2
    }
}

# Per-attempt output files accumulate; keep the newest 20. A server that inherited a handle on one can
# pin it, so a failed delete is fine.
Get-ChildItem -LiteralPath $LogDir -Filter "plane-up-*.log" -File -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -Skip 20 |
    ForEach-Object { try { [System.IO.File]::Delete($_.FullName) } catch { } }

# -- 2. the one command, until the plane is complete -------------------------------------------
$planeUp = $false
$boxUp = $false
$lastDown = @()
$attempt = 0
while (-not $planeUp -and $attempt -lt $MaxAttempts) {
    $attempt++
    # A fresh pair of files per attempt: a server the previous attempt started may still hold its
    # inherited handle on the old pair, and Start-Process cannot truncate a file that is held open.
    $tag = "{0}-a{1}" -f (Get-Date -Format "yyyyMMdd-HHmmss"), $attempt
    $outFile = Join-Path $LogDir "plane-up-$tag.out.log"
    $errFile = Join-Path $LogDir "plane-up-$tag.err.log"

    # Once the box step has succeeded, later attempts skip it: the box keeps running and the tunnel loop heals
    # by itself, so re-warming the shared GPU box on every retry would only load it.
    $planeArgs = @()
    if ($boxUp) { $planeArgs += "--no-remote" }

    Say ("bring-up attempt {0}/{1}: ops/shinrai-laptop-plane-up.sh {2}" -f $attempt, $MaxAttempts, ($planeArgs -join " "))
    $r = Invoke-ShinraiBash -Script $planeScript -ScriptArgs $planeArgs -WorkDir $Repo -OutFile $outFile -ErrFile $errFile `
        -Environment @{ SHINRAI_MODEL_HOST = $ModelHost } -TimeoutMinutes $AttemptTimeoutMinutes `
        -OnHeartbeat { param($sec) Say ("  still running after {0}s - {1}" -f $sec, ((Get-ShinraiTail $outFile 1) -join "")) }

    if ($r.TimedOut) {
        # Usually the laptop slept: Modern Standby pauses the attempt while the wall clock runs on. Stopping the
        # attempt's OWN tree is safe (its servers run outside it - Stop-ShinraiProcessTree), and retrying is how
        # the rest of the plane still comes up. Abandoning the loop here left Corporate without its FE after the
        # 2026-10-06 reboot.
        $stopped = Stop-ShinraiProcessTree -ProcessId $r.ProcessId
        Say "WARN attempt $attempt did not finish within $AttemptTimeoutMinutes min (did the laptop sleep?) - stopped its $stopped process(es); the servers it started run outside it and are untouched"
    }
    else {
        # The script's own definition of success: it prints this marker only when EVERY port in its plane
        # table answers. The exit code alone is not trusted - see Invoke-ShinraiBash for the 5.1 quirk.
        $planeUp = [bool](Select-String -LiteralPath $outFile -Pattern "SHINRAI_LAPTOP_PLANE_UP_DONE" -Quiet)
        if (-not $boxUp -and (Select-String -LiteralPath $outFile -Pattern "\[ok\] box plane up" -Quiet)) { $boxUp = $true }
        $tail = Get-ShinraiTail $outFile 40
        $lastDown = @($tail | Where-Object { $_ -match '\sDOWN\s*$' } | ForEach-Object { ($_.Trim() -split '\s+')[1] })
        Say ("attempt {0} finished: exit={1}, plane complete={2}" -f $attempt, $r.ExitCode, $planeUp)
        # Everything from the first and the last attempt; one line from the ones in between, so a long wait for
        # the VPN or for Docker does not bury the log.
        if ($attempt -eq 1 -or $planeUp -or $attempt -ge $MaxAttempts) {
            foreach ($l in $tail) { Say "    $l" }
            $errTail = Get-ShinraiTail $errFile 10
            if ($errTail.Count -gt 0) {
                Say "    -- stderr --"
                foreach ($l in $errTail) { Say "    $l" }
            }
        }
        else {
            Say ("    still DOWN: {0}" -f ($lastDown -join ", "))
        }
    }

    if (-not $planeUp -and $attempt -lt $MaxAttempts) {
        Say "plane not complete (VPN to the GPU box, or Docker, still coming up?) - retrying in ${RetrySeconds}s"
        Start-Sleep -Seconds $RetrySeconds
    }
}

if ($planeUp) { Say "plane COMPLETE after $attempt attempt(s)" }
if ($planeUp) { Set-ShinraiBootDone $bootMarker }
if (-not $planeUp) {
    Say ("plane INCOMPLETE after {0} attempt(s); still DOWN: {1}" -f $attempt, ($lastDown -join ", "))
    Say "fix the cause, then run by hand:  SHINRAI_MODEL_HOST=$ModelHost bash ops/shinrai-laptop-plane-up.sh   (or: ops\shinrai-autostart.ps1 -RunNow)"
}

# -- 3. prove it WORKS, not just that ports are open --------------------------------------------
# Runs in this process (not a child through a pipeline): it starts nothing long-lived, and a
# crash here must not cost the backup below.
$verifyCode = $null
$verify = Join-Path $PSScriptRoot "shinrai-verify.ps1"
if (Test-Path -LiteralPath $verify) {
    Say "running post-boot verification"
    try { & $verify *> $null; $verifyCode = $LASTEXITCODE }
    catch { Say "WARN verification crashed: $($_.Exception.Message)" }
    foreach ($l in (Get-ShinraiTail (Join-Path $LogDir "verify-latest.log") 60)) { Say "    $l" }
    if ($verifyCode -ne 0) { Say "WARN verification reported failures (above, and in verify-latest.log)" }
}

# -- 4. back up the source data ------------------------------------------------------------------
# The blob store is the one thing in this system with no second copy and nothing to rebuild it from:
# code is in GitHub, weights are re-downloadable, the retrieval index is derived FROM these bytes.
# Cheap enough for every logon (a few MB, 10 kept); each archive is read back before it counts.
# This is a LOCAL archive only. The script's second-machine copy (-ToH200) is deliberately not used:
# that host is retired, and where an off-machine copy of personal documents should go is the
# operator's decision to make, not a default to bake into a logon task.
$backupCode = $null
$backup = Join-Path $PSScriptRoot "shinrai-backup-data.ps1"
if (Test-Path -LiteralPath $backup) {
    Say "backing up the blob store + catalog"
    try {
        $backupLines = & $backup *>&1 | ForEach-Object { "$_" }
        $backupCode = $LASTEXITCODE
        foreach ($l in $backupLines) { Say "    $l" }
    }
    catch { Say "WARN data backup crashed: $($_.Exception.Message)" }
    if ($backupCode -ne 0) { Say "WARN data backup reported a problem (above)" }
}

Say ("==== SHINRAI boot done: plane={0} verify={1} backup={2} ====" -f $(if ($planeUp) { "COMPLETE" } else { "INCOMPLETE" }), $verifyCode, $backupCode)
exit $(if ($planeUp) { 0 } else { 1 })
