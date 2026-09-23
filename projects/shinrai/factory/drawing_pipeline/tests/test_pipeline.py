"""#10 — one named funnel over the stages that exist. Later stages still run."""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

import numpy as np
import pytest

from drawing_pipeline.pipeline import FUNCTIONS, STAGES, call


def _blank(h=200, w=220):
    return np.full((h, w), 255, dtype=np.uint8)


def _circle_page():
    import cv2

    page = _blank()
    cv2.circle(page, (100, 100), 18, 0, 2)
    return page


def test_the_colour_channel_reaches_stage_3_in_rgb_order(tmp_path):
    """§4A.3 — `annotations.py` and `stamps.py` both read `rgb[..., 0]` as
    RED. `cv2.imread` returns BGR, so without the conversion at this
    boundary red ink is invisible and blue ink is read as a correction
    mark. Swap the channels back and this goes red."""
    import cv2

    page = np.full((60, 80, 3), 255, dtype=np.uint8)
    page[10:30, 10:30] = (30, 30, 220)  # BGR on disk == RGB (220, 30, 30), red
    source = tmp_path / "red.png"
    cv2.imwrite(str(source), page)
    out = call(
        "pipeline.run",
        "job_rgb",
        source=source,
        out_dir=tmp_path / "out",
        pages=(),
        readers={"read_page": lambda *_a: (), "read_sheet": lambda *_a: {}},
    )
    pixel = out["pages"][0]["rgb"][20, 20]
    assert int(pixel[0]) > 180, "channel 0 must be RED"
    assert int(pixel[2]) < 80, "channel 2 must be BLUE"


def test_pipeline_is_a_named_table():
    assert tuple(STAGES) == (
        "render",
        "read",
        "measure",
        "assemble",
        "interpret",
        "bind",
        "represent",
        "build",
        "verify",
        "deliver",
    )
    assert tuple(FUNCTIONS) == ("pipeline.run",) + tuple(f"pipeline.{name}" for name in STAGES)


def test_unknown_stage_is_keyerror():
    with pytest.raises(KeyError):
        call("pipeline.crop")


def test_nine_stages_always_run_on_injected_ocr():
    page = _circle_page()
    ocr = ({"id": "ocr_001", "text": "φ12", "normalized_text": "φ12", "bbox": (40.0, 8.0, 72.0, 26.0)},)
    span = ((100.0, 80.0), (56.0, 26.0))
    out = call(
        "pipeline.run",
        "job_1",
        pages=({"gray": page, "binary": page, "ocr": ocr, "spans": (span,), "dpi": 200.0},),
    )
    assert out["package"]["pages"]
    assert out["package"]["parts"]
    assert out["pages"][0]["measure"]
    bound = tuple(hole for hole in out["package"]["pages"][0]["holes"] if hole.get("diameter_mm") == 12.0)
    assert bound
    assert out["features"]
    assert "bbox" not in out["features"][0]
    assert out["interpret_errors"] == ()
    assert out["ir"]["features"]
    assert out["ir"]["features"][0]["kind"] == "feature"
    assert "center" in out["ir"]["features"][0]
    assert "dimensions" in out["ir"]
    assert "relationships" in out["ir"]
    assert "constraints" in out["ir"]
    types = tuple(item.get("feature_type") for item in out["ir"]["features"])
    assert "hole_pattern" in types or "hole" in types
    for item in out["ir"]["features"]:
        assert item.get("bbox") != [0, 0, 1, 1]
        assert "bbox" not in item or item["bbox"] != [0, 0, 1, 1]
    assert set(out["cad"]) >= {"solve", "standards", "sheetmetal", "tree", "solids"}
    # CHANGED 2026-09-22 (P6). This used to assert the page builds NOTHING,
    # and it did: the ink sized the outline in pixels and nothing turned
    # those into millimetres, so `_box` returned None and Stage 7 emitted
    # no solid — silently, because `topology` then reported `skipped`.
    # `Always emit CAD` is a standing rule; Stage 8 now repairs the missing
    # extent from the hole's own read `φ12` and the part is built, flagged
    # `best_estimate` with what remains unproven.
    assert out["cad"]["solids"], "always emit: a page that reads a diameter can be built"
    assert tuple(row["operator"] for row in out["repairs"]) == ("best_estimate_extent",)
    outline = next(f for f in out["ir"]["features"] if f.get("feature_type") == "outline")
    assert outline["params"]["extent_source"] == "hole_handshake"
    assert outline["params"]["best_estimate"] is True
    assert "cam_records" not in out["cad"]
    assert out["verify_report"]["status"] == "proposed"
    assert isinstance(out["cam_records"], tuple)
    assert "checks" in out["verify_report"]


def test_injected_ask_fills_features_without_a_bbox():
    page = _circle_page()
    ocr = ({"id": "ocr_001", "text": "φ12", "normalized_text": "φ12", "bbox": (40.0, 8.0, 72.0, 26.0)},)
    span = ((100.0, 80.0), (56.0, 26.0))

    def ask(package_page=None, page=None, **_k):
        src = package_page or page or {}
        holes = tuple(item["id"] for item in (src.get("holes") or ()) if item.get("id"))
        texts = tuple(item["id"] for item in (src.get("ocr") or ()) if item.get("id"))
        return (
            {
                "feature_type": "hole",
                "geometry_refs": holes[:1],
                "linked_ocr": texts[:1],
                "bbox": [0, 0, 1, 1],
                "center": [100, 100],
            },
        )

    out = call(
        "pipeline.run",
        "job_ask",
        pages=({"gray": page, "binary": page, "ocr": ocr, "spans": (span,), "dpi": 200.0},),
        ask=ask,
    )
    assert out["features"]
    assert out["features"][0]["feature_type"] == "hole"
    assert out["features"][0]["geometry_refs"]
    assert "bbox" not in out["features"][0]
    assert "center" not in out["features"][0]
    assert out["ir"]["features"][0]["kind"] == "feature"
    assert out["ir"]["features"][0]["center"]
    assert "bbox" not in out["ir"]["features"][0] or out["ir"]["features"][0]["bbox"] != [0, 0, 1, 1]
    assert "dimensions" in out["ir"]
    assert "relationships" in out["ir"]
    assert "constraints" in out["ir"]
    assert set(out["cad"]) >= {"solve", "standards", "sheetmetal", "tree", "solids"}
    assert out["cad"]["solids"] == ()
    assert out["verify_report"]["status"] == "proposed"


def test_stub_readers_drive_read_then_assemble():
    page = _circle_page()
    readers = {
        "read_page": lambda t, e, img: ({"text": "φ12", "bbox": (40.0, 8.0, 72.0, 26.0)},),
        "read_sheet": lambda t, e, sheet: {0: "φ12"},
    }
    out = call("pipeline.run", "job_read", pages=({"gray": page, "binary": page, "dpi": 200.0},), readers=readers)
    ocr = out["package"]["pages"][0]["ocr"]
    assert ocr
    assert any("φ12" in (item.get("text") or item.get("original_text") or "") for item in ocr)
    assert out["package"]["parts"]


def test_a_page_error_does_not_fail_the_document():
    page = _circle_page()
    out = call(
        "pipeline.run",
        "job_iso",
        pages=(
            {"gray": page, "binary": page, "ocr": ({"id": "ocr_ok", "text": "φ12", "bbox": (40, 8, 72, 26)},)},
            {"page_id": "page_bad"},
        ),
    )
    assert out["package"] is not None
    assert len(out["package"]["pages"]) >= 1


def test_png_render_feeds_assemble(tmp_path: Path):
    import cv2

    source = tmp_path / "part.png"
    cv2.imwrite(str(source), _circle_page())
    ocr = ({"id": "ocr_001", "text": "①", "bbox": (10.0, 10.0, 24.0, 28.0)},)
    out = call(
        "pipeline.run",
        "job_png",
        source=source,
        out_dir=tmp_path / "out",
        pages=(),
        readers={
            "read_page": lambda t, e, img: ({"text": "①", "bbox": (10.0, 10.0, 24.0, 28.0)},),
            "read_sheet": lambda t, e, sheet: {0: "①"},
        },
    )
    del ocr
    assert out["pages"][0]["gray"] is not None
    assert out["pages"][0]["measure"]
    assert out["package"]["pages"]
    assert out["package"]["parts"]


def test_pipeline_has_no_crop_and_stays_a_thin_spine():
    """The cap guards against LOGIC accumulating here, not against stages.

    It was 200 when the spine had nine stages. S5b BIND makes ten, each
    costing about five lines, and the number is raised to say so rather
    than met by deleting blank lines — a guard quietly squeezed past is
    worse than one that moved for a stated reason. The teeth are below:
    no crop, and no branching at all. Those do not move."""
    import drawing_pipeline.pipeline as mod

    src = inspect.getsource(mod)
    tree = ast.parse(src)
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    names |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    names |= {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    assert "crop" not in names
    assert src.count("\n") < 210
    assert len([node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]) < 30
    forbidden = (ast.If, ast.IfExp, ast.While, ast.Break, ast.Continue)
    hits = [node for node in ast.walk(tree) if isinstance(node, forbidden)]
    assert hits == [], ast.dump(hits[0]) if hits else ""


def test_represent_rebuilds_edited_features_without_interpret(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("interpret must not run")

    monkeypatch.setattr("drawing_pipeline.semantic.call", boom)
    job = {
        "package": {
            "pages": (
                {
                    "page_id": "page_001",
                    "ocr": (),
                    "holes": ({"id": "h1", "center_px": (40.0, 60.0)},),
                    "page_notes": (),
                    "geometry": {},
                    "scale": {},
                    "spatial": (),
                    "links": (),
                },
            )
        },
        "features": (
            {"feature_type": "hole", "geometry_refs": ("h1",), "linked_ocr": (), "bbox": [0, 0, 1, 1]},
        ),
    }
    out = call("pipeline.represent", job)
    assert out["ir"]["features"][0]["kind"] == "feature"
    assert out["ir"]["features"][0]["center"] == (40.0, 60.0)
    assert "dimensions" in out["ir"]
    assert "relationships" in out["ir"]
    assert "constraints" in out["ir"]
    assert out["ir"]["features"][0].get("bbox") != [0, 0, 1, 1]


def test_pipeline_build_fills_cad_and_leaves_cam_to_deliver():
    job = {
        "ir": {
            "features": ({"id": "h1", "center": (8.0, 9.0), "feature_type": "hole"},),
            "dimensions": (
                {"id": "d_ref", "original_text": "(46)", "driving": False, "value_mm": 46.0, "geometry_refs": ("h1",)},
            ),
            "constraints": (
                {"type": "dimension", "members": ("h1",), "dimension_id": "d_ref", "driving": False, "value_mm": 46.0},
            ),
        },
        "package": {},
    }
    out = call("pipeline.build", job)
    assert set(out["cad"]) >= {"solve", "standards", "sheetmetal", "tree", "solids"}
    assert 46.0 not in (out["cad"]["solve"].get("residual_values") or ())
    assert "cam_records" not in out["cad"]


def test_cam_dialog_page_completes_measure_but_is_not_a_part():
    page = _circle_page()
    ocr = (
        {
            "id": "ocr_dlg",
            "text": "パターン作図",
            "normalized_text": "パターン作図",
            "bbox": (10.0, 10.0, 80.0, 24.0),
        },
    )
    out = call(
        "pipeline.run",
        "job_dialog",
        pages=({"gray": page, "binary": page, "ocr": ocr, "dpi": 200.0},),
        plugin="cpu",
    )
    measured = out["pages"][0]["measure"]
    assert out["pages"][0]["page_role"] == "cam_screenshot"
    assert out["package"]["pages"][0]["page_role"] == "cam_screenshot"
    assert isinstance(measured.get("skew"), dict)
    assert "radon" in measured["skew"]
    assert out["package"]["parts"] == ()


def test_live_original_read_seeds_dialog_then_runs_the_ladder(monkeypatch):
    import drawing_pipeline.pipeline as pipeline_mod

    page = _circle_page()
    called = []

    def fake_ocr(name, *args, **kwargs):
        called.append(name)
        if name == "read.cached":
            # P1 wrapped READ in the result cache. Uncached it is a straight
            # pass-through, so run the thunk and let the order below stand.
            return args[2]()
        if name == "live.original":
            return {
                "paddle": (
                    {
                        "text": "パターン作図",
                        "engine": "paddle",
                        "bbox": (10.0, 10.0, 90.0, 28.0),
                    },
                ),
                "paddle_en": (),
                "uocr": (),
                "calls": (),
            }
        raise AssertionError(f"unexpected OCR call {name}")

    monkeypatch.setattr(pipeline_mod, "ocr_call", fake_ocr)

    def fake_ladder(seeded, _job):
        called.append("refiner.run_ladder")
        assert seeded["paddle"][0]["text"] == "パターン作図"
        return {
            **seeded,
            "ocr": (
                {
                    "id": "ocr_dlg",
                    "text": "パターン作図",
                    "normalized_text": "パターン作図",
                    "bbox": (10.0, 10.0, 90.0, 28.0),
                },
            ),
        }

    monkeypatch.setattr(pipeline_mod, "_ladder_read", fake_ladder)
    out = pipeline_mod.read(
        {
            "pages": (
                {
                    "page_id": "page_002",
                    "page_number": 2,
                    "gray": page,
                    "binary": page,
                    "rgb": page,
                },
            ),
            "readers": None,
            "paddle_url": "http://paddle:1",
            "uocr_url": "",
        }
    )
    assert called == ["read.cached", "live.original", "refiner.run_ladder"]
    assert out["pages"][0]["page_role"] == "cam_screenshot"
    assert out["pages"][0]["ocr"][0]["text"] == "パターン作図"


def test_clean_whole_page_ocr_seeds_and_still_runs_the_treatment_ladder(monkeypatch):
    import drawing_pipeline.pipeline as pipeline_mod

    page = _circle_page()
    called = []

    def fake_ocr(name, *args, **kwargs):
        called.append(name)
        if name == "read.cached":
            # P1 wrapped READ in the result cache. Uncached it is a straight
            # pass-through, so run the thunk and let the order below stand.
            return args[2]()
        if name == "live.original":
            return {
                "paddle": (
                    {"text": "306", "engine": "paddle", "bbox": (20, 160, 60, 180)},
                    {"text": "3-φ12長穴", "engine": "paddle", "bbox": (150, 80, 210, 100)},
                ),
                "paddle_en": (
                    {"text": "306", "engine": "paddle_en", "bbox": (20, 160, 60, 180)},
                    {"text": "3-12", "engine": "paddle_en", "bbox": (150, 80, 190, 100)},
                ),
                "uocr": (),
                "calls": (),
            }
        raise AssertionError(f"unexpected OCR call {name}")

    monkeypatch.setattr(pipeline_mod, "ocr_call", fake_ocr)

    def fake_ladder(seeded, _job):
        called.append("refiner.run_ladder")
        assert len(seeded["paddle"]) == 2
        assert len(seeded["paddle_en"]) == 2
        return {
            **seeded,
            "ocr": (
                {
                    "id": "ocr_w",
                    "text": "306",
                    "normalized_text": "306",
                    "bbox": (20.0, 160.0, 60.0, 180.0),
                },
                {
                    "id": "ocr_slot",
                    "text": "3-φ12長穴",
                    "normalized_text": "3-φ12長穴",
                    "bbox": (150.0, 80.0, 210.0, 100.0),
                },
            ),
        }

    monkeypatch.setattr(pipeline_mod, "_ladder_read", fake_ladder)
    out = pipeline_mod.read(
        {
            "pages": (
                {
                    "page_id": "page_001",
                    "page_number": 1,
                    "gray": page,
                    "binary": page,
                    "rgb": page,
                },
            ),
            "readers": None,
            "paddle_url": "http://paddle:1",
            "uocr_url": "",
        }
    )
    assert called == ["read.cached", "live.original", "refiner.run_ladder"]
    assert out["pages"][0]["page_role"] == "drawing"
    assert {row["text"] for row in out["pages"][0]["ocr"]} >= {"306", "3-φ12長穴"}


def _plate_page():
    import cv2

    page = _blank(200, 400)
    cv2.rectangle(page, (20, 40), (380, 160), 0, 3)
    return page


def test_easy_nam_shape_completes_every_stage_on_drawing_and_dialog():
    drawing = _plate_page()
    dialog = _blank()
    asked = []

    def ask(package_page=None, page=None, **_k):
        src = package_page or page or {}
        asked.append(src.get("page_id") or src.get("page_role"))
        texts = {item.get("id"): item.get("text") or item.get("original_text") for item in (src.get("ocr") or ())}
        if any("パターン" in (text or "") for text in texts.values()):
            return (
                {
                    "feature_type": "title_block",
                    "role": "feature",
                    "geometry_refs": (),
                    "linked_ocr": tuple(texts),
                },
            )
        outlines = tuple(
            item.get("id")
            for item in ((src.get("geometry") or {}).get("outlines") or ())
            if item.get("id")
        ) or ("outline_1",)
        outline = outlines[0]
        return (
            {"feature_type": "outline", "geometry_refs": (outline,), "linked_ocr": ()},
            {"feature_type": "dimension", "role": "width", "geometry_refs": (outline,), "linked_ocr": ("ocr_w",)},
            {"feature_type": "dimension", "role": "height", "geometry_refs": (outline,), "linked_ocr": ("ocr_h",)},
            {"feature_type": "dimension", "role": "thickness", "geometry_refs": (outline,), "linked_ocr": ("ocr_t",)},
        )

    out = call(
        "pipeline.run",
        "job_nam",
        pages=(
            {
                "page_id": "page_001",
                "gray": drawing,
                "binary": drawing,
                "dpi": 200.0,
                "ocr": (
                    {"id": "ocr_w", "text": "306", "original_text": "306", "normalized_text": "306", "bbox": (180.0, 164.0, 230.0, 184.0)},
                    {"id": "ocr_h", "text": "50", "original_text": "50", "normalized_text": "50", "bbox": (4.0, 80.0, 24.0, 110.0)},
                    {"id": "ocr_t", "text": "SS16t", "original_text": "SS16t", "normalized_text": "SS16t", "bbox": (30.0, 8.0, 90.0, 26.0)},
                    {"id": "ocr_slot", "text": "3-φ12長穴", "original_text": "3-φ12長穴", "normalized_text": "3-φ12長穴", "bbox": (150.0, 70.0, 230.0, 90.0)},
                ),
            },
            {
                "page_id": "page_002",
                "gray": dialog,
                "binary": dialog,
                "dpi": 200.0,
                "ocr": (
                    {
                        "id": "ocr_dlg",
                        "text": "パターン作図",
                        "original_text": "パターン作図",
                        "normalized_text": "パターン作図",
                        "bbox": (10.0, 10.0, 90.0, 28.0),
                    },
                ),
            },
        ),
        ask=ask,
    )
    assert asked == ["page_001", "page_002"]
    assert out["pages"][0]["page_role"] == "drawing"
    assert out["pages"][1]["page_role"] == "cam_screenshot"
    assert isinstance(out["pages"][0]["measure"].get("skew"), dict)
    assert isinstance(out["pages"][1]["measure"].get("skew"), dict)
    assert len(out["package"]["parts"]) == 1
    values = {item.get("value_mm") for item in out["ir"]["dimensions"]}
    assert {306.0, 50.0, 16.0} <= values
    outline = next(item for item in out["ir"]["features"] if item.get("feature_type") == "outline")
    assert outline["params"]["width_mm"] == 306.0
    assert outline["params"]["height_mm"] == 50.0
    assert outline["params"]["thickness_mm"] == 16.0
    checks = tuple((out["verify_report"] or {}).get("checks") or ())
    solids = tuple((out["cad"] or {}).get("solids") or ())
    assert solids or checks, "the verifier must construct a solid or say why not"
