<#
  start-shinrai.ps1 — bring up the full SHINRAI dev stack on Windows.
  Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

  Starts, in order (each long-running service in its own window so you see logs):
    1. LLM model stack  (Docker: genius :8003, embed :8220, rerank :8221)
    2. GBrain           (:8210  — retrieval/grounding, host uv)
    3. Ingest sidecar   (:8209  — document parsing, host uv)
    4. Hermes runtime   (:8801  — the Assistant's answer engine, host)
    5. core-be          (:3001  — the API, host tsx)
    6. core-fe          (:3137  — the web UI, host next)

  Secrets (runtime key / moat / jwt) are generated ONCE into
  $HOME\.shinrai\dev-secrets.json and reused so core-be and the runtime always
  match. Re-running is safe: healthy services are left alone.

  Usage:   powershell -ExecutionPolicy Bypass -File .\start-shinrai.ps1
  Stop:    .\start-shinrai.ps1 -Stop

  GENIUS LANE (W0.3). By default this starts the LOCAL CPU stack and serves
  Gemma 4 E4B on :8003. That is an EDGE model, not the 26B-A4B genius — see the
  banner in deploy/llm-stack/docker-compose.yml. To run against the real genius
  on H200 instead (tunnel up, ops/h200-laptop-cutover-up.sh):

      .\start-shinrai.ps1 -GeniusUrl http://127.0.0.1:8910/v1

  A non-local -GeniusUrl SKIPS the local docker model stack entirely; embed and
  rerank still come from wherever SHINRAI_EMBED_URL / SHINRAI_RERANK_URL point.

  FAST LANE is OFF unless -FastlaneUrl is given. Nothing serves :8004 locally
  (this compose has genius/embed/rerank only), and llm.ts treats an unset
  fast-lane as "use the genius" — which is also the Spark cutover behaviour under
  max_llm_residents=1. Wiring it to a dead port instead made every fast: true call
  (Conductor plan, email triage, rolling summaries, query rewrite) fail and be
  silently skipped by its fail-soft caller.
#>
param(
  [switch]$Stop,
  [string]$GeniusUrl  = $(if ($env:SHINRAI_GENIUS_URL) { $env:SHINRAI_GENIUS_URL } else { "http://127.0.0.1:8003/v1" }),
  [string]$FastlaneUrl = $env:SHINRAI_FASTLANE_URL
)

# A genius on loopback :8003 is the local docker lane; anything else is remote
# (H200 proxy, tunnel) and must not trigger a local model-stack start.
$GeniusIsLocal = $GeniusUrl -match '^https?://(127\.0\.0\.1|localhost):8003(/|$)'

$ErrorActionPreference = "Stop"
$Repo = $PSScriptRoot
$ShinraiHome = Join-Path $HOME ".shinrai"
New-Item -ItemType Directory -Force -Path $ShinraiHome | Out-Null

function Test-Health($port) {
  try { Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$port/health" -TimeoutSec 3 | Out-Null; return $true }
  catch { return $false }
}
function Wait-Health($port, $name, $maxSec = 120) {
  for ($i = 0; $i -lt ($maxSec / 3); $i++) {
    if (Test-Health $port) { Write-Host "   ✓ $name healthy (:$port)" -ForegroundColor Green; return $true }
    Start-Sleep 3
  }
  Write-Host "   ✗ $name did NOT become healthy on :$port — check its window" -ForegroundColor Red; return $false
}
function Start-Svc($title, $workdir, $command) {
  # launch a persistent PowerShell window running $command in $workdir
  Start-Process powershell -ArgumentList @(
    "-NoExit","-Command",
    "`$host.UI.RawUI.WindowTitle='$title'; Set-Location '$workdir'; $command"
  ) | Out-Null
}

if ($Stop) {
  Write-Host "Stopping SHINRAI host services (LLM containers left running)..." -ForegroundColor Yellow
  foreach ($p in 3137,3001,8801,8209,8210) {
    # NOT $pid: that is a read-only PowerShell automatic variable (this process's
    # own id), so assigning it throws "Cannot overwrite variable PID" on every
    # port and -Stop stops nothing. The missing BOM used to hide this behind a
    # parse error, so the script had two faults stacked.
    $ownerPid = (Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1).OwningProcess
    if ($ownerPid) { Stop-Process -Id $ownerPid -Force -ErrorAction SilentlyContinue; Write-Host "  stopped :$p (pid $ownerPid)" }
  }
  Write-Host "Done. (To stop models: docker compose -f deploy/llm-stack/docker-compose.yml down)"
  return
}

# ── secrets (generate once, reuse) ───────────────────────────────────────────
$SecretsFile = Join-Path $ShinraiHome "dev-secrets.json"
if (Test-Path $SecretsFile) {
  $S = Get-Content $SecretsFile -Raw | ConvertFrom-Json
} else {
  function New-Hex { -join ((1..32) | ForEach-Object { '{0:x2}' -f (Get-Random -Max 256) }) }
  $S = [pscustomobject]@{ runtime_key = New-Hex; moat = New-Hex; jwt = New-Hex }
  $S | ConvertTo-Json | Set-Content $SecretsFile
  Write-Host "Generated dev secrets → $SecretsFile" -ForegroundColor Cyan
}

Write-Host "`n=== SHINRAI startup ($Repo) ===" -ForegroundColor Cyan

# ── 1. LLM model stack (Docker, CPU) ─────────────────────────────────────────
if ($GeniusIsLocal) {
  Write-Host "1) LLM model stack (docker, LOCAL CPU lane — Gemma 4 E4B, not the 26B genius)..."
  if (-not (Test-Health 8003)) {
    docker compose -f "$Repo/deploy/llm-stack/docker-compose.yml" up -d | Out-Null
  }
  Wait-Health 8003 "genius"  600 | Out-Null
  Wait-Health 8220 "embed"   120 | Out-Null
  Wait-Health 8221 "rerank"  120 | Out-Null
} else {
  Write-Host "1) LLM model stack: SKIPPED — genius is remote ($GeniusUrl)" -ForegroundColor Yellow
  Write-Host "   (ensure the H200 tunnel is up: bash ops/h200-laptop-cutover-up.sh)"
}

# ── 2. GBrain (:8210) ────────────────────────────────────────────────────────
Write-Host "2) GBrain (:8210)..."
if (-not (Test-Health 8210)) {
  Start-Svc "shinrai-gbrain" "$Repo\projects\shinrai\brain" (
    "`$env:SHINRAI_EMBED_URL='http://127.0.0.1:8220';" +
    "`$env:SHINRAI_RERANK_URL='http://127.0.0.1:8221';" +
    "`$env:SHINRAI_GBRAIN_DATA='$Repo\projects\shinrai\brain\.dev-data\gbrain';" +
    "uv run python -m uvicorn shinrai_gbrain.server:app --host 0.0.0.0 --port 8210")
  Wait-Health 8210 "gbrain" 180 | Out-Null
} else { Write-Host "   ✓ gbrain already up" -ForegroundColor Green }

# ── 3. Ingest sidecar (:8209) ────────────────────────────────────────────────
Write-Host "3) Ingest sidecar (:8209)..."
if (-not (Test-Health 8209)) {
  Start-Svc "shinrai-ingest" "$Repo\projects\shinrai\ingest" (
    "uv run python -m uvicorn shinrai_ingest.server:app --host 0.0.0.0 --port 8209")
  Wait-Health 8209 "ingest" 180 | Out-Null
} else { Write-Host "   ✓ ingest already up" -ForegroundColor Green }

# ── 4. Hermes runtime (:8801) ────────────────────────────────────────────────
Write-Host "4) Hermes agent runtime (:8801)..."
$RtHome = "$ShinraiHome\runtime\corporate"
if (-not (Test-Path "$RtHome\.env")) {
  Write-Host "   creating runtime home (needs git-bash 'bash' on PATH)..."
  bash "$Repo/projects/shinrai/agents/runtime/mk-home.sh" `
    "$RtHome" corporate "$GeniusUrl" 8801 $S.runtime_key $S.moat "" shinrai-genius | Out-Null
}
# the runtime home's .env is the source of truth for the key + moat; core-be MUST match it
$envLines = Get-Content "$RtHome\.env"
$RtKey  = (($envLines | Where-Object { $_ -like 'API_SERVER_KEY=*' }) -replace 'API_SERVER_KEY=','').Trim()
$RtMoat = (($envLines | Where-Object { $_ -like 'MOAT_SECRET=*' })   -replace 'MOAT_SECRET=','').Trim()
if (-not (Test-Health 8801)) {
  $venvPy = "$Repo\projects\shinrai\agents\hermes\.venv\Scripts\python.exe"
  Start-Svc "shinrai-runtime" "$Repo\projects\shinrai\agents\hermes" (
    "`$env:HERMES_HOME='$RtHome';" +
    "`$env:PYTHONPATH='$Repo\projects\shinrai\agents';" +
    "& '$venvPy' -m hermes_cli.main gateway run --replace")
  Wait-Health 8801 "runtime" 120 | Out-Null
} else { Write-Host "   ✓ runtime already up" -ForegroundColor Green }

# ── 5. core-be (:3001) ───────────────────────────────────────────────────────
Write-Host "5) core-be (:3001)..."
$BeDir = "$Repo\projects\shinrai\BE"
$BeEnv = Join-Path $BeDir ".env"
$BeDb = Join-Path $BeDir ".dev-data\shinrai.db"
$OpEmail = $null
$OpPasswordFile = Join-Path $ShinraiHome "operator-bootstrap-password"
if (Test-Path $BeEnv) {
  Get-Content $BeEnv | ForEach-Object {
    if ($_ -match '^\s*SHINRAI_OPERATOR_BOOTSTRAP_EMAIL=(.*)$') { $OpEmail = $Matches[1].Trim().Trim('"') }
    if ($_ -match '^\s*SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE=(.*)$') { $OpPasswordFile = $Matches[1].Trim().Trim('"') }
  }
}
if (-not $OpEmail) { $OpEmail = "demo@shinrai.local" }
if (-not (Test-Path $OpPasswordFile)) {
  throw "operator bootstrap password file missing: $OpPasswordFile (see docs/AUTH-BOOTSTRAP.md)"
}
if (-not (Test-Health 3001)) {
  Write-Host "   seeding Education + Factory QA fixtures (Corporate mailbox left intact)..."
  $env:SHINRAI_DB_PATH = $BeDb
  $env:SHINRAI_FACTORY_DB_PATH = Join-Path $BeDir ".dev-data\factory\shinrai.db"
  Push-Location $BeDir
  try { node --experimental-strip-types src/seed/seed-qa-workspace.mjs | Out-Host }
  finally { Pop-Location }
  Start-Svc "shinrai-core-be" $BeDir (
    "`$env:PORT='3001';" +
    "`$env:SHINRAI_DB_PATH='$BeDb';" +
    "`$env:SHINRAI_FACTORY_DB_PATH='$BeDir\.dev-data\factory\shinrai.db';" +
    "`$env:SHINRAI_OPERATOR_BOOTSTRAP_EMAIL='$OpEmail';" +
    "`$env:SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE='$OpPasswordFile';" +
    "`$env:SHINRAI_BRAIN_URL='http://127.0.0.1:8210';" +
    "`$env:SHINRAI_INGEST_URL='http://127.0.0.1:8209';" +
    "`$env:SHINRAI_GENIUS_URL='$GeniusUrl';" +
    "`$env:SHINRAI_GENIUS_MODEL='shinrai-genius';" +
    # Fast lane only when explicitly supplied — an unset URL makes llm.ts route
    # fast: true calls to the genius instead of failing against a dead port.
    $(if ($FastlaneUrl) { "`$env:SHINRAI_FASTLANE_URL='$FastlaneUrl';" } else { "" }) +
    "`$env:SUPABASE_JWT_SECRET='$($S.jwt)';" +
    "`$env:SHINRAI_MOAT_SECRET='$RtMoat';" +
    "`$env:SHINRAI_AGENT_RUNTIME_URL_CORPORATE='http://127.0.0.1:8801';" +
    "`$env:SHINRAI_AGENT_RUNTIME_KEY_CORPORATE='$RtKey';" +
    "`$env:SHINRAI_ALLOW_DEV_LOGIN='1';" +
    "`$env:SHINRAI_SYNC_ENABLED='0';" +
    "`$env:SHINRAI_BRAIN_SEARCH_TIMEOUT_MS='90000';" +   # CPU search is 30-40s (GPU: leave default)
    "`$env:SHINRAI_TURN_TIMEOUT_MS='1800000';" +          # CPU generation is minutes (GPU: leave default)
    "npx tsx src/server.ts")
  Wait-Health 3001 "core-be" 120 | Out-Null
} else { Write-Host "   ✓ core-be already up" -ForegroundColor Green }

# ── 6. core-fe (:3137) ───────────────────────────────────────────────────────
Write-Host "6) core-fe (:3137)..."
if (-not (Test-Health 3137)) {
  Start-Svc "shinrai-core-fe" "$Repo\projects\shinrai\frontend" (
    "`$env:CORE_API_PROXY_TARGET='http://127.0.0.1:3001';" +
    "`$env:NEXT_PUBLIC_SHINRAI_DEV_LOGIN='1';" +
    "npm run dev")
} else { Write-Host "   ✓ core-fe already up" -ForegroundColor Green }

Write-Host "`n=== SHINRAI is starting ===" -ForegroundColor Green
Write-Host "  Web UI : http://127.0.0.1:3137/login"
Write-Host "  Login  : $OpEmail  (password file: $OpPasswordFile)"
Write-Host "  SKUs   : Corporate · Education · Factory — same operator, pick the product on /login"
Write-Host "  API    : http://127.0.0.1:3001/health"
Write-Host "`nNOTE: models run on CPU here — the Assistant works but is SLOW"
Write-Host "      (search ~30-40s, generation minutes). For real speed, run the"
Write-Host "      LLM stack on a GPU. Stop everything with:  .\start-shinrai.ps1 -Stop`n"
