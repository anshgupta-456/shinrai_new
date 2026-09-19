"""§4.3 / build order 5a — exact fit owns the number; residual is confidence."""
from __future__ import annotations

import numpy as np
import pytest

from drawing_pipeline.geometry.fitting import circle, fit, line


def _ring(center, radius, n=200, span=(0.0, 2 * np.pi)):
    t0, t1 = span
    theta = np.linspace(t0, t1, n, endpoint=False)
    return np.column_stack(
        (center[0] + radius * np.cos(theta), center[1] + radius * np.sin(theta))
    )


def test_taubin_recovers_a_circle_to_subpixel():
    center = np.array([100.3, 80.7])
    radius = 42.5
    out = circle(_ring(center, radius))
    assert out["ok"] is True
    assert out["kind"] == "circle"
    assert np.linalg.norm(out["center"] - center) < 1e-6
    assert abs(out["radius"] - radius) < 1e-6
    assert out["residual"] < 1e-9


def test_taubin_recovers_an_incomplete_arc():
    """Kåsa is biased on short arcs; Taubin is the reason this stage exists."""
    center = np.array([50.0, 60.0])
    radius = 30.0
    out = circle(_ring(center, radius, n=80, span=(0.0, np.pi / 2)))
    assert out["ok"] is True
    assert np.linalg.norm(out["center"] - center) < 0.5
    assert abs(out["radius"] - radius) < 0.5


def test_residual_rises_with_noise():
    rng = np.random.default_rng(0)
    base = _ring((80.0, 90.0), 25.0)
    noise = rng.normal(0.0, 1.0, base.shape)
    r0 = circle(base)["residual"]
    r1 = circle(base + 0.5 * noise)["residual"]
    r2 = circle(base + 2.0 * noise)["residual"]
    assert r0 < r1 < r2


def test_fewer_than_three_points_is_an_empty_circle():
    out = circle(np.array([[0.0, 0.0], [1.0, 0.0]]))
    assert out["ok"] is False
    assert out["residual"] == np.inf


def test_collinear_points_are_not_a_huge_circle():
    pts = np.column_stack((np.linspace(0, 10, 20), np.zeros(20)))
    out = circle(pts)
    assert out["ok"] is False


def test_tls_recovers_a_line_and_its_residual_rises_with_noise():
    direction = np.array([3.0, 1.0])
    direction = direction / np.linalg.norm(direction)
    origin = np.array([10.0, 20.0])
    t = np.linspace(-40.0, 40.0, 100)
    base = origin + t[:, None] * direction
    clean = line(base)
    assert clean["ok"] is True
    assert clean["kind"] == "line"
    assert abs(clean["direction"] @ direction) > 0.999
    assert abs(clean["normal"] @ direction) < 1e-6
    assert clean["residual"] < 1e-9
    rng = np.random.default_rng(1)
    noise = rng.normal(0.0, 1.0, base.shape)
    r1 = line(base + 0.3 * noise)["residual"]
    r2 = line(base + 1.5 * noise)["residual"]
    assert clean["residual"] < r1 < r2


def test_fit_dispatches_by_name_and_typos_are_keyerror():
    pts = _ring((0.0, 0.0), 5.0, n=40)
    assert fit("circle", pts)["ok"] is True
    assert fit("line", pts[:10])["kind"] == "line"
    with pytest.raises(KeyError):
        fit("ellipse", pts)
