"""Build-order 12: ISO/JIS lookups. No GD&T. No surface finish."""
from __future__ import annotations

import importlib.util

from drawing_pipeline.cad import call


def test_m8_resolves_pitch_and_tap_drill():
    rows = call("cad.standards", ({"original_text": "M8"},))
    assert rows
    row = rows[0]
    assert row["pitch_mm"] == 1.25
    assert row["tap_drill_mm"] == 6.75
    assert "261" in row["standard"] or "965" in row["standard"]


def test_m8_with_explicit_pitch_keeps_tap_drill():
    rows = call("cad.standards", ({"original_text": "M8×1.25"},))
    assert rows[0]["pitch_mm"] == 1.25
    assert rows[0]["tap_drill_mm"] == 6.75


def test_counted_thread_carries_depth_and_count():
    rows = call("cad.standards", ({"original_text": "2-M6 深10"},))
    assert rows[0]["count"] == 2
    assert rows[0]["pitch_mm"] == 1.0
    assert rows[0]["tap_drill_mm"] == 5.0
    assert rows[0]["depth_mm"] == 10.0


def test_unstated_band_on_12_mm_is_iso_2768_medium():
    rows = call("cad.standards", ({"original_text": "12", "value_mm": 12.0},))
    assert rows
    row = rows[0]
    assert row["standard"].startswith("ISO 2768")
    assert row["grade"] == "中級"
    assert row["nominal_mm"] == 12.0
    assert row["tolerance_mm"] == 0.2


def test_bare_phi12_does_not_require_iso_286():
    rows = call("cad.standards", ({"original_text": "φ12"},))
    standards = tuple(row["standard"] for row in rows)
    assert any(item.startswith("ISO 2768") for item in standards)
    assert not any("286" in item for item in standards)


def test_phi12h7_table_resolves_when_the_fit_is_stated():
    rows = call("cad.standards", ({"original_text": "φ12H7"},))
    assert rows
    row = rows[0]
    assert "286" in row["standard"]
    assert row["nominal_mm"] == 12.0
    assert row["upper_mm"] == 0.018
    assert row["lower_mm"] == 0.0


def test_kiri_and_reamer_keep_count_and_diameter():
    kiri = call("cad.standards", ({"original_text": "2-6.6キリ"},))
    reamer = call("cad.standards", ({"original_text": "3-8リーマ"},))
    assert kiri[0]["count"] == 2
    assert kiri[0]["diameter_mm"] == 6.6
    assert kiri[0]["kind"] == "through_drill"
    assert reamer[0]["count"] == 3
    assert reamer[0]["diameter_mm"] == 8.0
    assert reamer[0]["kind"] == "reamed"


def test_no_gdt_or_surface_finish_modules():
    names = (
        "drawing_pipeline.cad.gd_t",
        "drawing_pipeline.cad.gdt",
        "drawing_pipeline.cad.surface_finish",
        "drawing_pipeline.cad.iso_1101",
        "drawing_pipeline.cad.iso_1302",
    )
    missing = tuple(name for name in names if importlib.util.find_spec(name) is None)
    assert missing == names


def test_m12_tap_drill_is_the_corpus_10_3():
    rows = call("cad.standards", ({"original_text": "3-M12"},))
    assert rows[0]["tap_drill_mm"] == 10.3
    assert rows[0]["pitch_mm"] == 1.75
    assert rows[0]["count"] == 3


def test_phi20g6_resolves_iso_286():
    rows = call("cad.standards", ({"original_text": "φ20g6"},))
    assert rows[0]["standard"] == "ISO 286"
    assert rows[0]["nominal_mm"] == 20.0
    assert rows[0]["upper_mm"] == -0.007
    assert rows[0]["lower_mm"] == -0.020


def test_unknown_thread_size_contributes_nothing():
    rows = call("cad.standards", ({"original_text": "M7"},))
    assert rows == ()


def test_iso_2768_fine_and_coarse_on_12_mm():
    fine = call("cad.standards", ({"original_text": "12 精級", "value_mm": 12.0},))
    coarse = call("cad.standards", ({"original_text": "12", "value_mm": 12.0, "grade": "粗級"},))
    medium = call("cad.standards", ({"original_text": "12", "value_mm": 12.0},))
    assert fine[0]["grade"] == "精級"
    assert fine[0]["tolerance_mm"] == 0.1
    assert coarse[0]["grade"] == "粗級"
    assert coarse[0]["tolerance_mm"] == 0.5
    assert medium[0]["grade"] == "中級"
    assert medium[0]["tolerance_mm"] == 0.2
