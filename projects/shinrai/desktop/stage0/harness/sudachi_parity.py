#!/usr/bin/env python3
"""Q2 — Sudachi tokenization parity vs fixture (Stage 0)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "ja_tokens.jsonl"


def run() -> dict:
    out: dict = {"id": "Q2", "os": sys.platform, "status": "blocked", "detail": "", "mismatches": []}
    if not FIX.is_file():
        out["detail"] = f"missing fixture {FIX}"
        return out
    try:
        from sudachipy import Dictionary, tokenizer  # type: ignore
    except ImportError:
        out["detail"] = "sudachipy not installed — install before claiming Q2"
        return out

    dic = Dictionary()
    tok = dic.create()
    mismatches = []
    n = 0
    for line in FIX.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        n += 1
        row = json.loads(line)
        surface = row["text"]
        expected = row["tokens"]
        got = [m.surface() for m in tok.tokenize(surface, tokenizer.Tokenizer.SplitMode.C)]
        if got != expected:
            mismatches.append({"text": surface, "expected": expected, "got": got})
    out["n"] = n
    out["mismatches"] = mismatches
    out["status"] = "pass" if n and not mismatches else ("fail" if mismatches else "blocked")
    out["detail"] = f"compared={n} mismatches={len(mismatches)}"
    return out


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
