"""Every vision-side switch reader honours a per-job override."""
from __future__ import annotations

import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import callout_reread  # noqa: E402
import extract_eud  # noqa: E402
import extract_eud_multipass  # noqa: E402
import pipeline_a  # noqa: E402
import reprojection_masks  # noqa: E402
import sketchir_grammar  # noqa: E402
import vector_pdf  # noqa: E402
import view_crops  # noqa: E402
from factory_kernel.switches import override_switches  # noqa: E402

READERS = {
    "FACTORY_VIEW_CROPS": (view_crops.view_crops_enabled, False, "1", True),
    "FACTORY_CALLOUT_REREAD": (callout_reread.callout_reread_enabled, False, "1", True),
    "FACTORY_EUD": (extract_eud.factory_eud_enabled, False, "1", True),
    "FACTORY_EUD_MULTIPASS": (extract_eud_multipass.factory_eud_multipass_enabled, False, "1", True),
    "FACTORY_EDGE_SCORER": (reprojection_masks.edge_scorer_enabled, False, "1", True),
    "FACTORY_EXTENT_BINDING": (pipeline_a.extent_binding_enabled, True, "0", False),
    "FACTORY_VECTOR_PDF": (vector_pdf.vector_pdf_enabled, True, "0", False),
    "FACTORY_VLM_JSON_SCHEMA": (sketchir_grammar.grammar_mode, "json_schema", "off", "off"),
}


def test_every_reader_honours_the_override(monkeypatch):
    for name in READERS:
        monkeypatch.delenv(name, raising=False)
    for name, (reader, default, raw, expected) in READERS.items():
        assert reader() == default, name
        with override_switches({name: raw}):
            assert reader() == expected, name
        assert reader() == default, name


def test_max_crops_is_switchable(monkeypatch):
    monkeypatch.delenv("FACTORY_VIEW_CROPS_MAX", raising=False)
    with override_switches({"FACTORY_VIEW_CROPS_MAX": "2"}):
        assert view_crops.max_view_crops() == 2
    assert view_crops.max_view_crops() == 4
