#Requires -Version 5.1
<#
.SYNOPSIS
  Verify the SHINRAI stack is not just listening, but actually working.

.DESCRIPTION
  Run by ops/shinrai-boot.ps1 after a logon bring-up, and safe to run by hand at any time. Writes a
  timestamped report plus a stable verify-latest.log, so the evidence from an unattended boot survives
  for whoever reads it next.

  Four things a port scan cannot tell you:

    1. PLANE      every port the product calls answers. The list lives in ONE place -
                  `ops/shinrai-laptop-plane-up.sh --status` - and is quoted here verbatim, together with
                  its Factory-container wiring check. It is not re-implemented: a second copy of "what
                  healthy means" is how the docs ended up describing a server that no longer existed.
    2. BRAIN      :8210 is the host GBrain and not a stale Docker container. A container squatting the
                  port answers /health perfectly and returns nothing, so answers come back ungrounded with
                  no error anywhere. Decided by WHICH PROCESS owns the port, which cannot go stale the way
                  a sentinel document can.
    3. DATABASE   a login with credentials that cannot exist is refused with a clean 401, not a 500.
                  Core's /health never touches the database, so a native-module/Node mismatch
                  (better-sqlite3 built for Node 22 running under 24) leaves /health green while EVERY
                  login throws internal_error. Needs no credentials and writes nothing.
    4. GROUNDING  retrieval returns real chunks for a real query.

.PARAMETER Quick
  Skip the grounding probe.
#>
param([switch]$Quick)

$ErrorActionPreference = "Continue"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
. (Join-Path $PSScriptRoot "shinrai-common.ps1")

$LogDir = Join-Path $env:USERPROFILE ".shinrai\stack"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Report = Join-Path $LogDir "verify-$Stamp.log"
$Latest = Join-Path $LogDir "verify-latest.log"

$lines = New-Object System.Collections.Generic.List[string]
function Say($msg) { Write-Host $msg; $lines.Add($msg) | Out-Null }

$failures = 0

# HTTP status without throwing: Windows PowerShell 5.1 and PowerShell 7 both surface the response on the
# exception, and a refusal (401, 500) is an ANSWER here, not an error.
function Get-HttpStatus($url, $method, $body, $headers) {
    try {
        $req = @{ UseBasicParsing = $true; Uri = $url; Method = $method; TimeoutSec = 25 }
        if ($body) { $req.Body = $body; $req.ContentType = "application/json" }
        if ($headers) { $req.Headers = $headers }
        $resp = Invoke-WebRequest @req
        return [int]$resp.StatusCode
    }
    catch {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        return 0
    }
}

Say "==== SHINRAI verify $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===="
$boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
Say ("boot: {0}   uptime: {1:hh\:mm\:ss}" -f $boot, ((Get-Date) - $boot))

# -- 1. the plane ----------------------------------------------------------------------------------
Say "PLANE (ops/shinrai-laptop-plane-up.sh --status)"
$planeScript = Join-Path $Repo "ops\shinrai-laptop-plane-up.sh"
$so = Join-Path $LogDir "verify-plane-$Stamp.out.log"
$se = Join-Path $LogDir "verify-plane-$Stamp.err.log"
try {
    $r = Invoke-ShinraiBash -Script $planeScript -ScriptArgs @("--status") -WorkDir $Repo `
        -OutFile $so -ErrFile $se -TimeoutMinutes 5
    $planeOut = @(Get-ShinraiTail $so 80)
    foreach ($l in $planeOut) { Say ("  " + $l) }

    $hasTable = [bool](@($planeOut | Where-Object { $_ -match 'PORT\s+NAME' }).Count)
    $down = @($planeOut | Where-Object { $_ -match '\sDOWN\s*$' }).Count
    $wiringFails = @($planeOut | Where-Object { $_ -match '\[FAIL\]' }).Count

    if ($r.TimedOut) { Say "  --status did not finish within 5 min"; $failures++ }
    elseif (-not $hasTable) {
        Say "  --status printed no plane table - Git Bash or the script itself failed. stderr:"
        foreach ($l in (Get-ShinraiTail $se 10)) { Say ("    " + $l) }
        $failures++
    }
    else {
        $failures += $down + $wiringFails
        if ($null -ne $r.ExitCode -and $r.ExitCode -ne 0 -and $down -eq 0) {
            Say "  --status exited $($r.ExitCode) with no DOWN row - read its output above"
            $failures++
        }
        if ($down -gt 0) { Say "  $down port(s) the product calls are DOWN (table above)" }
        if ($wiringFails -gt 0) { Say "  the Factory container cannot reach part of its plane (wiring lines above)" }
    }
}
catch { Say "  could not run the plane check: $($_.Exception.Message)"; $failures++ }

# -- 2. identity: the failure with no symptom -----------------------------------------------------
Say "BRAIN IDENTITY (the silent failure)"
$owner = $null
try {
    $conn = Get-NetTCPConnection -LocalPort 8210 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($conn) { $owner = (Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue).ProcessName }
}
catch { }
if ($owner -match '^python') {
    Say "  :8210 is owned by a host python process - the real GBrain"
}
elseif ($owner -match 'docker|wsl') {
    Say "  :8210 is held by a DOCKER container ($owner), not the host GBrain."
    Say "     Answers will come back ungrounded with no error anywhere."
    Say "     Fix: docker stop shinrai-gbrain; docker update --restart=no shinrai-gbrain; bash ops/shinrai-laptop-plane-up.sh --no-remote"
    $failures++
}
elseif ($owner) {
    Say "  :8210 is owned by an unexpected process ($owner) - find out what it is"
    $failures++
}
else {
    Say "  :8210 has no listener - GBrain is down (also shown in the plane table)"
}

# -- 3. the database path ---------------------------------------------------------------------------
Say "DATABASE (login path)"
$loginBody = '{"email":"verify-probe@invalid.example","password":"not-a-real-password-0000"}'
$status = Get-HttpStatus "http://127.0.0.1:3001/auth/login" "POST" $loginBody @{ "x-shinrai-product" = "corporate" }
if ($status -eq 401) {
    Say "  login with credentials that cannot exist -> 401: the database path works"
}
elseif ($status -eq 429) {
    Say "  login -> 429 (rate limited): cannot judge the database path just now"
}
elseif ($status -eq 0) {
    Say "  core-be :3001 did not answer"
    $failures++
}
elseif ($status -ge 500) {
    Say "  login -> ${status}: Core is UP but its database path is BROKEN."
    Say "     Usual cause: better-sqlite3 built for a different Node major than the one active now (nvm drift)."
    Say "     Fix: nvm use <the version in projects/shinrai/.nvmrc>; cd projects/shinrai; npm rebuild better-sqlite3; restart core-be"
    $failures++
}
else {
    Say "  login -> $status (expected 401) - the auth contract changed, or the probe is wrong"
    $failures++
}

# -- 4. grounding: retrieval actually returns evidence ---------------------------------------------
if (-not $Quick) {
    Say "GROUNDING"
    try {
        $body = @{ tenant_id = "tenant-corp-0001"; product = "corporate"; query = "warranty terms"; top_k = 3 } | ConvertTo-Json
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8210/search" -Method Post -Body $body `
            -ContentType "application/json" -TimeoutSec 60
        $hits = @(@($resp.results) + @($resp.hits) | Where-Object { $_ })
        if ($hits.Count -gt 0) {
            Say ("  retrieval returned {0} hit(s) - top: {1}" -f $hits.Count, $hits[0].title)
        }
        else {
            Say "  retrieval returned NO hits - nothing is indexed yet, or the embedding model is not answering (see the plane table)"
        }
    }
    catch { Say "  retrieval FAILED - $($_.Exception.Message)"; $failures++ }
}

if ($failures -eq 0) { Say "==== RESULT: ALL GOOD ====" }
else { Say "==== RESULT: $failures CHECK(S) FAILED ====" }

Set-Content -Path $Report -Value $lines -Encoding utf8
Set-Content -Path $Latest -Value $lines -Encoding utf8
Write-Host "report: $Report"
exit $(if ($failures -eq 0) { 0 } else { 1 })
