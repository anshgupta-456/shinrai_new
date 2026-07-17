#!/usr/bin/env python3
"""Synthesize handwritten-style dimensioned sketch PNGs from SketchIR fixtures.

Ground-truth IR + OCR hints ship in manifest.json for FACTORY eval.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Any

try:
    import PIL
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
except ImportError as exc:  # pragma: no cover
    raise SystemExit("sketch_synth requires Pillow: pip install pillow") from exc

ROOT = Path(__file__).resolve().parent
DEFAULT_FIXTURE_DIRS = [
    ROOT / "fixtures",
    ROOT.parent / "kernel" / "tests" / "fixtures",
]
CANVAS = (960, 720)
MARGIN = 80


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    """A scalable font that ACTUALLY honours ``size``, identically on every OS.

    This used to probe three hardcoded paths (DejaVu, macOS Arial, Liberation)
    and, on a miss, fall back to ``ImageFont.load_default()`` — which silently
    IGNORES ``size`` and renders PIL's ~8px bitmap default. On Windows none of
    the three paths exist, so every drawing was rendered with ~8px glyphs
    instead of the requested 22px, and the same seed produced a DIFFERENT
    corpus per platform. Both are correctness bugs for a corpus whose entire
    purpose is reproducible measurement: OCR-dependent facets were being scored
    against text no real drawing has, and no two machines agreed on the fixture.

    Fixed at the source rather than by adding a Windows path — that would leave
    the identical trap for the next platform. ``load_default(size)`` returns
    PIL's own bundled scalable font: no system dependency, no hardcoded paths,
    byte-identical output everywhere. If it is unavailable we RAISE rather than
    render at the wrong scale — a loud failure beats a silently invalid corpus.
    """
    try:
        return ImageFont.load_default(size)  # Pillow >= 10.1: bundled, scalable
    except TypeError as exc:  # pragma: no cover — Pillow < 10.1
        raise RuntimeError(
            f"Pillow >= 10.1 is required to render the corpus at size={size}px "
            f"(installed: {getattr(PIL, '__version__', 'unknown')}). Refusing to "
            "fall back to load_default(), which ignores the size and silently "
            "produces an ~8px, platform-dependent corpus."
        ) from exc


def _jitter_point(x: float, y: float, amp: float = 1.8) -> tuple[float, float]:
    return x + random.uniform(-amp, amp), y + random.uniform(-amp, amp)


def _draw_wobbly_line(
    draw: ImageDraw.ImageDraw,
    p0: tuple[float, float],
    p1: tuple[float, float],
    *,
    color: tuple[int, int, int] = (28, 25, 23),
    width: int = 2,
) -> None:
    steps = max(4, int(math.hypot(p1[0] - p0[0], p1[1] - p0[1]) / 12))
    pts = []
    for i in range(steps + 1):
        t = i / steps
        x = p0[0] + (p1[0] - p0[0]) * t
        y = p0[1] + (p1[1] - p0[1]) * t
        if 0 < i < steps:
            x, y = _jitter_point(x, y, 0.9)
        pts.append((x, y))
    draw.line(pts, fill=color, width=width, joint="curve")


def _handwrite_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    *,
    color: tuple[int, int, int] = (20, 20, 20),
) -> None:
    x, y = xy
    for ch in text:
        ox, oy = random.uniform(-1.2, 1.2), random.uniform(-1.0, 1.0)
        draw.text((x + ox, y + oy), ch, fill=color, font=font)
        try:
            x += font.getlength(ch)
        except AttributeError:
            x += font.getsize(ch)[0]


def _scale_rect(w: float, h: float, max_w: float, max_h: float) -> float:
    return min(max_w / max(w, 1e-6), max_h / max(h, 1e-6))


def _labels_for_ir(data: dict[str, Any]) -> list[str]:
    """Dimension strings to paint on the sketch (OCR ground truth)."""
    labels: list[str] = []
    units = data.get("units") or "mm"
    unit_suffix = " in" if units == "in" else " mm"

    for ent in data.get("entities") or []:
        if ent.get("kind") == "rect":
            labels.append(f"{int(ent['width']) if ent['width'] == int(ent['width']) else ent['width']}{unit_suffix}")
            labels.append(f"{int(ent['height']) if ent['height'] == int(ent['height']) else ent['height']}{unit_suffix}")
        elif ent.get("kind") == "circle":
            d = ent.get("diameter", 0)
            labels.append(f"φ{int(d) if d == int(d) else d}{unit_suffix.strip()}")

    for feat in data.get("features") or []:
        if feat.get("kind") == "hole":
            d = feat.get("diameter", 0)
            labels.append(f"φ{int(d) if d == int(d) else d}")

    for op in data.get("ops") or []:
        if op.get("kind") == "extrude":
            h = op.get("height", 0)
            if units == "mm":
                labels.append(f"t={int(h) if h == int(h) else h}")
                labels.append(f"厚={int(h) if h == int(h) else h}")
            else:
                labels.append(f"t={h} in")

    for dim in data.get("dimensions") or []:
        val = dim.get("value")
        if val is None:
            continue
        if dim.get("type") == "diameter":
            labels.append(f"φ{val}")
        elif dim.get("type") == "linear":
            labels.append(f"{val}{unit_suffix}")

    # dedupe preserving order
    seen: set[str] = set()
    out: list[str] = []
    for label in labels:
        if label not in seen:
            seen.add(label)
            out.append(label)
    return out


def render_sketch(data: dict[str, Any], *, seed: int = 0) -> Image.Image:
    """Rasterize a front-view sketch with dimension callouts."""
    random.seed(seed)
    img = Image.new("RGB", CANVAS, (250, 246, 240))
    draw = ImageDraw.Draw(img)
    font = _load_font(28)
    dim_font = _load_font(22)

    cx, cy = CANVAS[0] / 2, CANVAS[1] / 2
    max_w, max_h = CANVAS[0] - 2 * MARGIN, CANVAS[1] - 2 * MARGIN

    entities = data.get("entities") or []
    features = data.get("features") or []

    if not entities:
        _handwrite_text(draw, (MARGIN, MARGIN), "empty sketch", font)
        return img.filter(ImageFilter.GaussianBlur(radius=0.3))

    ent = entities[0]
    kind = ent.get("kind")

    if kind == "rect":
        w, h = float(ent["width"]), float(ent["height"])
        scale = _scale_rect(w, h, max_w * 0.55, max_h * 0.45)
        rw, rh = w * scale, h * scale
        x0, y0 = cx - rw / 2, cy - rh / 2
        x1, y1 = x0 + rw, y0 + rh
        _draw_wobbly_line(draw, (x0, y0), (x1, y0))
        _draw_wobbly_line(draw, (x1, y0), (x1, y1))
        _draw_wobbly_line(draw, (x1, y1), (x0, y1))
        _draw_wobbly_line(draw, (x0, y1), (x0, y0))
        units = data.get("units") or "mm"
        suf = " in" if units == "in" else " mm"
        _handwrite_text(draw, (cx - 30, y1 + 18), f"{w:g}{suf}", dim_font)
        _handwrite_text(draw, (x1 + 14, cy - 10), f"{h:g}{suf}", dim_font)
        for feat in features:
            if feat.get("kind") == "hole":
                hx = x0 + (float(feat["center"][0]) / w) * rw
                hy = y0 + (float(feat["center"][1]) / h) * rh
                r = float(feat.get("diameter", 8)) * scale / 2
                draw.ellipse((hx - r, hy - r, hx + r, hy + r), outline=(28, 25, 23), width=2)
                dval = feat["diameter"]
                _handwrite_text(draw, (hx + r + 6, hy - 14), f"φ{dval:g}", dim_font)
                _handwrite_text(draw, (hx + r + 6, hy + 8), f"{dval:g} mm", dim_font)

    elif kind == "circle":
        d = float(ent.get("diameter", 30))
        scale = _scale_rect(d, d, max_w * 0.45, max_h * 0.45)
        r = d * scale / 2
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(28, 25, 23), width=2)
        _handwrite_text(draw, (cx + r + 10, cy - 12), f"φ{d:g} mm", dim_font)

    elif kind == "polygon":
        pts_raw = ent.get("points") or []
        if len(pts_raw) >= 3:
            xs = [p[0] for p in pts_raw]
            ys = [p[1] for p in pts_raw]
            bw, bh = max(xs) - min(xs), max(ys) - min(ys)
            scale = _scale_rect(bw, bh, max_w * 0.5, max_h * 0.45)
            ox, oy = cx - (min(xs) + bw / 2) * scale, cy - (min(ys) + bh / 2) * scale
            poly = [(ox + p[0] * scale, oy + p[1] * scale) for p in pts_raw]
            for i in range(len(poly)):
                _draw_wobbly_line(draw, poly[i], poly[(i + 1) % len(poly)])
            base = max(xs) - min(xs)
            _handwrite_text(draw, (cx - 20, oy + max(ys) * scale + 16), f"{base:g} mm", dim_font)

    for op in data.get("ops") or []:
        if op.get("kind") == "extrude":
            _handwrite_text(draw, (MARGIN, CANVAS[1] - MARGIN - 10), f"t={op['height']:g}", dim_font)

    # paper grain
    noise = Image.effect_noise(CANVAS, 12).convert("RGB")
    img = Image.blend(img, noise, alpha=0.04)
    return img


def _fixture_paths(dirs: list[Path]) -> list[Path]:
    paths: list[Path] = []
    for d in dirs:
        if d.is_dir():
            paths.extend(sorted(d.glob("*.json")))
    # stable dedupe by stem
    seen: set[str] = set()
    out: list[Path] = []
    for p in paths:
        if p.stem in seen:
            continue
        seen.add(p.stem)
        out.append(p)
    return out


def build_corpus(out_dir: Path, fixture_dirs: list[Path] | None = None) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    img_dir = out_dir / "images"
    ir_dir = out_dir / "ir"
    img_dir.mkdir(exist_ok=True)
    ir_dir.mkdir(exist_ok=True)

    samples: list[dict[str, Any]] = []
    for path in _fixture_paths(fixture_dirs or DEFAULT_FIXTURE_DIRS):
        raw = json.loads(path.read_text(encoding="utf-8"))
        expected = raw.pop("_expected", {})
        ir = {k: v for k, v in raw.items() if k != "_expected"}
        stem = path.stem
        png_path = img_dir / f"{stem}.png"
        img = render_sketch(ir, seed=sum(ord(c) for c in stem) % 997)
        img.save(png_path, format="PNG", optimize=True)
        ir_path = ir_dir / f"{stem}.json"
        ir_path.write_text(json.dumps(ir, indent=2), encoding="utf-8")
        samples.append(
            {
                "id": stem,
                "image": str(png_path.relative_to(out_dir)),
                "ir": str(ir_path.relative_to(out_dir)),
                "source_fixture": str(path.relative_to(ROOT.parent.parent.parent.parent))
                if path.is_relative_to(ROOT.parent.parent.parent.parent)
                else path.name,
                "ocr_labels": _labels_for_ir(ir),
                "expected": expected,
            }
        )

    manifest = {
        "name": "factory-handwritten-sketch",
        "version": 1,
        "description": "Synthetic handwritten-style dimensioned sketches with SketchIR ground truth",
        "license": "LicenseRef-Proprietary",
        "sample_count": len(samples),
        "samples": samples,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "corpus" / "handwritten-sketch")
    manifest = build_corpus(out)
    print(f"built {manifest['sample_count']} sketches → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
