"""Factory RAG — retrieve similar past jobs to ground the drawing understanding.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The factory RAG indexes PAST factory jobs (each = a drawing's understanding plus its
quote/estimate outcome) into a namespaced vector store, and for a NEW drawing retrieves
the most similar past jobs. That retrieval powers two things:

  1. ``gbrain_context`` fed into the EUD (``extract_eud``) — REFERENCE ONLY, untrusted:
     "we have made a part like this before; here is what it was + what it cost."
  2. a similar-job draft estimate for the RFQ cockpit (roadmap UC②).

Embeddings: **bge-m3** (1024-d) — the SAME model production ``gbrain-factory`` uses.
Locally we call Ollama's native ``/api/embed``; point ``FACTORY_RAG_EMBED_URL`` at the
gbrain embed server (``/v1/embeddings``) in production. Store: one SQLite file per
(tenant, product) namespace — the same isolation primitive as gbrain-factory.

TRUST LAW: retrieved past jobs are REFERENCE ONLY. They NEVER become measurements on the
new drawing — OCR still owns numbers, and the EUD marks ``gbrain_context`` untrusted.
The RAG *suggests*; the drawing + OCR *decide*.
"""
from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import numpy as np

# ── config ───────────────────────────────────────────────────────────────────
EMBED_URL = os.environ.get("FACTORY_RAG_EMBED_URL", "http://127.0.0.1:11434").rstrip("/")
EMBED_MODEL = os.environ.get("FACTORY_RAG_EMBED_MODEL", "bge-m3")
# "ollama" → native /api/embed ; "openai" → /v1/embeddings (gbrain embed server)
EMBED_KIND = os.environ.get("FACTORY_RAG_EMBED_KIND", "ollama").strip().lower()
EMBED_TIMEOUT_S = float(os.environ.get("FACTORY_RAG_EMBED_TIMEOUT", "60"))
_DATA_DIR = os.environ.get("FACTORY_RAG_DIR") or os.environ.get("FACTORY_DATA_DIR", ".")
DEFAULT_TOP_K = int(os.environ.get("FACTORY_RAG_TOP_K", "3"))
CONTEXT_MAX_CHARS = int(os.environ.get("FACTORY_RAG_CONTEXT_MAX_CHARS", "3500"))


class EmbedUnavailable(Exception):
    """The embed backend failed — callers degrade honestly (no fabricated context)."""


def _embed(texts: list[str]) -> np.ndarray:
    """L2-normalized float32 matrix, row-aligned with ``texts``. Raises on failure."""
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    vecs: list[list[float]] = []
    try:
        with httpx.Client(timeout=EMBED_TIMEOUT_S) as client:
            for t in texts:
                t = (t or " ")[:6000]
                if EMBED_KIND == "openai":
                    r = client.post(f"{EMBED_URL}/v1/embeddings",
                                    json={"model": EMBED_MODEL, "input": [t]})
                    r.raise_for_status()
                    vecs.append(r.json()["data"][0]["embedding"])
                else:  # ollama native
                    r = client.post(f"{EMBED_URL}/api/embed",
                                    json={"model": EMBED_MODEL, "input": t})
                    r.raise_for_status()
                    vecs.append(r.json()["embeddings"][0])
    except Exception as exc:  # noqa: BLE001 — network/json/HTTP all one fate
        raise EmbedUnavailable(f"embed backend failed: {exc}") from exc
    mat = np.asarray(vecs, dtype=np.float32)
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0.0] = 1.0
    return mat / norms


# ── the past-job record ──────────────────────────────────────────────────────
@dataclass
class FactoryJob:
    """One past job — the unit indexed + retrieved."""

    job_id: str
    part_family: str = "unknown"
    material: str = ""
    summary: str = ""                       # natural-language topology description
    dimensions: dict[str, Any] = field(default_factory=dict)  # {"w":120,"h":80,"hole_d":10,"t":15}
    process: str = ""                        # e.g. "laser cut + drill"
    quantity: int | None = None
    quote_currency: str = "JPY"
    quote_total: float | None = None         # the past quoted price (the outcome)
    quote_unit: float | None = None          # per-piece price
    customer: str = ""
    notes: str = ""

    def searchable_text(self) -> str:
        """The text embedded + BM25'd. Front-load the topology + material — that is
        what makes two jobs 'similar' for reuse."""
        dims = ", ".join(f"{k}={v}" for k, v in self.dimensions.items() if v is not None)
        parts = [
            f"part_family: {self.part_family}",
            f"material: {self.material}" if self.material else "",
            f"summary: {self.summary}" if self.summary else "",
            f"dimensions: {dims}" if dims else "",
            f"process: {self.process}" if self.process else "",
            f"notes: {self.notes}" if self.notes else "",
        ]
        return "\n".join(p for p in parts if p)

    def to_row(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "part_family": self.part_family,
            "material": self.material,
            "summary": self.summary,
            "dimensions": json.dumps(self.dimensions, ensure_ascii=False),
            "process": self.process,
            "quantity": self.quantity,
            "quote_currency": self.quote_currency,
            "quote_total": self.quote_total,
            "quote_unit": self.quote_unit,
            "customer": self.customer,
            "notes": self.notes,
        }

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "FactoryJob":
        d = dict(row)
        try:
            dims = json.loads(d.get("dimensions") or "{}")
        except Exception:  # noqa: BLE001
            dims = {}
        return cls(
            job_id=d["job_id"], part_family=d.get("part_family") or "unknown",
            material=d.get("material") or "", summary=d.get("summary") or "",
            dimensions=dims, process=d.get("process") or "",
            quantity=d.get("quantity"), quote_currency=d.get("quote_currency") or "JPY",
            quote_total=d.get("quote_total"), quote_unit=d.get("quote_unit"),
            customer=d.get("customer") or "", notes=d.get("notes") or "",
        )


@dataclass
class JobHit:
    job: FactoryJob
    score: float


# ── the namespaced store (one SQLite per tenant×product, gbrain-style) ────────
class FactoryRagStore:
    """Vectors live in SQLite alongside the job metadata. Cosine over an in-memory
    matrix — exact recall at factory scale (hundreds/thousands of past jobs), no ANN
    to tune (the same rationale as the SQLite-brute-force GBrain dense lane)."""

    def __init__(self, tenant_id: str, product: str = "factory", base_dir: str | None = None):
        self.tenant_id = tenant_id
        self.product = product
        root = Path(base_dir or _DATA_DIR) / "rag" / product / tenant_id
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / "factory_rag.db"
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY, part_family TEXT, material TEXT, summary TEXT,
                dimensions TEXT, process TEXT, quantity INTEGER, quote_currency TEXT,
                quote_total REAL, quote_unit REAL, customer TEXT, notes TEXT,
                dim INTEGER, embedding BLOB
            )"""
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def index_job(self, job: FactoryJob) -> None:
        """Embed FIRST; only a fully-embedded job touches the store (no half-index)."""
        vec = _embed([job.searchable_text()])[0].astype(np.float32)
        row = job.to_row()
        self.conn.execute(
            """INSERT INTO jobs (job_id, part_family, material, summary, dimensions,
                 process, quantity, quote_currency, quote_total, quote_unit, customer,
                 notes, dim, embedding)
               VALUES (:job_id,:part_family,:material,:summary,:dimensions,:process,
                 :quantity,:quote_currency,:quote_total,:quote_unit,:customer,:notes,
                 :dim,:embedding)
               ON CONFLICT(job_id) DO UPDATE SET
                 part_family=excluded.part_family, material=excluded.material,
                 summary=excluded.summary, dimensions=excluded.dimensions,
                 process=excluded.process, quantity=excluded.quantity,
                 quote_currency=excluded.quote_currency, quote_total=excluded.quote_total,
                 quote_unit=excluded.quote_unit, customer=excluded.customer,
                 notes=excluded.notes, dim=excluded.dim, embedding=excluded.embedding""",
            {**row, "dim": int(vec.shape[0]), "embedding": vec.tobytes()},
        )
        self.conn.commit()

    def count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])

    def _load_matrix(self) -> tuple[list[sqlite3.Row], np.ndarray]:
        rows = self.conn.execute("SELECT * FROM jobs").fetchall()
        if not rows:
            return [], np.zeros((0, 0), dtype=np.float32)
        mat = np.vstack([
            np.frombuffer(r["embedding"], dtype=np.float32) for r in rows
        ])
        return rows, mat

    def retrieve(self, query: str, top_k: int = DEFAULT_TOP_K) -> list[JobHit]:
        """Cosine similarity over the indexed jobs. Vectors are pre-normalized, so a
        dot product IS cosine. Returns best-first with scores in [-1, 1]."""
        rows, mat = self._load_matrix()
        if not rows:
            return []
        qvec = _embed([query])[0]
        sims = mat @ qvec  # both L2-normalized → cosine
        order = np.argsort(-sims)[:top_k]
        return [JobHit(job=FactoryJob.from_row(rows[i]), score=float(sims[i])) for i in order]


# ── the two public products of retrieval ─────────────────────────────────────
def build_gbrain_context(
    query: str,
    *,
    tenant_id: str,
    product: str = "factory",
    top_k: int = DEFAULT_TOP_K,
    base_dir: str | None = None,
    min_score: float = 0.0,
) -> str:
    """Retrieve similar past jobs and format them as the EUD's ``gbrain_context``.

    REFERENCE ONLY — the block is explicitly labelled untrusted so the model never
    treats a past job's numbers as measurements from THIS drawing. Returns "" when
    nothing similar exists or the embed backend is down (honest degrade → no context).
    """
    try:
        store = FactoryRagStore(tenant_id, product, base_dir=base_dir)
    except Exception:  # noqa: BLE001
        return ""
    try:
        hits = store.retrieve(query, top_k=top_k)
    except EmbedUnavailable:
        return ""
    finally:
        store.close()

    hits = [h for h in hits if h.score >= min_score]
    if not hits:
        return ""

    lines = [
        "Similar PAST jobs we have manufactured (REFERENCE ONLY — do NOT use these "
        "numbers as measurements for the current drawing; they only hint at the part "
        "family, typical process, and prior pricing):",
    ]
    for h in hits:
        j = h.job
        dims = ", ".join(f"{k}={v}" for k, v in j.dimensions.items() if v is not None)
        price = (f"{j.quote_currency} {j.quote_total:,.0f}"
                 f"{f' ({j.quote_currency} {j.quote_unit:,.0f}/pc)' if j.quote_unit else ''}"
                 if j.quote_total is not None else "n/a")
        lines.append(
            f"- [{h.score:.2f}] {j.job_id}: {j.part_family}"
            f"{f', {j.material}' if j.material else ''}"
            f"{f' — {dims}' if dims else ''}"
            f"{f'; process: {j.process}' if j.process else ''}"
            f"; prior quote: {price}"
        )
    text = "\n".join(lines)
    return text[:CONTEXT_MAX_CHARS]


@dataclass
class DraftEstimate:
    currency: str
    unit_price: float | None
    total: float | None
    basis: list[str]           # job_ids the estimate leaned on
    confidence: float          # top similarity score
    rationale: str


def draft_estimate(
    query: str,
    *,
    tenant_id: str,
    product: str = "factory",
    quantity: int = 1,
    top_k: int = DEFAULT_TOP_K,
    base_dir: str | None = None,
) -> DraftEstimate | None:
    """UC②: a similar-past-job draft estimate. Similarity-weighted mean of the nearest
    past jobs' per-piece prices. A SUGGESTION for the operator, never an auto-quote —
    the moat still requires human approve-then-send."""
    try:
        store = FactoryRagStore(tenant_id, product, base_dir=base_dir)
    except Exception:  # noqa: BLE001
        return None
    try:
        hits = store.retrieve(query, top_k=top_k)
    except EmbedUnavailable:
        return None
    finally:
        store.close()

    priced = [h for h in hits if h.job.quote_unit is not None or h.job.quote_total is not None]
    if not priced:
        return None
    weights, units, basis = [], [], []
    for h in priced:
        unit = h.job.quote_unit
        if unit is None and h.job.quote_total is not None and h.job.quantity:
            unit = h.job.quote_total / max(1, h.job.quantity)
        if unit is None:
            continue
        w = max(0.0, h.score)
        weights.append(w)
        units.append(unit)
        basis.append(h.job.job_id)
    if not units or sum(weights) == 0:
        return None
    est_unit = float(np.average(units, weights=weights))
    cur = priced[0].job.quote_currency
    return DraftEstimate(
        currency=cur, unit_price=round(est_unit, 2), total=round(est_unit * quantity, 2),
        basis=basis, confidence=float(priced[0].score),
        rationale=(f"similarity-weighted mean of {len(units)} past job(s); "
                   f"nearest match {basis[0]} @ {priced[0].score:.2f}"),
    )


def factory_rag_enabled() -> bool:
    """Gate: ground the EUD with retrieved past-job context."""
    return os.environ.get("FACTORY_RAG", "0") == "1"


# ── CLI: index seed jobs / query ─────────────────────────────────────────────
if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Factory RAG — index past jobs / query similar.")
    ap.add_argument("cmd", choices=["index", "query", "estimate", "count"])
    ap.add_argument("--tenant", default="eval")
    ap.add_argument("--product", default="factory")
    ap.add_argument("--jobs", help="index: path to a JSON array of past jobs")
    ap.add_argument("--q", help="query/estimate: the query text (e.g. OCR of the new drawing)")
    ap.add_argument("--qty", type=int, default=1)
    ap.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    args = ap.parse_args()

    if args.cmd == "index":
        data = json.loads(Path(args.jobs).read_text(encoding="utf-8"))
        store = FactoryRagStore(args.tenant, args.product)
        for j in data:
            store.index_job(FactoryJob(**j))
        print(f"indexed {len(data)} jobs; store now holds {store.count()}")
        store.close()
    elif args.cmd == "count":
        store = FactoryRagStore(args.tenant, args.product)
        print(store.count())
        store.close()
    elif args.cmd == "query":
        store = FactoryRagStore(args.tenant, args.product)
        for h in store.retrieve(args.q, top_k=args.top_k):
            print(f"[{h.score:.3f}] {h.job.job_id} — {h.job.part_family} "
                  f"{h.job.material} {h.job.dimensions} quote={h.job.quote_total}")
        store.close()
        print("\n--- gbrain_context ---")
        print(build_gbrain_context(args.q, tenant_id=args.tenant, product=args.product, top_k=args.top_k))
    elif args.cmd == "estimate":
        est = draft_estimate(args.q, tenant_id=args.tenant, product=args.product,
                             quantity=args.qty, top_k=args.top_k)
        print(est)
