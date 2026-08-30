#Requires -Version 5.1
<#
.SYNOPSIS
  Auto-warm agent for Factory Qwen VLM (:8009 on H200).

.DESCRIPTION
  Listens on 127.0.0.1:8098 (plain TCP HTTP). Factory calls:
    POST http://host.docker.internal:8098/warm
  which SSHes to the H200 and runs ops/h200-start-qwen9b-8009.sh.

.PARAMETER Listen
  Start the HTTP listener (default).

.PARAMETER Once
  Run one warm cycle and exit (no listener).
#>
param(
  [switch]$Listen,
  [switch]$Once,
  [string]$H200Host = "",
  [string]$H200Root = "",
  [int]$Port = 8098,
  [int]$WarmTimeoutSec = 360
)

$ErrorActionPreference = "Continue"
if (-not $Listen -and -not $Once) { $Listen = $true }

if (-not $H200Host) {
  if ($env:H200_SSH_HOST) { $H200Host = $env:H200_SSH_HOST }
  else { $H200Host = "anshgupta456ansh@192.168.2.69" }
}
if (-not $H200Root) {
  if ($env:H200_SHINRAI_ROOT) { $H200Root = $env:H200_SHINRAI_ROOT }
  else { $H200Root = "~/ansh/shinrai/shinrai_new" }
}

$StateDir = Join-Path $env:USERPROFILE ".shinrai\stack"
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
$TunnelPidFile = Join-Path $StateDir "h200-tunnel.pid"
$WarmPidFile = Join-Path $StateDir "qwen-warm-agent.pid"
$LockFile = Join-Path $StateDir "qwen-warm.lock"
$LogFile = Join-Path $StateDir "qwen-warm-agent.log"

function Log([string]$msg) {
  $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
  Add-Content -Path $LogFile -Value $line -Encoding utf8
  Write-Host $line
}

function Test-Port([int]$P) {
  try {
    $c = New-Object System.Net.Sockets.TcpClient
    $iar = $c.BeginConnect("127.0.0.1", $P, $null, $null)
    $ok = $iar.AsyncWaitHandle.WaitOne(400, $false)
    if (-not $ok) { $c.Close(); return $false }
    $c.EndConnect($iar) | Out-Null
    $c.Close()
    return $true
  } catch { return $false }
}

function Test-QwenHealthy {
  try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:8009/v1/models" -UseBasicParsing -TimeoutSec 3
    return ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500)
  } catch { return $false }
}

function Test-Gemma12bHealthy {
  try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:8005/v1/models" -UseBasicParsing -TimeoutSec 3
    return ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500)
  } catch { return $false }
}

function Ensure-VisionTunnels {
  # :8009 = Qwen; :8005 = Gemma 12B Factory vision sidecar
  # Never replace a healthy product tunnel — a partial :8009-only restart drops ingest :8209 / Hermes :8801.
  if ((Test-Port 8900) -and (Test-Port 8209) -and (Test-Port 8801)) {
    return $true
  }
  $need8009 = -not (Test-Port 8009)
  $need8005 = -not (Test-Port 8005)
  if (-not $need8009 -and -not $need8005 -and (Test-Port 8209)) { return $true }
  Log "ensuring full SSH LocalForward set to $H200Host (incl. ingest :8209 / Hermes :8801)"
  if (Test-Path $TunnelPidFile) {
    $old = Get-Content $TunnelPidFile -ErrorAction SilentlyContinue
    if ($old) { Stop-Process -Id ([int]$old) -Force -ErrorAction SilentlyContinue }
  }
  $forwards = @(
    "-L", "8900:127.0.0.1:8900",
    "-L", "8910:127.0.0.1:8910",
    "-L", "8082:127.0.0.1:8082",
    "-L", "8083:127.0.0.1:8083",
    "-L", "8700:127.0.0.1:8700",
    "-L", "8801:127.0.0.1:8801",
    "-L", "9010:127.0.0.1:9010",
    "-L", "8210:127.0.0.1:8210",
    "-L", "8211:127.0.0.1:8211",
    "-L", "8209:127.0.0.1:8209",
    "-L", "8829:127.0.0.1:8829",
    "-L", "8009:127.0.0.1:8009",
    "-L", "8005:127.0.0.1:8005"
  )
  $sshArgs = @(
    "-o", "BatchMode=yes",
    "-o", "ExitOnForwardFailure=yes",
    "-o", "ServerAliveInterval=30",
    "-o", "ServerAliveCountMax=3",
    "-N"
  ) + $forwards + @($H200Host)
  $p = Start-Process -FilePath "ssh" -ArgumentList $sshArgs -WindowStyle Hidden -PassThru
  Set-Content -Path $TunnelPidFile -Value $p.Id
  Start-Sleep -Seconds 2
  return ((Test-Port 8009) -or (Test-Port 8005) -or (-not $need8009 -and -not $need8005))
}

function Ensure-QwenTunnel {
  return (Ensure-VisionTunnels)
}

function Invoke-Warm12b {
  $sw = [Diagnostics.Stopwatch]::StartNew()
  if (Test-Gemma12bHealthy) {
    return @{ ok = $true; already = $true; gemma12b_up = $true; elapsed_s = 0; detail = "already_warm" }
  }

  $lock12 = Join-Path $StateDir "gemma12b-warm.lock"
  $lockTaken = $false
  $fs = $null
  try {
    $fs = [IO.File]::Open($lock12, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    $lockTaken = $true
  } catch {
    Log "gemma12b warm already in progress - waiting on peer"
    $deadline = (Get-Date).AddSeconds($WarmTimeoutSec)
    while ((Get-Date) -lt $deadline) {
      if (Test-Gemma12bHealthy) {
        return @{ ok = $true; already = $false; gemma12b_up = $true; elapsed_s = [int]$sw.Elapsed.TotalSeconds; detail = "peer_warmed" }
      }
      Start-Sleep -Seconds 3
    }
    return @{ ok = $false; already = $false; gemma12b_up = $false; elapsed_s = [int]$sw.Elapsed.TotalSeconds; detail = "peer_timeout" }
  }

  try {
    if (Test-Gemma12bHealthy) {
      return @{ ok = $true; already = $true; gemma12b_up = $true; elapsed_s = 0; detail = "already_warm" }
    }
    [void](Ensure-VisionTunnels)

    Log "SSH warm-12b: $H200Host -> bash ops/h200-start-gemma12b-8005.sh"
    $remote = "cd $H200Root && bash ops/h200-start-gemma12b-8005.sh"
    $sshWarm = @(
      "-o", "BatchMode=yes",
      "-o", "ConnectTimeout=15",
      $H200Host,
      $remote
    )
    $p = Start-Process -FilePath "ssh" -ArgumentList $sshWarm `
      -NoNewWindow -PassThru -Wait `
      -RedirectStandardOutput (Join-Path $StateDir "gemma12b-warm-ssh.out") `
      -RedirectStandardError (Join-Path $StateDir "gemma12b-warm-ssh.err")
    Log ("SSH warm-12b exit=" + $p.ExitCode)

    $deadline = (Get-Date).AddSeconds([Math]::Max(30, $WarmTimeoutSec - [int]$sw.Elapsed.TotalSeconds))
    while ((Get-Date) -lt $deadline) {
      if (Test-Gemma12bHealthy) {
        Log ("Gemma12B :8005 healthy after " + [int]$sw.Elapsed.TotalSeconds + "s")
        return @{ ok = $true; already = $false; gemma12b_up = $true; elapsed_s = [int]$sw.Elapsed.TotalSeconds; detail = "warmed" }
      }
      Start-Sleep -Seconds 3
    }
    Log "Gemma12B warm timed out"
    return @{ ok = $false; already = $false; gemma12b_up = $false; elapsed_s = [int]$sw.Elapsed.TotalSeconds; detail = "timeout" }
  } finally {
    if ($lockTaken -and $fs) { $fs.Close(); $fs.Dispose() }
    Remove-Item $lock12 -Force -ErrorAction SilentlyContinue
  }
}

function Invoke-Warm {
  $sw = [Diagnostics.Stopwatch]::StartNew()
  if (Test-QwenHealthy) {
    return @{ ok = $true; already = $true; qwen_up = $true; elapsed_s = 0; detail = "already_warm" }
  }

  $lockTaken = $false
  $fs = $null
  try {
    $fs = [IO.File]::Open($LockFile, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    $lockTaken = $true
  } catch {
    Log "warm already in progress - waiting on peer"
    $deadline = (Get-Date).AddSeconds($WarmTimeoutSec)
    while ((Get-Date) -lt $deadline) {
      if (Test-QwenHealthy) {
        return @{ ok = $true; already = $false; qwen_up = $true; elapsed_s = [int]$sw.Elapsed.TotalSeconds; detail = "peer_warmed" }
      }
      Start-Sleep -Seconds 3
    }
    return @{ ok = $false; already = $false; qwen_up = $false; elapsed_s = [int]$sw.Elapsed.TotalSeconds; detail = "peer_timeout" }
  }

  try {
    if (Test-QwenHealthy) {
      return @{ ok = $true; already = $true; qwen_up = $true; elapsed_s = 0; detail = "already_warm" }
    }
    [void](Ensure-QwenTunnel)

    Log "SSH warm: $H200Host -> bash ops/h200-start-qwen9b-8009.sh"
    $remote = "cd $H200Root && bash ops/h200-start-qwen9b-8009.sh"
    $sshWarm = @(
      "-o", "BatchMode=yes",
      "-o", "ConnectTimeout=15",
      $H200Host,
      $remote
    )
    $p = Start-Process -FilePath "ssh" -ArgumentList $sshWarm `
      -NoNewWindow -PassThru -Wait `
      -RedirectStandardOutput (Join-Path $StateDir "qwen-warm-ssh.out") `
      -RedirectStandardError (Join-Path $StateDir "qwen-warm-ssh.err")
    Log ("SSH warm exit=" + $p.ExitCode)

    $deadline = (Get-Date).AddSeconds([Math]::Max(30, $WarmTimeoutSec - [int]$sw.Elapsed.TotalSeconds))
    while ((Get-Date) -lt $deadline) {
      if (Test-QwenHealthy) {
        Log ("Qwen :8009 healthy after " + [int]$sw.Elapsed.TotalSeconds + "s")
        return @{ ok = $true; already = $false; qwen_up = $true; elapsed_s = [int]$sw.Elapsed.TotalSeconds; detail = "warmed" }
      }
      Start-Sleep -Seconds 3
    }
    Log "Qwen warm timed out"
    return @{ ok = $false; already = $false; qwen_up = $false; elapsed_s = [int]$sw.Elapsed.TotalSeconds; detail = "timeout" }
  } finally {
    if ($lockTaken -and $fs) { $fs.Close(); $fs.Dispose() }
    Remove-Item $LockFile -Force -ErrorAction SilentlyContinue
  }
}

function ConvertTo-JsonSafe($obj) {
  ($obj | ConvertTo-Json -Compress -Depth 5)
}

function Send-HttpResponse([System.Net.Sockets.NetworkStream]$Stream, [int]$Code, [string]$Json) {
  $bytes = [Text.Encoding]::UTF8.GetBytes($Json)
  $reason = switch ($Code) {
    200 { "OK" }
    404 { "Not Found" }
    503 { "Service Unavailable" }
    default { "Error" }
  }
  $header = "HTTP/1.1 $Code $reason`r`nContent-Type: application/json; charset=utf-8`r`nContent-Length: $($bytes.Length)`r`nConnection: close`r`n`r`n"
  $hb = [Text.Encoding]::ASCII.GetBytes($header)
  $Stream.Write($hb, 0, $hb.Length)
  $Stream.Write($bytes, 0, $bytes.Length)
  $Stream.Flush()
}

if ($Once) {
  $r = Invoke-Warm
  Write-Host (ConvertTo-JsonSafe $r)
  if ($r.ok) { exit 0 } else { exit 1 }
}

if (Test-Path $WarmPidFile) {
  $oldPid = Get-Content $WarmPidFile -ErrorAction SilentlyContinue
  if ($oldPid) {
    $alive = Get-Process -Id ([int]$oldPid) -ErrorAction SilentlyContinue
    if ($alive -and (Test-Port $Port)) {
      Log ("already listening pid=" + $oldPid + " :" + $Port)
      exit 0
    }
  }
}

$listener = New-Object System.Net.Sockets.TcpListener ([Net.IPAddress]::Loopback, $Port)
try {
  $listener.Start()
} catch {
  Log ("FAILED to bind :$Port - " + $_.Exception.Message)
  exit 1
}
Set-Content -Path $WarmPidFile -Value $PID
Log ("listening on 127.0.0.1:$Port (H200=$H200Host)")

try {
  while ($true) {
    $client = $listener.AcceptTcpClient()
    try {
      $stream = $client.GetStream()
      $stream.ReadTimeout = 10000
      $buf = New-Object byte[] 8192
      $n = 0
      try { $n = $stream.Read($buf, 0, $buf.Length) } catch { $n = 0 }
      $raw = if ($n -gt 0) { [Text.Encoding]::ASCII.GetString($buf, 0, $n) } else { "" }
      $first = ($raw -split "`r?`n")[0]
      $method = ""
      $path = "/"
      if ($first -match "^(GET|POST)\s+(\S+)") {
        $method = $Matches[1]
        $path = ($Matches[2].Split("?")[0]).TrimEnd("/").ToLowerInvariant()
        if (-not $path) { $path = "/" }
      }

      $bodyObj = $null
      $code = 200
      try {
        if ($method -eq "GET" -and ($path -eq "/health" -or $path -eq "/")) {
          $bodyObj = @{
            ok = $true
            service = "shinrai-qwen-warm-agent"
            qwen_up = [bool](Test-QwenHealthy)
            gemma12b_up = [bool](Test-Gemma12bHealthy)
            tunnel_8009 = [bool](Test-Port 8009)
            tunnel_8005 = [bool](Test-Port 8005)
            h200 = $H200Host
          }
        } elseif ($method -eq "POST" -and $path -eq "/warm") {
          $bodyObj = Invoke-Warm
          if (-not $bodyObj.ok) { $code = 503 }
        } elseif ($method -eq "POST" -and ($path -eq "/warm-12b" -or $path -eq "/warm12b")) {
          $bodyObj = Invoke-Warm12b
          if (-not $bodyObj.ok) { $code = 503 }
        } else {
          $code = 404
          $bodyObj = @{ ok = $false; detail = "not_found" }
        }
      } catch {
        $code = 500
        $bodyObj = @{ ok = $false; detail = $_.Exception.Message }
        Log ("handler error: " + $_.Exception.Message)
      }
      Send-HttpResponse $stream $code (ConvertTo-JsonSafe $bodyObj)
    } catch {
      Log ("client error: " + $_.Exception.Message)
    } finally {
      try { $client.Close() } catch {}
    }
  }
} finally {
  try { $listener.Stop() } catch {}
  Remove-Item $WarmPidFile -Force -ErrorAction SilentlyContinue
  Log "stopped"
}
