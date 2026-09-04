"""switches — a job's override beats the environment, and only for that job."""
from __future__ import annotations

import pytest

from factory_kernel import feature_cap
from factory_kernel.switches import (
    ALLOWED_SWITCHES,
    active_overrides,
    override_switches,
    parse_switch_header,
    switch,
    switch_on,
    switch_overrides_allowed,
)
from factory_kernel.verify import reprojection_gate_mode


def test_override_beats_env_and_is_scoped(monkeypatch):
    monkeypatch.setenv("FACTORY_VIEW_CROPS", "0")
    assert switch("FACTORY_VIEW_CROPS") == "0"
    with override_switches({"FACTORY_VIEW_CROPS": "1"}):
        assert switch("FACTORY_VIEW_CROPS") == "1"
        assert switch_on("FACTORY_VIEW_CROPS", default=False) is True
        assert active_overrides() == {"FACTORY_VIEW_CROPS": "1"}
        with override_switches({"FACTORY_EUD": "1"}):
            assert switch("FACTORY_VIEW_CROPS") == "0", "an inner block replaces, it does not merge"
    assert switch("FACTORY_VIEW_CROPS") == "0"
    assert active_overrides() == {}


def test_unknown_names_are_dropped_not_applied(monkeypatch):
    monkeypatch.delenv("FACTORY_SKETCH_RENDER_DPI", raising=False)
    with override_switches({"FACTORY_SKETCH_RENDER_DPI": "50", "FACTORY_EUD": "1"}):
        assert switch("FACTORY_SKETCH_RENDER_DPI", "200") == "200"
        assert switch("FACTORY_EUD") == "1"


def test_switch_on_keeps_the_default_for_nonsense(monkeypatch):
    monkeypatch.setenv("FACTORY_VECTOR_PDF", "maybe")
    assert switch_on("FACTORY_VECTOR_PDF", default=True) is True
    monkeypatch.setenv("FACTORY_VECTOR_PDF", "off")
    assert switch_on("FACTORY_VECTOR_PDF", default=True) is False


@pytest.mark.parametrize(
    "raw, ok, rejected",
    [
        ("FACTORY_VIEW_CROPS=1,FACTORY_EUD=1", {"FACTORY_VIEW_CROPS": "1", "FACTORY_EUD": "1"}, []),
        (" factory_view_crops = on ", {"FACTORY_VIEW_CROPS": "on"}, []),
        ("FACTORY_VIEW_CROPS=1,PATH=/x", {"FACTORY_VIEW_CROPS": "1"}, ["PATH=/x"]),
        ("FACTORY_EUD", {}, ["FACTORY_EUD"]),
        ("FACTORY_VLM_JSON_SCHEMA=json;drop", {}, ["FACTORY_VLM_JSON_SCHEMA=json;drop"]),
        ("", {}, []),
        (None, {}, []),
    ],
)
def test_header_parsing_is_allow_listed(raw, ok, rejected):
    assert parse_switch_header(raw) == (ok, rejected)


def test_overrides_are_disabled_unless_the_process_says_so(monkeypatch):
    monkeypatch.delenv("FACTORY_ALLOW_SWITCH_OVERRIDES", raising=False)
    assert switch_overrides_allowed() is False
    monkeypatch.setenv("FACTORY_ALLOW_SWITCH_OVERRIDES", "1")
    assert switch_overrides_allowed() is True


def test_the_kernel_readers_honour_an_override(monkeypatch):
    monkeypatch.delenv("FACTORY_FEATURE_CAP_MAX", raising=False)
    monkeypatch.delenv("FACTORY_REPROJECTION_GATE", raising=False)
    with override_switches({"FACTORY_FEATURE_CAP_MAX": "7", "FACTORY_REPROJECTION_GATE": "hard"}):
        assert feature_cap.max_features_default() == 7
        assert reprojection_gate_mode() == "hard"
    assert feature_cap.max_features_default() == 20
    assert reprojection_gate_mode() == "advisory"


def test_import_time_constants_are_not_promised():
    assert "FACTORY_QWEN9B_VL_FEATURE_BUDGET" not in ALLOWED_SWITCHES
    assert "FACTORY_SKETCH_RENDER_DPI" not in ALLOWED_SWITCHES
