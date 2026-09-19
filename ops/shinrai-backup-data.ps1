#Requires -Version 5.1
<#
.SYNOPSIS
  Back up the laptop's SOURCE data: the blob store and its catalog.

.DESCRIPTION
  The blob store holds the ORIGINAL uploaded documents. Everything downstream is
  derived from it — GBrain's chunks and embeddings on the H200 are rebuilt by
  re-ingesting these bytes. Lose the blobs and no re-ingest can help, because
  there is nothing left to ingest.

  It is also the one piece of the system with no second copy anywhere. Source
  code is in GitHub, model weights are re-downloadable, the retrieval index is
  derived — this is not. Hence this script.

  WHY NOT GIT: these are real documents (resumes, tickets, contracts) carrying
  personal data. They do not belong in a repository, private or not. This writes
  archives to a local directory and, with -ToH200, a second machine — two
  failure domains, no PII in version control.

  CRASH-CONSISTENCY: a plain copy of a live SQLite database in WAL mode is NOT a
  valid backup — a commit can live in the -wal file while the .db is mid-write,
  and the pair can be captured out of step. (Right now the WAL is 5.7MB against
  a 2.2MB .db, so a naive copy would miss most of the recent catalog.) SQLite's
  online backup API reads a transactionally-consistent snapshot instead, which
  is what ops/ws-sqlite-consistent-backup.sh established for the WS and what
  this does for the laptop.

.PARAMETER Dest
  Where archives land. Default: %USERPROFILE%\.shinrai\backups

.PARAMETER ToH200
  Also copy the archive to the H200 (a second machine, second failure domain).

.PARAMETER Keep
  How many archives to retain locally. Default 10.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File ops/shinrai-backup-data.ps1
  powershell -ExecutionPolicy Bypass -File ops/shinrai-backup-data.ps1 -ToH200
#>
param(
    [string]$Dest = (Join-Path $env:USERPROFILE ".shinrai\backups"),
    [switch]$ToH200,
    [int]$Keep = 10,
    [string]$H200Host = $(if ($env:H200_SSH_HOST) { $env:H200_SSH_HOST } else { "anshgupta456ansh@192.168.2.69" })
)

# NOTE: keep every STRING literal in this file ASCII. Windows PowerShell 5.1
# reads a UTF-8 file without a BOM as Windows-1252, so an em dash becomes three
# characters ending in 0x94 = a curly close-quote, which PowerShell honours as a
# string delimiter. Inside a comment that is harmless; inside a string it closes
# the string early and every brace after it unbalances. Non-ASCII in comments is
# fine, which is why the other ops scripts get away with it.
$ErrorActionPreference = "Stop"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$DataDir = Join-Path $Repo "projects\shinrai\BE\.dev-data"
$Blobs = Join-Path $DataDir "blobs"
$Db = Join-Path $DataDir "shinrai.db"

if (-not (Test-Path $Blobs)) { Write-Host "FATAL: no blob store at $Blobs"; exit 1 }
New-Item -ItemType Directory -Force -Path $Dest | Out-Null

$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Staging = Join-Path $env:TEMP "shinrai-backup-$Stamp"
New-Item -ItemType Directory -Force -Path $Staging | Out-Null

function Say($m) { Write-Host $m }

try {
    Say "==== SHINRAI data backup $Stamp ===="

    # ── the catalog, via SQLite's online backup (never a file copy) ──────────
    if (Test-Path $Db) {
        $snap = Join-Path $Staging "shinrai.db"
        # Written to a temp file rather than a here-string: Windows PowerShell
        # 5.1 fails to parse an indented here-string inside try{}, and the
        # repo's other ops scripts are launched with 5.1.
        $pyFile = Join-Path $Staging "snapshot.py"
        $pyLines = @(
            "import sqlite3",
            "src = sqlite3.connect(r'''$Db''')",
            "dst = sqlite3.connect(r'''$snap''')",
            "with dst:",
            "    src.backup(dst)",
            "dst.execute('pragma wal_checkpoint(TRUNCATE)')",
            "ok = dst.execute('pragma integrity_check').fetchone()[0]",
            "n = dst.execute('select count(*) from files').fetchone()[0]",
            "dst.close(); src.close()",
            "print(str(ok) + '|' + str(n))"
        )
        Set-Content -Path $pyFile -Value $pyLines -Encoding UTF8
        $out = & python $pyFile 2>&1
        $parts = ("$out".Trim() -split "\|")
        if ($parts[0] -ne "ok") {
            Say "  FATAL: catalog snapshot failed integrity_check: $out"
            exit 1
        }
        Say ("  catalog     : ok, {0} file rows, {1:N0} bytes" -f $parts[1], (Get-Item $snap).Length)
    }
    else {
        Say "  catalog     : absent (blobs only)"
    }

    # ── the blobs ────────────────────────────────────────────────────────────
    $blobCount = (Get-ChildItem $Blobs -Recurse -File | Measure-Object).Count
    $blobBytes = (Get-ChildItem $Blobs -Recurse -File | Measure-Object -Property Length -Sum).Sum
    Copy-Item $Blobs -Destination (Join-Path $Staging "blobs") -Recurse -Force
    Say ("  blobs       : {0} files, {1:N0} bytes" -f $blobCount, $blobBytes)

    # ── archive ──────────────────────────────────────────────────────────────
    $Archive = Join-Path $Dest "shinrai-data-$Stamp.zip"
    Compress-Archive -Path (Join-Path $Staging "*") -DestinationPath $Archive -CompressionLevel Optimal -Force
    $size = (Get-Item $Archive).Length
    Say ("  archive     : {0} ({1:N0} bytes)" -f (Split-Path $Archive -Leaf), $size)

    # ── verify the archive can actually be read back ─────────────────────────
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [System.IO.Compression.ZipFile]::OpenRead($Archive)
    $entries = $zip.Entries.Count
    $hasDb = [bool]($zip.Entries | Where-Object { $_.FullName -eq "shinrai.db" })
    $zip.Dispose()
    if ($entries -lt $blobCount) {
        Say "  FATAL: archive holds $entries entries, expected at least $blobCount"
        exit 1
    }
    Say ("  verified    : {0} entries readable, catalog present: {1}" -f $entries, $hasDb)

    if ($ToH200) {
        $remote = "~/.shinrai/laptop-backups/"
        & ssh -o BatchMode=yes $H200Host "mkdir -p $remote" 2>&1 | Out-Null
        & scp -q $Archive "${H200Host}:$remote" 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) {
            $remoteSize = (& ssh -o BatchMode=yes $H200Host "stat -c%s $remote$(Split-Path $Archive -Leaf)" 2>$null)
            $match = ("$remoteSize".Trim() -eq "$size")
            Say ("  copied to H200: {0} (size matches: {1})" -f $remote, $match)
            if (-not $match) { Say "  WARN: size mismatch - treat the remote copy as unverified" }
        }
        else { Say "  WARN: copy to H200 failed - the local archive is still good" }
    }

    # ── retention ────────────────────────────────────────────────────────────
    $old = Get-ChildItem $Dest -Filter "shinrai-data-*.zip" | Sort-Object Name -Descending | Select-Object -Skip $Keep
    foreach ($f in $old) { Remove-Item $f.FullName -Force; Say "  pruned      : $($f.Name)" }

    Say "==== OK: $Archive ===="
    exit 0
}
finally {
    Remove-Item $Staging -Recurse -Force -ErrorAction SilentlyContinue
}
