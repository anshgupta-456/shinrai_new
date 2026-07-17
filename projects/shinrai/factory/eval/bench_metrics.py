"""Benchmark metrics — per-feature precision/recall/F1 (Phase 7) + pipeline outcomes
(Phase 2). Model-agnostic: consumes golden + predicted SketchIR dicts (and, for the
engineering layer, an EUD), returns TP/FP/FN counts you aggregate across a corpus.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Any


def _num_eq(a: Any, b: Any, tol: float) -> bool:
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return False
    return abs(a - b) / max(abs(a), abs(b), 1.0) <= tol


@dataclass
class Counts:
    """TP/FP/FN for one feature over one drawing (or accumulated over a corpus)."""
    tp: int = 0
    fp: int = 0
    fn: int = 0

    def __iadd__(self, o: "Counts") -> "Counts":
        self.tp += o.tp; self.fp += o.fp; self.fn += o.fn
        return self

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if (self.tp + self.fp) else (1.0 if not self.fn else 0.0)

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if (self.tp + self.fn) else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0


def _match_values(golden: list[float], pred: list[float], tol: float) -> Counts:
    """Greedy match of two number lists → TP (matched) / FP (extra pred) / FN (missed)."""
    remaining = list(pred)
    tp = 0
    for g in golden:
        for i, p in enumerate(remaining):
            if _num_eq(g, p, tol):
                tp += 1
                remaining.pop(i)
                break
    return Counts(tp=tp, fp=len(remaining), fn=len(golden) - tp)


def _hole_diams(ir: dict) -> list[float]:
    out = []
    for f in ir.get("features") or []:
        if isinstance(f, dict) and (f.get("kind") or "").lower() == "hole":
            try:
                out.append(float(f.get("diameter") or 0))
            except (TypeError, ValueError):
                pass
    return [d for d in out if d > 0]


def _iter_numbers(ir: dict) -> "list[float]":
    """Every number the IR asserts, from EVERY field a number can live in.

    A number is the same physical fact whether it is recorded in ``dimensions[]``,
    on an entity, on a feature, or as an ``ops[].height``. This must therefore
    read all of them — reading only some fields makes the score depend on which
    field a producer happened to choose, not on whether the number was right.
    """
    vals: list[float] = []

    def _add(v: Any) -> None:
        try:
            vals.append(float(v))
        except (TypeError, ValueError):
            pass

    for d in ir.get("dimensions") or []:
        if isinstance(d, dict):
            _add(d.get("value"))
    for e in ir.get("entities") or []:
        if isinstance(e, dict):
            for k in ("width", "height", "diameter", "radius"):
                if e.get(k) is not None:
                    _add(e[k])
    for f in ir.get("features") or []:
        if isinstance(f, dict):
            for k in ("diameter", "radius", "depth"):
                if f.get(k) is not None:
                    _add(f[k])
    # ops[].height is the extrude thickness -- a number the drawing LABELS ("t=15")
    # and which was previously invisible here. See _all_numbers for why that matters.
    for o in ir.get("ops") or []:
        if isinstance(o, dict) and o.get("height") is not None:
            _add(o["height"])
    return [v for v in vals if v > 0]


def _all_numbers(ir: dict, tol: float = 0.02) -> list[float]:
    """The DISTINCT numbers the IR asserts — deduped within the given tolerance.

    Two fixes in one, both measured on a real 72-drawing run (fp 86 -> 31,
    P 0.74 -> 0.86, F1 0.78 -> 0.84, facet dims 40.3% -> 48.6%):

    1. ``ops[].height`` is now read (via ``_iter_numbers``). Every synthetic
       drawing paints a ``t=15`` thickness label, but the golden records that
       value ONLY in ``ops[].height`` while the pipeline also records it in
       ``dimensions[]``. Reading only ``dimensions[]`` meant a CORRECTLY-read
       thickness had no golden counterpart and scored as a FALSE POSITIVE, while
       missing it entirely cost nothing -- the metric rewarded not reading it.

    2. The result is deduped. The same physical number is legitimately recorded
       in several fields (a disk's Ø20 appears in ``dimensions[]`` AND on the
       entity; a thickness in ``dimensions[]`` AND ``ops[]``), and golden and
       prediction do not use the same conventions. Matching raw multisets made
       the score depend on how many places each side happened to write a number.
       Adding ops[] WITHOUT dedupe measured *worse* than the original (fp 86 ->
       101): it gave the prediction two copies against the golden's one.

    Multiplicity is deliberately not preserved: this facet answers "did we read
    the numbers on the drawing". How MANY holes there are is scored separately
    and precisely by the ``holes`` and ``hole_count`` facets, and entity counts
    by ``entity_count``. Two distinct Ø6 holes contributing a single 6 here is
    correct for this question -- and is why dedupe costs no real signal.
    """
    distinct: list[float] = []
    for v in _iter_numbers(ir):
        if not any(_num_eq(v, seen, tol) for seen in distinct):
            distinct.append(v)
    return distinct


def score_geometry(golden: dict, pred: dict, tol: float = 0.02) -> dict[str, Counts]:
    """Per-feature TP/FP/FN for the geometry layer of one drawing."""
    out: dict[str, Counts] = {}

    gk = Counter((e.get("kind") or "").lower() for e in golden.get("entities") or [])
    pk = Counter((e.get("kind") or "").lower() for e in pred.get("entities") or [])
    tp = sum(min(gk[k], pk[k]) for k in gk | pk)
    out["entity_kinds"] = Counts(tp=tp, fp=sum(pk.values()) - tp, fn=sum(gk.values()) - tp)

    out["holes"] = _match_values(_hole_diams(golden), _hole_diams(pred), tol)
    out["dims"] = _match_values(_all_numbers(golden, tol), _all_numbers(pred, tol), tol)

    # extrude height (primary op) — binary presence+value
    def eh(ir):
        for o in ir.get("ops") or []:
            if (o.get("kind") or "").lower() == "extrude" and o.get("height"):
                return float(o["height"])
        return None
    g_h, p_h = eh(golden), eh(pred)
    if g_h is not None:
        ok = p_h is not None and _num_eq(g_h, p_h, tol)
        out["extrude"] = Counts(tp=1 if ok else 0, fp=1 if (p_h is not None and not ok) else 0,
                                fn=0 if ok else 1)
    return out


def score_engineering(eng_gt: dict, eud) -> dict[str, Counts]:
    """Per-feature TP/FP/FN for the engineering layer (needs the EUD)."""
    import re
    out: dict[str, Counts] = {}

    def norm(s):
        return re.sub(r"\s+", "", (s or "")).lower()

    # material
    gm = norm(eng_gt.get("material"))
    pm = norm(eud.material) or norm(eud.title_block.material if eud.title_block else "")
    if gm:
        out["material"] = Counts(tp=1 if gm in pm or pm in gm and pm else 0, fp=0,
                                 fn=0 if (pm and (gm in pm or pm in gm)) else 1)
    # tolerance
    gt_tol = str(eng_gt.get("tolerance") or "")
    ann = " ".join(a.raw for a in eud.annotations if (a.kind or "").lower() == "tolerance")
    if gt_tol:
        hit = gt_tol.replace("0.", ".") in ann.replace("0.", ".") or gt_tol in ann
        out["tolerance"] = Counts(tp=1 if hit else 0, fp=0, fn=0 if hit else 1)
    # intent (handwritten operation)
    gop = (eng_gt.get("handwritten") or {}).get("operation")
    if gop:
        hit = any((n.operation or "").lower() == gop for n in eud.handwritten_notes)
        out["intent"] = Counts(tp=1 if hit else 0, fp=0, fn=0 if hit else 1)
    return out


# ── Phase 2: pipeline outcomes ────────────────────────────────────────────────
@dataclass
class Outcome:
    label: str                      # ready | clarify | verify_fail | wrong_cad
    pipeline_a: bool = False        # did Pipeline A handle it (no VLM)?
    clarify_codes: list[str] = field(default_factory=list)


def _geometry_correct(golden: dict, pred: dict, tol: float) -> bool:
    """Coarse: right entity kinds + right hole count + all golden numbers present."""
    gk = Counter((e.get("kind") or "").lower() for e in golden.get("entities") or [])
    pk = Counter((e.get("kind") or "").lower() for e in pred.get("entities") or [])
    if gk != pk:
        return False
    if len(_hole_diams(golden)) != len(_hole_diams(pred)):
        return False
    return _match_values(_all_numbers(golden, tol), _all_numbers(pred, tol), tol).fn == 0


def pipeline_outcome(result, golden: dict, tol: float = 0.02) -> Outcome:
    """Classify one full-pipeline ValidationResult into the official buckets.
    ready (correct) · wrong_cad (emitted ready but geometry wrong) · clarify · verify_fail."""
    ir = result.ir.model_dump() if getattr(result, "ir", None) is not None else {}
    meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
    pa = bool(meta.get("pipeline_a")) or (meta.get("source_stage") == "pipeline_a")
    clarify_codes = [getattr(c, "code", None) or (c.get("code") if isinstance(c, dict) else None)
                     for c in (getattr(result, "clarify", None) or [])]
    clarify_codes = [c for c in clarify_codes if c]

    if getattr(result, "ok", False):
        label = "ready" if _geometry_correct(golden, ir, tol) else "wrong_cad"
    elif clarify_codes:
        label = "clarify"
    else:
        label = "verify_fail"
    return Outcome(label=label, pipeline_a=pa, clarify_codes=clarify_codes)


# ── aggregation ───────────────────────────────────────────────────────────────
def aggregate(per_drawing: list[dict[str, Counts]]) -> dict[str, Counts]:
    agg: dict[str, Counts] = {}
    for d in per_drawing:
        for feat, c in d.items():
            agg.setdefault(feat, Counts())
            agg[feat] += c
    return agg


def report_table(agg: dict[str, Counts]) -> str:
    lines = [f"{'feature':<14} {'P':>6} {'R':>6} {'F1':>6}   (tp/fp/fn)"]
    for feat, c in agg.items():
        lines.append(f"{feat:<14} {c.precision:>6.2f} {c.recall:>6.2f} {c.f1:>6.2f}   "
                     f"({c.tp}/{c.fp}/{c.fn})")
    return "\n".join(lines)
