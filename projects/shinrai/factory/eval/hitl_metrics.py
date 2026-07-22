#!/usr/bin/env python3
"""HITL benchmark metrics — score extraction quality as OPERATOR EFFORT, not ready-rate.

The product is an AI-assisted digitization workflow: the model extracts an
engineering representation, a human reviews/corrects it, CAD is generated from the
validated result. The unit of merit is therefore "how much correction work remains",
measured three ways:

  golden mode   (--pred-dir + --golden-dir)   P/R/F1 per feature class, hole position
                                              error, edit counts (add/delete/correct),
                                              auto-accept rate, modeled review time vs
                                              manual digitization time.
  workdir mode  (--work-dir)                  label-free completeness/effort proxies on
                                              a run_ai_test_eval work dir (customer
                                              corpus has no golden yet — K-003).
  compare mode  (--compare a.json b.json)     side-by-side markdown for two result
                                              files produced by the modes above.

Time constants are explicit estimates (seconds an operator needs per action in the
review UI) — tune with --cost-* once real operator telemetry exists; every report
states them. They change absolute time-saved numbers, never model ranking.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any

REL_TOL = 0.02          # numeric equality, same philosophy as bench_metrics
DIAM_TOL = 0.05         # hole diameter match window (5 %)
POS_GATE_FRAC = 0.25    # pairing gate: center dist <= 25 % of plate diagonal
POS_OK_MM = 2.0         # position correct if within max(2 mm, 2 % of diagonal)

COSTS = {  # seconds per operator action in the review UI
    "add_hole": 30.0, "del_hole": 5.0, "fix_hole": 10.0,
    "add_dim": 10.0, "del_dim": 3.0, "fix_dim": 5.0,
    "add_outline": 45.0, "fix_outline": 15.0,
    "add_extrude": 8.0, "fix_extrude": 5.0,
    "add_field": 7.0, "fix_field": 5.0,
    "review_base": 30.0,   # open + inspect a drawing with a populated extraction
    "manual_base": 60.0,   # open + inspect starting from a blank form
}


def _num_eq(a: float, b: float, tol: float = REL_TOL) -> bool:
    return abs(a - b) <= tol * max(abs(a), abs(b), 1.0)


def _dedup(values: list[float]) -> list[float]:
    out: list[float] = []
    for v in sorted(values):
        if not out or not _num_eq(out[-1], v):
            out.append(v)
    return out


def _greedy_match(golden: list[float], pred: list[float]) -> tuple[int, int, int]:
    """(tp, fp, fn) matching numeric bags within REL_TOL."""
    pred_left = list(pred)
    tp = 0
    for g in golden:
        for i, p in enumerate(pred_left):
            if _num_eq(g, p):
                pred_left.pop(i)
                tp += 1
                break
    return tp, len(pred_left), len(golden) - tp


def _all_numbers(ir: dict) -> list[float]:
    """Every distinct physical number the IR asserts (mirrors bench_metrics)."""
    vals: list[float] = []
    for d in ir.get("dimensions") or []:
        v = d.get("value")
        if isinstance(v, (int, float)) and v > 0:
            vals.append(float(v))
    for e in ir.get("entities") or []:
        for k in ("width", "height", "diameter", "radius"):
            v = e.get(k)
            if isinstance(v, (int, float)) and v > 0:
                vals.append(float(v))
    for f in ir.get("features") or []:
        for k in ("diameter", "radius", "depth"):
            v = f.get(k)
            if isinstance(v, (int, float)) and v > 0:
                vals.append(float(v))
    for op in ir.get("ops") or []:
        v = op.get("height")
        if isinstance(v, (int, float)) and v > 0:
            vals.append(float(v))
    return _dedup(vals)


def _holes(ir: dict) -> list[dict]:
    return [
        f for f in (ir.get("features") or [])
        if isinstance(f, dict) and str(f.get("kind", "")).lower() == "hole"
        and isinstance(f.get("diameter"), (int, float)) and f["diameter"] > 0
    ]


def _plate_diag(ir: dict) -> float:
    for e in ir.get("entities") or []:
        w, h = e.get("width"), e.get("height")
        if isinstance(w, (int, float)) and isinstance(h, (int, float)) and w > 0 and h > 0:
            return math.hypot(w, h)
        d = e.get("diameter")
        if isinstance(d, (int, float)) and d > 0:
            return float(d)
    return 100.0


def _match_holes(golden: dict, pred: dict) -> dict:
    """Greedy nearest-center pairing gated on distance; falls back to diameter-only
    when either side lacks centers. Returns counts + position stats."""
    gh, ph = _holes(golden), _holes(pred)
    diag = _plate_diag(golden)
    gate = POS_GATE_FRAC * diag
    pos_ok_tol = max(POS_OK_MM, 0.02 * diag)

    have_centers = all(isinstance(h.get("center"), list) and len(h["center"]) == 2 for h in gh + ph)
    pairs: list[tuple[dict, dict, float]] = []
    p_left = list(ph)
    if have_centers and gh and ph:
        cands = sorted(
            ((math.dist(g["center"], p["center"]), gi, p)
             for gi, g in enumerate(gh) for p in p_left),
            key=lambda t: t[0],
        )
        used_g: set[int] = set()
        for dist, gi, p in cands:
            if dist > gate or gi in used_g or p not in p_left:
                continue
            used_g.add(gi)
            p_left.remove(p)
            pairs.append((gh[gi], p, dist))
    else:
        for g in gh:
            for p in list(p_left):
                if _num_eq(float(g["diameter"]), float(p["diameter"]), DIAM_TOL):
                    p_left.remove(p)
                    pairs.append((g, p, float("nan")))
                    break

    exact = wrong = 0
    pos_errs: list[float] = []
    for g, p, dist in pairs:
        diam_ok = _num_eq(float(g["diameter"]), float(p["diameter"]), DIAM_TOL)
        pos_ok = (not math.isnan(dist)) and dist <= pos_ok_tol if have_centers else True
        if not math.isnan(dist):
            pos_errs.append(dist)
        if diam_ok and pos_ok:
            exact += 1
        else:
            wrong += 1
    return {
        "golden": len(gh), "pred": len(ph),
        "tp": len(pairs), "fp": len(p_left), "fn": len(gh) - len(pairs),
        "exact": exact, "wrong_value": wrong,
        "pos_mae_mm": round(statistics.fmean(pos_errs), 2) if pos_errs else None,
        "scored_position": have_centers,
    }


def _prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else (0.0 if fn else 1.0)
    r = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return {"tp": tp, "fp": fp, "fn": fn,
            "precision": round(p, 3), "recall": round(r, 3), "f1": round(f1, 3)}


def score_golden_sample(golden: dict, pred_row: dict, costs: dict) -> dict:
    pred = pred_row.get("ir") or {}
    out: dict[str, Any] = {
        "stem": pred_row.get("stem"),
        "model_ok": bool(pred_row.get("ok")),  # ok AND no clarify — the zero-question case
        "ir_present": bool(pred_row.get("ir")),
    }

    gk = sorted(str(e.get("kind", "")).lower() for e in golden.get("entities") or [])
    pk = sorted(str(e.get("kind", "")).lower() for e in pred.get("entities") or [])
    ek_tp, ek_fp, ek_fn = _multiset_match(gk, pk)
    out["entity_kinds"] = _prf(ek_tp, ek_fp, ek_fn)

    holes = _match_holes(golden, pred)
    out["holes"] = {**_prf(holes["tp"], holes["fp"], holes["fn"]), **{
        k: holes[k] for k in ("exact", "wrong_value", "pos_mae_mm", "scored_position")}}

    d_tp, d_fp, d_fn = _greedy_match(_all_numbers(golden), _all_numbers(pred))
    out["dims"] = _prf(d_tp, d_fp, d_fn)

    g_ext = next((op.get("height") for op in golden.get("ops") or []
                  if op.get("kind") == "extrude" and op.get("height")), None)
    p_ext = next((op.get("height") for op in pred.get("ops") or []
                  if op.get("kind") == "extrude" and op.get("height")), None)
    out["extrude"] = {
        "golden": g_ext, "pred": p_ext,
        "ok": bool(g_ext and p_ext and _num_eq(float(g_ext), float(p_ext))),
    }

    g_mat = ((golden.get("eng") or {}).get("material") or "").strip().lower()
    p_mat = str(((pred.get("metadata") or {}).get("material") or "")).strip().lower()
    out["material"] = {"golden": g_mat or None,
                       "ok": bool(g_mat) and g_mat in p_mat} if g_mat else {"golden": None, "ok": None}

    # --- edit model -------------------------------------------------------
    outline_missing = ek_fn > 0
    edits = {
        "adds": holes["fn"] + d_fn + (1 if outline_missing else 0)
                + (1 if g_ext and not p_ext else 0)
                + (1 if g_mat and not p_mat else 0),
        "deletes": holes["fp"] + d_fp + ek_fp,
        "corrections": holes["wrong_value"]
                + (1 if (g_ext and p_ext and not out["extrude"]["ok"]) else 0)
                + (1 if (g_mat and p_mat and not out["material"]["ok"]) else 0),
    }
    edits["total"] = sum(edits.values())
    out["edits"] = edits

    t_hitl = (costs["review_base"]
              + holes["fn"] * costs["add_hole"] + holes["fp"] * costs["del_hole"]
              + holes["wrong_value"] * costs["fix_hole"]
              + d_fn * costs["add_dim"] + d_fp * costs["del_dim"]
              + (costs["add_outline"] if outline_missing else 0)
              + (costs["add_extrude"] if g_ext and not p_ext else 0)
              + (costs["fix_extrude"] if g_ext and p_ext and not out["extrude"]["ok"] else 0)
              + (costs["add_field"] if g_mat and not p_mat else 0)
              + (costs["fix_field"] if g_mat and p_mat and not out["material"]["ok"] else 0))
    t_manual = (costs["manual_base"]
                + len(_holes(golden)) * costs["add_hole"]
                + len(_all_numbers(golden)) * costs["add_dim"]
                + costs["add_outline"]
                + (costs["add_extrude"] if g_ext else 0)
                + (costs["add_field"] if g_mat else 0))
    out["time"] = {
        "hitl_s": round(t_hitl, 1), "manual_s": round(t_manual, 1),
        "saved_pct": round(max(0.0, 1 - t_hitl / t_manual) * 100, 1) if t_manual else None,
    }

    n_pred_items = holes["pred"] + len(_all_numbers(pred)) + len(pk)
    n_exact = holes["exact"] + d_tp + ek_tp
    out["auto_accept_pct"] = round(100 * n_exact / n_pred_items, 1) if n_pred_items else None
    out["zero_edit"] = edits["total"] == 0
    return out


def _multiset_match(golden: list[str], pred: list[str]) -> tuple[int, int, int]:
    from collections import Counter
    g, p = Counter(golden), Counter(pred)
    tp = sum((g & p).values())
    return tp, sum((p - g).values()), sum((g - p).values())


def run_golden(pred_dir: Path, golden_dir: Path, costs: dict) -> dict:
    rows = []
    for pred_file in sorted(pred_dir.glob("*.pred.json")):
        stem = pred_file.name[: -len(".pred.json")]
        golden_file = golden_dir / f"{stem}.json"
        if not golden_file.exists():
            continue
        golden = json.loads(golden_file.read_text(encoding="utf-8"))
        label_meta = golden.get("_labeling")
        if label_meta is not None and label_meta.get("status") != "verified":
            continue  # unverified stub (R-2 labeling kit) — never score against it
        pred_row = json.loads(pred_file.read_text(encoding="utf-8"))
        rows.append(score_golden_sample(golden, pred_row, costs))
    if not rows:
        raise SystemExit(f"no scoreable pairs between {pred_dir} and {golden_dir}")

    def pool(key: str) -> dict:
        return _prf(sum(r[key]["tp"] for r in rows),
                    sum(r[key]["fp"] for r in rows),
                    sum(r[key]["fn"] for r in rows))

    agg = {
        "n": len(rows),
        "model_ok_rate": round(sum(r["model_ok"] for r in rows) / len(rows), 3),
        "ir_rate": round(sum(r["ir_present"] for r in rows) / len(rows), 3),
        "entity_kinds": pool("entity_kinds"),
        "holes": pool("holes"),
        "dims": pool("dims"),
        "extrude_acc": round(
            sum(1 for r in rows if r["extrude"]["ok"]) /
            max(1, sum(1 for r in rows if r["extrude"]["golden"])), 3),
        "material_acc": (lambda a: round(sum(a) / len(a), 3) if a else None)(
            [1 if r["material"]["ok"] else 0 for r in rows if r["material"]["ok"] is not None]),
        "hole_pos_mae_mm": (lambda v: round(statistics.fmean(v), 2) if v else None)(
            [r["holes"]["pos_mae_mm"] for r in rows if r["holes"]["pos_mae_mm"] is not None]),
        "edits_per_drawing_mean": round(statistics.fmean([r["edits"]["total"] for r in rows]), 2),
        "edits_per_drawing_median": statistics.median([r["edits"]["total"] for r in rows]),
        "zero_edit_pct": round(100 * sum(r["zero_edit"] for r in rows) / len(rows), 1),
        "auto_accept_pct_mean": (lambda v: round(statistics.fmean(v), 1) if v else None)(
            [r["auto_accept_pct"] for r in rows if r["auto_accept_pct"] is not None]),
        "time_saved_pct_mean": round(
            statistics.fmean([r["time"]["saved_pct"] for r in rows if r["time"]["saved_pct"] is not None]), 1),
        "costs": costs,
    }
    macro = [agg[k]["f1"] for k in ("entity_kinds", "holes", "dims")]
    agg["macro_f1"] = round(sum(macro) / len(macro), 3)
    return {"mode": "golden", "aggregate": agg, "samples": rows}


def run_workdir(work_dir: Path) -> dict:
    """Label-free completeness/effort proxies over a run_ai_test_eval work dir."""
    report = None
    for cand in sorted(work_dir.glob("ai_test_report*.json")):
        report = json.loads(cand.read_text(encoding="utf-8"))
        break
    by_id: dict[str, dict] = {}
    if report:
        for r in report.get("results", report if isinstance(report, list) else []):
            if isinstance(r, dict) and r.get("id"):
                by_id[r["id"]] = r

    rows = []
    for ir_file in sorted(work_dir.glob("*/ir.json")):
        sid = ir_file.parent.name
        ir = json.loads(ir_file.read_text(encoding="utf-8"))
        meta = ir.get("metadata") or {}
        rep = by_id.get(sid, {})
        clarifies = ir.get("clarify") or []
        entities = ir.get("entities") or []
        holes = _holes(ir)
        ocr_chars = len(str(meta.get("ocr_text") or ""))
        missing_fields = sum(1 for k in ("material", "sheet_thickness_mm", "part_name")
                             if not meta.get(k))
        rows.append({
            "id": sid,
            "tier": rep.get("tier"),
            "status": rep.get("status"),
            "entities": len(entities),
            "holes": len(holes),
            "dims": len(ir.get("dimensions") or []),
            "has_geometry": bool(entities),
            "ocr_chars": ocr_chars,
            "ocr_empty": ocr_chars == 0,
            "field_missing": missing_fields,
            "clarify_count": len(clarifies),
            "clarify_codes": sorted({str(c.get("code", c) if isinstance(c, dict) else c)
                                     for c in clarifies}),
            "edit_floor_proxy": len(clarifies) + missing_fields + (0 if entities else 1),
            "elapsed_s": rep.get("elapsed_s"),
        })
    if not rows:
        raise SystemExit(f"no */ir.json under {work_dir}")

    n = len(rows)
    from collections import Counter
    code_hist = Counter(c for r in rows for c in r["clarify_codes"])
    agg = {
        "n": n,
        "geometry_yield_pct": round(100 * sum(r["has_geometry"] for r in rows) / n, 1),
        "multi_entity_pct": round(100 * sum(r["entities"] > 1 for r in rows) / n, 1),
        "empty_ocr_pct": round(100 * sum(r["ocr_empty"] for r in rows) / n, 1),
        "ocr_chars_median": statistics.median([r["ocr_chars"] for r in rows]),
        "field_fill_pct": round(100 * (1 - sum(r["field_missing"] for r in rows) / (3 * n)), 1),
        "holes_total": sum(r["holes"] for r in rows),
        "dims_total": sum(r["dims"] for r in rows),
        "edit_floor_mean": round(statistics.fmean([r["edit_floor_proxy"] for r in rows]), 2),
        "clarify_per_drawing_mean": round(statistics.fmean([r["clarify_count"] for r in rows]), 2),
        "elapsed_s_mean": (lambda v: round(statistics.fmean(v), 1) if v else None)(
            [r["elapsed_s"] for r in rows if isinstance(r.get("elapsed_s"), (int, float))]),
        "clarify_code_histogram": dict(code_hist.most_common()),
    }
    return {"mode": "workdir", "work_dir": str(work_dir), "aggregate": agg, "samples": rows}


def _fmt(v: Any) -> str:
    return "—" if v is None else str(v)


def render_compare(a: dict, b: dict, name_a: str, name_b: str) -> str:
    lines = [f"| metric | {name_a} | {name_b} |", "|---|---|---|"]
    aa, ba = a["aggregate"], b["aggregate"]
    if a["mode"] == "golden":
        for key in ("macro_f1", "model_ok_rate", "extrude_acc", "material_acc",
                    "hole_pos_mae_mm", "edits_per_drawing_mean", "edits_per_drawing_median",
                    "zero_edit_pct", "auto_accept_pct_mean", "time_saved_pct_mean"):
            lines.append(f"| {key} | {_fmt(aa.get(key))} | {_fmt(ba.get(key))} |")
        for cls in ("entity_kinds", "holes", "dims"):
            for m in ("precision", "recall", "f1"):
                lines.append(f"| {cls}.{m} | {aa[cls][m]} | {ba[cls][m]} |")
    else:
        keys = sorted((set(aa) | set(ba)) - {"clarify_code_histogram"})
        for key in keys:
            if key == "clarify_code_histogram":
                continue
            lines.append(f"| {key} | {_fmt(aa.get(key))} | {_fmt(ba.get(key))} |")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred-dir", type=Path)
    ap.add_argument("--golden-dir", type=Path)
    ap.add_argument("--work-dir", type=Path)
    ap.add_argument("--compare", nargs=2, type=Path, metavar=("A_JSON", "B_JSON"))
    ap.add_argument("--names", nargs=2, default=["A", "B"])
    ap.add_argument("--out", type=Path, help="write result JSON here")
    for k, v in COSTS.items():
        ap.add_argument(f"--cost-{k.replace('_', '-')}", type=float, default=v)
    args = ap.parse_args()
    costs = {k: getattr(args, f"cost_{k}") for k in COSTS}

    if args.compare:
        a = json.loads(args.compare[0].read_text(encoding="utf-8"))
        b = json.loads(args.compare[1].read_text(encoding="utf-8"))
        print(render_compare(a, b, *args.names))
        return 0
    if args.pred_dir and args.golden_dir:
        result = run_golden(args.pred_dir, args.golden_dir, costs)
    elif args.work_dir:
        result = run_workdir(args.work_dir)
    else:
        ap.error("need --pred-dir+--golden-dir, --work-dir, or --compare")
        return 2

    out = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(out, encoding="utf-8")
        print(f"wrote {args.out}")
    print(json.dumps(result["aggregate"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
