"""Compile-verify adapter tests."""
from __future__ import annotations

import sys
from pathlib import Path

_ADAPTERS = Path(__file__).resolve().parent.parent.parent / "adapters"
if str(_ADAPTERS) not in sys.path:
    sys.path.insert(0, str(_ADAPTERS))

from compile_verify import compile_verify  # noqa: E402


def test_python_syntax_ok():
    r = compile_verify("import cadquery as cq\nresult = cq.Workplane('XY')\n", lang="python")
    assert r["ok"] is True


def test_python_syntax_fail():
    r = compile_verify("def broken(:\n", lang="python")
    assert r["ok"] is False
    assert "stderr" in r
