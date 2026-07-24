"""One-shot: remove stale done rows for eval corpus from ingest_manifest.csv."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

_EVAL_PREFIX = ("text_report_", "corp_report_", "scan_report_")


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    path = root / "outputs" / "ingest_manifest.csv"
    if not path.exists():
        print("no manifest")
        return 0
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    fieldnames = rows[0].keys() if rows else []
    kept = [
        r for r in rows
        if not (
            r.get("status") == "done"
            and any(str(r.get("dataset_doc_id", "")).startswith(p) for p in _EVAL_PREFIX)
        )
    ]
    removed = len(rows) - len(kept)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(kept)
    print(f"manifest: removed {removed} stale row(s), kept {len(kept)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
