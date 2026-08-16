#!/usr/bin/env python3
"""Sudachi mode-C tokenizer CLI for Stage 5 index worker (golden-aligned)."""
from __future__ import annotations

import json
import sys

from sudachipy import Dictionary, tokenizer


def main() -> int:
    dic = Dictionary()
    tok = dic.create()
    mode = tokenizer.Tokenizer.SplitMode.C
    for line in sys.stdin:
        line = line.rstrip("\n")
        if not line:
            continue
        # Each line is JSON string or raw text
        try:
            obj = json.loads(line)
            text = obj if isinstance(obj, str) else obj.get("text", "")
        except json.JSONDecodeError:
            text = line
        surfaces = [m.surface() for m in tok.tokenize(text, mode)]
        sys.stdout.write(json.dumps({"text": text, "tokens": surfaces}, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
