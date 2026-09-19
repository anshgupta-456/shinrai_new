"""One-shot Dual 69 against live Paddle + Unlimited-OCR. Not a product gate."""
from __future__ import annotations

import sys
from pathlib import Path

from linear8.dual_ocr import dual_read_corpus, format_dual_report

ROOT = Path(__file__).resolve().parents[4]
STAGE1 = ROOT / ".dev-data" / "linear8" / "stage1"
OUT = ROOT / ".dev-data" / "linear8" / "stage2-both"
LOG = OUT / "run.log"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    report = dual_read_corpus(
        STAGE1,
        OUT,
        paddle_url="http://192.168.30.206:8829",
        uocr_url="http://192.168.30.206:9011",
    )
    text = format_dual_report(report)
    LOG.write_text(text, encoding="utf-8")
    sys.stdout.buffer.write((text + "\n").encode("utf-8", errors="replace"))
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
