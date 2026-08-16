#!/usr/bin/env python3
"""Run Stage 0 falsifiers and write results JSON (fail-closed / blocked-honest)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from keychain_roundtrip import run as q4  # noqa: E402
from sqlcipher_wal_mmap import run as q1  # noqa: E402
from sudachi_parity import run as q2  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--out",
        default=str(
            ROOT.parent
            / "results"
            / f"stage0-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
        ),
    )
    args = p.parse_args(argv)
    report = {
        "programme": "phase6-stage0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "q3_note": "utilityProcess probe is Node/Electron — run npm run probe:ipc separately",
        "results": [q1(), q2(), q4()],
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"wrote {out}", flush=True)
    # Exit 0 even when blocked — spike honesty; Stage 1 must not start until pass.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
