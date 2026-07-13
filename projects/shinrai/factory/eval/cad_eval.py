"""CAD-generation correctness eval — golden SketchIR → emit → render + compile,
then check the built solid's volume/bounds against values computed from the golden.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

This isolates the DETERMINISTIC half of the pipeline (SketchIR → manufacturable CAD),
independent of vision: given a correct SketchIR, do we emit valid OpenSCAD/CadQuery/DXF,
render an STL, compile a STEP, and is the resulting geometry dimensionally right?

Facets per golden: emit_scad · emit_cq · emit_dxf · render_stl · compile_step · ap242 ·
bounds (bbox size vs golden, ±2%) · volume (vs analytic golden, ±5%).
Needs the render (:8421) and compile (:8422) sidecars up.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
GOLDEN_DIR = HERE / "corpus" / "handwritten-sketch" / "ir"
RENDER = "http://127.0.0.1:8421"
COMPILE = "http://127.0.0.1:8422"
BOUNDS_TOL = 0.02
VOL_TOL = 0.05

sys.path.insert(0, str(HERE.parent / "kernel"))
from factory_kernel.ir import parse_sketch_ir  # noqa: E402
from factory_kernel.emit_openscad import emit_openscad  # noqa: E402
from factory_kernel.emit_cadquery import emit_cadquery  # noqa: E402
from factory_kernel.emit_dxf import emit_dxf  # noqa: E402


def _extrude_height(g: dict) -> float | None:
    for o in g.get("ops") or []:
        if o.get("kind") == "extrude" and o.get("height"):
            return float(o["height"])
    return None


def expected_bounds_volume(g: dict) -> tuple[list[float] | None, float | None]:
    """Analytic bbox size [X,Y,Z] and solid volume from the golden IR.
    Handles the extruded rect(+holes) and circle/disk families precisely; returns
    None for shapes we don't model analytically (build-only check)."""
    h = _extrude_height(g)
    ents = g.get("entities") or []
    if not ents or h is None:
        return None, None
    e = ents[0]
    kind = (e.get("kind") or "").lower()
    holes = [f for f in (g.get("features") or []) if (f.get("kind") or "").lower() == "hole"]
    hole_area = sum(math.pi * (float(f.get("diameter", 0)) / 2) ** 2 for f in holes if f.get("diameter"))

    if kind == "rect":
        w, ht = float(e.get("width", 0)), float(e.get("height", 0))
        if w <= 0 or ht <= 0:
            return None, None
        vol = w * ht * h - hole_area * h
        return [w, ht, h], vol
    if kind == "circle":
        d = float(e.get("diameter") or (2 * float(e.get("radius", 0))))
        if d <= 0:
            return None, None
        vol = math.pi * (d / 2) ** 2 * h - hole_area * h
        return [d, d, h], vol
    return None, None


def _close(a: float, b: float, tol: float) -> bool:
    return abs(a - b) / max(abs(a), abs(b), 1.0) <= tol


def eval_one(stem: str) -> dict:
    g = json.loads((GOLDEN_DIR / f"{stem}.json").read_text(encoding="utf-8"))
    ir = parse_sketch_ir(g).ir
    r: dict = {"stem": stem}
    scad = emit_openscad(ir); cq = emit_cadquery(ir); dxf = emit_dxf(ir)
    r["emit_scad"] = bool(scad.strip()); r["emit_cq"] = bool(cq.strip()); r["emit_dxf"] = bool(dxf.strip())

    # render → STL
    try:
        jr = httpx.post(f"{RENDER}/render", json={"scad": scad, "include_stl": True}, timeout=180).json()
        r["render_stl"] = bool(jr.get("stl_path"))
    except Exception as exc:  # noqa: BLE001
        r["render_stl"] = False; r["render_err"] = str(exc)[:120]

    # compile → STEP + metrics
    exp_b, exp_v = expected_bounds_volume(g)
    try:
        jc = httpx.post(f"{COMPILE}/compile", json={"cadquery": cq, "dxf": dxf}, timeout=200).json()
        r["compile_step"] = bool(jc.get("step_ok")); r["ap242"] = bool(jc.get("ap242"))
        gm = jc.get("geometry_metrics") or {}
        got_b = gm.get("bounds_mm"); got_v = gm.get("volume_mm3")
        if exp_b and got_b and len(got_b) == 3:
            r["bounds"] = all(_close(a, b, BOUNDS_TOL) for a, b in zip(sorted(exp_b), sorted(got_b)))
            r["bounds_detail"] = f"exp{[round(x,1) for x in exp_b]} got{[round(x,1) for x in got_b]}"
        else:
            r["bounds"] = None
        if exp_v and got_v:
            r["volume"] = _close(exp_v, float(got_v), VOL_TOL)
            r["volume_detail"] = f"exp{exp_v:.0f} got{float(got_v):.0f}"
        else:
            r["volume"] = None
    except Exception as exc:  # noqa: BLE001
        r["compile_step"] = False; r["ap242"] = False; r["bounds"] = None; r["volume"] = None
        r["compile_err"] = str(exc)[:120]
    return r


FACETS = ["emit_scad", "emit_cq", "emit_dxf", "render_stl", "compile_step", "ap242", "bounds", "volume"]


def main() -> None:
    stems = sorted(p.stem for p in GOLDEN_DIR.glob("*.json"))
    results = [eval_one(s) for s in stems]
    w = max(len(s) for s in stems)
    print(f"{'drawing':<{w}}  " + "  ".join(f"{f:^11}" for f in FACETS))
    print("-" * (w + 2 + 13 * len(FACETS)))
    tot = {f: [0, 0] for f in FACETS}
    for r in results:
        cells = []
        for f in FACETS:
            v = r.get(f)
            cells.append(("·" if v is None else ("✓" if v else "✗")).center(11))
            if v is not None:
                tot[f][1] += 1; tot[f][0] += 1 if v else 0
        print(f"{r['stem']:<{w}}  " + "  ".join(cells))
        for k in ("bounds_detail", "volume_detail"):
            if r.get("bounds") is False and k == "bounds_detail" or r.get("volume") is False and k == "volume_detail":
                print(f"    {k}: {r[k]}")
    print("-" * (w + 2 + 13 * len(FACETS)))
    rates = []
    for f in FACETS:
        p, a = tot[f]
        rates.append((f"{p}/{a}" if a else "—").center(11))
    print(f"{'PASS':<{w}}  " + "  ".join(rates))


if __name__ == "__main__":
    main()
