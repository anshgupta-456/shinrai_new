#!/usr/bin/env python3
"""Merge latest Stage 0 probe JSON into results/stage0-<os>-YYYY-MM-DD.json."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


def _load_json(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig")
    # npm tee logs may prepend npm script banners — find first '{'
    idx = text.find("{")
    if idx < 0:
        raise ValueError(f"no JSON object in {path}")
    return json.loads(text[idx:])


def _latest(glob: str) -> Path | None:
    files = sorted(RESULTS.glob(glob), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def _go(status: str, note: str) -> str:
    if status == "pass":
        return f"GO — {note}" if note else "GO"
    if status == "blocked":
        return f"BLOCKED — {note}"
    return f"NO-GO — {note or status}"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--os", required=True, choices=("linux", "darwin", "win32"))
    p.add_argument("--out", required=True)
    args = p.parse_args(argv)

    q1_path = _latest("q1-node-*.json")
    q3_path = _latest("q3-electron-*.json")
    q2_path = RESULTS / "q2-latest.json"
    q4_path = RESULTS / "q4-latest.json"

    if not q1_path or not q1_path.is_file():
        print("missing Q1 results (npm run probe:sqlcipher)", file=sys.stderr)
        return 1
    if not q2_path.is_file():
        print("missing results/q2-latest.json", file=sys.stderr)
        return 1
    if not q4_path.is_file():
        print("missing results/q4-latest.json", file=sys.stderr)
        return 1

    q1 = _load_json(q1_path)
    q2 = _load_json(q2_path)
    q4 = _load_json(q4_path)
    if q3_path and q3_path.is_file():
        q3 = _load_json(q3_path)
    else:
        q3 = {
            "id": "Q3",
            "os": args.os,
            "status": "blocked",
            "detail": "no q3-electron-*.json — run npm run probe:ipc:electron (xvfb-run on headless)",
        }

    # Drop host-local temp paths from evidence.
    q1.pop("db_path", None)

    report = {
        "programme": "phase6-stage0",
        "os": args.os,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "go_no_go": {
            "Q1_sqlcipher_wal_mmap": _go(q1.get("status", ""), q1.get("detail", "")[:120]),
            "Q2_sudachi_python_baseline": _go(
                q2.get("status", ""),
                "python golden; native parity deferred to Stage 5",
            ),
            "Q3_utilityProcess_MessagePort": _go(
                q3.get("status", ""),
                q3.get("detail", "")[:120],
            ),
            "Q4_os_keychain": _go(q4.get("status", ""), q4.get("detail", "")[:120]),
        },
        "results": [q1, q2, q3, q4],
    }

    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
