#Requires -Version 5.1
<#
.SYNOPSIS
  Shared helpers for the Windows-side SHINRAI automation (boot, verify, autostart).

.DESCRIPTION
  Dot-source it:   . (Join-Path $PSScriptRoot "shinrai-common.ps1")

  Three things every logon-time script needs and none should re-derive:

    Get-ShinraiGitBash    the REAL Git Bash. Plain `bash.exe` on PATH is the WSL launcher in
                          C:\Windows\System32: a different Linux with a different filesystem, which
                          would run nothing of ours and report no error.
    Get-ShinraiModelHost  user@host of the GPU box. Precedence: the -Explicit argument, then
                          $env:SHINRAI_MODEL_HOST, then %USERPROFILE%\.shinrai\model-host (written by
                          ops/shinrai-autostart.ps1 -Install).
    Invoke-ShinraiBash    run a repo .sh to completion WITHOUT a PowerShell pipeline.

  WHY NO PIPELINE (measured 2026-10-04). The old boot script ran its bring-up as
  `& powershell ... | ForEach-Object { ... }`. The bring-up starts long-lived servers, and a server inherits
  the stdout pipe, so PowerShell waited for an EOF that only comes when the LAST server dies. The scheduled
  task sat in "Running" for four hours and the verification and data-backup steps behind it never ran
  (the newest backup archive was five weeks old). Here the child's output goes to FILES, so there is no pipe
  to hold open, and we wait on the launcher process alone. Never `Start-Process -Wait`: it waits for the
  whole descendant tree, which is the same hang by another route.

  Keep every string literal in this file ASCII: Windows PowerShell 5.1 reads a BOM-less file as ANSI.
#>

# One marker per Windows boot, written by the logon bring-up once the plane is up. The task's second logon trigger
# (five minutes later, shinrai-autostart.ps1) finds it and does nothing; without it, that second run is the retry.
function Get-ShinraiBootMarker {
    $boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
    Join-Path (Join-Path $env:USERPROFILE ".shinrai\stack") ("boot-done-{0:yyyyMMdd-HHmmss}.marker" -f $boot)
}

function Set-ShinraiBootDone([string]$Marker) {
    try {
        Set-Content -LiteralPath $Marker -Value (Get-Date -Format o) -Encoding ASCII
        # Markers of earlier boots mean nothing now.
        Get-ChildItem -LiteralPath (Split-Path $Marker -Parent) -Filter "boot-done-*.marker" -File -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -ne $Marker } | ForEach-Object { try { [System.IO.File]::Delete($_.FullName) } catch { } }
    }
    catch { Write-Host "WARN could not write $Marker : $($_.Exception.Message)" }
}

function Get-ShinraiGitBash {
    $candidates = New-Object System.Collections.Generic.List[string]
    if ($env:SHINRAI_GIT_BASH) { $candidates.Add($env:SHINRAI_GIT_BASH) }

    # git.exe usually sits in <Git>\cmd (or <Git>\mingw64\bin); bash.exe is in <Git>\bin. Walk up.
    $git = Get-Command git.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($git) {
        $dir = Split-Path $git.Source -Parent
        for ($i = 0; $i -lt 3 -and $dir; $i++) {
            $candidates.Add((Join-Path $dir "bin\bash.exe"))
            $dir = Split-Path $dir -Parent
        }
    }
    foreach ($base in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if ($base) { $candidates.Add((Join-Path $base "Git\bin\bash.exe")) }
    }

    foreach ($c in $candidates) {
        if ($c -and (Test-Path -LiteralPath $c)) { return $c }
    }
    throw "Git Bash not found (looked beside git.exe and under Program Files). Install Git for Windows, or set SHINRAI_GIT_BASH to its bin\bash.exe."
}

function Get-ShinraiModelHost {
    param([string]$Explicit = "")

    $file = Join-Path $env:USERPROFILE ".shinrai\model-host"
    $value = $Explicit
    if (-not $value) { $value = $env:SHINRAI_MODEL_HOST }
    if (-not $value -and (Test-Path -LiteralPath $file)) {
        $first = Get-Content -LiteralPath $file -TotalCount 1 -ErrorAction SilentlyContinue
        if ($first) { $value = "$first".Trim() }
    }
    if (-not $value) { return "" }

    # The value reaches `ssh <value>`. Refuse anything that could be read as an ssh option.
    if ($value -notmatch '^[A-Za-z0-9_][A-Za-z0-9._-]*@[A-Za-z0-9][A-Za-z0-9.-]*$') {
        throw "model host '$value' is not user@host"
    }
    return $value
}

function Stop-ShinraiProcessTree {
    <#
      Stops a process and every LIVE descendant; returns how many were stopped. Safe for an attempt of the one
      command: its servers are started as `( nohup ... & )`, whose short-lived parent exits at once, so a server is
      never a live descendant of the attempt. MEASURED 2026-10-06: a stuck attempt's tree was bash -> bash -> curl
      while Core BE, GBrain, ASR and the tunnel, all started by that attempt, ran on untouched after it was stopped.
      A child must also be YOUNGER than its parent, so a reused pid cannot pull an unrelated process into the tree.
    #>
    param([Parameter(Mandatory = $true)][int]$ProcessId)
    $all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
    $root = $all | Where-Object { $_.ProcessId -eq $ProcessId } | Select-Object -First 1
    if (-not $root) { return 0 }
    $tree = New-Object System.Collections.Generic.List[object]
    $queue = New-Object System.Collections.Generic.Queue[object]
    $queue.Enqueue($root)
    while ($queue.Count -gt 0) {
        $cur = $queue.Dequeue()
        $tree.Add($cur)
        foreach ($ch in $all) {
            if ($ch.ParentProcessId -eq $cur.ProcessId -and $ch.CreationDate -ge $cur.CreationDate -and -not ($tree | Where-Object { $_.ProcessId -eq $ch.ProcessId })) {
                $queue.Enqueue($ch)
            }
        }
    }
    foreach ($p in $tree) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
    return $tree.Count
}

function Get-ShinraiDockerDesktop {
    # The Docker Desktop APP. Not resources\Docker Desktop.exe: that one is Docker's URL handler, which exits with
    # "no argument received" when launched bare (found the hard way, 2026-10-06).
    $cli = (Get-Command docker.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
    $candidates = New-Object System.Collections.Generic.List[string]
    if ($cli) {
        # <root>\resources\bin\docker.exe -> <root>\Docker Desktop.exe
        $candidates.Add((Join-Path (Split-Path (Split-Path (Split-Path $cli -Parent) -Parent) -Parent) "Docker Desktop.exe"))
    }
    $candidates.Add((Join-Path $env:LOCALAPPDATA "Programs\DockerDesktop\Docker Desktop.exe"))
    $candidates.Add((Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"))
    foreach ($c in $candidates) { if ($c -and (Test-Path -LiteralPath $c)) { return $c } }
    return ""
}

function Test-ShinraiDockerDesktopRunning {
    return [bool](Get-Process -Name "Docker Desktop", "com.docker.backend" -ErrorAction SilentlyContinue)
}

function Test-ShinraiDockerEngine {
    # `docker info` with a hard limit: while Docker Desktop is half-started the CLI can hang instead of failing.
    param([int]$TimeoutSeconds = 15)
    $docker = (Get-Command docker.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
    if (-not $docker) { return $false }
    $tag = [guid]::NewGuid().ToString("N")
    $o = Join-Path $env:TEMP "shinrai-docker-info-$tag.out"
    $e = Join-Path $env:TEMP "shinrai-docker-info-$tag.err"
    try {
        $p = Start-Process -FilePath $docker -ArgumentList @("info", "--format", "{{.ServerVersion}}") -PassThru `
            -WindowStyle Hidden -RedirectStandardOutput $o -RedirectStandardError $e
        [void]$p.Handle
        if (-not $p.WaitForExit($TimeoutSeconds * 1000)) {
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
            return $false
        }
        return ($p.ExitCode -eq 0)
    }
    catch { return $false }
    finally {
        foreach ($f in @($o, $e)) { try { [System.IO.File]::Delete($f) } catch { } }
    }
}

function Get-ShinraiTail {
    # Last lines of a log, UTF-8, with terminal control codes removed: a native tool run without a terminal
    # can still emit "clear screen" sequences (measured: docker exec), which would land in boot.log as junk.
    param([string]$Path, [int]$Lines = 40)
    if (-not $Path -or -not (Test-Path -LiteralPath $Path)) { return @() }
    return @(Get-Content -LiteralPath $Path -Tail $Lines -Encoding UTF8 -ErrorAction SilentlyContinue |
        ForEach-Object { $_ -replace '\x1b\[[0-9;?]*[A-Za-z]', '' })
}

function Invoke-ShinraiBash {
    <#
      Runs <Script> under Git Bash (login shell, like an interactive Git Bash window) and waits for the
      LAUNCHER only. Stdout/stderr go to -OutFile/-ErrFile: pick a fresh pair per call, because a daemon the
      script starts can keep its inherited handle on them open after the script has finished.

      Returns { ExitCode; TimedOut; ProcessId }. On timeout the process is left running and the CALLER decides:
      stopping the launcher's tree is safe for the one command (see Stop-ShinraiProcessTree) and is what
      shinrai-boot.ps1 does before it retries.
    #>
    param(
        [Parameter(Mandatory = $true)][string]$Script,
        [string[]]$ScriptArgs = @(),
        [Parameter(Mandatory = $true)][string]$WorkDir,
        [Parameter(Mandatory = $true)][string]$OutFile,
        [Parameter(Mandatory = $true)][string]$ErrFile,
        [hashtable]$Environment = @{},
        [int]$TimeoutMinutes = 30,
        [int]$HeartbeatSeconds = 60,
        [scriptblock]$OnHeartbeat = $null
    )

    $bash = Get-ShinraiGitBash
    # Forward slashes: bash reads D:/a b/c.sh fine and never meets a backslash it would treat as an escape.
    $unixScript = ($Script -replace '\\', '/')
    $argList = @('-l', ('"' + $unixScript + '"')) + $ScriptArgs

    # The child inherits the environment as it is at the moment of Start-Process; restore ours right after.
    $saved = @{}
    foreach ($k in $Environment.Keys) {
        $saved[$k] = [Environment]::GetEnvironmentVariable($k, 'Process')
        [Environment]::SetEnvironmentVariable($k, [string]$Environment[$k], 'Process')
    }
    try {
        $p = Start-Process -FilePath $bash -ArgumentList $argList -WorkingDirectory $WorkDir `
            -PassThru -WindowStyle Hidden -RedirectStandardOutput $OutFile -RedirectStandardError $ErrFile
        # Windows PowerShell 5.1: the handle must be cached BEFORE the process exits or ExitCode reads back empty.
        [void]$p.Handle
    }
    finally {
        foreach ($k in $saved.Keys) { [Environment]::SetEnvironmentVariable($k, $saved[$k], 'Process') }
    }

    $started = Get-Date
    $deadline = $started.AddMinutes($TimeoutMinutes)
    while (-not $p.WaitForExit($HeartbeatSeconds * 1000)) {
        if ($OnHeartbeat) { & $OnHeartbeat ([int]((Get-Date) - $started).TotalSeconds) }
        if ((Get-Date) -gt $deadline) {
            return [pscustomobject]@{ ExitCode = $null; TimedOut = $true; ProcessId = $p.Id }
        }
    }
    $p.WaitForExit()
    return [pscustomobject]@{ ExitCode = $p.ExitCode; TimedOut = $false; ProcessId = $p.Id }
}
