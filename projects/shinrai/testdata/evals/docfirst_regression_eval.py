# /// script
# requires-python = ">=3.10"
# dependencies = ["requests", "pyarrow", "pillow"]
# ///
"""docfirst_regression_eval.py — the document-first RAG NO-REGRESSION gate.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The document-first evolution (native parsers · section tree · structure-aware
chunking · GBrain sections table · section-aware retrieval · groundInBrain
section context — DOCUMENT-RAG-EVOLUTION-PLAN.md Stages 1–6) is ADDITIVE and
default-safe by construction:
  - JDocQA is PDF-only → the sidecar's LiteParse FALLBACK lane → chunk_parsed
    VERBATIM (Stage 3), so the indexed chunks are byte-identical to pre-Stage-1;
  - the DEFAULT GBrain /search (no section_id / min_score / expand_parents) is
    the unchanged dense+BM25→RRF→rerank flow; duplicate suppression is exact-
    match only (no dupes in the JDocQA corpus).
So document-level recall MUST equal the recorded single-query baseline. This
harness proves that empirically — the guardrail the plan requires GREEN before
any retrieval flag (SHINRAI_BRAIN_MIN_SCORE / SHINRAI_BRAIN_PARENT_EXPANSION) is
defaulted ON. It also (optionally) measures the section-scoped + min_score paths
so their recall effect is on record, but ONLY the default path gates.

Run ON the WS (sidecar :8209 + GBrain :8210 + embed/rerank/OCR live; corpus at
/mnt/e/ai/datasets/jdocqa):
  uv run testdata/evals/docfirst_regression_eval.py --skip-ingest [--questions 60] [--docs 30]

Exit 0 = no regression (gate PASS); exit 1 = recall dropped below baseline−tol.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jdocqa_trust_eval import (  # noqa: E402
    GBRAIN_URL,
    PRODUCT,
    TENANT,
    ingest_documents,
    load_questions,
)

TOP_K = 8  # mirrors gbrainClient.TOP_K

# The recorded single-query baseline (2026-06-12, pre-document-first) — the bar
# the default path must still clear. Update ONLY with a re-measured baseline.
BASELINE = {"hit@1": 0.85, "hit@4": 0.933, "hit@8": 0.967}


def search(query: str, **extra: object) -> list[dict]:
    """One GBrain /search. ``extra`` forwards Stage-5 knobs (min_score, etc.)
    for the measured-but-not-gated variants; the DEFAULT call passes none."""
    body = {"tenant_id": TENANT, "product": PRODUCT, "query": query, "top_k": TOP_K, **extra}
    r = requests.post(f"{GBRAIN_URL}/search", json=body, timeout=120)
    r.raise_for_status()
    return r.json().get("results", [])


def docs_of(results: list[dict]) -> list[str]:
    return [str(res.get("document_id", "")).split("::")[0] for res in results]


def score(questions: list[dict], label: str, **extra: object) -> dict:
    hits = {1: 0, 4: 0, 8: 0}
    misses: list[dict] = []
    t0 = time.time()
    for q in questions:
        docs = docs_of(search(q["question"], **extra))
        for kk in hits:
            if q["pdf_name"] in docs[:kk]:
                hits[kk] += 1
        if q["pdf_name"] not in docs[:8]:
            misses.append({"qid": q["question_id"], "pdf": q["pdf_name"], "top1": docs[:1]})
    n = len(questions)
    return {
        "label": label,
        "n_questions": n,
        "hit@1": round(hits[1] / n, 4) if n else 0,
        "hit@4": round(hits[4] / n, 4) if n else 0,
        "hit@8": round(hits[8] / n, 4) if n else 0,
        "wall_s": round(time.time() - t0, 1),
        "misses": misses[:20],
    }


def regressions(current: dict, tol: float) -> list[str]:
    """Metrics where the current default path fell below baseline − tol."""
    out = []
    for k, base in BASELINE.items():
        if current[k] < base - tol:
            out.append(f"{k}: {current[k]:.4f} < baseline {base:.4f} (tol {tol})")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", type=int, default=30)
    ap.add_argument("--questions", type=int, default=60)
    ap.add_argument("--skip-ingest", action="store_true", help="reuse the already-indexed eval ns")
    ap.add_argument("--tolerance", type=float, default=0.0, help="allowed recall slack vs baseline")
    ap.add_argument(
        "--min-score",
        type=float,
        default=None,
        help="also measure the min_score-thresholded path (recorded, NOT gated)",
    )
    ap.add_argument("--out", default="/home/dev/.shinrai/docfirst-regression-eval.json")
    args = ap.parse_args()

    questions, doc_pages = load_questions(args.docs, args.questions)
    print(f"corpus: {len(doc_pages)} documents, {len(questions)} questions")

    probe = search(questions[0]["question"]) if questions else []
    if not probe and args.skip_ingest:
        print("[warn] eval ns appears EMPTY — ingesting the corpus first")
    if not probe or not args.skip_ingest:
        try:
            ingest_documents(doc_pages)
        except Exception as e:  # noqa: BLE001
            print(f"[warn] ingest stopped early ({type(e).__name__}: {e}) — scoring on what indexed")

    # THE GATE: the default document-first path vs the recorded baseline.
    default = score(questions, "document-first default")
    regressed = regressions(default, args.tolerance)

    variants = []
    if args.min_score is not None:
        variants.append(score(questions, f"min_score={args.min_score}", min_score=args.min_score))

    result = {
        "baseline": BASELINE,
        "default": default,
        "variants": variants,
        "tolerance": args.tolerance,
        "regressed": regressed,
        "gate": "PASS" if not regressed else "FAIL",
        "note": "Document-first evolution (Stages 1–6) is additive/default-safe; the DEFAULT "
        "GBrain /search recall must not drop below the pre-evolution baseline. Only 'default' gates.",
    }
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if regressed:
        print("\nGATE FAIL — document-first default regressed recall:", file=sys.stderr)
        for r in regressed:
            print(f"  - {r}", file=sys.stderr)
        return 1
    print("\nGATE PASS — no recall regression vs baseline.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
