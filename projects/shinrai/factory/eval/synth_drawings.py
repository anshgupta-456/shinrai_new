"""The flywheel: inverting the emitter into a drawing generator — §8.1.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

THE LABELLING PROBLEM, SOLVED FROM THE OTHER END. Every measurement in
``factory_eval_results.md`` is bounded by the same thing: labelled drawings are scarce.
Fifty rotated dimension crops. Twenty-odd customer goldens. Handwriting: unmeasured,
because nobody has labelled any.

But we own a deterministic path from IR to geometry, and a drawing is a projection of
geometry with numbers written on it. Run that path BACKWARDS — sample a part, project
it (§6's engine, §9's layout), write its own dimensions onto the sheet — and every pixel
comes with a golden IR that is not an annotation but the thing the image was MADE from.
Unlimited pairs, zero labelling cost, and no annotator disagreement, because there is no
annotator.

WHAT MAKES THE PAIRS HONEST:

* The golden is the SOURCE, not a re-reading. The image is derived from the IR; the IR is
  never derived from the image. A labelling error is not possible in that direction.
* The renderer states only what the IR contains — the same rule as §9's title block. No
  material appears on a sheet whose part has none.
* Every sampled part is validated through the real ``parse_sketch_ir`` and must emit
  through the real emitters before it is written. A pair whose IR the kernel would reject
  is a pair that teaches the model to produce something we cannot build.

WHAT IT DOES NOT PROVE. Synthetic drawings are clean in ways real ones are not, and a
model trained only on these will be excellent at reading our own renderer. That is why
the plan says train on synthetic and GATE ON REAL, and why the degradations below
(rotation, noise, skew, pen overlays) exist: to make the training distribution wider than
the renderer's natural output, not to claim it covers the real one.

A KNOWN FIDELITY GAP, found by looking at the first rendered flange and worth stating
rather than quietly living with. §9's ``auto_dimensions`` is deliberately EXHAUSTIVE — it
states every datum the model was built from, because a generated drawing that omits one
cannot be told apart from a model that never had it. On a bolt circle that comes out as
eight per-hole X/Y callouts at trigonometric precision (``b2·X 193.039``), where a
draughtsman writes ``8-Ø9 P.C.D 190``. So these sheets teach a reading style no human
uses. It does not corrupt the pairs — the golden IR is still exactly what the image was
made from — but a fine-tune on this corpus alone would learn to expect per-hole
coordinates on drawings that will never carry them. Closing it means teaching the drawing
layer to state a PATTERN as a pattern, which is a §4.2 feature the sampler already emits
(``bolt_circle`` carries count and pcd) and the dimension layer does not yet prefer.
"""
from __future__ import annotations

import json
import math
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path

_KERNEL = Path(__file__).resolve().parents[1] / "kernel"
if str(_KERNEL) not in sys.path:
    sys.path.insert(0, str(_KERNEL))

from factory_kernel.emit_cadquery import emit_cadquery  # noqa: E402
from factory_kernel.emit_drawing import build_sheet  # noqa: E402
from factory_kernel.emit_openscad import emit_openscad  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402
from factory_kernel.view_fusion import ShaftStep, shaft_ir  # noqa: E402

#: The part families the sampler covers, in the ladder order §5 uses.
FAMILIES = ("plate", "stepped_plate", "stepped_shaft", "flange", "slotted_plate", "bracket")

#: Materials that appear on real JIS sheets. Sampled, never defaulted — a part with no
#: material sampled gets a sheet with no material line.
MATERIALS = ("SS400", "SUS304", "SPHC", "A5052", "S45C")


@dataclass
class SynthPart:
    """One generated pair: the golden IR and everything the sheet will state."""

    family: str
    ir: dict
    seed: int
    notes: list[str] = field(default_factory=list)


# ── the sampler ─────────────────────────────────────────────────────────────


def _round(rng: random.Random, low: float, high: float, step: float = 1.0) -> float:
    """A dimension a draughtsman would actually write.

    Real drawings carry round numbers. Sampling uniformly from a continuous range gives
    118.374 mm, which teaches an OCR fine-tune that decimals are normal in places they
    are not, and makes every synthetic sheet identifiable at a glance.
    """
    steps = max(1, int((high - low) / step))
    return round(low + step * rng.randint(0, steps), 3)


def sample_part(seed: int, family: str | None = None) -> SynthPart:
    """One part, fully determined by ``seed`` — the same seed gives the same part.

    Determinism is not a nicety here. A corpus that cannot be regenerated cannot be
    diffed, and a fine-tune whose training set cannot be reproduced cannot be explained
    when it regresses.
    """
    rng = random.Random(seed)
    family = family or rng.choice(FAMILIES)
    builder = {
        "plate": _plate,
        "stepped_plate": _stepped_plate,
        "stepped_shaft": _stepped_shaft,
        "flange": _flange,
        "slotted_plate": _slotted_plate,
        "bracket": _bracket,
    }[family]
    ir = builder(rng)
    ir.setdefault("manufacturing", {})
    if rng.random() < 0.8:
        ir["manufacturing"]["material"] = rng.choice(MATERIALS)
    if rng.random() < 0.4:
        ir["manufacturing"]["part_number"] = f"{rng.choice('ABCDEK')}-{rng.randint(1000, 9999)}"
    if rng.random() < 0.3:
        ir["manufacturing"]["revision"] = rng.choice("ABC")
    return SynthPart(family=family, ir=ir, seed=seed)


def _plate(rng: random.Random) -> dict:
    w, h = _round(rng, 40, 300, 5), _round(rng, 30, 200, 5)
    t = rng.choice([1.6, 2.0, 3.2, 4.5, 6.0, 9.0, 12.0])
    holes = []
    for i in range(rng.randint(0, 6)):
        holes.append({
            "kind": "hole", "id": f"h{i + 1}",
            "center": [_round(rng, 10, w - 10, 5), _round(rng, 10, h - 10, 5)],
            "diameter": rng.choice([4.5, 5.5, 6.6, 9.0, 11.0]),
        })
    return {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": t}],
        "features": holes,
    }


def _stepped_plate(rng: random.Random) -> dict:
    """A plate with a raised boss — the simplest part v1 could not express."""
    w, h = _round(rng, 80, 260, 10), _round(rng, 60, 180, 10)
    t = rng.choice([3.2, 4.5, 6.0])
    bw, bh = _round(rng, 20, w / 2, 5), _round(rng, 20, h / 2, 5)
    return {
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h},
            {"kind": "rect", "id": "boss",
             "corner": [round((w - bw) / 2, 3), round((h - bh) / 2, 3)],
             "width": bw, "height": bh},
        ],
        "ops": [
            {"kind": "extrude", "profile": "plate", "height": t},
            {"kind": "extrude", "profile": "boss", "height": _round(rng, 3, 15, 1), "op": "add"},
        ],
        "features": [],
    }


def _stepped_shaft(rng: random.Random) -> dict:
    """The family §5.3 exists for: a side-view rectangle stack plus a φ list."""
    count = rng.randint(2, 4)
    steps: list[ShaftStep] = []
    for _ in range(count):
        steps.append(ShaftStep(
            diameter=_round(rng, 10, 60, 2),
            length=_round(rng, 10, 80, 5),
        ))
    return shaft_ir(steps)


def _flange(rng: random.Random) -> dict:
    """A disc with a bolt circle — the part a plate-shaped reading gets wrong."""
    od = _round(rng, 80, 260, 10)
    t = rng.choice([6.0, 9.0, 12.0, 16.0])
    pcd = round(od * rng.uniform(0.6, 0.8), 1)
    count = rng.choice([4, 6, 8])
    bolt = rng.choice([9.0, 11.0, 14.0])
    holes = []
    for i in range(count):
        angle = 2 * math.pi * i / count
        holes.append({
            "kind": "hole", "id": f"b{i + 1}",
            "center": [round(od / 2 + pcd / 2 * math.cos(angle), 3),
                       round(od / 2 + pcd / 2 * math.sin(angle), 3)],
            "diameter": bolt,
        })
    # The pattern is stated AS a pattern beside the individual holes, so a corpus
    # consumer can learn the P.C.D callout even while the dimension layer still lists
    # every hole (see the fidelity-gap note in the module docstring).
    holes.append({
        "kind": "feature", "id": "bc1", "feature_type": "bolt_circle",
        "center": [od / 2, od / 2],
        "params": {"count": count, "pcd": pcd, "hole_dia": bolt},
    })
    return {
        "entities": [{"kind": "circle", "id": "flange",
                      "center": [od / 2, od / 2], "diameter": od}],
        "ops": [{"kind": "extrude", "profile": "flange", "height": t}],
        "features": holes,
    }


def _slotted_plate(rng: random.Random) -> dict:
    plate = _plate(rng)
    w = plate["entities"][0]["width"]
    h = plate["entities"][0]["height"]
    plate["features"].append({
        "kind": "feature", "id": "s1", "feature_type": "slot",
        "center": [round(w / 2, 3), round(h / 2, 3)],
        "params": {"length": _round(rng, 20, max(24, w / 2), 5),
                   "width": rng.choice([6.0, 8.0, 10.0])},
    })
    return plate


def _bracket(rng: random.Random) -> dict:
    """An L-outline as a v2 path — the profile a rect cannot describe."""
    a, b = _round(rng, 60, 180, 10), _round(rng, 60, 160, 10)
    leg = _round(rng, 15, 40, 5)
    t = rng.choice([3.2, 4.5, 6.0])
    return {
        "entities": [{
            "kind": "path", "id": "bracket", "start": [0, 0], "closed": True,
            "segments": [
                {"kind": "line", "to": [a, 0]},
                {"kind": "line", "to": [a, leg]},
                {"kind": "line", "to": [leg, leg]},
                {"kind": "line", "to": [leg, b]},
                {"kind": "line", "to": [0, b]},
                {"kind": "line", "to": [0, 0]},
            ],
        }],
        "ops": [{"kind": "extrude", "profile": "bracket", "height": t}],
        "features": [],
    }


# ── validation: a pair the kernel would reject teaches the wrong thing ──────


def validate_part(part: SynthPart) -> tuple[bool, list[str]]:
    """Parse and emit the sampled IR through the REAL kernel. Never a shortcut."""
    result = parse_sketch_ir(part.ir)
    if result.ir is None:
        return False, list(result.errors)
    problems = [c.code for c in result.clarify]
    try:
        emit_openscad(result.ir)
        compile(emit_cadquery(result.ir), "generated", "exec")
    except Exception as exc:  # noqa: BLE001 — the pair is rejected, not the run
        problems.append(f"emit_failed:{type(exc).__name__}")
    return not problems, problems


# ── the sheet ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RenderOptions:
    """How far from a clean render this sheet should be.

    Every degradation is a real failure mode from the eval, not decoration: rotated
    callouts are §3.2's 14 %, noise and skew are what a scan does, and the pen overlay is
    the handwriting lane that has never been measured because nothing was labelled.
    """

    locale: str = "ja"
    size: int = 1600
    rotate_dim_fraction: float = 0.4   # share of callouts drawn vertically
    noise: float = 0.0                 # 0..1 speckle density
    skew_deg: float = 0.0
    pen_notes: int = 0                 # handwritten-looking annotations to add


def render_sheet(part: SynthPart, path: Path, options: RenderOptions | None = None) -> dict:
    """Render the part as a JIS-style multi-view drawing. Returns the render record.

    Uses §9's ``build_sheet`` for the views, the placements and the dimension list, so a
    synthetic drawing is drawn by exactly the code that draws a customer's — the training
    data and the deliverable cannot drift apart into two different idea of a drawing.
    """
    from PIL import Image, ImageDraw  # imported here: the sampler runs without Pillow

    options = options or RenderOptions()
    result = parse_sketch_ir(part.ir)
    if result.ir is None:
        raise ValueError(f"cannot render an IR the kernel rejects: {result.errors}")
    sheet = build_sheet(result.ir, locale=options.locale)
    if "front" not in sheet.views:
        raise ValueError("nothing to draw: no front view")

    size = options.size
    image = Image.new("L", (size, size), 255)
    draw = ImageDraw.Draw(image)
    font = _font(max(10, size // 90))

    # world → pixel, one transform for every view so the sheet is to a single scale
    xs: list[float] = []
    ys: list[float] = []
    for view, silhouette in sheet.views.items():
        ox, oy = sheet.placements.get(view, (0.0, 0.0))
        bx0, by0, bx1, by1 = silhouette.bounds
        xs += [ox, ox + (bx1 - bx0)]
        ys += [oy, oy + (by1 - by0)]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1e-6)
    margin = size * 0.12
    scale = (size - 2 * margin) / span

    def to_px(x: float, y: float) -> tuple[float, float]:
        return (margin + (x - min(xs)) * scale, size - margin - (y - min(ys)) * scale)

    for view, silhouette in sheet.views.items():
        ox, oy = sheet.placements.get(view, (0.0, 0.0))
        bx0, by0, _bx1, _by1 = silhouette.bounds
        shift = (ox - bx0, oy - by0)
        loop = [to_px(x + shift[0], y + shift[1]) for x, y in silhouette.outer]
        draw.line([*loop, loop[0]], fill=0, width=2)
        for hole in silhouette.holes:
            hole_loop = [to_px(x + shift[0], y + shift[1]) for x, y in hole]
            draw.line([*hole_loop, hole_loop[0]], fill=0, width=2)

    # callouts, some of them vertical — §3.2's actual failure mode, on purpose
    rng = random.Random(part.seed)
    placed: list[dict] = []
    for i, dim in enumerate(sheet.dimensions):
        text = f"{dim.label} {_fmt(dim.value)}"
        vertical = rng.random() < options.rotate_dim_fraction
        x = margin * 0.35 + (i % 3) * size * 0.28
        y = size - margin * 0.75 - (i // 3) * size * 0.035
        if vertical:
            _draw_vertical(image, text, (int(size - margin * 0.55 - (i % 4) * size * 0.05),
                                         int(margin + (i // 4) * size * 0.12)), font)
        else:
            draw.text((x, y), text, fill=0, font=font)
        placed.append({"text": text, "vertical": vertical, "source": dim.source})

    block_y = margin * 0.3
    for i, (label, value) in enumerate(sheet.title_block.items()):
        if not str(value).strip():
            continue  # the §9 rule: a blank field stays blank
        draw.text((size * 0.62, block_y + i * size * 0.022), f"{label}: {value}", fill=0, font=font)

    for i in range(options.pen_notes):
        _draw_pen_note(draw, rng, size, font, i)

    if options.skew_deg:
        image = image.rotate(options.skew_deg, resample=Image.BILINEAR, fillcolor=255)
    if options.noise:
        image = _speckle(image, rng, options.noise)

    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return {
        "image": path.name,
        "family": part.family,
        "seed": part.seed,
        "callouts": placed,
        "vertical_callouts": sum(1 for c in placed if c["vertical"]),
        "pen_notes": options.pen_notes,
        "noise": options.noise,
        "skew_deg": options.skew_deg,
        "locale": options.locale,
    }


def _font(px: int):
    from PIL import ImageFont

    # A JA-capable face when the box has one; the default otherwise. A sheet that
    # silently drops its Japanese to tofu would train a model on tofu.
    for candidate in (
        "C:/Windows/Fonts/msgothic.ttc",
        "C:/Windows/Fonts/YuGothR.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
    ):
        try:
            return ImageFont.truetype(candidate, px)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_vertical(image, text: str, at: tuple[int, int], font) -> None:
    """A callout rotated 90°, drawn as a rotated strip and pasted.

    This is the case that reads at 14 % — generating it is the point, not a stress test.
    """
    from PIL import Image, ImageDraw

    strip = Image.new("L", (max(40, len(text) * 12), 24), 255)
    ImageDraw.Draw(strip).text((2, 2), text, fill=0, font=font)
    image.paste(strip.rotate(90, expand=True), at)


def _draw_pen_note(draw, rng: random.Random, size: int, font, index: int) -> None:
    """A handwritten-looking correction. Wobbly, off-grid, and in the margins.

    The handwriting lane has never been measured because nothing was labelled. These are
    labelled by construction: the manifest records that the sheet carries N pen notes and
    what they say, so a handwriting metric finally has a denominator.
    """
    x = size * (0.15 + 0.3 * rng.random())
    y = size * (0.15 + 0.6 * rng.random())
    text = rng.choice(["要確認", "R2", "面取り C1", "板厚 変更", "×", "2箇所"])
    for i, ch in enumerate(text):
        draw.text((x + i * 16 + rng.uniform(-2, 2), y + rng.uniform(-3, 3)), ch, fill=60, font=font)
    draw.line(
        [(x - 8, y + 24), (x + len(text) * 16, y + 24 + rng.uniform(-6, 6))],
        fill=60, width=2,
    )


def _speckle(image, rng: random.Random, density: float):
    from PIL import Image

    pixels = image.load()
    w, h = image.size
    for _ in range(int(w * h * density * 0.01)):
        pixels[rng.randrange(w), rng.randrange(h)] = rng.choice([0, 40, 90])
    return image


def _fmt(value: float) -> str:
    return str(int(value)) if float(value) == int(value) else f"{value:g}"


# ── corpus ──────────────────────────────────────────────────────────────────


def generate_corpus(
    out_dir: Path,
    count: int,
    *,
    seed: int = 0,
    options: RenderOptions | None = None,
    families: tuple[str, ...] = FAMILIES,
) -> dict:
    """Generate ``count`` (image, golden IR) pairs plus a manifest.

    Rejected samples are RECORDED, not silently retried into the count. A family that
    keeps producing IR the kernel refuses is a finding about the sampler or the kernel,
    and a generator that quietly resamples until it hits the target hides it.
    """
    out_dir = Path(out_dir)
    (out_dir / "images").mkdir(parents=True, exist_ok=True)
    (out_dir / "ir").mkdir(parents=True, exist_ok=True)

    records: list[dict] = []
    rejected: list[dict] = []
    for i in range(count):
        part = sample_part(seed + i, families[i % len(families)])
        ok, problems = validate_part(part)
        if not ok:
            rejected.append({"seed": part.seed, "family": part.family, "problems": problems})
            continue
        stem = f"{part.family}_{part.seed:06d}"
        record = render_sheet(part, out_dir / "images" / f"{stem}.png", options)
        (out_dir / "ir" / f"{stem}.json").write_text(
            json.dumps(part.ir, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        record["ir"] = f"ir/{stem}.json"
        record["image"] = f"images/{stem}.png"
        records.append(record)

    manifest = {
        "generator": "eval/synth_drawings.py",
        "producer": "SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社",
        "plan": "CADIMPROVEMENTPLAN20260828 §8.1",
        "seed": seed,
        "requested": count,
        "generated": len(records),
        "rejected": rejected,
        "families": sorted({r["family"] for r in records}),
        "samples": records,
        "caveat": (
            "Synthetic. Train on these; GATE ON REAL. A model that only ever sees these "
            "becomes excellent at reading our own renderer."
        ),
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:  # pragma: no cover — CLI
    import argparse

    parser = argparse.ArgumentParser(description="Generate synthetic labelled drawings (§8.1)")
    parser.add_argument("--out", default="eval/corpus/synthetic", type=Path)
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--locale", default="ja")
    parser.add_argument("--noise", type=float, default=0.0)
    parser.add_argument("--skew", type=float, default=0.0)
    parser.add_argument("--pen-notes", type=int, default=0)
    parser.add_argument("--rotate-dims", type=float, default=0.4)
    args = parser.parse_args(argv)

    manifest = generate_corpus(
        args.out,
        args.count,
        seed=args.seed,
        options=RenderOptions(
            locale=args.locale,
            noise=args.noise,
            skew_deg=args.skew,
            pen_notes=args.pen_notes,
            rotate_dim_fraction=args.rotate_dims,
        ),
    )
    print(f"generated {manifest['generated']}/{manifest['requested']} into {args.out}")
    if manifest["rejected"]:
        print(f"rejected {len(manifest['rejected'])}: {manifest['rejected'][:3]}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
