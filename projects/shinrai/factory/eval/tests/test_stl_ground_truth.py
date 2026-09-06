"""Multi-body truths and compound stems — the 3d_* corpus (2026-09-07).

The customer's STLs for the new pairs are NESTS: every plate on the fax in one file,
the flange and the gusset side by side, three brackets in one export. One bbox+volume
against such a file can never pass, whatever the pipeline did. So the truth is split
into connected bodies and OUR solid is scored against the body it matches best.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stl_ground_truth import (  # noqa: E402
    compare_multibody,
    metrics,
    read_stl,
    split_bodies,
)
from run_stl_gate import find_pairs  # noqa: E402


def _box(x0, y0, z0, w, h, d):
    """12 outward-facing triangles of an axis-aligned box."""
    x1, y1, z1 = x0 + w, y0 + h, z0 + d
    p = {
        "a": (x0, y0, z0), "b": (x1, y0, z0), "c": (x1, y1, z0), "d": (x0, y1, z0),
        "e": (x0, y0, z1), "f": (x1, y0, z1), "g": (x1, y1, z1), "h": (x0, y1, z1),
    }
    faces = [
        ("a", "c", "b"), ("a", "d", "c"),  # bottom (-z)
        ("e", "f", "g"), ("e", "g", "h"),  # top (+z)
        ("a", "b", "f"), ("a", "f", "e"),  # front (-y)
        ("b", "c", "g"), ("b", "g", "f"),  # right (+x)
        ("c", "d", "h"), ("c", "h", "g"),  # back (+y)
        ("d", "a", "e"), ("d", "e", "h"),  # left (-x)
    ]
    return [tuple(p[k] for k in f) for f in faces]


def _write_ascii(path: Path, tris) -> Path:
    lines = ["solid t"]
    for a, b, c in tris:
        lines.append("facet normal 0 0 0\nouter loop")
        for v in (a, b, c):
            lines.append(f"vertex {v[0]} {v[1]} {v[2]}")
        lines.append("endloop\nendfacet")
    lines.append("endsolid t")
    path.write_text("\n".join(lines))
    return path


def test_split_bodies_finds_two_separated_boxes(tmp_path: Path) -> None:
    nest = _write_ascii(tmp_path / "nest.stl", _box(0, 0, 0, 100, 50, 6) + _box(500, 0, 0, 30, 30, 9))
    bodies = split_bodies(read_stl(nest))
    assert len(bodies) == 2
    sizes = sorted(len(b) for b in bodies)
    assert sizes == [12, 12]


def test_single_body_is_one_component(tmp_path: Path) -> None:
    one = _write_ascii(tmp_path / "one.stl", _box(0, 0, 0, 100, 50, 6))
    assert len(split_bodies(read_stl(one))) == 1


def test_compare_multibody_scores_against_the_matching_body(tmp_path: Path) -> None:
    truth = _write_ascii(
        tmp_path / "truth.stl",
        _box(0, 0, 0, 100, 50, 6) + _box(500, 0, 0, 30, 30, 9),
    )
    # Our solid is the small box, modelled at the origin (no nesting offset).
    ours = _write_ascii(tmp_path / "ours.stl", _box(0, 0, 0, 30, 30, 9))
    result = compare_multibody(ours, truth)
    assert result["pass"] is True
    assert result["truth_bodies"] == 2
    assert result["matched_truth_body"]["bounds_mm"] == [30.0, 30.0, 9.0]
    assert result["ours_bodies"] == 1
    # the OTHER truth body is reported, not silently dropped
    assert len(result["unmatched_truth_bodies"]) == 1


def test_compare_multibody_fails_when_no_body_matches(tmp_path: Path) -> None:
    truth = _write_ascii(tmp_path / "truth.stl", _box(0, 0, 0, 100, 50, 6) + _box(500, 0, 0, 30, 30, 9))
    ours = _write_ascii(tmp_path / "ours.stl", _box(0, 0, 0, 70, 70, 2))
    result = compare_multibody(ours, truth)
    assert result["pass"] is False
    assert result["findings"]


def test_compare_multibody_single_body_truth_matches_legacy_compare(tmp_path: Path) -> None:
    truth = _write_ascii(tmp_path / "truth.stl", _box(0, 0, 0, 100, 50, 6))
    ours = _write_ascii(tmp_path / "ours.stl", _box(-50, -25, 0, 100, 50, 6))
    result = compare_multibody(ours, truth)
    assert result["pass"] is True
    assert result["truth_bodies"] == 1


def test_metrics_of_body_is_translation_invariant() -> None:
    a = _box(0, 0, 0, 100, 50, 6)
    b = _box(500, 300, 20, 100, 50, 6)
    from stl_ground_truth import metrics_of_triangles
    ma, mb = metrics_of_triangles(a), metrics_of_triangles(b)
    assert ma.bounds_mm == mb.bounds_mm
    assert abs(ma.volume_mm3 - mb.volume_mm3) < 1e-6
    assert abs(ma.volume_mm3 - 100 * 50 * 6) < 1e-6


def test_find_pairs_resolves_compound_and_page_stems(tmp_path: Path) -> None:
    for name in (
        "3d_1 - Copy.stl", "3d_1.png",
        "3d_3_1_2_3.stl", "3d_3_1.png", "3d_3_2.png", "3d_3_3.png",
        "3d_4.stl", "3d_4.png", "3d_4_1.png",
        "easy_drawing_1.stl", "easy_drawing_1.pdf",
        "orphan.png",
    ):
        (tmp_path / name).write_bytes(b"x")
    pairs, unpaired = find_pairs(tmp_path)
    got = {d.name: t.name for d, t in pairs}
    assert got == {
        "3d_1.png": "3d_1 - Copy.stl",
        "3d_3_1.png": "3d_3_1_2_3.stl",
        "3d_3_2.png": "3d_3_1_2_3.stl",
        "3d_3_3.png": "3d_3_1_2_3.stl",
        "3d_4.png": "3d_4.stl",
        "3d_4_1.png": "3d_4.stl",
        "easy_drawing_1.pdf": "easy_drawing_1.stl",
    }
    assert [p.name for p in unpaired] == ["orphan.png"]
