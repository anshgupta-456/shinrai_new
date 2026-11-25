#Requires -Version 5.1
<#
.SYNOPSIS
  Install / remove the Scheduled Task that brings SHINRAI up at logon.

.DESCRIPTION
  The laptop half of the stack (Core, the FE, the Factory docker stack, the sidecars, the three Hermes
  runtimes and the SSH tunnel to the GPU box) runs as ordinary user processes, so a reboot ends all of it
  while Docker's containers come back on their own. That asymmetry is what makes a restart look like
  "everything broke". This registers ops/shinrai-boot.ps1 to run at logon; it runs THE one command
  (ops/shinrai-laptop-plane-up.sh) until the whole plane is up, then verifies and backs up the blob store.

  It also sets any local `shinrai-gbrain` container to restart=no. GBrain runs as a host process on :8210
  now; a container restored by Docker at boot would take that port first and, answering /health with an
  empty brain, make the one command skip starting the real one ("already healthy"). Nothing about
  that is visible to the user: answers just come back ungrounded.

  Runs as the current user, only when logged on: the tunnel needs this user's SSH key and the servers are
  user processes.

.PARAMETER Install
  Register (or replace) the task. Needs the GPU box: -ModelHost, $env:SHINRAI_MODEL_HOST, or a value
  already saved in %USERPROFILE%\.shinrai\model-host.

.PARAMETER ModelHost
  user@host of the GPU box. Saved to %USERPROFILE%\.shinrai\model-host, because a logon task has no
  command line to carry it. Re-run -Install with a new value to change it.

.PARAMETER Uninstall
  Remove the task and restore the container's restart policy.

.PARAMETER Status
  Show the task, the saved GPU box, the last boot log lines and the container's restart policy.

.PARAMETER RunNow
  Trigger the task immediately (a real run, same as a logon would do).

.PARAMETER StartDocker
  With -Install: the logon task also launches Docker Desktop when it is not running. Off by default - whether
  Docker starts at sign-in is the operator's choice; without it the Factory stack waits until Docker runs.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File ops/shinrai-autostart.ps1 -Install -ModelHost user@host
  powershell -ExecutionPolicy Bypass -File ops/shinrai-autostart.ps1 -Install -StartDocker
  powershell -ExecutionPolicy Bypass -File ops/shinrai-autostart.ps1 -Status
#>
param(
    [switch]$Install,
    [switch]$Uninstall,
    [switch]$Status,
    [switch]$RunNow,
    [switch]$StartDocker,
    [string]$ModelHost = "",
    [int]$DelaySeconds = 30
)

$ErrorActionPreference = "Continue"
$TaskName = "SHINRAI stack (logon)"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BootScript = Join-Path $Repo "ops\shinrai-boot.ps1"
$StateDir = Join-Path $env:USERPROFILE ".shinrai"
$ModelHostFile = Join-Path $StateDir "model-host"
$BootLog = Join-Path $StateDir "stack\boot.log"

. (Join-Path $PSScriptRoot "shinrai-common.ps1")

function Get-Task { Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue }

function Set-GbrainRestart($policy) {
    $docker = (Get-Command docker.exe -ErrorAction SilentlyContinue).Source
    if (-not $docker) { Write-Host "  docker.exe not found - skipping restart policy"; return }
    $exists = (& $docker ps -a --filter "name=shinrai-gbrain" --format "{{.Names}}" 2>$null) -join ""
    if ($exists -notmatch "shinrai-gbrain") { Write-Host "  no shinrai-gbrain container - nothing to do"; return }
    & $docker update --restart=$policy shinrai-gbrain 2>&1 | Out-Null
    Write-Host "  shinrai-gbrain restart policy -> $policy"
}

function Stop-RunningBootWrapper {
    # Stop only the wrapper PROCESS, not the task through the scheduler: the servers its run started are
    # not the installer's to kill. The wrapper is a powershell.exe whose command line names its script.
    $own = $PID
    $wrappers = @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.ProcessId -ne $own -and $_.CommandLine -match 'shinrai-boot\.ps1' })
    foreach ($w in $wrappers) {
        Stop-Process -Id $w.ProcessId -Force -ErrorAction SilentlyContinue
        Write-Host "  stopped the running boot wrapper (pid $($w.ProcessId)); the servers it started keep running"
    }
}

if ($Uninstall) {
    if (Get-Task) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "removed scheduled task: $TaskName"
    }
    else { Write-Host "no such task: $TaskName" }
    Set-GbrainRestart "unless-stopped"
    exit 0
}

if ($Install) {
    if (-not (Test-Path $BootScript)) { Write-Host "FATAL missing $BootScript"; exit 1 }

    # Fail NOW, at the keyboard, rather than at logon with nobody looking.
    try {
        $hostValue = Get-ShinraiModelHost -Explicit $ModelHost
        $bashPath = Get-ShinraiGitBash
    }
    catch { Write-Host "FATAL $($_.Exception.Message)"; exit 1 }
    if (-not $hostValue) {
        Write-Host "FATAL no GPU box configured. Pass -ModelHost user@host (or set SHINRAI_MODEL_HOST)."
        exit 1
    }
    New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
    Set-Content -LiteralPath $ModelHostFile -Value $hostValue -Encoding ASCII

    $action = New-ScheduledTaskAction -Execute "powershell.exe" `
        -Argument ("-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$BootScript`" -DelaySeconds $DelaySeconds" + $(if ($StartDocker) { " -StartDocker" } else { "" })) `
        -WorkingDirectory $Repo
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    # A second try five minutes after logon (2026-11-25: the first run's PowerShell was killed before it started and
    # nothing retried). While the first run is still going, IgnoreNew drops it; once the first has brought the plane
    # up, the boot script finds this boot's marker and ends at once.
    $retry = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $retry.Delay = "PT5M"
    # No execution time limit: a first boot may rebuild Factory containers and wait on the VPN. The
    # wrapper bounds itself (-MaxAttempts / -AttemptTimeoutMinutes) and always ends with a log line.
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -MultipleInstances IgnoreNew
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" `
        -LogonType Interactive -RunLevel Limited

    $existing = Get-Task
    if ($existing) {
        if ($existing.State -eq "Running") { Stop-RunningBootWrapper }
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    }
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($trigger, $retry) `
        -Settings $settings -Principal $principal `
        -Description "At logon: runs ops/shinrai-laptop-plane-up.sh (GPU box, tunnel, sidecars, Hermes, Core, Factory, FE) until the whole plane is up, then verifies and backs up the blob store." | Out-Null
    Write-Host "installed scheduled task: $TaskName"
    Write-Host "  runs     : at logon of $env:USERNAME, after a ${DelaySeconds}s settle"
    Write-Host ("  docker   : {0}" -f $(if ($StartDocker) { "launches Docker Desktop if it is not running" } else { "waits only if something else starts Docker Desktop (install with -StartDocker to launch it)" }))
    Write-Host "  GPU box  : $hostValue  (saved to $ModelHostFile)"
    Write-Host "  Git Bash : $bashPath"
    Write-Host "  boot log : $BootLog"
    Set-GbrainRestart "no"
    exit 0
}

if ($RunNow) {
    if (-not (Get-Task)) { Write-Host "task not installed - run with -Install first"; exit 1 }
    # Asked for by hand: run it even if this boot's bring-up already finished.
    Remove-Item -LiteralPath (Get-ShinraiBootMarker) -ErrorAction SilentlyContinue
    Start-ScheduledTask -TaskName $TaskName
    Write-Host "triggered: $TaskName   (progress: Get-Content '$BootLog' -Wait -Tail 20)"
    exit 0
}

# default: status
$t = Get-Task
if ($t) {
    $info = Get-ScheduledTaskInfo -TaskName $TaskName
    $meaning = switch ($info.LastTaskResult) {
        0 { "ok - the plane came up complete" }
        1 { "ran, but the plane was incomplete - see the boot log" }
        267009 { "still running" }
        267011 { "has not run yet" }
        default { "" }
    }
    Write-Host "task    : $TaskName [$($t.State)]"
    Write-Host ("docker  : {0}" -f $(if ($t.Actions[0].Arguments -match '-StartDocker') { "the task launches Docker Desktop" } else { "the task does not launch Docker Desktop" }))
    Write-Host "last run: $($info.LastRunTime)  result=$($info.LastTaskResult)  $meaning"
    Write-Host "next run: $($info.NextRunTime)"
}
else {
    Write-Host "task    : NOT INSTALLED"
}
try {
    $savedHost = Get-ShinraiModelHost
    if ($savedHost) { Write-Host "GPU box : $savedHost" }
    else { Write-Host "GPU box : NOT SET - run -Install -ModelHost user@host" }
}
catch { Write-Host "GPU box : INVALID - $($_.Exception.Message)" }
if (Test-Path -LiteralPath $BootLog) {
    Write-Host "boot log: $BootLog"
    foreach ($l in (Get-ShinraiTail $BootLog 3)) { Write-Host "          $l" }
}
$docker = (Get-Command docker.exe -ErrorAction SilentlyContinue).Source
if ($docker) {
    $pol = (& $docker inspect shinrai-gbrain --format "{{.HostConfig.RestartPolicy.Name}}" 2>$null)
    if ($pol) { Write-Host "gbrain container restart policy: $pol  (want: no)" }
}
