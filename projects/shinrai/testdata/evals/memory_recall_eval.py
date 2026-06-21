# /// script
# requires-python = ">=3.10"
# dependencies = ["requests"]
# ///
"""memory_recall_eval.py — per-tenant semantic memory recall (memory v2 / M-A).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The M-A quality gate: seed N durable tenant facts (JA + EN, the "how this
company works" flavour), then ask one paraphrased question per fact that does
NOT repeat the fact's surface words, and score whether the gold fact surfaces in
the assistant's top-k recall through the REAL stack (Sudachi-FTS5 + bge-m3 dense
→ RRF → bge-reranker). A paraphrase gap is what makes this discriminative — pure
keyword overlap would inflate the score.

Done bar (docs/ROADMAP-EXECUTION.md M-A): recall@4 ≥ 0.9.

Also spot-checks the separation wall: the seeded facts must be INVISIBLE from a
different tenant and from the other product (cross-ns recall returns none of the
gold facts).

Run ON the WS (where bge-m3 + reranker live):
  uv run testdata/evals/memory_recall_eval.py [--keep]
Results: WS ~/.shinrai/memory-recall-eval.json
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import requests

GBRAIN_URL = os.environ.get("GBRAIN_URL", "http://127.0.0.1:8210")
TENANT = "eval-memory-0001"
PRODUCT = "corporate"

# (fact_id, durable fact, a paraphrased question that must recall it).
# The question deliberately avoids the fact's key surface tokens so we measure
# semantic recall, not literal FTS overlap.
CASES: list[tuple[str, str, str]] = [
    ("f01", "請求書の宛名は常に経理部の田中さんにする。", "インボイスは誰に宛てて出せばいい?"),
    ("f02", "会議の議事録は箇条書きで簡潔にまとめる方針。", "ミーティングのまとめはどんな形式で書く?"),
    ("f03", "顧客KITSUNE社の主担当は営業部の佐藤。", "キツネのアカウントを動かしているのは誰?"),
    ("f04", "経費精算の締め日は毎月25日。", "立替金の申請はいつまでに出す必要がある?"),
    ("f05", "社外メールの結びは『何卒よろしくお願い申し上げます』で統一。", "取引先への文面はどう締めくくる?"),
    ("f06", "The fiscal year ends on March 31st.", "When does our accounting period close?"),
    ("f07", "Board reports must be submitted in both English and Japanese.", "What languages do the directors' documents need?"),
    ("f08", "Vendor contracts over 2 million yen need the CFO's sign-off.", "Who approves large supplier agreements?"),
    ("f09", "オフィスの来客受付は1階の総務に連絡する。", "ゲストが来たらどこに取り次げばいい?"),
    ("f10", "プロジェクトHANABIのコードレビューは火曜に行う。", "花火の案件でレビューをするのは何曜日?"),
]


def remember_all(tenant: str, product: str) -> None:
    facts = [{"fact_id": fid, "content": content, "source_ref": "eval"} for fid, content, _ in CASES]
    r = requests.post(
        f"{GBRAIN_URL}/memory/remember",
        json={"tenant_id": tenant, "product": product, "facts": facts},
        timeout=120,
    )
    r.raise_for_status()
    print(f"  seeded {len(facts)} facts → {r.json()}")


def recall(tenant: str, product: str, query: str, top_k: int = 8) -> tuple[list[str], dict]:
    r = requests.post(
        f"{GBRAIN_URL}/memory/recall",
        json={"tenant_id": tenant, "product": product, "query": query, "top_k": top_k},
        timeout=120,
    )
    r.raise_for_status()
    body = r.json()
    return [f["fact_id"] for f in body.get("results", [])], body


def forget_all(tenant: str, product: str) -> None:
    for fid, _, _ in CASES:
        requests.post(
            f"{GBRAIN_URL}/memory/forget",
            json={"tenant_id": tenant, "product": product, "fact_id": fid},
            timeout=30,
        )


def embedding_registry() -> dict:
    try:
        r = requests.get(f"{GBRAIN_URL}/embedding/registry", timeout=10)
        r.raise_for_status()
        body = r.json()
        return body if isinstance(body, dict) else {}
    except Exception:
        return {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="leave the eval facts in place (default: forget after)")
    ap.add_argument("--out", default=str(Path.home() / ".shinrai" / "memory-recall-eval.json"))
    args = ap.parse_args()

    print("memory_recall_eval — M-A per-tenant semantic recall")
    registry = embedding_registry()
    if registry.get("active_model"):
        print(f"  embedding={registry['active_model']} dim={registry.get('active_dim')}")
    remember_all(TENANT, PRODUCT)

    hits = {1: 0, 4: 0, 8: 0}
    lanes = {"dense": 0, "rerank": 0}
    per_q = []
    for fid, fact, question in CASES:
        ranked, body = recall(TENANT, PRODUCT, question, top_k=8)
        rank = ranked.index(fid) + 1 if fid in ranked else None
        for k in hits:
            if rank is not None and rank <= k:
                hits[k] += 1
        lanes["dense"] += int(body.get("dense_used", False))
        lanes["rerank"] += int(body.get("rerank_used", False))
        per_q.append({"fact_id": fid, "question": question, "rank": rank})
        print(f"  {fid}: rank={rank}  «{question}»")

    n = len(CASES)
    recall_at = {f"recall@{k}": round(hits[k] / n, 3) for k in hits}

    # Separation spot-check: gold facts must NOT surface cross-ns.
    leak_tenant, _ = recall("eval-memory-OTHER", PRODUCT, CASES[0][2])
    leak_product, _ = recall(TENANT, "education", CASES[0][2])
    gold = {fid for fid, _, _ in CASES}
    isolation_ok = not (gold & set(leak_tenant)) and not (gold & set(leak_product))

    result = {
        "tenant": TENANT,
        "product": PRODUCT,
        "embedding_model": registry.get("active_model"),
        "embedding_registry": registry,
        "n": n,
        **recall_at,
        "lanes_used": {k: f"{v}/{n}" for k, v in lanes.items()},
        "isolation_ok": isolation_ok,
        "per_question": per_q,
        "pass": recall_at["recall@4"] >= 0.9 and isolation_ok,
    }
    print(json.dumps({k: result[k] for k in ("recall@1", "recall@4", "recall@8", "lanes_used", "isolation_ok", "pass")}, ensure_ascii=False, indent=2))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  wrote {out}")

    if not args.keep:
        forget_all(TENANT, PRODUCT)
        print("  cleaned up eval facts")

    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
