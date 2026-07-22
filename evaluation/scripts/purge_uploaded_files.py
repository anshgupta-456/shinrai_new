"""purge_uploaded_files.py — delete ALL files from the SHINRAI Files section
(Corporate/Education/Factory — whichever product is in config.yaml).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Use this to clean up after an eval ingest run left hundreds/thousands of
.txt/.pdf documents in the live Files UI. Each DELETE also removes the blob
and un-indexes from GBrain (best-effort).

Run:  python evaluation/scripts/purge_uploaded_files.py [--dry-run]
"""
from __future__ import annotations

import argparse
import sys

from tqdm import tqdm

from utils import ShinraiClient, load_config, setup_logging

# Skip system-generated rows the Files UI normally hides from the library.
_INTERNAL_KINDS = frozenset({"recording", "transcript", "minutes", "submission"})


def main() -> int:
    ap = argparse.ArgumentParser(description="Purge all uploaded files from SHINRAI Files.")
    ap.add_argument("--config", default=None)
    ap.add_argument("--dry-run", action="store_true", help="list only; do not delete")
    ap.add_argument("--include-internal", action="store_true", help="also delete meeting/transcript rows")
    args = ap.parse_args()

    cfg = load_config(args.config)
    log = setup_logging(cfg, "purge_uploaded_files")
    client = ShinraiClient(cfg, log)
    client.login()

    rows = client.list_files()
    if not args.include_internal:
        rows = [r for r in rows if r.get("kind") not in _INTERNAL_KINDS]

    log.info("found %d file(s) in tenant=%s product=%s",
             len(rows), client.tenant_id, client.product)
    if not rows:
        return 0
    if args.dry_run:
        for r in rows[:20]:
            log.info("  would delete: %s  %s  kind=%s", r.get("file_id"), r.get("name"), r.get("kind"))
        if len(rows) > 20:
            log.info("  … and %d more", len(rows) - 20)
        return 0

    ok = fail = 0
    for r in tqdm(rows, desc="delete", unit="file"):
        fid = str(r.get("file_id") or "")
        if not fid:
            continue
        if client.delete_file(fid):
            ok += 1
        else:
            fail += 1
    log.info("purge complete: %d deleted, %d failed", ok, fail)
    return 1 if fail and not ok else 0


if __name__ == "__main__":
    sys.exit(main())
