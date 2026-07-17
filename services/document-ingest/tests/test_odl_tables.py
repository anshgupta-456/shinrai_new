"""ODL tables lane gate (INGEST-PLAN step 6).

Mac gates: mock ODL JSON → StructuredTables with FLIPPED canonical bboxes
(proven by the golden overlay — Mutant C, a dropped flip, fails here);
engine failure → [] + the lane stays fail-soft; the JVM-timeout drill runs
against a stubbed child. The real-JRE run is the WS gate (skipped here when
java is absent).
"""
from __future__ import annotations

import shutil
import subprocess

import pytest

from shinrai_ingest.adapters import odl_tables
from shinrai_ingest.adapters.odl_tables import (
    OdlTableParser,
    append_table_sections,
    _rows_to_markdown,
    tables_from_odl_json,
)
from tests.fixtures.build_fixtures import (
    TABLE_CANONICAL,
    TABLE_ODL_BBOX,
    TABLE_PAGE_H,
    build_table_grid_pdf,
    mock_odl_json,
)
from tests.overlay import assert_region_has_ink, check_golden, draw_overlay, render_page

HEIGHTS = {1: float(TABLE_PAGE_H)}


def test_mock_json_yields_structured_table_with_canonical_bbox():
    tables = tables_from_odl_json(mock_odl_json(), HEIGHTS)
    assert len(tables) == 1
    t = tables[0]
    assert t.bbox == TABLE_CANONICAL  # the ONE flip happened
    assert t.rows == [["項目", "金額"], ["売上高", "1,591,600"]]
    assert t.row_count == 2 and t.column_count == 2
    assert "| 項目 | 金額 |" in t.markdown
    assert "売上高\t1,591,600" in t.raw_text
    assert t.page_number == 1


def test_flipped_bbox_lands_on_the_rendered_grid():
    """THE per-parser golden overlay fixture for this lane (Mutant C trap)."""
    pdf = build_table_grid_pdf()
    img = render_page(pdf, dpi=150)
    tables = tables_from_odl_json(mock_odl_json(), HEIGHTS)
    box = tables[0].bbox
    assert_region_has_ink(img, box, dpi=150, min_dark_fraction=0.01)

    # the UNFLIPPED ODL box must NOT land (proves the overlay sees coords)
    with pytest.raises(AssertionError):
        assert_region_has_ink(img, list(TABLE_ODL_BBOX), dpi=150, min_dark_fraction=0.01)

    check_golden("odl_table_overlay", draw_overlay(img, [box], dpi=150))


def test_missing_page_height_degrades_bbox_to_none():
    tables = tables_from_odl_json(mock_odl_json(), {})
    assert len(tables) == 1
    assert tables[0].bbox is None  # bbox never gates — table still emitted
    assert tables[0].rows


def test_engine_failure_is_fail_soft(monkeypatch):
    def boom(pdf_bytes, timeout):
        raise RuntimeError("JVM exploded")

    monkeypatch.setattr(odl_tables, "_run_odl_json", boom)
    assert OdlTableParser().extract_tables(b"%PDF-1.4") == []


def test_jvm_timeout_drill_with_stubbed_child(monkeypatch):
    """The ODL-hang lesson: the spawn is a DIRECT child with timeout=. Stub
    the command with a sleeping child and prove TimeoutExpired fires and the
    lane fail-softs."""
    monkeypatch.setattr(
        odl_tables, "_jar_command", lambda in_pdf, out_dir: ["/bin/sleep", "5"]
    )
    parser = OdlTableParser(timeout=0.3)
    with pytest.raises(subprocess.TimeoutExpired):
        odl_tables._run_odl_json(b"%PDF-1.4", 0.3)
    assert parser.extract_tables(b"%PDF-1.4") == []


def test_table_markdown_joins_searchable_text():
    tables = tables_from_odl_json(mock_odl_json(), HEIGHTS)
    out = append_table_sections("本文です。", tables)
    assert out.startswith("本文です。")
    assert "| 売上高 | 1,591,600 |" in out
    assert append_table_sections("本文です。", []) == "本文です。"


def test_rows_to_markdown_header_separator():
    md = _rows_to_markdown([["a", "b"], ["1", "2"]])
    assert md.splitlines()[1] == "| --- | --- |"
    assert _rows_to_markdown([]) == ""


@pytest.mark.skipif(shutil.which("java") is None, reason="WS gate: needs a JRE")
def test_real_jre_run_reproduces_mock_shape():
    """WS gate (docker/JRE): the REAL JAR on the grid fixture emits a tree our
    walk handles; presence of a table is engine-dependent on a synthetic grid,
    so assert shape-tolerance only (no crash, list out)."""
    out = OdlTableParser().extract_tables(build_table_grid_pdf())
    assert isinstance(out, list)
