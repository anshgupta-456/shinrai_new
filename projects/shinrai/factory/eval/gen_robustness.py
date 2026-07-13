"""Phase-8 robustness corpus — take a clean corpus and emit per-degradation variants so
the benchmark can measure performance DEGRADATION by type (blur, rotation, low-res, scan
noise, occlusion). Ground-truth IR is copied unchanged (same part, worse image).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

  uv --project api run python eval/gen_robustness.py --base <clean_corpus> --out <root>
  # → <root>/{clean,blur,rotate,lowres,noise,occlusion}/{images,ir}
Then benchmark each variant dir with factory_bench.py to get a degradation curve.
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter


def _blur(img, rng):
    return img.filter(ImageFilter.GaussianBlur(rng.uniform(1.5, 3.0)))


def _rotate(img, rng):
    return img.rotate(rng.uniform(-8, 8), resample=Image.BICUBIC, fillcolor=(245, 244, 240))


def _lowres(img, rng):
    w, h = img.size
    s = rng.uniform(0.28, 0.42)
    return img.resize((int(w * s), int(h * s)), Image.BILINEAR).resize((w, h), Image.BILINEAR)


def _noise(img, rng):
    arr = np.asarray(img.convert("RGB")).astype(np.float32)
    n = np.random.default_rng(rng.randint(0, 10**6)).normal(0, rng.uniform(18, 32), arr.shape)
    img = Image.fromarray(np.clip(arr + n, 0, 255).astype(np.uint8))
    return ImageEnhance.Contrast(img).enhance(rng.uniform(0.65, 0.85))


def _occlusion(img, rng):
    d = ImageDraw.Draw(img)
    w, h = img.size
    for _ in range(rng.randint(1, 2)):  # coffee-stain / fold blobs
        cx, cy = rng.randint(0, w), rng.randint(int(h * 0.3), h)
        r = rng.randint(40, 110)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(210, 200, 180))
    return img


DEGRADATIONS = {"blur": _blur, "rotate": _rotate, "lowres": _lowres,
                "noise": _noise, "occlusion": _occlusion}


def main() -> None:
    import random
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    base = Path(args.base); out = Path(args.out)
    imgs = sorted((base / "images").glob("*.png"))

    for variant in ["clean", *DEGRADATIONS]:
        rng = random.Random(hash(variant) & 0xFFFF)
        (out / variant / "images").mkdir(parents=True, exist_ok=True)
        (out / variant / "ir").mkdir(parents=True, exist_ok=True)
        for p in imgs:
            shutil.copy(base / "ir" / f"{p.stem}.json", out / variant / "ir" / f"{p.stem}.json")
            img = Image.open(p).convert("RGB")
            if variant != "clean":
                img = DEGRADATIONS[variant](img, rng)
            img.save(out / variant / "images" / p.name, format="PNG")
    print(f"robustness variants ({', '.join(['clean', *DEGRADATIONS])}) → {out}")


if __name__ == "__main__":
    main()
