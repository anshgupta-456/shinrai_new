"""generate_questions.py — auto-generate grounded eval questions for corpora
that ship no gold QA (scanned_docs, custom), from the POST-OCR document text.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Runs AFTER ingest. For each ingested document it:
  1. pulls the extracted (OCR'd) text back from SHINRAI
     (GET /agent/files/:id/text — the same chunks the retriever sees),
  2. asks the genius LLM to write N factual QA pairs answerable from THAT text
     alone, each anchored to a UNIQUE identifier (company + reporting period,
     title, proper noun) so it cannot be answered by a similar document in the
     library — the fix for generic questions colliding across near-identical docs
     (question + short expected answer + page),
  3. merges them into questions.csv in the common schema.

This measures the REAL pipeline: the questions are grounded in what OCR actually
produced, so a broken OCR lane surfaces as unanswerable questions + low recall.
The generator LLM is used ONLY to author questions — never to answer them during
evaluation (that is run_evaluation.py against the live RAG).

Idempotent: existing generated questions for a doc are kept unless --force
(config: question_generation.skip_existing).

Run:  python evaluation/scripts/generate_questions.py [--only scanned_docs] [--force]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

from tqdm import tqdm

from utils import Config, Question, ShinraiClient, load_config, setup_logging

_QCOLS = ["question_id", "document", "question", "expected_answer",
          "dataset", "language", "page", "metadata"]
# Corpora that have NO gold QA and therefore need generation by default.
_NO_GOLD = {"scanned_docs", "text_reports", "custom"}

_SYS = (
    "You are a meticulous QA author building an evaluation set for a document "
    "retrieval system whose library contains MANY similar documents (e.g. dozens "
    "of quarterly reports from different companies). From the SOURCE TEXT you will "
    "write factual questions answerable using ONLY that text. Rules: "
    "(1) each answer must be a short span or phrase copied/derived directly from "
    "the text; "
    "(2) no yes/no, no opinion, no questions about the document's formatting; "
    "(3) prefer concrete facts — numbers, names, dates, defined terms; "
    "(4) each question must be self-contained (never say 'this document', 'the "
    "report', or 'the company' without naming it); "
    "(5) CRITICAL — each question must UNIQUELY identify THIS document within a "
    "library of similar ones. Anchor every question to a distinguishing detail "
    "found in the source text: the organization/company or proper name AND the "
    "specific reporting period (e.g. 'Q3 FY2024'), a unique title, or author. A "
    "question that a DIFFERENT but similar document could also answer (e.g. 'How "
    "many employees did the company have?') is INVALID — rewrite it to name the "
    "company and period (e.g. 'How many employees did Northwind Trading Co. report "
    "for Q3 FY2024?'). "
    "Return ONLY a JSON array of objects: "
    "[{\"question\": str, \"answer\": str, \"page\": int|null}]. No prose."
)


def _load_manifest(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh) if r.get("file_id") and r.get("status") == "done"]


def _load_questions(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _write_questions(path: Path, rows: list[dict[str, Any]], log) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=_QCOLS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in _QCOLS})
    log.info("questions.csv now holds %d question(s) → %s", len(rows), path)


def _extract_json_array(text: str) -> list[dict[str, Any]]:
    """Robustly pull the first JSON array of objects out of an LLM response
    (tolerates code fences / leading prose)."""
    if not text:
        return []
    fence = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.DOTALL)
    candidate = fence.group(1) if fence else None
    if candidate is None:
        start = text.find("[")
        end = text.rfind("]")
        candidate = text[start : end + 1] if (start != -1 and end > start) else None
    if not candidate:
        return []
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError:
        return []
    return [d for d in data if isinstance(d, dict) and d.get("question")]


_PUNCT_FOR_SPAN = re.compile(r"[^\w\s　-鿿가-힯]", re.UNICODE)


def _answer_in_source(answer: str, source: str) -> bool:
    """Reject QA whose gold span is not in the OCR text (cover logos, stale ids)."""
    a = (answer or "").strip()
    s = source or ""
    if not a or not s:
        return False
    if a.lower() in s.lower():
        return True
    na = _PUNCT_FOR_SPAN.sub(" ", a.lower())
    ns = _PUNCT_FOR_SPAN.sub(" ", s.lower())
    na = " ".join(na.split())
    ns = " ".join(ns.split())
    if na and na in ns:
        return True
    ops = [ch for ch in a if ch in "+-*/^~?|&!%<>="]
    if ops and not na:
        return all(ch in s for ch in ops)
    return False


def generate_for_document(
    client: ShinraiClient, cfg: Config, dataset: str, doc_id: str, file_id: str, log
) -> list[Question]:
    per_doc = int(cfg.get("evaluation.question_generation.per_document", 5))
    max_chars = int(cfg.get("evaluation.question_generation.max_context_chars", 12000))
    temperature = float(cfg.get("evaluation.question_generation.temperature", 0.2))
    language = str(cfg.get(f"datasets.{dataset}.language", "en"))

    text = client.file_text(file_id)
    if not text or len(text.strip()) < 80:
        log.warning("  %s: extracted text is empty/tiny (%d chars) — OCR may have "
                    "failed; skipping generation", doc_id, len(text or ""))
        return []
    context = text.strip()[:max_chars]
    user = (
        f"SOURCE TEXT (extracted from a scanned document via OCR):\n\n{context}\n\n"
        f"Write exactly {per_doc} questions following the rules. Every question MUST "
        f"name the specific organization/company and reporting period (or another "
        f"unique identifier) found in the text above, so that it cannot be answered "
        f"by a similar but different document. Language: "
        f"{'Japanese' if language == 'ja' else 'English'}."
    )
    raw = client.synth(_SYS, user, max_tokens=1800, temperature=temperature)
    items = _extract_json_array(raw)
    if not items:
        log.warning("  %s: generator returned no parseable QA (raw %d chars)", doc_id, len(raw))
        return []
    out: list[Question] = []
    for i, it in enumerate(items[:per_doc]):
        q = str(it.get("question") or "").strip()
        a = str(it.get("answer") or "").strip()
        if not q or not a:
            continue
        if not _answer_in_source(a, context):
            log.warning("  %s: drop QA — answer not in OCR text: %s", doc_id, a[:80])
            continue
        page = it.get("page")
        out.append(
            Question(
                question_id=f"gen_{doc_id}_{i}",
                document=doc_id,
                question=q,
                expected_answer=a,
                dataset=dataset,
                language=language,
                page=str(page) if isinstance(page, int) else "",
                metadata={"relevant_doc_ids": [doc_id], "generated": True, "file_id": file_id},
            )
        )
    log.info("  %s: generated %d QA pair(s)", doc_id, len(out))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate grounded eval questions from OCR'd docs.")
    ap.add_argument("--config", default=None)
    ap.add_argument("--only", default="", help="comma list of dataset keys (default: scanned_docs,custom)")
    ap.add_argument("--force", action="store_true", help="regenerate even if questions already exist")
    args = ap.parse_args()

    cfg = load_config(args.config)
    log = setup_logging(cfg, "generate_questions")
    if not bool(cfg.get("evaluation.question_generation.enabled", True)):
        log.info("question_generation.enabled is false — nothing to do")
        return 0

    only = {k.strip() for k in args.only.split(",") if k.strip()} or _NO_GOLD
    skip_existing = bool(cfg.get("evaluation.question_generation.skip_existing", True)) and not args.force

    manifest = _load_manifest(cfg.path("paths.ingest_manifest"))
    targets = [r for r in manifest if r.get("dataset") in only
               or r.get("dataset", "").split("_")[-1] in only]
    if not targets:
        log.warning("no ingested documents match %s — run ingest_documents.py first", sorted(only))
        return 0

    existing = _load_questions(cfg.path("paths.questions_csv"))
    have_docs = {r["document"] for r in existing
                 if str(r.get("metadata", "")).find("\"generated\": true") != -1}

    client = ShinraiClient(cfg, log)
    client.login()

    generated: list[Question] = []
    for r in tqdm(targets, desc="genq", unit="doc"):
        doc_id, file_id, dataset = r["dataset_doc_id"], r["file_id"], r["dataset"]
        if skip_existing and doc_id in have_docs:
            log.info("  %s: already has generated questions (skip)", doc_id)
            continue
        try:
            generated.extend(generate_for_document(client, cfg, dataset, doc_id, file_id, log))
        except Exception as exc:  # noqa: BLE001
            log.error("  %s: generation crashed: %s", doc_id, exc)

    # Merge: keep every non-target existing row + regenerated targets.
    regenerated_docs = {q.document for q in generated}
    merged: list[dict[str, Any]] = []
    for row in existing:
        is_generated = str(row.get("metadata", "")).find("\"generated\": true") != -1
        if is_generated and row.get("document") in regenerated_docs:
            continue  # replaced below
        merged.append(row)
    for q in generated:
        merged.append({
            "question_id": q.question_id, "document": q.document, "question": q.question,
            "expected_answer": q.expected_answer, "dataset": q.dataset, "language": q.language,
            "page": q.page, "metadata": json.dumps(q.metadata, ensure_ascii=False),
        })

    _write_questions(cfg.path("paths.questions_csv"), merged, log)
    log.info("generated %d new question(s) across %d document(s)",
             len(generated), len(regenerated_docs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
