"""prepare_dataset.py — normalize every dataset into ONE common format.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Two outputs per run:
  1. per-dataset ``datasets/<name>/documents/<doc_id>.<ext>`` — the files that
     ingest_documents.py will upload through the EXISTING SHINRAI ingest API.
  2. ``evaluation/questions.csv`` — every question in the common schema:
        question_id, document, question, expected_answer,
        dataset, language, page, metadata
     where ``document`` (+ metadata.relevant_doc_ids) reference the doc_id =
     the document filename stem. That stem is the join key across the whole
     framework (prepare → ingest manifest → results → metrics).

Dataset-specific mapping:
  * FinanceBench — one document per report (real PDF at datasets/financebench/
    pdfs/<doc>.pdf if present, else the dataset's evidence text); page from the
    annotation; gold = the answer.
  * BEIR SciFact / FiQA — each corpus passage is a document; questions are the
    queries; relevant docs come from qrels; distractors sampled up to the cap so
    recall stays measurable. No gold free-text answer (retrieval datasets).
  * JaQuAD — one document per unique context; gold = the extractive answer.
  * custom — user files in datasets/custom/ are documents as-is; optional
    datasets/custom/questions.jsonl supplies questions.

Run:  python evaluation/scripts/prepare_dataset.py [--only jaquad]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import sys
from pathlib import Path
from typing import Any, Iterable

from utils import Config, Question, load_config, setup_logging

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")
_DOC_EXTS = {
    ".pdf", ".docx", ".pptx", ".xlsx", ".md", ".txt", ".csv", ".html", ".doc", ".ppt", ".xls",
    # handwritten / scanned image uploads (LiteParse + OCR lane)
    ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff",
}
_SEED = 1899  # reproducible distractor sampling


def safe_id(raw: str, maxlen: int = 80) -> str:
    """Filesystem-safe, stable doc id. A short content hash keeps distinct raw
    ids distinct even after truncation/sanitization."""
    s = _SAFE.sub("_", str(raw)).strip("_") or "doc"
    if len(s) <= maxlen:
        return s
    h = hashlib.sha1(str(raw).encode("utf-8")).hexdigest()[:8]
    return f"{s[: maxlen - 9]}_{h}"


def _docs_dir(cfg: Config, name: str) -> Path:
    d = cfg.path("paths.datasets_dir") / name / "documents"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cache_dir(cfg: Config, name: str) -> Path:
    return cfg.path("paths.datasets_dir") / name / "hf"


def _write_doc(docs_dir: Path, doc_id: str, text: str, ext: str = ".txt") -> None:
    (docs_dir / f"{doc_id}{ext}").write_text(text, encoding="utf-8")


def _col(row: dict[str, Any], *names: str) -> Any:
    for n in names:
        if n in row and row[n] is not None:
            return row[n]
    return None


def _limits(cfg: Config) -> tuple[int | None, int | None]:
    return (
        cfg.get("evaluation.limits.max_questions_per_dataset"),
        cfg.get("evaluation.limits.max_documents_per_dataset"),
    )


# ─────────────────────────────── FinanceBench ───────────────────────────────
def prepare_financebench(cfg: Config, name: str, log) -> list[Question]:
    from datasets import load_dataset

    max_q, _ = _limits(cfg)
    ds = load_dataset(cfg.require(f"datasets.{name}.hf_id"), cache_dir=str(_cache_dir(cfg, name)))
    split = "train" if "train" in ds else list(ds.keys())[0]
    rows = list(ds[split])
    if max_q:
        rows = rows[:max_q]

    docs_dir = _docs_dir(cfg, name)
    pdfs_dir = cfg.path("paths.datasets_dir") / name / "pdfs"
    evidence_by_doc: dict[str, list[str]] = {}
    questions: list[Question] = []

    for i, r in enumerate(rows):
        qid = str(_col(r, "financebench_id", "id") or f"fb_{i}")
        question = str(_col(r, "question") or "").strip()
        answer = str(_col(r, "answer") or "").strip()
        doc_name = str(_col(r, "doc_name", "document") or f"doc_{i}")
        doc_id = safe_id(doc_name)
        page = _col(r, "page_number", "page") or ""
        evidence = _col(r, "evidence")
        ev_texts: list[str] = []
        if isinstance(evidence, list):
            for e in evidence:
                if isinstance(e, dict):
                    t = _col(e, "evidence_text", "text")
                    if isinstance(t, str) and t.strip():
                        ev_texts.append(t.strip())
                        if page == "":
                            page = _col(e, "page_number", "page") or ""
        elif isinstance(evidence, str) and evidence.strip():
            ev_texts.append(evidence.strip())
        evidence_by_doc.setdefault(doc_id, []).extend(ev_texts)
        if not question:
            continue
        questions.append(
            Question(
                question_id=qid,
                document=doc_id,
                question=question,
                expected_answer=answer,
                dataset=name,
                language=cfg.get(f"datasets.{name}.language", "en"),
                page=str(page),
                metadata={"relevant_doc_ids": [doc_id], "doc_name": doc_name},
            )
        )

    # Materialize one document per report: prefer a real PDF, else evidence text.
    for doc_id, snippets in evidence_by_doc.items():
        real_pdf = pdfs_dir / f"{doc_id}.pdf"
        if real_pdf.exists():
            log.debug("  financebench: using real PDF for %s", doc_id)
            continue  # ingest_documents will pick up the pdf directly
        uniq = list(dict.fromkeys(s for s in snippets if s))
        body = "\n\n".join(uniq) or f"(no evidence text available for {doc_id})"
        _write_doc(docs_dir, doc_id, f"# {doc_id}\n\n{body}\n")
    log.info("financebench: %d questions, %d documents", len(questions), len(evidence_by_doc))
    return questions


# ────────────────────────────────── BEIR ────────────────────────────────────
def prepare_beir(cfg: Config, name: str, log) -> list[Question]:
    from datasets import load_dataset

    max_q, max_docs = _limits(cfg)
    hf_id = cfg.require(f"datasets.{name}.hf_id")
    qrels_id = cfg.require(f"datasets.{name}.qrels_id")
    split = cfg.get(f"datasets.{name}.split", "test")
    cache = str(_cache_dir(cfg, name))

    corpus = load_dataset(hf_id, "corpus", cache_dir=cache)["corpus"]
    queries = load_dataset(hf_id, "queries", cache_dir=cache)["queries"]
    qrels_ds = load_dataset(qrels_id, split=split, cache_dir=cache)

    # qrels: query-id → {relevant corpus-id}
    rel: dict[str, set[str]] = {}
    for r in qrels_ds:
        if int(_col(r, "score") or 0) >= 1:
            rel.setdefault(str(_col(r, "query-id", "query_id")), set()).add(
                str(_col(r, "corpus-id", "corpus_id"))
            )

    q_index = {str(_col(q, "_id", "id")): str(_col(q, "text", "query") or "") for q in queries}
    # Select queries that HAVE relevance judgments (so recall is defined).
    judged = [qid for qid in q_index if qid in rel and rel[qid]]
    random.Random(_SEED).shuffle(judged)
    if max_q:
        judged = judged[:max_q]

    needed_docs: set[str] = set()
    for qid in judged:
        needed_docs |= rel[qid]

    # Distractors up to the document cap so retrieval isn't trivially perfect.
    corpus_index: dict[str, dict[str, str]] = {}
    all_ids: list[str] = []
    for c in corpus:
        cid = str(_col(c, "_id", "id"))
        corpus_index[cid] = {
            "title": str(_col(c, "title") or ""),
            "text": str(_col(c, "text") or ""),
        }
        all_ids.append(cid)
    if max_docs:
        distractor_budget = max(0, max_docs - len(needed_docs))
        pool = [cid for cid in all_ids if cid not in needed_docs]
        random.Random(_SEED).shuffle(pool)
        needed_docs |= set(pool[:distractor_budget])

    docs_dir = _docs_dir(cfg, name)
    id_map: dict[str, str] = {}  # corpus-id → safe doc_id
    for cid in needed_docs:
        c = corpus_index.get(cid)
        if not c:
            continue
        did = safe_id(f"{name}_{cid}")
        id_map[cid] = did
        title = c["title"].strip()
        _write_doc(docs_dir, did, (f"# {title}\n\n" if title else "") + c["text"].strip() + "\n")

    questions: list[Question] = []
    for qid in judged:
        rel_ids = [id_map[c] for c in rel[qid] if c in id_map]
        if not rel_ids:
            continue
        questions.append(
            Question(
                question_id=safe_id(f"{name}_{qid}"),
                document=rel_ids[0],
                question=q_index[qid],
                expected_answer="",  # BEIR is retrieval — no gold free-text answer
                dataset=name,
                language="en",
                page="",
                metadata={"relevant_doc_ids": rel_ids, "n_relevant": len(rel_ids)},
            )
        )
    log.info("beir %s: %d questions, %d documents (%d judged-relevant)",
             name, len(questions), len(needed_docs), sum(len(v) for v in rel.values()))
    return questions


# ────────────────────────────────── JaQuAD ──────────────────────────────────
def prepare_jaquad(cfg: Config, name: str, log) -> list[Question]:
    from datasets import load_dataset

    max_q, max_docs = _limits(cfg)
    split = cfg.get(f"datasets.{name}.split", "validation")
    ds = load_dataset(cfg.require(f"datasets.{name}.hf_id"), split=split, cache_dir=str(_cache_dir(cfg, name)))
    rows = list(ds)
    if max_q:
        rows = rows[:max_q]

    docs_dir = _docs_dir(cfg, name)
    seen_ctx: dict[str, str] = {}  # context hash → doc_id
    questions: list[Question] = []
    for i, r in enumerate(rows):
        context = str(_col(r, "context") or "").strip()
        question = str(_col(r, "question") or "").strip()
        title = str(_col(r, "title") or "ctx")
        ans = _col(r, "answers")
        gold = ""
        if isinstance(ans, dict):
            texts = _col(ans, "text")
            if isinstance(texts, list) and texts:
                gold = str(texts[0])
            elif isinstance(texts, str):
                gold = texts
        if not context or not question:
            continue
        chash = hashlib.sha1(context.encode("utf-8")).hexdigest()[:10]
        doc_id = seen_ctx.get(chash)
        if doc_id is None:
            if max_docs and len(seen_ctx) >= max_docs:
                continue  # respect the document cap
            doc_id = safe_id(f"{title}_{chash}")
            seen_ctx[chash] = doc_id
            _write_doc(docs_dir, doc_id, f"# {title}\n\n{context}\n")
        questions.append(
            Question(
                question_id=str(_col(r, "id") or f"jaquad_{i}"),
                document=doc_id,
                question=question,
                expected_answer=gold,
                dataset=name,
                language="ja",
                page="",
                metadata={"relevant_doc_ids": [doc_id], "title": title},
            )
        )
    log.info("jaquad: %d questions, %d documents", len(questions), len(seen_ctx))
    return questions


# ────────────────────────────────── custom ──────────────────────────────────
def prepare_custom(cfg: Config, name: str, log) -> list[Question]:
    """User docs live in datasets/custom/ as-is (never copied). Optional
    questions.jsonl pairs questions with a document filename."""
    custom_dir = cfg.path("paths.datasets_dir") / "custom"
    files = {p.stem: p for p in custom_dir.iterdir() if p.is_file() and p.suffix.lower() in _DOC_EXTS}
    log.info("custom: %d document(s) discovered", len(files))
    qfile = custom_dir / "questions.jsonl"
    if not qfile.exists():
        log.warning(
            "custom: %d document(s) found but NO questions.jsonl in %s — these docs will be "
            "ingested but have no eval questions. Add a questions.jsonl (one JSON object per "
            "line: {\"question\": ..., \"expected_answer\": ..., \"document\": \"<filename>\"}) "
            "to evaluate them.",
            len(files), custom_dir,
        )
        return []
    questions: list[Question] = []
    for i, line in enumerate(qfile.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            log.warning("custom: skipping malformed questions.jsonl line %d", i + 1)
            continue
        question = str(obj.get("question") or "").strip()
        if not question:
            continue
        doc_ref = obj.get("document")
        doc_id = safe_id(Path(str(doc_ref)).stem) if doc_ref else (next(iter(files)) if files else "")
        questions.append(
            Question(
                question_id=str(obj.get("question_id") or f"custom_{i}"),
                document=doc_id,
                question=question,
                expected_answer=str(obj.get("expected_answer") or ""),
                dataset=name,
                language=str(obj.get("language") or cfg.get("datasets.custom.language", "en")),
                page=str(obj.get("page") or ""),
                metadata={"relevant_doc_ids": [doc_id] if doc_id else []},
            )
        )
    log.info("custom: %d question(s) from questions.jsonl", len(questions))
    return questions


# ─────────────────────────── scanned_docs (OCR) ─────────────────────────────
def prepare_scanned_docs(cfg: Config, name: str, log) -> list[Question]:
    """The OCR big-PDF lane. Builds the image-only PDFs (via make_scanned_pdfs)
    if they don't exist yet, then returns NO gold questions — questions for this
    corpus are produced by generate_questions.py AFTER ingest (grounded in the
    OCR'd text). ingest_documents.py discovers the PDFs under documents/."""
    docs_dir = _docs_dir(cfg, name)
    existing = [p for p in docs_dir.glob("*.pdf")]
    if not existing:
        log.info("scanned_docs: no PDFs yet — building the corpus …")
        try:
            import make_scanned_pdfs  # noqa: PLC0415

            # Dispatch MUST mirror make_scanned_pdfs.main(): it also branches on
            # synthetic_style, whose default is corporate_report. Before W0.1 this
            # path always built the Gutenberg book-page lane, so the corpus you got
            # depended on which entry point ran — and the identity-uniqueness
            # assertion in _build_corporate_reports was never reached from here.
            source = str(cfg.get("datasets.scanned_docs.source", "synthetic")).lower()
            style = str(cfg.get("datasets.scanned_docs.synthetic_style", "corporate_report")).lower()
            if source == "custom":
                make_scanned_pdfs._build_custom(cfg, docs_dir, force=False, log=log)
            elif style == "gutenberg":
                make_scanned_pdfs._build_synthetic(cfg, docs_dir, force=False, log=log)
            else:
                make_scanned_pdfs._build_corporate_reports(cfg, docs_dir, force=False, log=log)
        except Exception as exc:  # noqa: BLE001
            log.error("scanned_docs build failed: %s (run make_scanned_pdfs.py manually)", exc)
        existing = [p for p in docs_dir.glob("*.pdf")]
    log.info("scanned_docs: %d document(s) ready (questions come from generate_questions.py)",
             len(existing))
    return []


def prepare_text_reports(cfg: Config, name: str, log) -> list[Question]:
    """Born-digital 20–30 page finance/sales .txt reports (plain-text lane, NO OCR).
    Questions come from generate_questions.py after ingest — same as scanned_docs."""
    docs_dir = _docs_dir(cfg, name)
    existing = [p for p in docs_dir.glob("*.txt")]
    if not existing:
        log.info("text_reports: no .txt files yet — building the corpus …")
        try:
            import make_text_reports  # noqa: PLC0415

            make_text_reports.build_corpus(cfg, docs_dir, force=False, log=log)
        except Exception as exc:  # noqa: BLE001
            log.error("text_reports build failed: %s (run make_text_reports.py manually)", exc)
        existing = [p for p in docs_dir.glob("*.txt")]
    log.info("text_reports: %d document(s) ready (questions come from generate_questions.py)",
             len(existing))
    return []


_HANDLERS = {
    "financebench": prepare_financebench,
    "beir_scifact": prepare_beir,
    "beir_fiqa": prepare_beir,
    "jaquad": prepare_jaquad,
    "custom": prepare_custom,
    "scanned_docs": prepare_scanned_docs,
    "text_reports": prepare_text_reports,
}


def write_questions_csv(cfg: Config, questions: Iterable[Question], log) -> Path:
    out = cfg.path("paths.questions_csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["question_id", "document", "question", "expected_answer",
                    "dataset", "language", "page", "metadata"])
        for q in questions:
            w.writerow([q.question_id, q.document, q.question, q.expected_answer,
                        q.dataset, q.language, q.page, json.dumps(q.metadata, ensure_ascii=False)])
            n += 1
    log.info("wrote %d questions → %s", n, out)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Normalize datasets into questions.csv + documents/.")
    ap.add_argument("--config", default=None)
    ap.add_argument("--only", default="", help="comma list of dataset keys (default: all in config)")
    args = ap.parse_args()

    cfg = load_config(args.config)
    log = setup_logging(cfg, "prepare_dataset")

    wanted = list(cfg.get("evaluation.datasets", []))
    if args.only:
        keys = {k.strip() for k in args.only.split(",") if k.strip()}
        wanted = [d for d in wanted if d in keys or d.split("_")[-1] in keys]

    all_questions: list[Question] = []
    for name in wanted:
        handler = _HANDLERS.get(name)
        if not handler:
            log.warning("no handler for dataset '%s' — skipping", name)
            continue
        try:
            all_questions.extend(handler(cfg, name, log))
        except Exception as exc:  # noqa: BLE001
            log.error("prepare %s failed: %s", name, exc)

    write_questions_csv(cfg, all_questions, log)
    log.info("prepared %d total questions across %d datasets", len(all_questions), len(wanted))
    return 0


if __name__ == "__main__":
    sys.exit(main())
