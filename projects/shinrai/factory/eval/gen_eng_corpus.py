"""Generate drawings annotated with MATERIAL + TOLERANCE + a HANDWRITTEN instruction,
recording ground truth for the Phase-4 engineering-metrics eval.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Geometry alone doesn't measure what an engineer's drawing carries. This overlays the
non-geometric layer onto rendered sketches and records the truth so we can score:
  material extraction · tolerance extraction · handwritten-intent extraction.

Output per drawing: images/<id>.png + ir/<id>.json (geometry + an "eng" ground-truth block).
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from PIL import ImageDraw
from sketch_synth import _load_font, render_sketch

R = random.Random(20260713)

MATERIALS = ["SS304", "SPHC", "A5052", "SS316", "SUS304", "SECC"]
TOLERANCES = [0.05, 0.1, 0.2, 0.3]
# (raw pen text, structured operation ground truth)
HAND_OPS = [
    ("Increase φ10 to φ12", {"operation": "modify_dimension", "target": "hole", "from": 10, "to": 12}),
    ("Chamfer all edges C2", {"operation": "chamfer", "target": "all_edges"}),
    ("Deburr all edges", {"operation": "deburr", "target": "all_edges"}),
    ("Mirror this side", {"operation": "mirror", "target": "right_side"}),
    ("Drill after bending", {"operation": "drill", "params": {"after": "bend"}}),
]


def _plate_ir(w, h, t, d):
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h}],
        "features": [{"kind": "hole", "id": "h1", "center": [w / 2, h / 2], "diameter": d}],
        "dimensions": [
            {"type": "linear", "id": "d_w", "value": w, "target": "plate.w"},
            {"type": "linear", "id": "d_h", "value": h, "target": "plate.h"},
            {"type": "diameter", "id": "d_hole", "value": d, "target": "h1"},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": t}],
    }


def _overlay(img, material, tol, hand_raw):
    d = ImageDraw.Draw(img)
    f = _load_font(22)
    fp = _load_font(24)  # "pen"
    # material — title-block style, top-right
    d.text((img.width - 240, 30), f"材質 MATERIAL: {material}", fill=(20, 20, 20), font=f)
    # general tolerance — bottom-right
    d.text((img.width - 240, img.height - 60), f"公差 TOL: ±{tol}", fill=(20, 20, 20), font=f)
    # handwritten note — blue "pen", lower-left, slightly rotated feel via jitter
    x, y = 60, img.height - 120
    for i, ch in enumerate(hand_raw):
        d.text((x + i * 12, y + (i % 3 - 1) * 2), ch, fill=(20, 40, 160), font=fp)
    return img


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--count", type=int, default=12)
    args = ap.parse_args()
    out = Path(args.out)
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "ir").mkdir(parents=True, exist_ok=True)

    for i in range(args.count):
        w, h = R.choice([100, 120, 150, 200]), R.choice([60, 80, 100])
        t, dia = R.choice([3, 5, 6, 8, 10]), R.choice([8, 10, 12, 16])
        material = R.choice(MATERIALS)
        tol = R.choice(TOLERANCES)
        hand_raw, hand_gt = R.choice(HAND_OPS)

        ir = _plate_ir(w, h, t, dia)
        img = render_sketch(ir, seed=i)
        _overlay(img, material, tol, hand_raw)
        stem = f"eng_{i:02d}"
        img.save(out / "images" / f"{stem}.png", format="PNG", optimize=True)
        ir["eng"] = {  # ground truth for the engineering-metrics scorer
            "material": material,
            "tolerance": tol,
            "handwritten": {"raw": hand_raw, **hand_gt},
        }
        (out / "ir" / f"{stem}.json").write_text(
            json.dumps(ir, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"generated {args.count} engineering-annotated drawings → {out}")


if __name__ == "__main__":
    main()
