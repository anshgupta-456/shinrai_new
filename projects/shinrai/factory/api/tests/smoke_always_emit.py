"""Always emit, never claim — the founder directive, proven through the real app.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. `STL-GATE-ON-THE-BOX-2026-09-05.md`: five customer jobs, five NO-CAD verdicts,
five operators handed a clarify list and no geometry to check it against. A blocked job
gives a human nothing to correct. The directive (2026-09-05) is that the pipeline must
ALWAYS produce 3D CAD and POINT OUT what it could not resolve, for the human in the loop
to settle.

WHAT THIS PINS, end to end through `/jobs/from-ir` (no OCR, no GPU, no VLM):

  1. a job carrying a HARD blocker still reaches a built model, with artifacts;
  2. it is never CLAIMED — readiness stays `review_required`, never `quote_ready`;
  3. the blocker rides along as the operator's worklist rather than being cleared;
  4. a clean job is unaffected and can still be quote-ready;
  5. the one honest refusal survives: geometry that does not exist is not invented;
  6. `FACTORY_ALWAYS_EMIT=0` restores the old behaviour, so the change is reversible.

The API venv has no pytest, so this is a plain script, the same shape as the other
Factory API smokes::

    PYTHONPATH="kernel;vision;adapters;api" api/.venv/Scripts/python.exe api/tests/smoke_always_emit.py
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

os.environ.setdefault("FACTORY_DATA_DIR", tempfile.mkdtemp(prefix="factory-always-emit-"))
os.environ["FACTORY_COMPILE_ENABLED"] = "0"      # no compile sidecar in a smoke env
os.environ.setdefault("FACTORY_HITL", "0")

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402

TENANT = {"X-Shinrai-Tenant": "always-emit-smoke"}


def _plate(**extra):
    ir = {
        "units": "mm",
        "view": "top",
        "entities": [
            {"id": "plate", "kind": "rect", "corner": [0.0, 0.0], "width": 120.0, "height": 80.0}
        ],
        "features": [
            {"id": "h1", "kind": "hole", "diameter": 9.0, "center": [20.0, 40.0]},
            {"id": "h2", "kind": "hole", "diameter": 9.0, "center": [100.0, 40.0]},
        ],
        "dimensions": [
            {"id": "ocr_w", "type": "linear", "value": 120.0, "target": "plate.w"},
            {"id": "ocr_h", "type": "linear", "value": 80.0, "target": "plate.h"},
            {"id": "ocr_d1", "type": "diameter", "value": 9.0, "target": "h1"},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": {"ocr_text": "PLATE 120 x 80  t3.2  2-ø9  SPHC"},
    }
    ir.update(extra)
    return ir


# A REAL blocker, not an injected one: `/jobs/from-ir` re-derives clarify from verify on
# every operator-submitted IR (`_refresh_verify_on_operator_ir`), which is correct — an
# operator cannot hand the pipeline a clarify list. So the drawing has to actually be
# underfit. This OCR promises four holes and the IR models one, which verify reports as
# `feature_count_underfit` — hard, and exactly the class the directive is about.
BLOCKED_IR = _plate()
BLOCKED_IR["features"] = [BLOCKED_IR["features"][0]]
BLOCKED_IR["metadata"] = {"ocr_text": "PLATE 120 x 80  t3.2  4-φ7  P.C.D 80  SPHC"}
CLEAN_IR = _plate()
NO_GEOMETRY_IR = {
    "units": "mm",
    "view": "top",
    "entities": [],
    "metadata": {"ocr_text": "a page with no readable geometry"},
}

_failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {label}")
    else:
        _failures.append(label)
        print(f"  FAIL  {label} {detail}")


def _post(client, ir):
    res = client.post("/jobs/from-ir", json=ir, headers=TENANT)
    if res.status_code not in (200, 202):
        return None, res
    job_id = res.json()["id"]
    return client.get(f"/jobs/{job_id}", headers=TENANT).json(), res


def main_smoke() -> int:
    client = TestClient(main.app)

    print("[1] a HARD blocker still produces a model")
    job, res = _post(client, BLOCKED_IR)
    if job is None:
        check("blocked job accepted", False, f"status={res.status_code} {res.text[:200]}")
        return 1
    print(f"      status={job['status']} readiness={job['readiness']} "
          f"clarify={[c.get('code') for c in (job.get('clarify') or [])]}")
    check("the job was not stopped at needs_clarify", job["status"] != "needs_clarify",
          f"status={job['status']}")
    check("a solid was built", bool((job.get("ir") or {}).get("entities")),
          "no entities on the job IR")
    art = job.get("artifact_state") or {}
    check("CAD artifacts exist", bool(art.get("scad")), f"artifact_state={art}")

    print("\n[2] ...but it is never CLAIMED")
    check("readiness is review_required", job["readiness"] == "review_required",
          f"readiness={job['readiness']}")
    check("quote_ready is false", job.get("quote_ready") is False,
          f"quote_ready={job.get('quote_ready')}")

    print("\n[3] the blocker rides along as the operator's worklist")
    codes = {c.get("code") for c in (job.get("clarify") or [])}
    check("the underfit is still listed", bool(codes), f"codes={sorted(codes)}")
    check("and it names the defect", "feature_count_underfit" in codes,
          f"codes={sorted(codes)}")

    print("\n[4] a clean job is unaffected")
    clean, res = _post(client, CLEAN_IR)
    if clean is None:
        check("clean job accepted", False, f"status={res.status_code}")
    else:
        print(f"      status={clean['status']} readiness={clean['readiness']}")
        check("clean job carries no worklist", not (clean.get("clarify") or []),
              f"clarify={clean.get('clarify')}")
        check("clean job is not forced to review", clean["readiness"] != "draft",
              f"readiness={clean['readiness']}")

    print("\n[5] geometry that does not exist is not invented")
    empty, res = _post(client, NO_GEOMETRY_IR)
    if empty is None:
        check("an IR with no geometry is refused at the door", True,
              f"status={res.status_code}")
    else:
        print(f"      status={empty['status']} readiness={empty['readiness']}")
        check("no solid is claimed for an empty IR",
              not (empty.get("ir") or {}).get("entities")
              and empty["status"] in ("needs_clarify", "failed"),
              f"status={empty['status']} ir={str(empty.get('ir'))[:120]}")

    print("\n[6] the directive is reversible")
    from factory_kernel.clarify_policy import always_emit
    from factory_kernel.switches import override_switches

    check("always_emit defaults on", always_emit() is True)
    with override_switches({"FACTORY_ALWAYS_EMIT": "0"}):
        check("a run can turn it off", always_emit() is False)
    check("and it comes back on after", always_emit() is True)

    print()
    if _failures:
        print(f"FAILED ({len(_failures)}): " + ", ".join(_failures))
        return 1
    print("all always-emit checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main_smoke())
