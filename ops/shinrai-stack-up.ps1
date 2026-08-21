#Requires -Version 5.1
<#
.SYNOPSIS
  SHINRAI Laptop + H200 full stack bring-up (Era B).

.DESCRIPTION
  One command to bring product + AI tunnels + Factory CAD online on Windows.

  Order:
    1) H200 SSH tunnels (Spark/Genius/SIL/OCR/ASR/Ingest/Paddle + Qwen :8009 forward)
    2) Qwen auto-warm agent :8098 (Factory POSTs /warm when VLM is needed)
    3) Core BE :3001, FE :3137, Hermes :8801, GBrain :8210 (start if down)
    4) Factory CAD :8420/:8421/:8422 via Docker Compose
    5) Wire SHINRAI_FACTORY_URL into BE .env if missing
    6) Health matrix (Qwen cold is OK until first VLM-needed job)

  Spark scheduler + KV cache live on H200 inside Spark. This script only
  verifies Spark is reachable; it does not reimplement the scheduler.

  Product WS is never used. Plugin Runtime / Marketplace are not started.

.PARAMETER Up
  Start anything that is down.

.PARAMETER Status
  Print health matrix only (default if no switch).

.PARAMETER DownFactory
  Stop Factory CAD containers only.

.PARAMETER WithQwen
  Deprecated no-op (Qwen tunnel + auto-warm are always on). Kept for scripts.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File ops/shinrai-stack-up.ps1 -Up
  powershell -ExecutionPolicy Bypass -File ops/shinrai-stack-up.ps1 -Status
#>
param(
  [switch]$Up,
  [switch]$Status,
  [switch]$DownFactory,
  [switch]$WithQwen,
  [string]$H200Host = $(if ($env:H200_SSH_HOST) { $env:H200_SSH_HOST } else { "anshgupta456ansh@192.168.2.69" }),
  [string]$RepoRoot = ""
)

$ErrorActionPreference = "Continue"
if (-not $RepoRoot) {
  $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
  if (-not (Test-Path (Join-Path $RepoRoot "projects\shinrai"))) {
    throw "Cannot locate repo root from $PSScriptRoot"
  }
}

$BeDir = Join-Path $RepoRoot "projects\shinrai\BE"
$FeDir = Join-Path $RepoRoot "projects\shinrai\frontend"
$HermesDir = Join-Path $RepoRoot "projects\shinrai\agents\hermes"
$AgentsDir = Join-Path $RepoRoot "projects\shinrai\agents"
$HermesHome = Join-Path $env:USERPROFILE ".shinrai\runtime\corporate"
$BeEnv = Join-Path $BeDir ".env"
$FactoryCompose = Join-Path $RepoRoot "deploy\product\docker-compose.factory-cad.yml"
$StateDir = Join-Path $env:USERPROFILE ".shinrai\stack"
$TunnelPidFile = Join-Path $StateDir "h200-tunnel.pid"
$WarmAgentPidFile = Join-Path $StateDir "qwen-warm-agent.pid"
$WarmAgentScript = Join-Path $PSScriptRoot "shinrai-qwen-warm-agent.ps1"
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null

function Write-Step([string]$msg) { Write-Host "[stack] $msg" -ForegroundColor Cyan }
function Write-Ok([string]$msg) { Write-Host "[ok]    $msg" -ForegroundColor Green }
function Write-Warn([string]$msg) { Write-Host "[warn]  $msg" -ForegroundColor Yellow }
function Write-Bad([string]$msg) { Write-Host "[fail]  $msg" -ForegroundColor Red }

function Test-Port([int]$Port) {
  try {
    $c = New-Object System.Net.Sockets.TcpClient
    $iar = $c.BeginConnect("127.0.0.1", $Port, $null, $null)
    $ok = $iar.AsyncWaitHandle.WaitOne(500, $false)
    if (-not $ok) { $c.Close(); return $false }
    $c.EndConnect($iar) | Out-Null
    $c.Close()
    return $true
  } catch { return $false }
}

function Test-Http([string]$Url, [hashtable]$Headers = $null, [int]$TimeoutSec = 4) {
  try {
    $params = @{ Uri = $Url; UseBasicParsing = $true; TimeoutSec = $TimeoutSec }
    if ($Headers) { $params.Headers = $Headers }
    $r = Invoke-WebRequest @params
    return ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500)
  } catch {
    if ($_.Exception.Response) {
      $code = [int]$_.Exception.Response.StatusCode
      # 401 on Spark/Genius means tunnel + service are up (auth required)
      return ($code -eq 401 -or ($code -ge 200 -and $code -lt 500))
    }
    return $false
  }
}

function Get-DotEnvValue([string]$Path, [string]$Key) {
  if (-not (Test-Path $Path)) { return $null }
  $line = Get-Content $Path | Where-Object { $_ -match ("^" + [regex]::Escape($Key) + "=") } | Select-Object -First 1
  if (-not $line) { return $null }
  return ($line.Substring($Key.Length + 1)).Trim()
}

function Set-DotEnvValue([string]$Path, [string]$Key, [string]$Value) {
  $lines = @()
  if (Test-Path $Path) { $lines = @(Get-Content $Path) }
  $found = $false
  $out = foreach ($l in $lines) {
    if ($l -match ("^" + [regex]::Escape($Key) + "=")) {
      $found = $true
      ($Key + "=" + $Value)
    } else {
      $l
    }
  }
  if (-not $found) { $out = @($out) + ($Key + "=" + $Value) }
  Set-Content -Path $Path -Value $out -Encoding utf8
}

function Ensure-Tunnel {
  # Forward H200 AI plane + cold VLM ports (Qwen :8009, Gemma12B :8005).
  # :8009/:8005 TCP can be up while remotes are still cold — that is expected.
  # GBrain :8210 is H200-hosted (cutover) — must be forwarded or stack falls into local docker hang.
  $need = @(8900, 8910, 8082, 8700, 8801, 9010, 8210, 8211, 8209, 8829, 8009, 8005)
  $missing = @($need | Where-Object { -not (Test-Port $_) })
  if ($missing.Count -eq 0) {
    Write-Ok ("H200 tunnels already listening (" + ($need -join ", ") + ")")
    return
  }
  Write-Step ("Starting SSH tunnel to " + $H200Host + " (missing: " + ($missing -join ", ") + ")")
  if (Test-Path $TunnelPidFile) {
    $old = Get-Content $TunnelPidFile -ErrorAction SilentlyContinue
    if ($old) { Stop-Process -Id ([int]$old) -Force -ErrorAction SilentlyContinue }
  }
  # Free leftover LocalForwards (e.g. ad-hoc :8005-only tunnel) so ExitOnForwardFailure succeeds.
  foreach ($port in $need) {
    try {
      Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique |
        ForEach-Object {
          $proc = Get-Process -Id $_ -ErrorAction SilentlyContinue
          if ($proc -and $proc.ProcessName -match '^(ssh|ssh-agent)$') {
            Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
          }
        }
    } catch {}
  }
  Start-Sleep -Seconds 1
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
  Start-Sleep -Seconds 3
  $coreNeed = @(8900, 8910, 8700, 8801, 9010, 8210, 8211, 8209, 8829)
  $still = @($coreNeed | Where-Object { -not (Test-Port $_) })
  if ($still.Count -gt 0) {
    Write-Warn ("Tunnel incomplete - still closed: " + ($still -join ", ") + ". Is H200 STEP 1 up?")
  } else {
    Write-Ok ("Tunnel up (pid=" + $p.Id + "; :8009/:8005 ready for auto-warm)")
  }
}

function Ensure-QwenWarmAgent {
  if (-not (Test-Path $WarmAgentScript)) {
    Write-Warn "missing ops/shinrai-qwen-warm-agent.ps1 - Factory cannot auto-warm Qwen/12B"
    return
  }
  $needRestart = $false
  if ((Test-Port 8098) -and (Test-Http "http://127.0.0.1:8098/health")) {
    try {
      $h = (Invoke-WebRequest "http://127.0.0.1:8098/health" -UseBasicParsing -TimeoutSec 3).Content
      if ($h -match "gemma12b_up") {
        Write-Ok "VLM auto-warm agent :8098 (/warm + /warm-12b)"
        return
      }
      Write-Step "Warm agent :8098 is stale (no warm-12b) - restarting"
      $needRestart = $true
    } catch {
      Write-Step "Warm agent health unreadable - restarting"
      $needRestart = $true
    }
  }
  if (-not $needRestart -and (Test-Port 8098) -and (Test-Http "http://127.0.0.1:8098/health")) {
    return
  }
  Write-Step "Starting VLM auto-warm agent :8098"
  if (Test-Path $WarmAgentPidFile) {
    $old = Get-Content $WarmAgentPidFile -ErrorAction SilentlyContinue
    if ($old) { Stop-Process -Id ([int]$old) -Force -ErrorAction SilentlyContinue }
  }
  try {
    Get-NetTCPConnection -LocalPort 8098 -State Listen -ErrorAction SilentlyContinue |
      Select-Object -ExpandProperty OwningProcess -Unique |
      ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
  } catch {
    # ignore cleanup races
  }
  $log = Join-Path $StateDir "qwen-warm-agent.out.log"
  $err = Join-Path $StateDir "qwen-warm-agent.err.log"
  $argLine = "-NoProfile -ExecutionPolicy Bypass -File `"$WarmAgentScript`" -Listen -H200Host `"$H200Host`""
  $p = Start-Process -FilePath "powershell.exe" -ArgumentList $argLine `
    -WindowStyle Hidden -PassThru -RedirectStandardOutput $log -RedirectStandardError $err
  Set-Content -Path $WarmAgentPidFile -Value $p.Id
  for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Milliseconds 500
    if (Test-Http "http://127.0.0.1:8098/health") {
      Write-Ok ("VLM auto-warm agent :8098 (pid=" + $p.Id + ")")
      return
    }
  }
  Write-Warn ("VLM warm agent not healthy yet - see " + $err)
}

function Ensure-Core {
  if (Test-Http "http://127.0.0.1:3001/health") {
    Write-Ok "Core :3001"
    return
  }
  Write-Step "Starting Core BE (npm run dev)"
  $npm = (Get-Command npm.cmd -ErrorAction SilentlyContinue).Source
  if (-not $npm) { Write-Bad "npm.cmd not found"; return }
  Get-ChildItem Env:SHINRAI_*, Env:SIL_*, Env:CORS_* -ErrorAction SilentlyContinue | ForEach-Object {
    Remove-Item ("Env:" + $_.Name) -ErrorAction SilentlyContinue
  }
  $log = Join-Path $env:TEMP "shinrai-core-be.log"
  $err = Join-Path $env:TEMP "shinrai-core-be.err.log"
  Start-Process -FilePath $npm -ArgumentList @("run", "dev") -WorkingDirectory $BeDir `
    -RedirectStandardOutput $log -RedirectStandardError $err -WindowStyle Hidden | Out-Null
  for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 1
    if (Test-Http "http://127.0.0.1:3001/health") { Write-Ok "Core :3001"; return }
  }
  Write-Bad ("Core did not become healthy - see " + $err)
}

function Ensure-Fe {
  if (Test-Port 3137) { Write-Ok "FE :3137"; return }
  Write-Step "Starting Frontend (next dev -p 3137)"
  $npm = (Get-Command npm.cmd -ErrorAction SilentlyContinue).Source
  if (-not $npm) { Write-Bad "npm.cmd not found"; return }
  $log = Join-Path $env:TEMP "shinrai-fe.log"
  $err = Join-Path $env:TEMP "shinrai-fe.err.log"
  Start-Process -FilePath $npm -ArgumentList @("run", "dev", "--", "-p", "3137") -WorkingDirectory $FeDir `
    -RedirectStandardOutput $log -RedirectStandardError $err -WindowStyle Hidden | Out-Null
  for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Seconds 1
    if (Test-Port 3137) { Write-Ok "FE :3137"; return }
  }
  Write-Warn ("FE not ready yet - see " + $err)
}

function Ensure-Hermes {
  if (Test-Http "http://127.0.0.1:8801/health") { Write-Ok "Hermes :8801"; return }
  if (-not (Test-Path $HermesHome)) {
    Write-Warn ("Hermes home missing: " + $HermesHome + " - skip")
    return
  }
  Write-Step "Starting Hermes gateway :8801"
  $py = Join-Path $HermesDir ".venv\Scripts\python.exe"
  if (-not (Test-Path $py)) { Write-Bad "Hermes venv python missing"; return }
  $log = Join-Path $env:TEMP "shinrai-hermes-8801.log"
  $err = Join-Path $env:TEMP "shinrai-hermes-8801.err.log"
  $env:HERMES_HOME = $HermesHome
  $env:PYTHONPATH = $AgentsDir
  $env:PYTHONUNBUFFERED = "1"
  Get-Content (Join-Path $HermesHome ".env") -ErrorAction SilentlyContinue | ForEach-Object {
    if ([string]::IsNullOrWhiteSpace($_) -or $_ -match '^\s*#' -or $_ -notmatch '=') { return }
    $k, $v = $_.Split("=", 2)
    if ($k -match '^(API_SERVER_|SHINRAI_PRODUCT|OPENAI_|MOAT_)') {
      Set-Item -Path ("Env:" + $k.Trim()) -Value $v.Trim().Trim('"').Trim("'")
    }
  }
  Start-Process -FilePath $py -ArgumentList @("-m", "hermes_cli.main", "gateway", "run", "--replace") `
    -WorkingDirectory $HermesDir -RedirectStandardOutput $log -RedirectStandardError $err -WindowStyle Hidden | Out-Null
  for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Seconds 1
    if (Test-Http "http://127.0.0.1:8801/health") { Write-Ok "Hermes :8801"; return }
  }
  Write-Bad ("Hermes not healthy - see " + $err)
}

function Ensure-GBrain {
  if (Test-Http "http://127.0.0.1:8210/health") { Write-Ok "GBrain :8210"; return }
  Write-Step "Starting GBrain :8210 (docker compose)"
  $dockerExe = (Get-Command docker.exe -ErrorAction SilentlyContinue).Source
  if (-not $dockerExe) { $dockerExe = "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin\docker.exe" }
  if (-not (Test-Path $dockerExe)) { Write-Warn "docker.exe missing - skip GBrain"; return }
  & $dockerExe info 1>$null 2>$null
  if ($LASTEXITCODE -ne 0) {
    Write-Warn "GBrain :8210 down - Docker not ready. Re-run after Docker Desktop is up."
    return
  }
  $gbrainCompose = Join-Path $RepoRoot "deploy\product\docker-compose.gbrain-laptop.yml"
  if (-not (Test-Path $gbrainCompose)) { Write-Warn "missing docker-compose.gbrain-laptop.yml"; return }
  $token = Get-DotEnvValue $BeEnv "SHINRAI_SPARK_TOKEN"
  if (-not $token) { $token = Get-DotEnvValue $BeEnv "SHINRAI_GENIUS_API_KEY" }
  if ($token) {
    $env:SHINRAI_SPARK_TOKEN = $token
    $env:SHINRAI_EMBED_TOKEN = $token
  }
  $env:SHINRAI_SPARK_EMBED_URL = "http://host.docker.internal:8900"
  $env:SHINRAI_SPARK_RERANK_URL = "http://host.docker.internal:8900"
  $env:SHINRAI_EMBED_BACKEND = "spark"
  $env:SHINRAI_RERANK_BACKEND = "spark"
  Push-Location $RepoRoot
  & $dockerExe compose -f $gbrainCompose up -d --build
  Pop-Location
  for ($i = 0; $i -lt 45; $i++) {
    Start-Sleep -Seconds 2
    if (Test-Http "http://127.0.0.1:8210/health") { Write-Ok "GBrain :8210"; return }
  }
  Write-Warn "GBrain not healthy yet - docker logs shinrai-gbrain"
}

function Ensure-Factory {
  if ((Test-Http "http://127.0.0.1:8420/health") -and (Test-Port 8421) -and (Test-Port 8422)) {
    Write-Ok "Factory CAD :8420/:8421/:8422"
    return
  }
  Write-Step "Starting Factory CAD (docker compose)"
  if (-not (Test-Path $FactoryCompose)) { Write-Bad ("Missing " + $FactoryCompose); return }
  $dockerExe = $null
  foreach ($c in @(
      (Get-Command docker.exe -ErrorAction SilentlyContinue).Source,
      "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin\docker.exe"
    )) {
    if ($c -and (Test-Path $c)) { $dockerExe = $c; break }
  }
  if (-not $dockerExe) { Write-Bad "docker.exe not found"; return }
  # Auto-launch Docker Desktop if engine is down
  try {
    & $dockerExe info 1>$null 2>$null
    if ($LASTEXITCODE -ne 0) { throw "down" }
  } catch {
    $dd = Join-Path $env:LOCALAPPDATA "Programs\DockerDesktop\Docker Desktop.exe"
    if (Test-Path $dd) {
      Write-Step "Starting Docker Desktop..."
      Start-Process $dd | Out-Null
      $readyEngine = $false
      for ($i = 0; $i -lt 48; $i++) {
        Start-Sleep -Seconds 5
        & $dockerExe info 1>$null 2>$null
        if ($LASTEXITCODE -eq 0) { $readyEngine = $true; Write-Ok ("Docker engine ready (" + ($i * 5) + "s)"); break }
      }
      if (-not $readyEngine) {
        Write-Bad "Docker Desktop did not become ready - open it manually, then re-run laptop-up"
        return
      }
    } else {
      Write-Bad "Docker engine not running - start Docker Desktop"
      return
    }
  }
  $token = Get-DotEnvValue $BeEnv "SHINRAI_SPARK_TOKEN"
  if (-not $token) { $token = Get-DotEnvValue $BeEnv "SHINRAI_GENIUS_API_KEY" }
  if ($token) {
    $env:SHINRAI_SPARK_TOKEN = $token
    $env:OPENAI_API_KEY = $token
    $env:SHINRAI_GENIUS_API_KEY = $token
  }
  $env:SHINRAI_BE_GENIUS_URL = "http://host.docker.internal:8910/v1"
  $env:SHINRAI_UNLIMITED_OCR_URL = "http://host.docker.internal:9010"
  $env:FACTORY_INGEST_URL = "http://host.docker.internal:8209"
  # Factory VLM = Qwen9B. URLs always set; auto-warm agent starts H200 Qwen when
  # Pipeline A misses confidence and Feature Recognition needs the VLM.
  $env:FACTORY_VISION_BACKEND = "qwen9b"
  $env:FACTORY_WORKER_DEFAULT = "qwen9b"
  $env:FACTORY_QWEN9B_VL_MODEL = "qwen35-9b-vision"
  $env:FACTORY_QWEN9B_DOC_MODEL = "qwen35-9b-vision"
  $env:SHINRAI_CUTOVER_ENABLE_QWEN = "1"
  $env:FACTORY_QWEN9B_VL_URL = "http://host.docker.internal:8009/v1"
  $env:FACTORY_QWEN9B_DOC_URL = "http://host.docker.internal:8009/v1"
  $env:FACTORY_QWEN_AUTO_WARM = "1"
  $env:FACTORY_QWEN_AUTO_WARM_URL = "http://host.docker.internal:8098"
  # Gemma 12B: sidecar today (:8005), Spark alias later (FACTORY_12B_PLANE=spark).
  $env:FACTORY_12B_PLANE = "sidecar"
  $env:FACTORY_12B_VISION_URL = "http://host.docker.internal:8005/v1"
  $env:FACTORY_12B_VISION_MODEL = "factory-vision"
  $env:FACTORY_12B_AUTO_WARM = "1"
  $env:FACTORY_12B_AUTO_WARM_URL = "http://host.docker.internal:8098"
  if (Test-Http "http://127.0.0.1:8009/v1/models") {
    Write-Step "Factory VLM = Qwen9B (already warm :8009)"
  } else {
    Write-Step "Factory VLM = Qwen9B (auto-warm via :8098 when Pipeline A needs VLM)"
  }
  if (Test-Http "http://127.0.0.1:8005/v1/models") {
    Write-Step "Gemma12B vision :8005 already warm (tunnel)"
  } else {
    Write-Step "Gemma12B vision :8005 cold-ok (auto-warm via :8098 /warm-12b)"
  }
  if ($WithQwen) {
    Write-Step "WithQwen is deprecated - auto-warm is always enabled"
  }

  Push-Location $RepoRoot
  & docker compose -f $FactoryCompose up -d --build
  Pop-Location
  $ready = $false
  for ($i = 0; $i -lt 90; $i++) {
    Start-Sleep -Seconds 2
    if (Test-Http "http://127.0.0.1:8420/health") {
      Write-Ok ("Factory CAD :8420 (waited " + ($i * 2) + "s)")
      $ready = $true
      break
    }
  }
  if (-not $ready) { Write-Bad "Factory :8420 not healthy - docker logs shinrai-factory" }
  if (Test-Path $BeEnv) {
    $prev = Get-DotEnvValue $BeEnv "SHINRAI_FACTORY_URL"
    Set-DotEnvValue $BeEnv "SHINRAI_FACTORY_URL" "http://127.0.0.1:8420"
    Write-Ok "BE SHINRAI_FACTORY_URL=http://127.0.0.1:8420"
    if ($prev -ne "http://127.0.0.1:8420" -and (Test-Http "http://127.0.0.1:3001/health")) {
      Write-Step "Restarting Core so it reloads SHINRAI_FACTORY_URL"
      $owners = Get-NetTCPConnection -LocalPort 3001 -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique
      foreach ($procId in $owners) {
        try { Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue } catch {}
      }
      Start-Sleep -Seconds 2
      Ensure-Core
    }
  }
}

function Stop-Factory {
  Write-Step "Stopping Factory CAD"
  Push-Location $RepoRoot
  & docker compose -f $FactoryCompose down
  Pop-Location
}

function Show-Matrix {
  Write-Host ""
  Write-Host "======== STEP 2 - LAPTOP HEALTH MATRIX ========" -ForegroundColor Cyan
  $rows = @(
    @{ n = "Core"; p = 3001; u = "http://127.0.0.1:3001/health"; opt = $false },
    # Next.js sometimes slow on first HTTP — TCP listen is enough for "up"
    @{ n = "FE"; p = 3137; u = $null; opt = $false },
    @{ n = "Hermes"; p = 8801; u = "http://127.0.0.1:8801/health"; opt = $false },
    @{ n = "GBrain"; p = 8210; u = "http://127.0.0.1:8210/health"; opt = $false },
    @{ n = "Factory API"; p = 8420; u = "http://127.0.0.1:8420/health"; opt = $false },
    @{ n = "Factory render"; p = 8421; u = "http://127.0.0.1:8421/health"; opt = $false },
    @{ n = "Factory compile"; p = 8422; u = "http://127.0.0.1:8422/health"; opt = $false },
    @{ n = "Spark (tunnel)"; p = 8900; u = "http://127.0.0.1:8900/health"; opt = $false },
    @{ n = "Genius (tunnel)"; p = 8910; u = "http://127.0.0.1:8910/health"; opt = $false },
    @{ n = "SIL (tunnel)"; p = 8700; u = "http://127.0.0.1:8700/health"; opt = $false },
    # OCR may be cold if H200 skipped it — fail-soft for laptop matrix (ingest/Paddle still work)
    @{ n = "OCR (tunnel)"; p = 9010; u = "http://127.0.0.1:9010/health"; opt = $true },
    @{ n = "ASR (tunnel)"; p = 8211; u = "http://127.0.0.1:8211/health"; opt = $false },
    @{ n = "Ingest (tunnel)"; p = 8209; u = "http://127.0.0.1:8209/health"; opt = $false },
    @{ n = "Paddle (tunnel)"; p = 8829; u = $null; opt = $true },
    @{ n = "VLM warm agent"; p = 8098; u = "http://127.0.0.1:8098/health"; opt = $false },
    @{ n = "Qwen VLM"; p = 8009; u = "http://127.0.0.1:8009/v1/models"; opt = $true },
    @{ n = "Gemma12B vision"; p = 8005; u = "http://127.0.0.1:8005/v1/models"; opt = $true }
  )
  $fail = 0
  foreach ($r in $rows) {
    $tcp = Test-Port $r.p
    $httpOk = $false
    if ($r.u -and $tcp) { $httpOk = Test-Http $r.u }
    $up = $tcp -and ($httpOk -or -not $r.u)
    if ($up) {
      Write-Ok ("{0,-16} :{1} UP" -f $r.n, $r.p)
    } elseif ($r.opt) {
      Write-Warn ("{0,-16} :{1} DOWN (optional / cold-ok)" -f $r.n, $r.p)
    } else {
      Write-Bad ("{0,-16} :{1} DOWN" -f $r.n, $r.p)
      $fail++
    }
  }
  Write-Host ""
  Write-Host "STEP 1 (H200): bash ops/shinrai-h200-up.sh --status" -ForegroundColor DarkGray
  Write-Host "Spark scheduler + KV: on H200 (tunnel :8900)." -ForegroundColor DarkGray
  Write-Host "Qwen :8009 / Gemma12B :8005: cold-ok; auto-warm via :8098 (/warm, /warm-12b)." -ForegroundColor DarkGray
  return $fail
}

Write-Host ("SHINRAI stack orchestrator  repo=" + $RepoRoot) -ForegroundColor Cyan

if ($DownFactory) {
  Stop-Factory
  exit 0
}

if ($Up) {
  Ensure-Tunnel
  Ensure-QwenWarmAgent
  Ensure-Core
  Ensure-Fe
  Ensure-Hermes
  Ensure-GBrain
  Ensure-Factory
  # Long Factory docker builds can outlive a flaky FE probe — re-ensure before matrix.
  if (-not (Test-Port 3137)) { Ensure-Fe }
}

if (-not $Up -and -not $Status -and -not $DownFactory) { $Status = $true }

$code = Show-Matrix
if ($code -gt 0) { exit 1 } else { exit 0 }
