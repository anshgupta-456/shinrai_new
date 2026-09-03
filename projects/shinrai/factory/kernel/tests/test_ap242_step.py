"""CADIMPROVEMENTPLAN20260828 §3.6 — the STEP export claimed AP242 and wrote AP214.

    try:
        cq.exporters.export(result, out_step, exportType='STEP', schema='AP242')
    except TypeError:
        cq.exporters.export(result, out_step, exportType='STEP')

CadQuery's ``export`` has no ``schema`` parameter, so the TypeError was not a
compatibility hedge — it was the only branch that ever ran. The fallback was silent and
unconditional, which is why nothing noticed: the plan said AP242, the file said AP214,
and no code ever compared the two.

The schema is an OCCT static, set before the writer is constructed. And because asking
is not writing, the generated script reads FILE_SCHEMA back out of the file it produced
and reports what is ACTUALLY in the header — the only claim a gate may trust.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

KERNEL = Path(__file__).resolve().parents[1]
if str(KERNEL) not in sys.path:
    sys.path.insert(0, str(KERNEL))

from factory_kernel.emit_cadquery import AP242_METRICS, STEP_PRELUDE_SOURCE, emit_cadquery
from factory_kernel.ir import parse_sketch_ir

FIXTURES = KERNEL.parent / "eval" / "fixtures"


def _plate_ir():
    data = json.loads((FIXTURES / "ja_plate_t10.json").read_text(encoding="utf-8"))
    res = parse_sketch_ir(data.get("ir") or data)
    assert res.ok, res.errors
    return res.ir


def _prelude_namespace() -> dict:
    """Exec just the prelude — the rest of the script needs cadquery, which is not
    installed outside the compile sidecar. The prelude is deliberately import-free
    for exactly this reason: it is the part that must be testable off the box."""
    ns: dict = {"re": re}
    exec(compile(STEP_PRELUDE_SOURCE, "step_prelude", "exec"), ns)  # noqa: S102
    return ns


# ── the defect ──────────────────────────────────────────────────────────────

def test_the_schema_kwarg_is_gone() -> None:
    src = emit_cadquery(_plate_ir())
    assert "schema='AP242'" not in src, "export() has no schema kwarg — it only ever raised"
    assert "except TypeError" not in src, "the silent AP214 fallback is the bug"


def test_the_script_requests_ap242_before_it_exports() -> None:
    src = emit_cadquery(_plate_ir())
    lines = src.splitlines()
    request = next(i for i, l in enumerate(lines) if l.strip() == "request_ap242()")
    export = next(i for i, l in enumerate(lines) if "exporters.export(result, out_step" in l)
    assert request < export, "an OCCT static set after the writer exists changes nothing"


def test_the_script_reads_the_header_back() -> None:
    src = emit_cadquery(_plate_ir())
    assert "step_schema = step_schema_of(out_step)" in src
    assert "'ap242'" in AP242_METRICS and "step_schema" in AP242_METRICS


def test_generated_script_is_valid_python() -> None:
    compile(emit_cadquery(_plate_ir()), "generated", "exec")


# ── the read-back, which is what a gate is allowed to trust ─────────────────

def _step_file(tmp_path: Path, schema: str) -> Path:
    path = tmp_path / "model.step"
    path.write_text(
        "ISO-10303-21;\nHEADER;\n"
        "FILE_DESCRIPTION((''),'2;1');\n"
        f"FILE_SCHEMA(('{schema}'));\nENDSEC;\n",
        encoding="utf-8",
    )
    return path


def test_read_back_reports_ap242_when_the_header_says_so(tmp_path: Path) -> None:
    ns = _prelude_namespace()
    schema = ns["step_schema_of"](
        str(_step_file(tmp_path, "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF { 1 0 }"))
    )
    assert schema.startswith("AP242")


def test_read_back_reports_ap214_honestly(tmp_path: Path) -> None:
    """The failure mode this exists to catch: the request was ignored."""
    ns = _prelude_namespace()
    schema = ns["step_schema_of"](str(_step_file(tmp_path, "AUTOMOTIVE_DESIGN { 1 0 }")))
    assert schema == "AUTOMOTIVE_DESIGN { 1 0 }"
    assert "AP242" not in schema.upper()


def test_read_back_of_a_missing_or_headerless_file_is_empty(tmp_path: Path) -> None:
    ns = _prelude_namespace()
    assert ns["step_schema_of"](str(tmp_path / "absent.step")) == ""
    headerless = tmp_path / "junk.step"
    headerless.write_text("not a step file", encoding="utf-8")
    assert ns["step_schema_of"](str(headerless)) == ""


def test_request_ap242_never_raises_without_occt() -> None:
    """No OCP/OCC on this box — the request must degrade, not kill the compile."""
    ns = _prelude_namespace()
    assert ns["request_ap242"]() in ("requested", "unavailable")
