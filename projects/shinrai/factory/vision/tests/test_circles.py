"""Deterministic circle detector — resolution-independence + concentric merge."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engineering_parser"))
import circles  # noqa: E402

cv2 = circles.cv2
requires_cv2 = pytest.mark.skipif(cv2 is None, reason="OpenCV not installed (detector degrades to VLM)")


def test_graceful_without_opencv_or_missing_file(tmp_path):
    # a missing file always returns unavailable, regardless of cv2 presence
    res = circles.detect_circles(tmp_path / "nope.png")
    assert res.available is False and res.count == 0


def _draw(path, size, specs, *, fill=False):
    import numpy as np
    img = np.full((size, size), 255, dtype=np.uint8)
    for cx, cy, r in specs:
        cv2.circle(img, (cx, cy), r, 0, -1 if fill else 3)
    cv2.imwrite(str(path), img)


# Sparse synthetic fixtures vote weakly vs the production accumulator (150, tuned
# for busy real drawings), so the tests lower it — exercising the detector LOGIC
# (count · concentric merge · resolution independence), not the production knob.
_ACC = 25


@requires_cv2
def test_counts_distinct_holes(tmp_path):
    p = tmp_path / "plate4.png"
    _draw(p, 1000, [(250, 250, 40), (750, 250, 40), (250, 750, 40), (750, 750, 40)])
    res = circles.detect_circles(p, accumulator_threshold=30)
    assert res.available is True
    assert res.count == 4  # four distinct centres, none merged (well separated)


@requires_cv2
def test_concentric_ring_is_one_feature(tmp_path):
    # a hole drawn with its Ø-callout ring = ONE feature, not two
    p = tmp_path / "counterbore.png"
    _draw(p, 1000, [(500, 500, 40), (500, 500, 75)])
    res = circles.detect_circles(p, accumulator_threshold=_ACC)
    assert res.count == 1
    assert res.raw_count >= res.count  # merge only ever reduces


@requires_cv2
def test_verification_rejects_ringless_candidate():
    # candidate verification: a real ring (full edge support) is kept; a phantom
    # Hough centre with no edge around it (blank area) is rejected.
    import numpy as np
    edges = np.zeros((1000, 1000), dtype=np.uint8)
    cv2.circle(edges, (500, 500), 100, 255, 1)      # a real ring in the edge map
    kept = circles._verify_candidates(
        [(500.0, 500.0, 100.0), (200.0, 200.0, 50.0)],  # real + phantom (blank area)
        edges, support_min=0.8, n_samples=36, tol_r_frac=0.2,
    )
    centres = [(round(c[0]), round(c[1])) for c in kept]
    assert (500, 500) in centres        # real ring survives
    assert (200, 200) not in centres    # ringless phantom filtered out


@requires_cv2
def test_verification_default_on_keeps_clean_circles(tmp_path):
    # the shipped default (verify on) must not reject genuine drawn circles
    p = tmp_path / "verify_on.png"
    _draw(p, 1000, [(300, 300, 45), (700, 700, 45)])
    res = circles.detect_circles(p, accumulator_threshold=30)  # verify defaults on
    assert res.count == 2


@requires_cv2
def test_resolution_independent(tmp_path):
    # the SAME layout at 2x scale must yield the SAME count (fractions, not px)
    small, big = tmp_path / "s.png", tmp_path / "b.png"
    _draw(small, 800, [(200, 200, 32), (600, 600, 32)])
    _draw(big, 1600, [(400, 400, 64), (1200, 1200, 64)])
    assert (circles.detect_circles(small, accumulator_threshold=_ACC).count
            == circles.detect_circles(big, accumulator_threshold=_ACC).count == 2)
