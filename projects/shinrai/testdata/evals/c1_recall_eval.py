# /// script
# requires-python = ">=3.10"
# dependencies = ["requests", "pyarrow", "pillow"]
# ///
"""c1_recall_eval.py — P10·C1 multi-query expansion recall-lift, measured.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

C1 (BE/src/lib/brainClient.ts) expands the user query into ≤3 alternative forms on
the qwopus fast lane (paraphrase / synonym / cross-lingual JA↔EN), retrieves each
ns-scoped via GBrain /search, and RRF-merges — higher recall WITHOUT a second text
lane (the founder's recall-gate constraint: retrieval-side, ingest untouched).

This harness measures the LIFT on the SAME JDocQA ground truth the single-query
baseline used (hit@1 0.85 / hit@4 0.933 / hit@8 0.967, 2026-06-12). It mirrors C1's
EXACT rewrite prompt + RRF math (k=60) against the same qwopus endpoint the BE uses,
so the number is faithful to the deployed path — without needing an internal BE hook.

  baseline   = single GBrain /search per question (what shipped before C1)
  multiquery = qwopus rewrite → per-variant /search → rrfMerge → top-k  (C1)

Run ON the WS (qwopus :8004 + GBrain :8210 reachable; eval ns already indexed):
  uv run testdata/evals/c1_recall_eval.py --skip-ingest [--questions 60] [--docs 30]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jdocqa_trust_eval import GBRAIN_URL, PRODUCT, TENANT, ingest_documents, load_questions  # noqa: E402

# qwopus fast lane (host loopback — same model the BE's SHINRAI_FASTLANE_URL points at,
# just via the host port rather than the compose service name).
FASTLANE_URL = "http://127.0.0.1:8004/v1"
FAST_MODEL = "qwopus-fast"
TOP_K = 8           # mirrors gbrainClient.TOP_K
MAX_VARIANTS = 3    # mirrors brainClient.MAX_VARIANTS
RRF_K = 60          # mirrors brainClient.rrfMerge default

# The EXACT rewrite prompt from brainClient.rewriteQueries — keep in lockstep.
REWRITE_PROMPT = (
    "Rewrite this knowledge-base search query into up to 3 ALTERNATIVE forms that retrieve "
    "the SAME information from a bilingual Japanese+English corpus: (1) a paraphrase, "
    "(2) a synonym/keyword variant, (3) a cross-lingual variant (JA↔EN). Keep each short and "
    "faithful — never add new topics. Reply ONLY as JSON {\"variants\":[\"...\"]}.\n\nQUERY: "
)


def rewrite_queries(query: str) -> list[str]:
    """Mirror brainClient.rewriteQueries: qwopus → variants, fail-soft to [query]."""
    q = query.strip()
    if not q:
        return []
    try:
        r = requests.post(
            f"{FASTLANE_URL}/chat/completions",
            json={
                "model": FAST_MODEL,
                "max_tokens": 300,
                "temperature": 0.3,
                "messages": [{"role": "user", "content": REWRITE_PROMPT + q[:500]}],
                "response_format": {"type": "json_object"},
                "chat_template_kwargs": {"enable_thinking": False},
            },
            timeout=15,
        )
        r.raise_for_status()
        content = r.json()["choices"][0]["message"].get("content") or ""
        parsed = json.loads(content)
        variants = parsed.get("variants")
        out = [q]
        seen = {q.strip().lower()}
        if isinstance(variants, list):
            for v in variants[:MAX_VARIANTS]:
                if isinstance(v, str) and v.strip():
                    k = v.strip().lower()
                    if k not in seen:
                        seen.add(k)
                        out.append(v.strip())
        return out
    except Exception:
        return [q]  # fast lane down / bad JSON → single query (byte-for-behavior with v1)


def search(query: str) -> list[dict]:
    r = requests.post(
        f"{GBRAIN_URL}/search",
        json={"tenant_id": TENANT, "product": PRODUCT, "query": query, "top_k": TOP_K},
        timeout=120,
    )
    r.raise_for_status()
    return r.json().get("results", [])


import os

ORIG_WEIGHT = float(os.environ.get("C1_ORIG_WEIGHT", "1.0"))  # 1.0 = plain RRF (the shipped form)


def rrf_merge(lists: list[list[dict]], top_k: int, k: int = RRF_K) -> list[dict]:
    """Mirror brainClient.rrfMerge (dedup by chunk_id, sum 1/(k+rank+1)).
    lists[0] is the ORIGINAL query; C1_ORIG_WEIGHT>1 favours it (salvage experiment)."""
    score: dict[str, float] = {}
    best: dict[str, dict] = {}
    for li, lst in enumerate(lists):
        w = ORIG_WEIGHT if li == 0 else 1.0
        for rank, res in enumerate(lst):
            cid = str(res.get("chunk_id", f"{res.get('document_id','')}#{rank}"))
            score[cid] = score.get(cid, 0.0) + w / (k + rank + 1)
            best.setdefault(cid, res)
    return sorted(best.values(), key=lambda r: -score[str(r.get("chunk_id", f"{r.get('document_id','')}#0"))])[:top_k]


def docs_of(results: list[dict]) -> list[str]:
    return [str(res.get("document_id", "")).split("::")[0] for res in results]


def score(questions: list[dict], multiquery: bool) -> dict:
    hits = {1: 0, 4: 0, 8: 0}
    n = 0
    misses = []
    variant_counts = []
    t0 = time.time()
    for q in questions:
        if multiquery:
            queries = rewrite_queries(q["question"])
            variant_counts.append(len(queries))
            if len(queries) <= 1:
                docs = docs_of(search(q["question"]))
            else:
                lists = []
                for vq in queries:
                    try:
                        lists.append(search(vq))
                    except Exception:
                        lists.append([])
                merged = rrf_merge(lists, TOP_K)
                docs = docs_of(merged if merged else (lists[0] if lists else []))
        else:
            docs = docs_of(search(q["question"]))
        n += 1
        for kk in hits:
            if q["pdf_name"] in docs[:kk]:
                hits[kk] += 1
        if q["pdf_name"] not in docs[:8]:
            misses.append({"qid": q["question_id"], "pdf": q["pdf_name"], "top1": docs[:1]})
    out = {
        "mode": "multiquery" if multiquery else "baseline",
        "n_questions": n,
        "hit@1": round(hits[1] / n, 4) if n else 0,
        "hit@4": round(hits[4] / n, 4) if n else 0,
        "hit@8": round(hits[8] / n, 4) if n else 0,
        "wall_s": round(time.time() - t0, 1),
        "misses": misses[:20],
    }
    if multiquery and variant_counts:
        out["avg_variants"] = round(sum(variant_counts) / len(variant_counts), 2)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", type=int, default=30)
    ap.add_argument("--questions", type=int, default=60)
    ap.add_argument("--skip-ingest", action="store_true", help="reuse the already-indexed eval ns")
    ap.add_argument("--out", default="/home/dev/.shinrai/c1-recall-eval.json")
    args = ap.parse_args()

    questions, doc_pages = load_questions(args.docs, args.questions)
    print(f"corpus: {len(doc_pages)} documents, {len(questions)} questions")

    # sanity: is the eval ns actually populated? (a DB reset since 2026-06-12 would empty it)
    probe = search(questions[0]["question"]) if questions else []
    if (not probe and args.skip_ingest) or (not args.skip_ingest):
        if not probe:
            print("[warn] eval ns appears EMPTY — ingesting the corpus first (per-doc fault-tolerant)")
        # fault-tolerant: a single sidecar 422 (one unprocessable PDF) must not abort the
        # whole eval — score on whatever indexed. The lift (delta) is measured on the same ns
        # for both modes, so a few missing docs depress baseline+multiquery equally.
        try:
            ingest_documents(doc_pages)
        except Exception as e:  # noqa: BLE001
            print(f"[warn] ingest stopped early ({type(e).__name__}: {e}) — scoring on what indexed")

    base = score(questions, multiquery=False)
    mq = score(questions, multiquery=True)
    delta = {k: round(mq[k] - base[k], 4) for k in ("hit@1", "hit@4", "hit@8")}
    result = {
        "baseline": base,
        "multiquery": mq,
        "delta": delta,
        "fastlane_url": FASTLANE_URL,
        "note": "C1 multi-query+RRF vs single-query, SAME JDocQA ground truth + GBrain chain. "
        "Mirrors brainClient rewrite prompt + rrfMerge(k=60). Positive delta = recall lift.",
    }
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
