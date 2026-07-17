"""Banned-dependency / no-egress gate (INGEST-PLAN step 1 + Mutant G).

AST-walks the RUNTIME tree (shinrai_ingest/) and fails on any import of:
- copyleft engines banned by the license gate (PyMuPDF/fitz=AGPL,
  pdf2image/poppler=GPL, ghostscript=AGPL, MinerU),
- the bundled-Tesseract path (first-use traineddata download = egress),
- any cloud AI SDK (on-prem invariant #4),
- any HTTP/network client or mail/DB/embedding lib (D1: the sidecar never
  embeds, never writes the brain, never egresses — LiteParse's Rust core
  owns the one allowed outbound call, to SHINRAI_OCR_URL).

Tests (this directory) may use httpx; the runtime tree may not.
"""
from __future__ import annotations

import ast
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1] / "shinrai_ingest"

BANNED_ROOTS = {
    # copyleft / license-gated engines
    "fitz", "pymupdf", "pdf2image", "ghostscript", "mineru", "magic_pdf",
    "pytesseract", "tesserocr",
    # cloud AI SDKs
    "google", "openai", "anthropic", "vertexai", "boto3", "botocore",
    # network / egress
    "requests", "httpx", "aiohttp", "urllib3", "socket", "smtplib",
    "ftplib", "telnetlib", "imaplib", "poplib", "websockets", "websocket",
    "http",
    # DB / embedding / model runtimes (Node owns embed + brain writes)
    "sqlalchemy", "psycopg", "psycopg2", "asyncpg", "sqlite3", "chromadb",
    "faiss", "qdrant_client", "sentence_transformers", "torch", "tensorflow",
    "transformers",
}

# urllib.parse is harmless stdlib; urllib.request/error are egress.
BANNED_DOTTED_PREFIXES = ("urllib.request", "urllib.error")
ALLOWED_DOTTED = {"urllib.parse"}


def _violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    bad: list[str] = []
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        for name in names:
            if name in ALLOWED_DOTTED:
                continue
            root = name.split(".")[0]
            if root in BANNED_ROOTS or name.startswith(BANNED_DOTTED_PREFIXES):
                bad.append(f"{path.relative_to(RUNTIME_ROOT.parent)}:{node.lineno} imports {name}")
    return bad


def test_runtime_tree_exists():
    assert RUNTIME_ROOT.is_dir()
    assert any(RUNTIME_ROOT.rglob("*.py"))


def test_no_banned_imports_in_runtime_tree():
    bad: list[str] = []
    for py in sorted(RUNTIME_ROOT.rglob("*.py")):
        bad.extend(_violations(py))
    assert not bad, "BANNED imports in the runtime tree:\n" + "\n".join(bad)
