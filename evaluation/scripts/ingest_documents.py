"""ingest_documents.py — upload every prepared document through the EXISTING
SHINRAI ingest pipeline and record the doc_id → file_id manifest.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Discovers documents under ``datasets/<name>/documents/`` (plus user files in
``datasets/custom/``), uploads each via ShinraiClient (POST /agent/ingest — the
real pipeline: sidecar parse → embed → GBrain index), waits for indexing, retries
failures, shows progress, and writes ``outputs/ingest_manifest.csv``:

    dataset, dataset_doc_id, file_id, chunks_indexed, status, error

``dataset_doc_id`` = the document filename stem (the framework-wide join key).
``file_id`` = the SHINRAI-assigned document_id used later to score retrieval.

Idempotent: a doc already 'done' in the manifest is skipped unless --force.

Run:  python evaluation/scripts/ingest_documents.py [--only jaquad] [--force]
"""
from __future__ import annotations

import argparse
import csv
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Iterable

from tqdm import tqdm

from utils import Config, IngestResult, ShinraiClient, load_config, setup_logging

_DOC_EXTS = {
    ".pdf", ".docx", ".pptx", ".xlsx", ".md", ".txt", ".csv", ".html", ".doc", ".ppt", ".xls",
    ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff",
}
_MANIFEST_COLS = [
    "dataset", "dataset_doc_id", "file_id", "chunks_indexed", "status", "error",
    # OCR observability (improvement pass) — read by check_ocr.py.
    "ocr_used", "doc_lane", "page_count", "source_kind",
]


def _b(v: bool | None) -> str:
    return "" if v is None else ("true" if v else "false")


def _s(v) -> str:
    return "" if v is None else str(v)


def discover_documents(cfg: Config, only: set[str]) -> list[tuple[str, str, Path]]:
    """Return [(dataset, dataset_doc_id, path)] for every document to ingest."""
    datasets_dir = cfg.path("paths.datasets_dir")
    found: list[tuple[str, str, Path]] = []
    for ds_name in cfg.get("evaluation.datasets", []):
        if only and ds_name not in only and ds_name.split("_")[-1] not in only:
            continue
        if ds_name == "custom":
            base = datasets_dir / "custom"
            if base.exists():
                for p in sorted(base.iterdir()):
                    if p.is_file() and p.suffix.lower() in _DOC_EXTS:
                        found.append(("custom", p.stem, p))
            continue
        docs = datasets_dir / ds_name / "documents"
        if docs.exists():
            for p in sorted(docs.iterdir()):
                if p.is_file() and p.suffix.lower() in _DOC_EXTS:
                    found.append((ds_name, p.stem, p))
    return found


def load_manifest(path: Path) -> dict[str, IngestResult]:
    out: dict[str, IngestResult] = {}
    if not path.exists():
        return out
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            ocr = row.get("ocr_used", "")
            out[row["dataset_doc_id"]] = IngestResult(
                dataset_doc_id=row["dataset_doc_id"],
                dataset=row.get("dataset", ""),
                file_id=row.get("file_id") or None,
                chunks_indexed=int(row.get("chunks_indexed") or 0),
                status=row.get("status", ""),
                error=row.get("error") or None,
                ocr_used=(True if ocr == "true" else False if ocr == "false" else None),
                doc_lane=row.get("doc_lane") or None,
                page_count=int(row["page_count"]) if (row.get("page_count") or "").isdigit() else None,
                source_kind=row.get("source_kind") or None,
            )
    return out


def write_manifest(path: Path, results: Iterable[IngestResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(_MANIFEST_COLS)
        for r in results:
            w.writerow([
                r.dataset, r.dataset_doc_id, r.file_id or "", r.chunks_indexed, r.status, r.error or "",
                _b(r.ocr_used), _s(r.doc_lane), _s(r.page_count), _s(r.source_kind),
            ])


def main() -> int:
    ap = argparse.ArgumentParser(description="Ingest prepared documents through SHINRAI.")
    ap.add_argument("--config", default=None)
    ap.add_argument("--only", default="", help="comma list of dataset keys")
    ap.add_argument("--force", action="store_true", help="re-ingest docs already marked done")
    ap.add_argument("--limit", type=int, default=None, help="cap documents this run (laptop smoke)")
    args = ap.parse_args()

    cfg = load_config(args.config)
    log = setup_logging(cfg, "ingest_documents")
    only = {k.strip() for k in args.only.split(",") if k.strip()}

    client = ShinraiClient(cfg, log)
    client.login()

    docs = discover_documents(cfg, only)
    if not docs:
        log.warning("no documents discovered — run prepare_dataset.py first")
        return 0

    manifest_path = cfg.path("paths.ingest_manifest")
    manifest = load_manifest(manifest_path)
    todo = [
        (ds, did, p)
        for (ds, did, p) in docs
        if args.force or manifest.get(did, IngestResult(did, ds, None, 0, "")).status != "done"
    ]
    if args.limit:
        todo = todo[: args.limit]
    log.info("%d documents discovered, %d to ingest (%d already done)",
             len(docs), len(todo), len(docs) - len(todo))

    if args.force:
        # --force mints a new file_id. The previous row stays in GBrain unless
        # we DELETE it first — leftover ids then race the live document.
        for _ds, did, _p in todo:
            prev = manifest.get(did)
            fid = prev.file_id if prev else None
            if not fid:
                continue
            if client.delete_file(fid):
                log.info("force: deleted previous file_id %s for %s", fid, did)
            else:
                log.warning("force: could not delete previous file_id %s for %s", fid, did)

    concurrency = int(cfg.get("shinrai.ingest.concurrency", 2))
    n_ok = n_fail = 0
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        futures = {
            pool.submit(client.ingest_document, p, did, ds): (ds, did)
            for (ds, did, p) in todo
        }
        for fut in tqdm(as_completed(futures), total=len(futures), desc="ingest", unit="doc"):
            ds, did = futures[fut]
            try:
                res = fut.result()
            except Exception as exc:  # noqa: BLE001
                res = IngestResult(did, ds, None, 0, "failed", str(exc)[:200])
            manifest[did] = res
            if res.status == "done":
                n_ok += 1
            else:
                n_fail += 1
                log.warning("ingest failed: %s/%s — %s", ds, did, res.error)
            # persist incrementally so a crash mid-batch keeps progress
            write_manifest(manifest_path, manifest.values())

    write_manifest(manifest_path, manifest.values())
    total_chunks = sum(r.chunks_indexed for r in manifest.values())
    log.info("ingest complete: %d ok, %d failed, %d chunks indexed → %s",
             n_ok, n_fail, total_chunks, manifest_path)
    return 1 if n_fail and not n_ok else 0


if __name__ == "__main__":
    sys.exit(main())
