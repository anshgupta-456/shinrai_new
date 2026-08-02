# SHINRAI MkDocs — local preview (Windows PowerShell)
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Usage (from repo root):
#   .\scripts\docs-serve.ps1
#   .\scripts\docs-serve.ps1 -Install   # create .venv-docs + install deps first
#
# Open http://127.0.0.1:8000 after "Serving on ..." appears.

param(
    [switch]$Install
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

$Venv = Join-Path $Root ".venv-docs"
$Python = Join-Path $Venv "Scripts\python.exe"

function Ensure-Venv {
    if (Test-Path $Python) { return }
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        uv venv $Venv --python 3.13
    } elseif (Get-Command py -ErrorAction SilentlyContinue) {
        py -3.13 -m venv $Venv
    } else {
        python -m venv $Venv
    }
}

function Install-Deps {
    Ensure-Venv
    & $Python -m pip install -U pip
    & $Python -m pip install -r (Join-Path $Root "requirements-docs.txt")
}

if ($Install) {
    Install-Deps
}

if (Test-Path $Python) {
    & $Python -m mkdocs serve @args
} elseif (Get-Command mkdocs -ErrorAction SilentlyContinue) {
    mkdocs serve @args
} else {
    Write-Host "MkDocs not found. Run: .\scripts\docs-serve.ps1 -Install" -ForegroundColor Yellow
    exit 1
}
