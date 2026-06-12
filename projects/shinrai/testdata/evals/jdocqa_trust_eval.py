# /// script
# requires-python = ">=3.10"
# dependencies = ["requests", "pyarrow", "pillow"]
# ///
"""jdocqa_trust_eval.py — JA document retrieval + TRUST grounding on JDocQA.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Ground truth reality (verified 2026-06-12, see testdata/LICENSES.md):
- The public JDocQA annotations carry question_page_number (page-level) but the
  bbox RECTANGLES were never published, and the source-PDF zip is gone (403;
  official channel = request form). The page images we have (speed/JDocQA, the
  llm-jp-eval-mm set) are exactly the answer-clue pages — so within-document
  page-match has no negatives.
- The DISCRIMINATIVE metric therefore is document-level retrieval: group every
  question's clue-page images by pdf_name into ONE GBrain document (ingested
  through the REAL sidecar → OCR → page+bbox chunks → GBrain /index), then ask
  each question against the whole eval namespace and score whether the right
  document surfaces in the top-k (hit@1 / hit@4 / hit@8).
- Full bbox-IoU TRUST eval is blocked on the original PDFs (founder form item).

Run ON the WS:
  uv run testdata/evals/jdocqa_trust_eval.py [--docs 30] [--questions 60] [--skip-ingest]
"""
from __future__ import annotations

import argparse
import io
import json
import time
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq
import requests

INGEST_URL = "http://127.0.0.1:8209/ingest"
GBRAIN_URL = "http://127.0.0.1:8210"
TENANT = "eval-jdocqa-0001"
PRODUCT = "corporate"
DATASET = Path("/mnt/e/ai/datasets/jdocqa")


def load_questions(max_docs: int, max_q: int) -> tuple[list[dict], dict[str, list[tuple[int, bytes]]]]:
    """Join parquet rows (images) with the mizuumi annotations (pdf_name, no_reason).

    Returns (questions, doc_pages) where doc_pages maps pdf_name -> deduped
    [(image_index_within_doc, jpeg_bytes)].
    """
    ann_rows = [
        json.loads(l)
        for l in (DATASET / "annotations" / "jdocqa_test_all.json").read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]
    tables = [pq.read_table(p) for p in sorted((DATASET / "images").glob("test-*.parquet"))]

    # speed/JDocQA dropped 12 unconvertible rows; question_id indexes the
    # ORIGINAL test order, so join by question_id, never by parquet position.
    pq_rows: dict[int, dict] = {}
    for t in tables:
        cols = t.column_names
        for batch in t.to_batches():
            d = batch.to_pydict()
            for j in range(len(d[cols[0]])):
                row = {c: d[c][j] for c in cols}
                pq_rows[int(row["question_id"])] = row

    # Prove the join key: parquet rows carry the question text — it must match
    # the annotation at the same question_id, or the page-ground-truth is junk.
    checked = 0
    for qid, row in pq_rows.items():
        if checked >= 25:
            break
        if qid >= len(ann_rows):
            raise SystemExit(f"question_id {qid} outside annotation range — join broken")
        pq_q = str(row.get("question", ""))[:30]
        ann_q = str(ann_rows[qid].get("question", ""))[:30]
        if pq_q and ann_q and pq_q != ann_q:
            raise SystemExit(f"join mismatch at qid={qid}: {pq_q!r} != {ann_q!r}")
        checked += 1

    questions: list[dict] = []
    doc_pages: dict[str, list[tuple[int, bytes]]] = defaultdict(list)
    seen_hashes: dict[str, set] = defaultdict(set)
    kept_docs: list[str] = []

    for qid, ann in enumerate(ann_rows):
        if qid not in pq_rows:
            continue
        no_reason = str(ann.get("no_reason", ""))
        if "0" in no_reason.split(","):  # unanswerable → no grounding target
            continue
        pdf = ann["pdf_name"]
        if pdf not in kept_docs:
            if len(kept_docs) >= max_docs:
                continue
            kept_docs.append(pdf)
        row = pq_rows[qid]
        imgs = []
        for k in range(4):
            cell = row.get(f"image_{k}")
            if cell is None:
                continue
            data = cell.get("bytes") if isinstance(cell, dict) else getattr(cell, "bytes", None)
            if data:
                imgs.append(bytes(data))
        if not imgs:
            continue
        for data in imgs:
            h = hash(data)
            if h not in seen_hashes[pdf]:
                seen_hashes[pdf].add(h)
                doc_pages[pdf].append((len(doc_pages[pdf]) + 1, data))
        if len(questions) < max_q:
            questions.append(
                {
                    "question_id": qid,
                    "pdf_name": pdf,
                    "question": ann["question"].split("\n")[0],
                    "page_gt": str(ann.get("question_page_number", "")),
                }
            )

    questions = [q for q in questions if q["pdf_name"] in doc_pages]
    return questions, dict(doc_pages)


def ingest_documents(doc_pages: dict[str, list[tuple[int, bytes]]]) -> None:
    """Each pdf_name's clue pages → ONE multi-page PDF → real sidecar → GBrain."""
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None  # eval-side: we downscale below, the sidecar keeps ITS guard

    PART_PAGES = 6  # keep each assembled PDF under the sidecar's 20MB upload cap

    for n, (pdf_name, pages) in enumerate(sorted(doc_pages.items()), 1):
        ims = []
        for _, data in pages:
            im = Image.open(io.BytesIO(data))
            im = im.convert("RGB")
            # keep pages within the sidecar's per-page pixel budget; max side
            # 2880 matches the OCR det ceiling, so nothing is lost for OCR
            if max(im.size) > 2880:
                im.thumbnail((2880, 2880))
            ims.append(im)
        total_chunks = 0
        for part_no, start in enumerate(range(0, len(ims), PART_PAGES), 1):
            part = ims[start : start + PART_PAGES]
            buf = io.BytesIO()
            # resolution=300 → MediaBox = pixels/300*72 pt (real scanner
            # geometry); pixel-dims-as-points pages are 40-inch MediaBoxes the
            # sidecar's 300dpi render budget correctly refuses
            part[0].save(buf, format="PDF", save_all=True, append_images=part[1:], resolution=300.0)
            buf.seek(0)
            doc_id = pdf_name if len(ims) <= PART_PAGES else f"{pdf_name}::p{part_no}"
            r = requests.post(
                INGEST_URL,
                data={"tenant_id": TENANT, "product": PRODUCT},
                files={"file": (pdf_name, buf, "application/pdf")},
                timeout=1800,
            )
            r.raise_for_status()
            payload = r.json()
            chunks = [
                {
                    "index": i,
                    "content": c.get("text") or c.get("content") or "",
                    "char_start": c.get("char_start", 0),
                    "char_end": c.get("char_end", 0),
                    "page_start": c.get("page_start", 1),
                    "page_end": c.get("page_end", 1),
                }
                for i, c in enumerate(payload.get("chunks", []))
                if (c.get("text") or c.get("content") or "").strip()
            ]
            if not chunks:
                print(f"[warn] {doc_id}: 0 chunks from sidecar")
                continue
            r2 = requests.post(
                f"{GBRAIN_URL}/index",
                json={
                    "tenant_id": TENANT,
                    "product": PRODUCT,
                    "document_id": doc_id,
                    "title": pdf_name,
                    "chunks": chunks,
                },
                timeout=600,
            )
            r2.raise_for_status()
            total_chunks += len(chunks)
        print(f"[{n}/{len(doc_pages)}] {pdf_name}: {len(pages)} pages → {total_chunks} chunks indexed")


def run_retrieval(questions: list[dict]) -> dict:
    hits = {1: 0, 4: 0, 8: 0}
    scored = 0
    misses = []
    for q in questions:
        r = requests.post(
            f"{GBRAIN_URL}/search",
            json={"tenant_id": TENANT, "product": PRODUCT, "query": q["question"], "top_k": 8},
            timeout=120,
        )
        r.raise_for_status()
        docs = [str(res.get("document_id", "")).split("::")[0] for res in r.json().get("results", [])]
        scored += 1
        for k in hits:
            if q["pdf_name"] in docs[:k]:
                hits[k] += 1
        if q["pdf_name"] not in docs[:8]:
            misses.append({"question_id": q["question_id"], "pdf": q["pdf_name"], "top1": docs[:1]})
    return {
        "n_questions": scored,
        "hit@1": round(hits[1] / scored, 4) if scored else 0,
        "hit@4": round(hits[4] / scored, 4) if scored else 0,
        "hit@8": round(hits[8] / scored, 4) if scored else 0,
        "misses": misses[:20],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", type=int, default=30)
    ap.add_argument("--questions", type=int, default=60)
    ap.add_argument("--skip-ingest", action="store_true", help="reuse the already-indexed eval ns")
    ap.add_argument("--out", default="/home/dev/.shinrai/jdocqa-trust-eval.json")
    args = ap.parse_args()

    t0 = time.time()
    questions, doc_pages = load_questions(args.docs, args.questions)
    print(f"corpus: {len(doc_pages)} documents, {len(questions)} questions")
    if not args.skip_ingest:
        ingest_documents(doc_pages)
    result = run_retrieval(questions)
    result["corpus_docs"] = len(doc_pages)
    result["wall_s"] = round(time.time() - t0, 1)
    result["note"] = (
        "doc-level retrieval through the REAL chain (sidecar OCR → GBrain Sudachi+dense+rerank); "
        "bbox-IoU blocked on original PDFs (request form) — see LICENSES.md"
    )
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
