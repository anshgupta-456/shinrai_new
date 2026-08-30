#Requires -Version 5.1
<#
.SYNOPSIS
  SSH LocalForward laptop → H200 1-GPU AI plane + reverse Core :3001.

  Default forwards do NOT include Qwen :8009 / Gemma12B :8005 (second GPU).
  Pass -ExtraGpu only if H200 was started with --allow-extra-gpu.

.PARAMETER Watch
  Keep the tunnel alive: retry SSH whenever H200 (or Fortinet VPN) drops.

.PARAMETER Stop
  Kill the tunnel recorded in ~/.shinrai/stack/h200-tunnel.pid
#>
param(
  [switch]$Watch,
  [switch]$Stop,
  [switch]$ExtraGpu,
  [string]$H200Host = $(if ($env:H200_SSH_HOST) { $env:H200_SSH_HOST } else { "anshgupta456ansh@192.168.2.69" })
)

$ErrorActionPreference = "Continue"
$StateDir = Join-Path $env:USERPROFILE ".shinrai\stack"
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
$PidFile = Join-Path $StateDir "h200-tunnel.pid"
$LogFile = Join-Path $StateDir "h200-tunnel.log"

# 1-GPU plane. Keep in sync with ops/h200-spark-laptop-tunnel.sh (minus extra-GPU ports).
$Forwards = @(
  "-L", "8900:127.0.0.1:8900",
  "-L", "8910:127.0.0.1:8910",
  "-L", "8082:127.0.0.1:8082",
  "-L", "8700:127.0.0.1:8700",
  "-L", "8801:127.0.0.1:8801",
  "-L", "8802:127.0.0.1:8802",
  "-L", "8805:127.0.0.1:8805",
  "-L", "8899:127.0.0.1:8899",
  "-L", "9010:127.0.0.1:9010",
  "-L", "8210:127.0.0.1:8210",
  "-L", "8211:127.0.0.1:8211",
  "-L", "8209:127.0.0.1:8209",
  "-L", "8829:127.0.0.1:8829",
  "-L", "8230:127.0.0.1:8230",
  "-R", "3001:127.0.0.1:3001"
)

if ($ExtraGpu) {
  $Forwards += @(
    "-L", "8009:127.0.0.1:8009",
    "-L", "8005:127.0.0.1:8005",
    "-L", "8083:127.0.0.1:8083"
  )
}

$BindPorts = @(8900, 8910, 8082, 8700, 8801, 8802, 8805, 8899, 9010, 8210, 8211, 8209, 8829, 8230)
if ($ExtraGpu) { $BindPorts += @(8009, 8005, 8083) }

function Write-Log([string]$msg) {
  $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
  Add-Content -Path $LogFile -Value $line -Encoding utf8
  Write-Host $line
}

function Test-Port([int]$P) {
  try {
    $c = New-Object System.Net.Sockets.TcpClient
    $iar = $c.BeginConnect("127.0.0.1", $P, $null, $null)
    $ok = $iar.AsyncWaitHandle.WaitOne(400, $false)
    if ($ok) { $c.EndConnect($iar) | Out-Null }
    $c.Close()
    return $ok
  } catch { return $false }
}

function Stop-LocalAiDupes {
  # Laptop must not occupy H200-forwarded ports (Hermes / local GBrain docker).
  # Core :3001 stays — that is the reverse hop.
  Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.CommandLine -and (
      $_.CommandLine -match 'hermes_cli.main gateway' -or
      $_.CommandLine -match 'shinrai_gbrain.server'
    )
  } | ForEach-Object {
    Write-Log ("stopping local AI dupe pid=" + $_.ProcessId)
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
  }
  $docker = (Get-Command docker.exe -ErrorAction SilentlyContinue).Source
  if ($docker) {
    & $docker rm -f shinrai-gbrain 2>$null | Out-Null
  }
  foreach ($port in @(8801, 8802, 8805, 8899, 8210, 8900, 8910, 9010, 8209, 8829, 8211)) {
    try {
      Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique |
        ForEach-Object {
          $proc = Get-Process -Id $_ -ErrorAction SilentlyContinue
          if ($proc -and $proc.ProcessName -match '^(ssh|python|python3|uvicorn)$') {
            if ($proc.ProcessName -match '^ssh') { return }
            # leave ssh; python on hermes/gbrain already killed above
          }
        }
    } catch {}
  }
}

function Stop-Tunnel {
  if (Test-Path $PidFile) {
    $old = Get-Content $PidFile -ErrorAction SilentlyContinue
    if ($old) { Stop-Process -Id ([int]$old) -Force -ErrorAction SilentlyContinue }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
  }
  Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.Name -eq 'ssh.exe' -and $_.CommandLine -and $_.CommandLine -match '8900:127.0.0.1:8900'
  } | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
  }
}

function Test-Plane {
  # Every forwarded port must be present, not just one of them.
  #
  # This used to be `(Test-Port 8900) -or (Test-Port 8910)`. Because ssh -L
  # binds all of its local ports the instant it starts, a tunnel from an
  # EARLIER run with a narrower forward list still satisfied that test — so
  # the script reported 'already reachable' and never rebuilt. Observed live:
  # :8900/:8910 forwarded while :8802 and :8805 were not, which made every
  # Education and Factory turn fail with agent_runtime_unavailable even though
  # the H200 gateways were healthy. Checking the whole set turns a silent
  # partial tunnel into a rebuild.
  foreach ($p in $BindPorts) {
    if (-not (Test-Port $p)) {
      Write-Log "tunnel incomplete - :$p not forwarded"
      return $false
    }
  }
  return $true
}

if ($Stop) {
  Stop-Tunnel
  Write-Log "tunnel stopped"
  exit 0
}

function Start-Tunnel {
  Stop-Tunnel
  Stop-LocalAiDupes
  Start-Sleep -Seconds 1
  foreach ($port in $BindPorts) {
    try {
      Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique |
        ForEach-Object {
          $proc = Get-Process -Id $_ -ErrorAction SilentlyContinue
          if ($proc -and $proc.ProcessName -match '^ssh') {
            Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
          }
        }
    } catch {}
  }
  Start-Sleep -Seconds 1
  $sshArgs = @(
    "-o", "BatchMode=yes",
    "-o", "ExitOnForwardFailure=yes",
    "-o", "ConnectTimeout=12",
    "-o", "ServerAliveInterval=20",
    "-o", "ServerAliveCountMax=3",
    "-N"
  ) + $Forwards + @($H200Host)
  $p = Start-Process -FilePath "ssh" -ArgumentList $sshArgs -WindowStyle Hidden -PassThru
  Set-Content -Path $PidFile -Value $p.Id
  Start-Sleep -Seconds 3
  if (-not (Get-Process -Id $p.Id -ErrorAction SilentlyContinue)) {
    Write-Log "ssh exited immediately (H200/VPN down?)"
    return $false
  }
  Write-Log ("tunnel pid=" + $p.Id)
  return $true
}

if (-not $Watch) {
  if (Test-Plane) {
    Write-Log "Spark/genius already reachable on localhost"
    exit 0
  }
  if (Start-Tunnel -and Test-Plane) {
    Write-Log "tunnel up (Spark :8900 / genius :8910)"
    exit 0
  }
  Write-Log "plane not reachable — Fortinet VPN + bash ops/shinrai-h200-up.sh on H200, then re-run with -Watch"
  exit 1
}

Write-Log ("watch start host=" + $H200Host)
while ($true) {
  if (Test-Plane) {
    Start-Sleep -Seconds 8
    continue
  }
  Write-Log "plane down — attempting SSH tunnel"
  [void](Start-Tunnel)
  if (Test-Plane) {
    Write-Log "plane restored"
  } else {
    Start-Sleep -Seconds 8
  }
}
