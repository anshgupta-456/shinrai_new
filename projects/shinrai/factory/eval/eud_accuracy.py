# DEPRECATED: superseded by SHINRAI Benchmark Suite v2
# (projects/shinrai/factory/benchmark/ -- see docs/MIGRATION.md). v2's eud_facets
# metric imports this module's score_one; prefer `ops/ws-factory-bench-v2.sh`.
"""EUD accuracy harness — score the EUD → SketchIR path against the golden corpus.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Two modes:
  * offline  — score already-emitted SketchIR JSON files (``--pred-dir DIR``), one
               ``<stem>.sketchir.json`` per drawing. No GPU/model needed.
  * live     — run the wired EUD front-end (``extract_sketch_ir_via_eud``) over every
               corpus image against the configured VLM, then score. Needs the GPU up.

Scoring is per-facet so we can see WHERE the model is strong/weak, not one opaque
number. Facets (each drawing contributes pass/fail per facet it applies to):

  units · view · entity_kinds · entity_count · hole_count · dims · primary_op

Dimensions/heights compare with a relative tolerance (``--tol``, default 2%). The
aggregate prints per-facet pass-rate + an overall mean, plus a per-drawing table.

Run (offline, from the factory dir):
  uv --project api run python eval/eud_accuracy.py \
     --pred-dir <dir-of-sketchir-json>
Run (live):
  FACTORY_GENIUS_URL=... FACTORY_VISION_BACKEND=gemma FACTORY_VISION_MODEL=gemma3:12b \
  uv --project api run python eval/eud_accuracy.py --live
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
# FACTORY_EVAL_CORPUS overrides the corpus root (for the larger generated set).
CORPUS = Path(os.environ["FACTORY_EVAL_CORPUS"]) if os.environ.get("FACTORY_EVAL_CORPUS") \
    else HERE / "corpus" / "handwritten-sketch"
GOLDEN_DIR = CORPUS / "ir"
IMAGE_DIR = CORPUS / "images"


def _num_eq(a: Any, b: Any, tol: float) -> bool:
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return False
    if a == b:
        return True
    scale = max(abs(a), abs(b), 1.0)
    return abs(a - b) / scale <= tol


def _entity_kinds(ir: dict) -> Counter:
    return Counter((e.get("kind") or "").lower() for e in ir.get("entities") or [])


def _hole_count(ir: dict) -> int:
    return sum(1 for f in ir.get("features") or [] if (f.get("kind") or "").lower() == "hole")


def _golden_dim_values(ir: dict) -> list[float]:
    vals = []
    for d in ir.get("dimensions") or []:
        try:
            vals.append(float(d.get("value")))
        except (TypeError, ValueError):
            pass
    # include entity intrinsic sizes + hole diameters so a pred that carries the
    # number on the entity (not a dimension row) still credits.
    for e in ir.get("entities") or []:
        for k in ("width", "height", "diameter", "radius"):
            if e.get(k) is not None:
                try:
                    vals.append(float(e[k]))
                except (TypeError, ValueError):
                    pass
    for f in ir.get("features") or []:
        if f.get("diameter") is not None:
            try:
                vals.append(float(f["diameter"]))
            except (TypeError, ValueError):
                pass
    return vals


def _pred_all_numbers(ir: dict) -> list[float]:
    return _golden_dim_values(ir)  # same extraction shape works for pred


def _primary_op(ir: dict) -> tuple[str, float | None]:
    for o in ir.get("ops") or []:
        kind = (o.get("kind") or "").lower()
        if kind in ("extrude", "revolve"):
            h = o.get("height")
            try:
                h = float(h) if h is not None else None
            except (TypeError, ValueError):
                h = None
            return kind, h
    return "", None


def score_one(golden: dict, pred: dict, tol: float) -> dict[str, bool | None]:
    """Return {facet: True/False/None}; None = facet not applicable to this drawing."""
    facets: dict[str, bool | None] = {}

    facets["units"] = (golden.get("units") or "mm") == (pred.get("units") or "mm")
    facets["view"] = (golden.get("view") or "").lower() == (pred.get("view") or "").lower() \
        if golden.get("view") else None

    gk, pk = _entity_kinds(golden), _entity_kinds(pred)
    facets["entity_kinds"] = gk == pk if gk else None
    facets["entity_count"] = (sum(gk.values()) == sum(pk.values())) if gk else None

    g_holes = _hole_count(golden)
    facets["hole_count"] = (g_holes == _hole_count(pred)) if (golden.get("features")) else None

    g_vals = _golden_dim_values(golden)
    if g_vals:
        p_vals = _pred_all_numbers(pred)
        remaining = list(p_vals)
        matched = 0
        for gv in g_vals:
            for i, pv in enumerate(remaining):
                if _num_eq(gv, pv, tol):
                    matched += 1
                    remaining.pop(i)
                    break
        facets["dims"] = matched == len(g_vals)
        facets["_dims_detail"] = f"{matched}/{len(g_vals)}"  # type: ignore[assignment]
    else:
        facets["dims"] = None

    g_op, g_h = _primary_op(golden)
    if g_op:
        p_op, p_h = _primary_op(pred)
        ok = (g_op == p_op)
        if ok and g_h is not None:
            ok = p_h is not None and _num_eq(g_h, p_h, tol)
        facets["primary_op"] = ok
    else:
        facets["primary_op"] = None

    return facets


FACET_ORDER = ["units", "view", "entity_kinds", "entity_count", "hole_count", "dims", "primary_op"]


def _sym(v: bool | None) -> str:
    return "·" if v is None else ("✓" if v else "✗")


def report(results: dict[str, dict]) -> None:
    name_w = max((len(n) for n in results), default=8)
    header = f"{'drawing':<{name_w}}  " + "  ".join(f"{f:^11}" for f in FACET_ORDER)
    print(header)
    print("-" * len(header))
    totals = {f: [0, 0] for f in FACET_ORDER}  # [pass, applicable]
    for name, facets in results.items():
        cells = []
        for f in FACET_ORDER:
            v = facets.get(f)
            label = _sym(v)
            if f == "dims" and facets.get("_dims_detail"):
                label = f"{label} {facets['_dims_detail']}"
            cells.append(f"{label:^11}")
            if v is not None:
                totals[f][1] += 1
                totals[f][0] += 1 if v else 0
        print(f"{name:<{name_w}}  " + "  ".join(cells))
    print("-" * len(header))
    rate_cells = []
    overall_pass = overall_app = 0
    for f in FACET_ORDER:
        p, a = totals[f]
        overall_pass += p
        overall_app += a
        rate_cells.append(f"{(p / a * 100):.0f}%".center(11) if a else "—".center(11))
    print(f"{'PASS-RATE':<{name_w}}  " + "  ".join(rate_cells))
    if overall_app:
        print(f"\nOVERALL facet accuracy: {overall_pass}/{overall_app} = "
              f"{overall_pass / overall_app * 100:.1f}%")


def load_golden(stem: str) -> dict:
    return json.loads((GOLDEN_DIR / f"{stem}.json").read_text(encoding="utf-8"))


def run_offline(pred_dir: Path, tol: float) -> dict[str, dict]:
    results = {}
    for gpath in sorted(GOLDEN_DIR.glob("*.json")):
        stem = gpath.stem
        pred_path = pred_dir / f"{stem}.sketchir.json"
        if not pred_path.is_file():
            continue
        pred = json.loads(pred_path.read_text(encoding="utf-8"))
        results[stem] = score_one(load_golden(stem), pred, tol)
    return results


def run_live(tol: float, ocr_url: str | None = None, legacy: bool = False) -> dict[str, dict]:
    import asyncio
    sys.path.insert(0, str(HERE.parent / "vision"))
    from extract_eud import extract_eud, extract_sketch_ir_via_eud  # noqa: E402
    from extract_sketch import extract_sketch_ir  # noqa: E402 — the OLD one-shot path
    from factory_kernel.ir import parse_sketch_ir  # noqa: E402
    from eud_to_sketchir import eud_to_sketchir_dict  # noqa: E402
    if ocr_url:
        from factory_ocr import ingest_sketch, ocr_text_from_ingest  # noqa: E402
        from factory_kernel.merge import merge_sketch_ir  # noqa: E402

    async def one(img: Path) -> dict:
        if legacy:
            # The pre-EUD baseline: image → SketchIR in one shot (image-only).
            res = await extract_sketch_ir(img, backend="gemma")
            return res.ir.model_dump() if res.ir is not None else {}
        if not ocr_url:
            res = await extract_sketch_ir_via_eud(img, ocr_markdown="")
            return res.ir.model_dump() if res.ir is not None else {}
        # With OCR: replicate the pipeline's ingest → EUD → MERGE → parse path so
        # OCR numbers (thickness, hole Ø) are deterministically attached (line 650
        # of factory_pipeline). This is the step the plain wrapper skips.
        ocr_md = ""
        payload = {"chunks": [], "regions": []}
        try:
            payload = await ingest_sketch(
                img, tenant_id="eval", product="factory", ingest_url=ocr_url
            )
            ocr_md = ocr_text_from_ingest(payload)
        except Exception as exc:  # noqa: BLE001
            print(f"    [ocr failed for {img.stem}: {exc}]", file=sys.stderr)
        eud = await extract_eud(img, ocr_markdown=ocr_md)
        ir_dict = eud_to_sketchir_dict(eud)
        try:
            ir_dict = merge_sketch_ir(ir_dict, payload)
        except Exception as exc:  # noqa: BLE001
            print(f"    [merge failed for {img.stem}: {exc}]", file=sys.stderr)
        res = parse_sketch_ir(ir_dict)
        return res.ir.model_dump() if res.ir is not None else {}

    results = {}
    for gpath in sorted(GOLDEN_DIR.glob("*.json")):
        stem = gpath.stem
        img = next((IMAGE_DIR / f"{stem}{ext}" for ext in (".png", ".jpg", ".jpeg")
                    if (IMAGE_DIR / f"{stem}{ext}").is_file()), None)
        if img is None:
            continue
        pred = asyncio.run(one(img))
        results[stem] = score_one(load_golden(stem), pred, tol)
        print(f"  scored {stem}", file=sys.stderr)
    return results


def run_full_pipeline(tol: float, ingest_url: str) -> dict[str, dict]:
    """The FAIR eval: the whole pipeline (OCR → vision → merge → verify) exactly as a
    user experiences it. Old vs new = toggle FACTORY_EUD in the environment;
    FACTORY_PIPELINE_MODE=fugu_legacy keeps it on the vision/EUD lane (not Pipeline A)."""
    import asyncio
    sys.path.insert(0, str(HERE.parent / "vision"))
    from factory_pipeline import run_factory_fugu_pipeline  # noqa: E402

    async def one(img: Path) -> dict:
        res = await run_factory_fugu_pipeline(
            img, tenant_id="eval", product="factory", ingest_url=ingest_url,
        )
        return res.ir.model_dump() if res.ir is not None else {}

    results = {}
    for gpath in sorted(GOLDEN_DIR.glob("*.json")):
        stem = gpath.stem
        img = next((IMAGE_DIR / f"{stem}{ext}" for ext in (".png", ".jpg", ".jpeg")
                    if (IMAGE_DIR / f"{stem}{ext}").is_file()), None)
        if img is None:
            continue
        try:
            pred = asyncio.run(one(img))
        except Exception as exc:  # noqa: BLE001
            print(f"    [pipeline failed for {stem}: {exc}]", file=sys.stderr)
            pred = {}
        results[stem] = score_one(load_golden(stem), pred, tol)
        print(f"  scored {stem}", file=sys.stderr)
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description="Score EUD → SketchIR against the golden corpus.")
    ap.add_argument("--pred-dir", help="offline: dir of <stem>.sketchir.json files")
    ap.add_argument("--live", action="store_true", help="run EUD live over the corpus images")
    ap.add_argument("--legacy", action="store_true", help="baseline: the OLD one-shot extract_sketch_ir path (pre-EUD)")
    ap.add_argument("--full-pipeline", help="run the FULL pipeline (OCR→vision→merge→verify) via the ingest URL, e.g. http://127.0.0.1:8209")
    ap.add_argument("--ocr-url", help="ingest sidecar base URL (e.g. http://127.0.0.1:8209) — feeds OCR into the pipeline")
    ap.add_argument("--tol", type=float, default=0.02, help="relative tolerance for numbers")
    args = ap.parse_args()

    if args.full_pipeline:
        results = run_full_pipeline(args.tol, args.full_pipeline)
    elif args.live:
        results = run_live(args.tol, ocr_url=args.ocr_url, legacy=args.legacy)
    elif args.pred_dir:
        results = run_offline(Path(args.pred_dir), args.tol)
    else:
        ap.error("pass --live or --pred-dir")

    if not results:
        print("No drawings scored (no matching predictions found).")
        return
    report(results)


if __name__ == "__main__":
    main()
