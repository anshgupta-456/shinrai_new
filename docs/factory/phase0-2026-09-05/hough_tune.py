"""Tune the circle detector against a real objective: the STL's own volume deficit.

complex_drawing_1 is a flat plate, 99.1 % of its bounding box. The 16,726 mm3 missing from
1,960,200 is what the holes removed, so at t = 6 the drawing must carry 2,788 mm2 of hole.
As a FRACTION of the plate that is 2788 / (495 x 660) = 0.853 % — scale-free, so no mm/px is
needed to score a detector against it.

n = 1. It is the only one of the five pairs that is a flat plate; the others fill 1.5-61 % of
their bbox, so their deficit is shape, not holes.
"""
from __future__ import annotations

import itertools
import math
import sys
from pathlib import Path

F = Path(r"D:\Ansh Gupta\downloads\SHINRAI\projects\shinrai\factory")
for p in (F, F / "kernel", F / "vision"):
    sys.path.insert(0, str(p))

import cv2  # noqa: E402

from engineering_parser import circles  # noqa: E402
from engineering_parser.geometry_cv import detect_part_outline  # noqa: E402

TARGET_FRAC = 2788.0 / (495.0 * 660.0)

png = Path(sys.argv[1])
img = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
H, W = img.shape[:2]
outline, _rej, _n = detect_part_outline(png)
if outline is None:
    sys.stdout.write("no outline; cannot score\n")
    raise SystemExit(1)
x0, y0, x1, y1 = outline.bbox
px0, py0, px1, py1 = x0 * W, y0 * H, x1 * W, y1 * H
plate_px = (px1 - px0) * (py1 - py0)
sys.stdout.write(
    "plate bbox %.0fx%.0f px  area %.0f px2   target hole frac %.5f (2788 mm2)\n"
    % (px1 - px0, py1 - py0, plate_px, TARGET_FRAC)
)
sys.stdout.flush()

rows = []
for min_r, acc, canny, sup in itertools.product(
    (0.006, 0.003, 0.002), (120.0, 60.0, 30.0), (50.0,), (0.6,)
):
    try:
        res = circles.detect_circles(
            png, min_radius_frac=min_r, accumulator_threshold=acc,
            canny_high=canny, support_min=sup,
        )
    except Exception as exc:  # noqa: BLE001
        sys.stdout.write("  min_r=%.3f acc=%.0f -> error %s\n" % (min_r, acc, type(exc).__name__))
        sys.stdout.flush()
        continue
    inside = [c for c in res.circles if px0 <= c.cx <= px1 and py0 <= c.cy <= py1]
    area = sum(math.pi * c.radius ** 2 for c in inside)
    frac = area / plate_px if plate_px else 0.0
    sys.stdout.write(
        "  min_r=%.3f acc=%.0f -> found=%d inside=%d frac=%.5f\n"
        % (min_r, acc, res.count, len(inside), frac)
    )
    sys.stdout.flush()
    rows.append((abs(frac - TARGET_FRAC), min_r, acc, canny, sup, len(inside), frac))

rows.sort()
sys.stdout.write("\nclosest to the budget:\n")
for e, mr, acc, cy, sup, n, frac in rows[:8]:
    sys.stdout.write(
        "  err=%.5f  n=%-4d frac=%.5f   min_r=%.3f acc=%.0f canny=%.0f sup=%.1f\n"
        % (e, n, frac, mr, acc, cy, sup)
    )
sys.stdout.write("\nbest-count rows (35-50 holes implied by the budget):\n")
for e, mr, acc, cy, sup, n, frac in sorted(rows, key=lambda r: abs(r[5] - 42))[:6]:
    sys.stdout.write(
        "  n=%-4d frac=%.5f err=%.5f  min_r=%.3f acc=%.0f\n" % (n, frac, e, mr, acc)
    )
