"""Stage 9 DELIVER. cam_records is primary. Missing OCCT / ezdxf is empty files."""
from __future__ import annotations

import json

from drawing_pipeline.cad import call


def test_deliver_emits_cam_records_and_bom():
    job = {
        "ir": {
            "features": (
                {"id": "o1", "feature_type": "outline", "params": {"width_mm": 306.0, "height_mm": 50.0}},
                {
                    "id": "hpat",
                    "feature_type": "hole_pattern",
                    "params": {
                        "count": 3,
                        "pitch_mm": 143.0,
                        "offset_x_mm": 10.0,
                        "offset_y_mm": -10.0,
                        "diameter_mm": 12.0,
                    },
                },
            ),
            "dimensions": ({"original_text": "3-M12", "geometry_refs": ("hpat",)},),
        },
        "package": {"material": "SPHC", "thickness_mm": 3.2},
        "cad": {},
    }
    out = call("cad.deliver", job)
    assert any(item["primitive"] == "circle" and item["dia"] == 10.3 for item in out["cam_records"])
    assert out["bom"]["material"] == "SPHC"
    assert out["bom"]["thickness_mm"] == 3.2
    assert "pmi" in out
    assert out["artifacts"].get("model.step") in (None, (), "")


def test_pmi_reads_resolved_standards_from_build():
    ir = {
        "features": ({"id": "h1", "feature_type": "hole", "params": {"diameter_mm": 8.0}},),
        "dimensions": ({"original_text": "M8", "geometry_refs": ("h1",)},),
        "constraints": (),
    }
    cad = call("cad.build", ir, package={})
    out = call("cad.deliver", {"ir": ir, "cad": cad, "package": {}})
    assert any(row.get("tap_drill_mm") == 6.75 for row in out["pmi"])
    assert out["artifacts"]["pmi.json"] == out["pmi"]


import math


def _job(parts=()):
    return {
        "ir": {
            "features": (
                {"id": "o1", "feature_type": "outline", "params": {"width_mm": 306.0, "height_mm": 50.0}},
                {"id": "h1", "feature_type": "hole_pattern",
                 "params": {"count": 3, "diameter_mm": 12.0}},
            ),
            "dimensions": (),
        },
        "package": {"material": "SPHC", "thickness_mm": 3.2, "parts": parts},
        "cad": {},
    }


def test_four_identical_plates_are_one_bom_row_at_quantity_four():
    """§11.7: 'Four identical plates are one row at qty 4.' Quantity was
    absent from the BOM entirely, and it is what the shop is quoting."""
    out = call("cad.deliver", _job(parts=(
        {"part_id": "part_A", "label": "①", "quantity": 4, "pages": ("page_001",),
         "union_evidence": ("label:①",)},
    )))
    rows = out["document_bom"]
    assert len(rows) == 1
    assert rows[0]["quantity"] == 4
    assert rows[0]["part_id"] == "part_A"
    assert rows[0]["material"] == "SPHC"


def test_every_part_gets_its_own_bom_row():
    out = call("cad.deliver", _job(parts=(
        {"part_id": "part_A", "quantity": 4}, {"part_id": "part_B", "quantity": 1},
    )))
    assert tuple(r["part_id"] for r in out["document_bom"]) == ("part_A", "part_B")
    assert tuple(r["quantity"] for r in out["document_bom"]) == (4, 1)


def test_parts_json_carries_the_union_evidence():
    """§4.4a keeps union_evidence so 'a wrong grouping is inspectable
    rather than mysterious' — dropping it here would defeat that."""
    out = call("cad.deliver", _job(parts=(
        {"part_id": "part_B", "label": "②", "quantity": 2, "pages": ("page_002", "page_003"),
         "union_evidence": ("label:②", "sheet_continuation")},
    )))
    row = out["parts"][0]
    assert row["union_evidence"] == ("label:②", "sheet_continuation")
    assert row["pages"] == ("page_002", "page_003")
    assert out["artifacts"]["parts.json"] == out["parts"]


def test_cut_length_is_the_outline_plus_every_hole():
    out = call("cad.deliver", _job())
    want = 2.0 * (306.0 + 50.0) + math.pi * 12.0 * 3
    assert abs(out["bom"]["cut_length_mm"] - want) < 1e-3


def test_kernel_artifacts_stay_empty_when_there_is_no_solid():
    """STEP / STL still need a body. A drawing does not — it is regenerated
    from the IR the shop already programmed."""
    out = call("cad.deliver", _job())
    for name in ("document.step", "model.stl", "model.step", "formed.step"):
        assert name in out["artifacts"]
        assert out["artifacts"][name] == ()


def test_the_derived_drawing_is_regenerated_from_the_ir():
    """§11.7: views + the dimensions we read, generated from the model.
    No solid yet, so the IR outline is the model."""
    out = call("cad.deliver", _job())
    svg = out["artifacts"]["drawing.svg"]
    pdf = out["artifacts"]["drawing.pdf"]
    png = out["artifacts"]["preview.png"]
    assert "<svg" in svg
    assert "306" in svg and "50" in svg
    assert pdf.startswith(b"%PDF") or (isinstance(pdf, dict) and (pdf.get("pdf") or b"").startswith(b"%PDF"))
    raw = png if isinstance(png, (bytes, bytearray)) else png.get("png")
    assert raw.startswith(b"\x89PNG")


def test_document_bom_json_is_the_document_bom_rows():
    out = call("cad.deliver", _job(parts=(
        {"part_id": "part_A", "label": "①", "quantity": 4},
    )))
    assert out["artifacts"]["document.bom.json"] == out["document_bom"]
    assert out["artifacts"]["cam_records.json"] == out["cam_records"]


def test_each_part_gets_its_own_step_and_dxf():
    """§11.7: everything above is emitted per part. Quantity 4 is still
    one file, not four copies."""
    ir = {
        "features": (
            {"id": "o1", "feature_type": "outline", "part_id": "part_A",
             "params": {"width_mm": 10.0, "height_mm": 20.0, "thickness_mm": 3.2}},
            {"id": "o2", "feature_type": "outline", "part_id": "part_B",
             "params": {"width_mm": 30.0, "height_mm": 20.0, "thickness_mm": 3.2}},
        ),
        "dimensions": (),
        "constraints": (),
    }
    pkg = {
        "material": "SPHC",
        "thickness_mm": 3.2,
        "parts": (
            {"part_id": "part_A", "label": "①", "quantity": 4},
            {"part_id": "part_B", "label": "②", "quantity": 1},
        ),
    }
    cad = call("cad.build", ir, package=pkg)
    out = call("cad.deliver", {"ir": ir, "cad": cad, "package": pkg})
    files = out["artifacts"]["parts"]
    assert set(files) == {"part_A", "part_B"}
    assert files["part_A"]["flat.dxf"]["blank_mm"][0] == 10.0
    assert files["part_B"]["flat.dxf"]["blank_mm"][0] == 30.0
    assert files["part_A"]["model.step"]["ok"] is True
    assert files["part_B"]["model.step"]["ok"] is True
    assert files["part_A"]["model.step"] != files["part_B"]["model.step"]
    assert files["part_A"]["formed.step"] == files["part_A"]["model.step"]


def test_document_step_is_a_nest_not_an_assembly():
    ir = {
        "features": (
            {"id": "o1", "feature_type": "outline", "part_id": "part_A",
             "params": {"width_mm": 10.0, "height_mm": 20.0, "thickness_mm": 3.2}},
            {"id": "o2", "feature_type": "outline", "part_id": "part_B",
             "params": {"width_mm": 30.0, "height_mm": 20.0, "thickness_mm": 3.2}},
        ),
        "dimensions": (),
        "constraints": (),
    }
    pkg = {
        "material": "SPHC",
        "thickness_mm": 3.2,
        "parts": (
            {"part_id": "part_A", "quantity": 1},
            {"part_id": "part_B", "quantity": 1},
        ),
    }
    cad = call("cad.build", ir, package=pkg)
    out = call("cad.deliver", {"ir": ir, "cad": cad, "package": pkg})
    nest = out["artifacts"]["document.step"]
    assert nest != ()
    assert nest["ok"] is True
    assert nest["schema"] == "AP242"
    assert (nest.get("step") or "").startswith("ISO-10303-21;")
    assert out["artifacts"]["document.drawing.pdf"] != ()
    pdf = out["artifacts"]["document.drawing.pdf"]
    raw = pdf if isinstance(pdf, (bytes, bytearray)) else pdf.get("pdf")
    assert raw.startswith(b"%PDF")


def test_model_stl_is_written_when_the_solid_exists():
    ir = {
        "features": (
            {"id": "o1", "feature_type": "outline",
             "params": {"width_mm": 10.0, "height_mm": 20.0, "thickness_mm": 3.2}},
        ),
        "dimensions": (),
        "constraints": (),
    }
    cad = call("cad.build", ir, package={"material": "SPHC", "thickness_mm": 3.2})
    out = call("cad.deliver", {"ir": ir, "cad": cad, "package": {"material": "SPHC", "thickness_mm": 3.2}})
    stl = out["artifacts"]["model.stl"]
    raw = stl if isinstance(stl, (bytes, bytearray)) else stl.get("stl")
    assert raw[:5] == b"solid" or raw[:80].find(b"solid") != -1 or len(raw) > 80
    assert out["artifacts"]["preview.png"] != ()


def test_out_dir_writes_the_shop_files(tmp_path):
    ir = {
        "features": (
            {"id": "o1", "feature_type": "outline", "part_id": "part_A",
             "params": {"width_mm": 10.0, "height_mm": 20.0, "thickness_mm": 3.2}},
        ),
        "dimensions": ({"original_text": "10", "value_mm": 10.0, "geometry_refs": ("o1",)},),
        "constraints": (),
    }
    pkg = {"material": "SPHC", "thickness_mm": 3.2, "parts": ({"part_id": "part_A", "quantity": 2},)}
    cad = call("cad.build", ir, package=pkg)
    call("cad.deliver", {"ir": ir, "cad": cad, "package": pkg, "out_dir": tmp_path})
    assert (tmp_path / "cam_records.json").exists()
    assert (tmp_path / "document.bom.json").exists()
    assert (tmp_path / "drawing.svg").exists()
    assert (tmp_path / "ir.json").exists()
    assert (tmp_path / "job.json").exists()
    assert json.loads((tmp_path / "job.json").read_text(encoding="utf-8"))["pipeline"] == "drawing_pipeline"
    assert (tmp_path / "parts" / "part_A" / "model.step").exists()
    assert (tmp_path / "parts" / "part_A" / "flat.dxf").exists()
    assert not (tmp_path / "missing.stl").exists()
    step = (tmp_path / "parts" / "part_A" / "model.step").read_text(encoding="utf-8", errors="replace")
    assert step.startswith("ISO-10303-21;")
    assert (tmp_path / "parts" / "part_A" / "model.stl").stat().st_size > 80


def test_deliver_emits_model_step_when_the_solid_exists():
    ir = {
        "features": (
            {
                "id": "o1",
                "feature_type": "outline",
                "params": {"width_mm": 10.0, "height_mm": 20.0, "thickness_mm": 3.2},
            },
        ),
        "dimensions": (),
        "constraints": (),
    }
    cad = call("cad.build", ir, package={"material": "SPHC", "thickness_mm": 3.2})
    out = call("cad.deliver", {"ir": ir, "cad": cad, "package": {"material": "SPHC", "thickness_mm": 3.2}})
    step = out["artifacts"]["model.step"]
    assert step != ()
    assert step["ok"] is True
    assert step["schema"] == "AP242"
    assert (step.get("step") or "").startswith("ISO-10303-21;")
    assert out["artifacts"]["formed.step"] == step
    assert out["artifacts"]["bom.json"] == out["bom"]
