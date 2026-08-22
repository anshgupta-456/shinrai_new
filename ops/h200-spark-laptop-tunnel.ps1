#Requires -Version 5.1
<#
.SYNOPSIS
  SSH LocalForward laptop → H200 loopback AI plane. Reconnects until ingest is reachable.

.PARAMETER Watch
  Keep the tunnel alive: retry SSH whenever H200 (or Fortinet VPN) drops.

.PARAMETER Stop
  Kill the tunnel recorded in ~/.shinrai/stack/h200-tunnel.pid
#>
param(
  [switch]$Watch,
  [switch]$Stop,
  [string]$H200Host = $(if ($env:H200_SSH_HOST) { $env:H200_SSH_HOST } else { "anshgupta456ansh@192.168.2.69" })
)

$ErrorActionPreference = "Continue"
$StateDir = Join-Path $env:USERPROFILE ".shinrai\stack"
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
$PidFile = Join-Path $StateDir "h200-tunnel.pid"
$LogFile = Join-Path $StateDir "h200-tunnel.log"

# Keep in sync with ops/h200-spark-laptop-tunnel.sh + Factory VLM sidecars.
$Forwards = @(
  "-L", "8900:127.0.0.1:8900",
  "-L", "8910:127.0.0.1:8910",
  "-L", "8082:127.0.0.1:8082",
  "-L", "8083:127.0.0.1:8083",
  "-L", "8700:127.0.0.1:8700",
  "-L", "8801:127.0.0.1:8801",
  # education + factory agent runtimes. Each product needs its OWN hermes
  # home: hermes state (memory, skills, state.db) is process-global, so a
  # shared runtime would breach Edu-Corp separation by construction.
  "-L", "8802:127.0.0.1:8802",
  "-L", "8805:127.0.0.1:8805",
  "-L", "9010:127.0.0.1:9010",
  "-L", "8210:127.0.0.1:8210",
  "-L", "8211:127.0.0.1:8211",
  "-L", "8209:127.0.0.1:8209",
  "-L", "8829:127.0.0.1:8829",
  "-L", "8009:127.0.0.1:8009",
  "-L", "8005:127.0.0.1:8005"
)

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

function Test-Ingest {
  try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:8209/health" -UseBasicParsing -TimeoutSec 4
    return ($r.StatusCode -eq 200)
  } catch { return $false }
}

function Stop-Tunnel {
  if (Test-Path $PidFile) {
    $old = Get-Content $PidFile -ErrorAction SilentlyContinue
    if ($old) { Stop-Process -Id ([int]$old) -Force -ErrorAction SilentlyContinue }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
  }
  Get-NetTCPConnection -LocalPort 8209 -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique |
    ForEach-Object {
      $proc = Get-Process -Id $_ -ErrorAction SilentlyContinue
      if ($proc -and $proc.ProcessName -match '^ssh') {
        Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
      }
    }
}

if ($Stop) {
  Stop-Tunnel
  Write-Log "tunnel stopped"
  exit 0
}

function Start-Tunnel {
  Stop-Tunnel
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
  Start-Sleep -Seconds 2
  if (-not (Get-Process -Id $p.Id -ErrorAction SilentlyContinue)) {
    Write-Log "ssh exited immediately (H200/VPN down?)"
    return $false
  }
  Write-Log ("tunnel pid=" + $p.Id)
  return $true
}

if (-not $Watch) {
  if (Test-Ingest) {
    Write-Log "ingest already healthy"
    exit 0
  }
  if (Start-Tunnel -and Test-Ingest) {
    Write-Log "ingest 200"
    exit 0
  }
  Write-Log "ingest not reachable — connect Fortinet VPN, then re-run with -Watch"
  exit 1
}

Write-Log ("watch start host=" + $H200Host)
while ($true) {
  if (Test-Ingest) {
    Start-Sleep -Seconds 8
    continue
  }
  Write-Log "ingest down — attempting SSH tunnel"
  [void](Start-Tunnel)
  if (Test-Ingest) {
    Write-Log "ingest restored"
  } else {
    Start-Sleep -Seconds 8
  }
}
