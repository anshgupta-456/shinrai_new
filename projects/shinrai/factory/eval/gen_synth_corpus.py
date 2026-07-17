"""Generate a LARGER synthetic sketch corpus with ground-truth SketchIR.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The 14-drawing `handwritten-sketch` corpus is too small to trust a percentage.
This parametrically varies the proven shape families (plate, plate+holes, disk,
wide plate, thick block) across dimensions/materials and renders each with the
existing `sketch_synth.render_sketch`, writing `images/<id>.png` + `ir/<id>.json`
(the SAME golden format the eval scores against).

NOTE: still SYNTHETIC / clean printed text — this stresses the pipeline at SCALE and
consistency, NOT real-world robustness (fax scans, handwriting, coffee stains). Those
need real data (customer-private) — see the eval doc §6.

Usage:
  uv --project api run python eval/gen_synth_corpus.py <out_dir> [--per-family 12]
  FACTORY_EVAL_CORPUS=<out_dir> uv --project api run python eval/eud_accuracy.py --live
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter
from sketch_synth import render_sketch

R = random.Random(20260713)  # fixed seed → reproducible corpus


def _degrade(img: Image.Image, rng: random.Random) -> Image.Image:
    """Simulate a poor scan / fax: rotation, resolution loss, blur, noise, faded contrast.
    Tests perception ROBUSTNESS — the 'poor scans' benchmark tier — while the ground-truth
    IR is unchanged (the geometry is the same part, just a worse image of it)."""
    w, h = img.size
    # slight skew (a page fed crooked)
    img = img.rotate(rng.uniform(-2.5, 2.5), resample=Image.BICUBIC, fillcolor=(245, 244, 240))
    # fax-grade resolution loss (downscale → upscale)
    s = rng.uniform(0.5, 0.72)
    img = img.resize((int(w * s), int(h * s)), Image.BILINEAR).resize((w, h), Image.BILINEAR)
    # scanner blur
    img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.5, 1.3)))
    # sensor / paper noise
    arr = np.asarray(img.convert("RGB")).astype(np.float32)
    noise = np.random.default_rng(rng.randint(0, 10**6)).normal(0, rng.uniform(6, 16), arr.shape)
    img = Image.fromarray(np.clip(arr + noise, 0, 255).astype(np.uint8))
    # faded toner / low contrast
    img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.72, 0.92))
    return img


def _plate(w, h, t):
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h}],
        "dimensions": [
            {"type": "linear", "id": "d_w", "value": w, "target": "plate.w"},
            {"type": "linear", "id": "d_h", "value": h, "target": "plate.h"},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": t}],
    }


def _add_holes(ir, n, d, w, h):
    feats = []
    if n == 1:
        feats = [{"kind": "hole", "id": "h1", "center": [w / 2, h / 2], "diameter": d}]
    elif n == 2:
        feats = [
            {"kind": "hole", "id": "h1", "center": [w * 0.25, h / 2], "diameter": d},
            {"kind": "hole", "id": "h2", "center": [w * 0.75, h / 2], "diameter": d},
        ]
    elif n == 4:
        m = min(w, h) * 0.18
        feats = [
            {"kind": "hole", "id": "h1", "center": [m, m], "diameter": d},
            {"kind": "hole", "id": "h2", "center": [w - m, m], "diameter": d},
            {"kind": "hole", "id": "h3", "center": [m, h - m], "diameter": d},
            {"kind": "hole", "id": "h4", "center": [w - m, h - m], "diameter": d},
        ]
    ir["features"] = feats
    ir["dimensions"].append({"type": "diameter", "id": "d_hole", "value": d, "target": "h1"})
    return ir


def _disk(dia, t):
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "circle", "id": "disk", "center": [dia / 2, dia / 2], "diameter": dia}],
        "dimensions": [{"type": "diameter", "id": "d_dia", "value": dia, "target": "disk"}],
        "ops": [{"kind": "extrude", "profile": "disk", "height": t}],
    }


def gen(per_family: int) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    for i in range(per_family):
        w, h = R.choice([80, 100, 120, 150, 200, 250]), R.choice([40, 50, 60, 80, 100, 150])
        t = R.choice([2, 3, 3.2, 5, 6, 8, 10, 12, 15, 20])
        d = R.choice([6, 8, 10, 12, 16, 20])
        dia = R.choice([20, 30, 40, 60, 80, 120])
        out.append((f"plate_{i:02d}", _plate(w, h, t)))
        out.append((f"plate_1hole_{i:02d}", _add_holes(_plate(w, h, t), 1, d, w, h)))
        out.append((f"plate_2hole_{i:02d}", _add_holes(_plate(w, h, t), 2, d, w, h)))
        out.append((f"plate_4hole_{i:02d}", _add_holes(_plate(max(w, 120), max(h, 100), t), 4, d, max(w, 120), max(h, 100))))
        out.append((f"disk_{i:02d}", _disk(dia, t)))
        out.append((f"wide_{i:02d}", _plate(R.choice([200, 250, 300]), R.choice([15, 20, 25]), R.choice([2, 3, 3.2]))))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--per-family", type=int, default=12)
    ap.add_argument("--degrade", action="store_true",
                    help="apply poor-scan augmentation (rotation/blur/noise/fade) — the robustness tier")
    args = ap.parse_args()
    out = Path(args.out)
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "ir").mkdir(parents=True, exist_ok=True)
    drng = random.Random(424242)
    samples = gen(args.per_family)
    for i, (stem, ir) in enumerate(samples):
        img = render_sketch(ir, seed=i)
        if args.degrade:
            img = _degrade(img, drng)
        img.save(out / "images" / f"{stem}.png", format="PNG", optimize=True)
        (out / "ir" / f"{stem}.json").write_text(json.dumps(ir, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"generated {len(samples)} drawings -> {out}")


if __name__ == "__main__":
    main()
