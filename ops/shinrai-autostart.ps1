#Requires -Version 5.1
<#
.SYNOPSIS
  Install / remove the Scheduled Task that brings SHINRAI up at logon.

.DESCRIPTION
  The laptop half of the stack (core-be, core-fe, the H200 SSH tunnel, the VLM
  warm agent) runs as ordinary foreground processes, so a reboot ends all of it
  while Docker's containers come back on their own. That asymmetry is what makes
  a restart look like "everything broke". This registers ops/shinrai-boot.ps1 to
  run at logon so the whole stack returns together.

  It also sets the local `shinrai-gbrain` container to restart=no. That
  container is a FALLBACK for when the H200 is unreachable; left on
  restart=unless-stopped it starts at boot and takes 127.0.0.1:8210 before the
  tunnel exists, so the BE silently talks to an empty brain. The stack script
  still starts it on demand when the tunnel is genuinely down.

  Runs as the current user, only when logged on: the tunnel needs this user's
  SSH key, and the dev servers are user processes.

.PARAMETER Install
  Register (or replace) the task.

.PARAMETER Uninstall
  Remove the task and restore the container's restart policy.

.PARAMETER Status
  Show the task and the container's restart policy.

.PARAMETER RunNow
  Trigger the task immediately (a real run, same as a logon would do).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File ops/shinrai-autostart.ps1 -Install
  powershell -ExecutionPolicy Bypass -File ops/shinrai-autostart.ps1 -Status
#>
param(
    [switch]$Install,
    [switch]$Uninstall,
    [switch]$Status,
    [switch]$RunNow,
    [int]$DelaySeconds = 30
)

$ErrorActionPreference = "Continue"
$TaskName = "SHINRAI stack (logon)"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BootScript = Join-Path $Repo "ops\shinrai-boot.ps1"

function Get-Task { Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue }

function Set-GbrainRestart($policy) {
    $docker = (Get-Command docker.exe -ErrorAction SilentlyContinue).Source
    if (-not $docker) { Write-Host "  docker.exe not found - skipping restart policy"; return }
    $exists = (& $docker ps -a --filter "name=shinrai-gbrain" --format "{{.Names}}" 2>$null) -join ""
    if ($exists -notmatch "shinrai-gbrain") { Write-Host "  no shinrai-gbrain container - nothing to do"; return }
    & $docker update --restart=$policy shinrai-gbrain 2>&1 | Out-Null
    Write-Host "  shinrai-gbrain restart policy -> $policy"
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

    $action = New-ScheduledTaskAction -Execute "powershell.exe" `
        -Argument ("-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$BootScript`" -DelaySeconds $DelaySeconds") `
        -WorkingDirectory $Repo
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    # No execution time limit: a first boot may rebuild Factory containers, and a
    # task killed mid-flight takes its children (the VLM warm agent) with it.
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -MultipleInstances IgnoreNew
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" `
        -LogonType Interactive -RunLevel Limited

    if (Get-Task) { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false }
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
        -Settings $settings -Principal $principal `
        -Description "Brings the SHINRAI laptop stack (tunnel, core-be, core-fe, warm agent, Factory) up at logon." | Out-Null
    Write-Host "installed scheduled task: $TaskName"
    Set-GbrainRestart "no"
    Write-Host "  boot log: $env:USERPROFILE\.shinrai\stack\boot.log"
    exit 0
}

if ($RunNow) {
    if (-not (Get-Task)) { Write-Host "task not installed - run with -Install first"; exit 1 }
    Start-ScheduledTask -TaskName $TaskName
    Write-Host "triggered: $TaskName"
    exit 0
}

# default: status
$t = Get-Task
if ($t) {
    $info = Get-ScheduledTaskInfo -TaskName $TaskName
    Write-Host "task    : $TaskName [$($t.State)]"
    Write-Host "last run: $($info.LastRunTime)  result=$($info.LastTaskResult)"
    Write-Host "next run: $($info.NextRunTime)"
}
else {
    Write-Host "task    : NOT INSTALLED"
}
$docker = (Get-Command docker.exe -ErrorAction SilentlyContinue).Source
if ($docker) {
    $p = (& $docker inspect shinrai-gbrain --format "{{.HostConfig.RestartPolicy.Name}}" 2>$null)
    if ($p) { Write-Host "gbrain container restart policy: $p  (want: no)" }
}
