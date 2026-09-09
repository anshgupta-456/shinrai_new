"""A job that produced no solid must not call itself ready.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-10 on the Phase-0 box, 3d_1.png. The record said `status: ready` with
`errors: []`, and scad, step and dxf all written -- but `artifact_state.stl` was false and
there was no model.stl on disk. Its IR adds the `disk` profile four times and then cuts the
SAME profile at the same height, so the emitters ran, wrote their files, and produced no
body. The API, the operator and the STL gate were all told the drawing was done while no
model existed; the gate scored it NO-CAD.

`readiness` already fell to review_required, but readiness is the QUOTE claim. `status` is
what says the pipeline finished with something to look at. Always-emit names this as its one
honest exception: "an empty solid presented as a draft would be the very misleading
placeholder the old rule was right about".

The API venv has no pytest, so this is a plain script, the same shape as the other Factory
API smokes::

    PYTHONPATH="kernel;vision;adapters;api" api/.venv/Scripts/python.exe api/tests/smoke_empty_solid_is_not_ready.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_FACTORY = Path(__file__).resolve().parents[2]
for sub in ("kernel", "vision", "adapters", "api"):
    p = str(_FACTORY / sub)
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault("FACTORY_DATA_DIR", tempfile.mkdtemp(prefix="factory-empty-solid-"))
os.environ["FACTORY_COMPILE_ENABLED"] = "0"

import main  # noqa: E402

FAILURES: list[str] = []


def check(label: str, cond: bool) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILURES.append(label)


def _job(**kw) -> "main.JobRecord":
    base = dict(
        id="j-empty", status=main.JobStatus.READY,
        created_at="2026-09-10T00:00:00Z", updated_at="2026-09-10T00:00:00Z",
    )
    base.update(kw)
    return main.JobRecord(**base)


def _dir(*, stl: bool, scad: bool = True, step: bool = True, dxf: bool = True) -> Path:
    d = Path(tempfile.mkdtemp(prefix="job-"))
    if stl:
        (d / "model.stl").write_text("solid x\nendsolid x\n")
    if scad:
        (d / "model.scad").write_text("cube([1,1,1]);")
    if step:
        (d / "model.step").write_text("ISO-10303-21;")
    if dxf:
        (d / "profile.dxf").write_text("0\nSECTION\n")
    return d


print("1. the measured case: no STL, nothing else wrong")
job = _job(scad="cube([1,1,1]);", step_available=True, dxf_available=True)
main._finalize_readiness(job, _dir(stl=False))
check("status is no longer READY", job.status != main.JobStatus.READY)
check("status is needs_clarify", job.status == main.JobStatus.NEEDS_CLARIFY)
check("emit_empty is on the worklist", "emit_empty" in job.blocking_clarify_codes)
check("artifact_state records the missing stl", job.artifact_state.get("stl") is False)
check("never quote_ready", job.quote_ready is False)
item = next((c for c in job.clarify if c.get("code") == "emit_empty"), None)
check("the operator is told, in both languages",
      bool(item) and bool(item.get("message_en")) and bool(item.get("message_ja")))

print("2. an EMPTY stl file counts as no solid, not as a solid")
d = _dir(stl=False)
(d / "model.stl").write_text("")
job = _job(scad="cube([1,1,1]);", step_available=True, dxf_available=True)
main._finalize_readiness(job, d)
check("zero-byte stl is refused", job.status == main.JobStatus.NEEDS_CLARIFY)

print("3. a job WITH a solid is untouched — the guard must not fire on good jobs")
# A verify_report is required for quote_ready at all: `_quote_critical_verify_codes`
# answers {"verify_report_missing"} for a job that carries none, which is correct — a
# quote claim without verification is the thing readiness exists to prevent.
job = _job(scad="cube([1,1,1]);", step_available=True, dxf_available=True,
           verify_report={"issues": []})
main._finalize_readiness(job, _dir(stl=True))
check("stays READY", job.status == main.JobStatus.READY)
check("no emit_empty invented", "emit_empty" not in job.blocking_clarify_codes)
check("can still be quote_ready", job.readiness == main.JobReadiness.QUOTE_READY)

print("4. it does not stack on repeated calls")
job = _job(scad="cube([1,1,1]);", step_available=True, dxf_available=True)
d = _dir(stl=False)
main._finalize_readiness(job, d)
job.status = main.JobStatus.READY          # as if a later stage re-marked it
main._finalize_readiness(job, d)
check("exactly one emit_empty", [c.get("code") for c in job.clarify].count("emit_empty") == 1)

print("5. a job that never claimed READY is left alone")
job = _job(status=main.JobStatus.FAILED)
main._finalize_readiness(job, _dir(stl=False))
check("FAILED stays FAILED", job.status == main.JobStatus.FAILED)
check("no emit_empty added to a failed job", "emit_empty" not in job.blocking_clarify_codes)

print()
if FAILURES:
    print(f"FAILED {len(FAILURES)}:")
    for f in FAILURES:
        print("   -", f)
    sys.exit(1)
print("smoke_empty_solid_is_not_ready: all checks passed")
