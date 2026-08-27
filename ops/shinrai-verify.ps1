#Requires -Version 5.1
<#
.SYNOPSIS
  Verify the SHINRAI stack is not just listening, but actually working.

.DESCRIPTION
  Run by ops/shinrai-boot.ps1 after a logon bring-up, and safe to run by hand at
  any time. Writes a timestamped report plus a stable verify-latest.log, so the
  evidence from an unattended boot survives for whoever reads it next.

  Checks three things a port scan cannot:

    1. HEALTH   — every service answers, tunnelled ones with their bearer token.
    2. IDENTITY — :8210 is the H200 brain and not the local fallback container.
       This is the failure that has no symptom: the port is up, the BE is happy,
       and every answer silently comes back ungrounded. Decided by WHICH PROCESS
       owns the port (ssh tunnel vs Docker), which cannot go stale the way a
       sentinel document can.
    3. GROUNDING — the retrieval path returns real chunks for a real query.

.PARAMETER Quick
  Skip the grounding probe (health + identity only).
#>
param([switch]$Quick)

$ErrorActionPreference = "Continue"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$EnvFile = Join-Path $Repo "projects\shinrai\BE\.env"
$LogDir = Join-Path $env:USERPROFILE ".shinrai\stack"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Report = Join-Path $LogDir "verify-$Stamp.log"
$Latest = Join-Path $LogDir "verify-latest.log"

$lines = New-Object System.Collections.Generic.List[string]
function Say($msg) { Write-Host $msg; $lines.Add($msg) | Out-Null }

function Get-EnvValue($name) {
    if (-not (Test-Path $EnvFile)) { return "" }
    foreach ($l in Get-Content $EnvFile) {
        if ($l -match "^\s*$([regex]::Escape($name))\s*=\s*(.+)$") { return $Matches[1].Trim() }
    }
    return ""
}

$failures = 0
function Probe($label, $url, $token, $optional) {
    $headers = @{}
    if ($token) { $headers["Authorization"] = "Bearer $token" }
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri $url -Headers $headers -TimeoutSec 25
        Say ("  {0,-22} OK" -f $label)
    }
    catch {
        $code = $_.Exception.Response.StatusCode.value__
        if ($optional) {
            Say ("  {0,-22} COLD ({1})" -f $label, $(if ($code) { $code } else { "no response" }))
            return
        }
        Say ("  {0,-22} FAIL ({1})" -f $label, $(if ($code) { $code } else { "no response" }))
        $script:failures++
    }
}

Say "==== SHINRAI verify $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===="
$boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
Say ("boot: {0}   uptime: {1:hh\:mm\:ss}" -f $boot, ((Get-Date) - $boot))

$spark = Get-EnvValue "SHINRAI_SPARK_TOKEN"
$genius = Get-EnvValue "SHINRAI_GENIUS_API_KEY"
$sil = Get-EnvValue "SIL_INTEL_TOKEN"

Say "LAPTOP"
Probe "core-be :3001"       "http://127.0.0.1:3001/health"
Probe "core-fe :3137"       "http://127.0.0.1:3137/login"
Probe "factory :8420"       "http://127.0.0.1:8420/health"
Probe "factory-render:8421" "http://127.0.0.1:8421/health"
Probe "factory-compile:8422" "http://127.0.0.1:8422/health"
Probe "qwen-warm :8098"     "http://127.0.0.1:8098/health"

Say "H200 (via tunnel)"
Probe "spark :8900"         "http://127.0.0.1:8900/health/ready" $spark
Probe "genius :8910"        "http://127.0.0.1:8910/v1/models" $genius
Probe "sil :8700"           "http://127.0.0.1:8700/health" $sil $true
Probe "gbrain :8210"        "http://127.0.0.1:8210/health"
Probe "ingest :8209"        "http://127.0.0.1:8209/health"
Probe "paddle-ocr :8829"    "http://127.0.0.1:8829/health"
Probe "unlimited-ocr :9010" "http://127.0.0.1:9010/health"
Probe "hermes-corp :8801"   "http://127.0.0.1:8801/health" "" $true
Probe "hermes-edu :8802"    "http://127.0.0.1:8802/health" "" $true
Probe "hermes-factory:8805" "http://127.0.0.1:8805/health" "" $true
Probe "hermes-warm :8899"   "http://127.0.0.1:8899/health" "" $true

# ── identity: the failure with no symptom ────────────────────────────────────
# WHICH PROCESS owns 8210 is the ground truth, not what any document contains.
# An earlier version asked for a known document id and called a 0-char answer
# "empty container" — then the user deleted that document and the check cried
# wolf on a perfectly good brain. Ownership cannot go stale: the tunnel is ssh,
# the fallback container is Docker.
Say "BRAIN IDENTITY (the silent failure)"
$owner = $null
try {
    $conn = Get-NetTCPConnection -LocalPort 8210 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($conn) { $owner = (Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue).ProcessName }
}
catch { }
if ($owner -match "ssh") {
    Say "  :8210 is the H200 brain (owned by the ssh tunnel) - correct"
}
elseif ($owner -match "docker|com.docker") {
    Say "  :8210 is the LOCAL FALLBACK CONTAINER, not the H200 brain."
    Say "     Answers will come back ungrounded with no error anywhere."
    Say "     Fix: docker stop shinrai-gbrain, then ops/shinrai-stack-up.ps1 -Up"
    $failures++
}
elseif ($owner) {
    Say "  :8210 owned by an unexpected process ($owner) - check the tunnel"
    $failures++
}
else {
    Say "  :8210 has no listener - the tunnel is down"
    $failures++
}

# ── grounding: retrieval actually returns evidence ───────────────────────────
if (-not $Quick) {
    Say "GROUNDING"
    try {
        $body = @{ tenant_id = "tenant-corp-0001"; product = "corporate"
                   query = "ensemble test macro avg f1-score"; top_k = 3 } | ConvertTo-Json
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:8210/search" -Method Post -Body $body `
            -ContentType "application/json" -TimeoutSec 60
        $hits = @($r.results); if (-not $hits -or $hits.Count -eq 0) { $hits = @($r.hits) }
        if ($hits -and $hits.Count -gt 0 -and $hits[0]) {
            Say ("  retrieval returned {0} hit(s) - top: {1}" -f $hits.Count, $hits[0].title)
        }
        else { Say "  retrieval returned NO hits"; $failures++ }
    }
    catch { Say "  retrieval FAILED - $($_.Exception.Message)"; $failures++ }
}

if ($failures -eq 0) { Say "==== RESULT: ALL GOOD ====" }
else { Say "==== RESULT: $failures CHECK(S) FAILED ====" }

Set-Content -Path $Report -Value $lines -Encoding utf8
Set-Content -Path $Latest -Value $lines -Encoding utf8
Write-Host "report: $Report"
exit $(if ($failures -eq 0) { 0 } else { 1 })
