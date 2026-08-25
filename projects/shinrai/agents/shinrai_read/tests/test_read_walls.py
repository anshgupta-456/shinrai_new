"""Read/write trust-class wall for shinrai_read (E-009).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

shinrai_read may speak loopback HTTP to Core /internal/read. It must never
import the moat signer, the mint core, or a send-capable protocol library.
The same AST walk lives in BE moat-loop.smoke Mutant D'; this file is the
one the package docstring cites so a `pytest` on the overlay cannot miss it.
"""
from __future__ import annotations

import ast
from pathlib import Path

FORBIDDEN_TOP = {
    "smtplib",
    "imaplib",
    "poplib",
    "caldav",
    "ftplib",
    "telnetlib",
    "xmlrpc",
    "subprocess",
    "socket",
    "ssl",
}
FORBIDDEN_MODULES = {"shinrai.moat_signer", "shinrai.tools._mint"}
SANCTIONED = {("web_tools.py", "socket")}  # DNS-only SSRF check before urllib.

ROOT = Path(__file__).resolve().parents[1]


def test_shinrai_read_never_imports_the_moat_or_a_write_sink() -> None:
    bad: list[str] = []
    for path in ROOT.rglob("*.py"):
        if "tests" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                if (path.name, name) in SANCTIONED:
                    continue
                top = name.split(".", 1)[0]
                if (
                    top in FORBIDDEN_TOP
                    or name in FORBIDDEN_MODULES
                    or name.startswith("shinrai.moat")
                    or name.endswith("._mint")
                ):
                    bad.append(f"{path}:{node.lineno}:{name}")
    assert bad == []
