"""purge_uploaded_files.py — delete files from the SHINRAI Files section
(Corporate/Education/Factory — whichever product is in config.yaml).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Use this to clean up after an eval ingest run left hundreds/thousands of
.txt/.pdf documents in the live Files UI. Each DELETE also removes the blob
and un-indexes from GBrain (best-effort).

Run:
  python evaluation/scripts/purge_uploaded_files.py --dry-run
  python evaluation/scripts/purge_uploaded_files.py --eval-only
  python evaluation/scripts/purge_uploaded_files.py --from-manifest
"""
from __future__ import annotations

import argparse
import csv
import re
import sys

from tqdm import tqdm

from utils import ShinraiClient, load_config, setup_logging

# Skip system-generated rows the Files UI normally hides from the library.
_INTERNAL_KINDS = frozenset({"recording", "transcript", "minutes", "submission"})

# Synthetic eval corpus filenames (make_text_reports / make_scanned_pdfs).
_EVAL_NAME = re.compile(
    r"^(text_report_\d+|corp_report_\d+|scan_report_\d+)\.(txt|pdf)$",
    re.IGNORECASE,
)


def _eval_file_ids_from_manifest(cfg) -> set[str]:
    path = cfg.path("paths.ingest_manifest")
    if not path.exists():
        return set()
    out: set[str] = set()
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            fid = (row.get("file_id") or "").strip()
            if fid and row.get("status") == "done":
                out.add(fid)
    return out


def _is_eval_upload(row: dict) -> bool:
    name = str(row.get("name") or "")
    return bool(_EVAL_NAME.match(name))


def main() -> int:
    ap = argparse.ArgumentParser(description="Purge uploaded files from SHINRAI Files.")
    ap.add_argument("--config", default=None)
    ap.add_argument("--dry-run", action="store_true", help="list only; do not delete")
    ap.add_argument("--include-internal", action="store_true", help="also delete meeting/transcript rows")
    ap.add_argument(
        "--eval-only",
        action="store_true",
        help="only delete synthetic eval corpus files (text_report_*, corp_report_*, scan_report_*)",
    )
    ap.add_argument(
        "--from-manifest",
        action="store_true",
        help="only delete file_ids marked done in outputs/ingest_manifest.csv",
    )
    args = ap.parse_args()

    if args.eval_only and args.from_manifest:
        print("choose one of --eval-only or --from-manifest", file=sys.stderr)
        return 2

    cfg = load_config(args.config)
    log = setup_logging(cfg, "purge_uploaded_files")
    client = ShinraiClient(cfg, log)
    client.login()

    rows = client.list_files()
    if not args.include_internal:
        rows = [r for r in rows if r.get("kind") not in _INTERNAL_KINDS]

    manifest_ids: set[str] = set()
    if args.from_manifest:
        manifest_ids = _eval_file_ids_from_manifest(cfg)
        rows = [r for r in rows if str(r.get("file_id") or "") in manifest_ids]
    elif args.eval_only:
        rows = [r for r in rows if _is_eval_upload(r)]

    log.info(
        "found %d file(s) to purge in tenant=%s product=%s",
        len(rows),
        client.tenant_id,
        client.product,
    )
    if not rows:
        return 0
    if args.dry_run:
        for r in rows[:30]:
            log.info("  would delete: %s  %s  kind=%s", r.get("file_id"), r.get("name"), r.get("kind"))
        if len(rows) > 30:
            log.info("  … and %d more", len(rows) - 30)
        return 0

    ok = fail = 0
    deleted_ids: set[str] = set()
    deleted_stems: set[str] = set()
    for r in tqdm(rows, desc="delete", unit="file"):
        fid = str(r.get("file_id") or "")
        if not fid:
            continue
        if client.delete_file(fid):
            ok += 1
            deleted_ids.add(fid)
            name = str(r.get("name") or "")
            if name:
                deleted_stems.add(name.rsplit(".", 1)[0])
        else:
            fail += 1
    log.info("purge complete: %d deleted, %d failed", ok, fail)

    if deleted_ids and (args.from_manifest or args.eval_only):
        manifest_path = cfg.path("paths.ingest_manifest")
        if manifest_path.exists():
            with manifest_path.open(encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                fieldnames = reader.fieldnames or []
                all_rows = list(reader)
            if args.from_manifest:
                kept = [row for row in all_rows if row.get("file_id") not in deleted_ids]
            else:
                kept = [
                    row for row in all_rows
                    if row.get("file_id") not in deleted_ids
                    and row.get("dataset_doc_id") not in deleted_stems
                ]
            removed = len(all_rows) - len(kept)
            with manifest_path.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(kept)
            log.info("updated manifest: removed %d row(s) → %s", removed, manifest_path)

    return 1 if fail and not ok else 0


if __name__ == "__main__":
    sys.exit(main())
