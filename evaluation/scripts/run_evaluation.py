"""run_evaluation.py — run every question through the EXISTING SHINRAI query
pipeline and record raw results.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

For each row of questions.csv:
  * retrieval  → ShinraiClient.search  (ranked chunk_ids / document_ids / pages /
    scores + retrieval latency) — the existing dense+BM25→RRF→rerank engine.
  * answer     → ShinraiClient.chat    (predicted answer + citations + generation/
    total latency) — the existing agentic turn. Skipped in mode=retrieval_only.

The dataset's relevant doc_ids are resolved to SHINRAI file_ids via the ingest
manifest, so compute_metrics.py is a pure function of results.csv. This script
NEVER retrieves or generates itself — it only calls the API.

Output: outputs/results.csv

Run:  python evaluation/scripts/run_evaluation.py [--only jaquad] [--resume] [--limit N]
"""
from __future__ import annotations

import argparse
import ast
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tqdm import tqdm

from utils import Config, ShinraiClient, load_config, setup_logging

_RESULT_COLS = [
    "question_id", "dataset", "language", "question", "expected_answer", "expected_page",
    "predicted_answer",
    "retrieved_chunk_ids", "retrieved_document_ids", "retrieved_pages", "retrieved_scores",
    "citation_document_ids", "citation_pages",
    "relevant_file_ids",
    "retrieval_latency_ms", "generation_latency_ms", "ttft_ms", "total_latency_ms",
    "dense_used", "rerank_used", "abstained",
    "error", "timestamp",
]


def load_manifest(path: Path) -> dict[str, str]:
    """dataset_doc_id → file_id (only 'done' rows with a file_id)."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("file_id"):
                out[row["dataset_doc_id"]] = row["file_id"]
    return out


def _parse_meta(raw: str) -> dict[str, Any]:
    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        try:
            return ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            return {}


def _join(values: list[Any]) -> str:
    return "|".join("" if v is None else str(v) for v in values)


def load_questions(path: Path, only: set[str], limit: int | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if only and row["dataset"] not in only and row["dataset"].split("_")[-1] not in only:
                continue
            row["metadata"] = _parse_meta(row.get("metadata", ""))
            rows.append(row)
    if limit:
        rows = rows[:limit]
    return rows


def already_done(path: Path) -> set[str]:
    done: set[str] = set()
    if not path.exists():
        return done
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if not (row.get("error") or "").strip():
                done.add(row["question_id"])
    return done


def evaluate_one(
    client: ShinraiClient, q: dict[str, Any], manifest: dict[str, str], mode: str
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Returns (results_row, retrieval_debug_rows). The debug rows are one per
    retrieved chunk (rank/id/doc/page/score/span/length) — improvement #8."""
    errors: list[str] = []
    relevant_ids = q["metadata"].get("relevant_doc_ids") or [q.get("document")]
    relevant_file_ids = [manifest[d] for d in relevant_ids if d in manifest]

    ret = client.search(q["question"])
    if ret.error:
        errors.append(f"search:{ret.error}")

    predicted = ""
    ttft = gen = None
    total = ret.latency_ms
    cite_docs: list[str] = []
    cite_pages: list[str] = []
    if mode != "retrieval_only":
        chat = client.chat(q["question"])
        if chat.error:
            errors.append(f"chat:{chat.error}")
        predicted = chat.answer
        ttft, gen, total = chat.ttft_ms, chat.generation_ms, chat.total_ms
        cite_docs = [c.document_id or "" for c in chat.citations]
        cite_pages = [str(c.page_start) if c.page_start is not None else "" for c in chat.citations]

    row = {
        "question_id": q["question_id"],
        "dataset": q["dataset"],
        "language": q.get("language", ""),
        "question": q["question"],
        "expected_answer": q.get("expected_answer", ""),
        "expected_page": q.get("page", ""),
        "predicted_answer": predicted,
        "retrieved_chunk_ids": _join([h.chunk_id for h in ret.hits]),
        "retrieved_document_ids": _join([h.document_id for h in ret.hits]),
        "retrieved_pages": _join([h.page_start for h in ret.hits]),
        "retrieved_scores": _join([round(h.score, 6) if h.score is not None else "" for h in ret.hits]),
        "citation_document_ids": _join(cite_docs),
        "citation_pages": _join(cite_pages),
        "relevant_file_ids": _join(relevant_file_ids),
        "retrieval_latency_ms": round(ret.latency_ms, 2),
        "generation_latency_ms": round(gen, 2) if gen is not None else "",
        "ttft_ms": round(ttft, 2) if ttft is not None else "",
        "total_latency_ms": round(total, 2) if total is not None else "",
        "dense_used": ret.dense_used if ret.dense_used is not None else "",
        "rerank_used": ret.rerank_used if ret.rerank_used is not None else "",
        "abstained": ret.abstained if ret.abstained is not None else "",
        "error": "; ".join(errors),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    debug_rows = [
        {
            "question_id": q["question_id"],
            "dataset": q["dataset"],
            "rank": i + 1,
            "chunk_id": h.chunk_id,
            "document_id": h.document_id,
            "page_start": h.page_start if h.page_start is not None else "",
            "page_end": h.page_end if h.page_end is not None else "",
            "score": round(h.score, 6) if h.score is not None else "",
            "char_start": h.char_start if h.char_start is not None else "",
            "char_end": h.char_end if h.char_end is not None else "",
            "chunk_length": h.content_length,
            "content_sha": h.content_sha,
            "section_path": h.section_path or "",
        }
        for i, h in enumerate(ret.hits)
    ]
    return row, debug_rows


_DEBUG_COLS = [
    "question_id", "dataset", "rank", "chunk_id", "document_id",
    "page_start", "page_end", "score", "char_start", "char_end",
    "chunk_length", "content_sha", "section_path",
]


def main() -> int:
    ap = argparse.ArgumentParser(description="Run questions through the SHINRAI query pipeline.")
    ap.add_argument("--config", default=None)
    ap.add_argument("--only", default="", help="comma list of dataset keys")
    ap.add_argument("--limit", type=int, default=None, help="cap total questions (smoke run)")
    ap.add_argument("--resume", action="store_true", help="skip questions already in results.csv")
    args = ap.parse_args()

    cfg = load_config(args.config)
    log = setup_logging(cfg, "run_evaluation")
    only = {k.strip() for k in args.only.split(",") if k.strip()}
    mode = str(cfg.get("evaluation.mode", "full"))

    questions_path = cfg.path("paths.questions_csv")
    if not questions_path.exists():
        log.error("questions.csv not found — run prepare_dataset.py first")
        return 1
    manifest = load_manifest(cfg.path("paths.ingest_manifest"))
    if not manifest:
        log.warning("ingest manifest empty — retrieval metrics will have no ground-truth file_ids")

    questions = load_questions(questions_path, only, args.limit)
    results_path = cfg.path("paths.results_csv")
    done = already_done(results_path) if args.resume else set()
    pending = [q for q in questions if q["question_id"] not in done]
    log.info("evaluating %d question(s) [mode=%s, %d skipped by --resume]", len(pending), mode, len(questions) - len(pending))

    client = ShinraiClient(cfg, log)
    client.login()

    results_path.parent.mkdir(parents=True, exist_ok=True)
    debug_path = cfg.path("paths.retrieval_debug_csv")
    append = bool(args.resume and results_path.exists())
    fh = results_path.open("a" if append else "w", newline="", encoding="utf-8")
    writer = csv.DictWriter(fh, fieldnames=_RESULT_COLS)
    # retrieval_debug.csv (improvement #8): one row per retrieved chunk.
    dfh = debug_path.open("a" if (append and debug_path.exists()) else "w", newline="", encoding="utf-8")
    dwriter = csv.DictWriter(dfh, fieldnames=_DEBUG_COLS)
    if not append:
        writer.writeheader()
    if not (append and debug_path.exists()):
        dwriter.writeheader()
    n_err = 0
    try:
        for q in tqdm(pending, desc=f"eval[{mode}]", unit="q"):
            debug_rows: list[dict[str, Any]] = []
            try:
                row, debug_rows = evaluate_one(client, q, manifest, mode)
            except Exception as exc:  # noqa: BLE001 — never abort the whole run
                log.error("question %s crashed: %s", q.get("question_id"), exc)
                row = {c: "" for c in _RESULT_COLS}
                row.update({"question_id": q.get("question_id", ""), "dataset": q.get("dataset", ""),
                            "error": f"crash:{exc}", "timestamp": datetime.now(timezone.utc).isoformat()})
            if row.get("error"):
                n_err += 1
            writer.writerow(row)
            for d in debug_rows:
                dwriter.writerow(d)
            fh.flush()
            dfh.flush()
    finally:
        fh.close()
        dfh.close()

    log.info("wrote results → %s and retrieval debug → %s (%d rows this run, %d with errors)",
             results_path, debug_path, len(pending), n_err)
    return 0


if __name__ == "__main__":
    sys.exit(main())
