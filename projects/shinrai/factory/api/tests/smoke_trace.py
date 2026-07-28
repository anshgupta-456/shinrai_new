"""Engineering Trace API smoke — end-to-end through the real FastAPI app.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Runs the deterministic ``/jobs/from-ir`` path (no OCR, no GPU, no sidecars) and
asserts the trace surfaces behave: stages recorded, IR versioned, root cause
computed, rerun invalidation planned, tenant wall held.

The API venv has no pytest, so this is a plain script — the same shape as the
other Factory API smokes::

    PYTHONPATH="kernel;vision;adapters;api" api/.venv/Scripts/python.exe api/tests/smoke_trace.py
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

os.environ.setdefault("FACTORY_DATA_DIR", tempfile.mkdtemp(prefix="factory-trace-smoke-"))
os.environ["FACTORY_TRACE"] = "1"
os.environ["FACTORY_COMPILE_ENABLED"] = "0"      # no compile sidecar in a smoke env
os.environ.setdefault("FACTORY_HITL", "0")

from fastapi.testclient import TestClient  # noqa: E402

from factory_kernel.trace import StageId  # noqa: E402
from factory_kernel.trace_store import TraceRecorder, load_trace  # noqa: E402

import main  # noqa: E402

TENANT = {"X-Shinrai-Tenant": "smoke-tenant"}
OTHER_TENANT = {"X-Shinrai-Tenant": "other-tenant"}

PLATE_IR = {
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
    "metadata": {"ocr_text": "PLATE 120 x 80  t3.2  2-ø9"},
}

_failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {label}")
    else:
        _failures.append(label)
        print(f"  FAIL  {label} {detail}")


def main_smoke() -> int:
    client = TestClient(main.app)

    print("\n[1] create job from IR")
    res = client.post("/jobs/from-ir", json=PLATE_IR, headers=TENANT)
    check("job accepted", res.status_code in (200, 202), f"status={res.status_code} body={res.text[:300]}")
    job_id = res.json()["id"]
    job = client.get(f"/jobs/{job_id}", headers=TENANT).json()
    print(f"      job={job_id} status={job['status']} readiness={job['readiness']}")

    print("\n[2] GET /trace")
    res = client.get(f"/jobs/{job_id}/trace", headers=TENANT)
    check("trace 200", res.status_code == 200, f"status={res.status_code} body={res.text[:300]}")
    if res.status_code != 200:
        return 1
    trace = res.json()
    stages = [s["stage"] for s in trace["stages"]]
    print(f"      stages={stages}")
    check("cad_generation recorded", "cad_generation" in stages)
    check("ladder present", bool(trace.get("ladder")))
    check("no-store header", res.headers.get("cache-control") == "no-store")

    gen = next(s for s in trace["stages"] if s["stage"] == "cad_generation")
    check("confidence has a basis", bool(gen["confidence_basis"]), f"basis={gen['confidence_basis']!r}")
    check("understanding populated", bool(gen["understanding"].get("operations")))
    check("duration measured", gen["duration_ms"] > 0)

    print("\n[3] GET /trace/ir/{version}")
    # The from-ir path emits CAD without mutating the IR, so it legitimately has
    # no IR versions. Append two versions through the recorder to exercise the
    # snapshot + delta endpoint against a real on-disk trace.
    job_dir = Path(os.environ["FACTORY_DATA_DIR"]) / job_id
    rec = TraceRecorder(job_dir, job_id=job_id, tenant_id="smoke-tenant", trace=load_trace(job_dir))
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir({**PLATE_IR, "features": []})
    with rec.stage(StageId.FEATURE_RECOGNITION) as st:
        st.set_ir(PLATE_IR)
    rec.finish()

    res = client.get(f"/jobs/{job_id}/trace/ir/2", headers=TENANT)
    check("ir version 200", res.status_code == 200, f"status={res.status_code} body={res.text[:200]}")
    if res.status_code == 200:
        body = res.json()
        check("ir snapshot returned", bool(body["ir"].get("entities")))
        check("producing stage named", body["stage"] == "feature_recognition")
        added = {a["key"] for a in (body["delta"] or {}).get("added", [])}
        check("delta shows the two holes", added == {"feature:h1", "feature:h2"}, f"added={added}")
    res = client.get(f"/jobs/{job_id}/trace/ir/999", headers=TENANT)
    check("missing version 404", res.status_code == 404)

    print("\n[4] GET /trace/report")
    res = client.get(f"/jobs/{job_id}/trace/report", headers=TENANT)
    check("report 200", res.status_code == 200, f"status={res.status_code} body={res.text[:300]}")
    if res.status_code == 200:
        report = res.json()["report"]
        print(f"      root_cause={report['earliest_root_cause']} action={report['recommended_action']['action']}")
        check("verdicts present", bool(report["stage_verdicts"]))
        check("overall_en written", bool(report["overall_en"]))
        check("overall_ja written", bool(report["overall_ja"]))

    print("\n[5] GET /trace/rerun-plan")
    res = client.get(f"/jobs/{job_id}/trace/rerun-plan?stage=cad_generation", headers=TENANT)
    check("rerun plan 200", res.status_code == 200, f"status={res.status_code} body={res.text[:200]}")
    if res.status_code == 200:
        plan = res.json()
        print(f"      rerun={plan['plan']['rerun']} replayed={plan['plan']['replayed']}")
        check("target first in rerun set", plan["plan"]["rerun"][0] == "cad_generation")
        # Re-emitting changes no upstream engineering fact: cad_artifacts feeds
        # nothing, and verification PRODUCES cad_generation's input rather than
        # consuming its output (verify.py is the final authority). So a re-emit
        # must rerun exactly one stage.
        check("re-emit reruns only itself", plan["plan"]["rerun"] == ["cad_generation"])
        check("verification not re-run", "mechanical_review" not in plan["plan"]["rerun"])
        check("verify_report is a declared requirement", "verify_report" in plan["requires"])
        # This job never ran verification (the from-ir path emits directly), so the
        # plan must report it as NOT RUN rather than promising to replay it.
        check("stages that never ran are reported as skipped",
              "mechanical_review" in plan["plan"]["skipped"])
    res = client.get(f"/jobs/{job_id}/trace/rerun-plan?stage=not_a_stage", headers=TENANT)
    check("unknown stage 400", res.status_code == 400)
    res = client.get(f"/jobs/{job_id}/trace/rerun-plan?stage=drawing_understanding", headers=TENANT)
    check("stage that did not run 409", res.status_code == 409, f"status={res.status_code}")

    print("\n[6] tenant wall")
    for path in ("trace", "trace/report", "trace/ir/1", "trace/rerun-plan?stage=cad_generation"):
        res = client.get(f"/jobs/{job_id}/{path}", headers=OTHER_TENANT)
        check(f"foreign tenant blocked on /{path.split('?')[0]}", res.status_code == 404,
              f"status={res.status_code}")

    print("\n[7] trace files on disk")
    check("trace.json written", (job_dir / "trace" / "trace.json").is_file())
    check("events.jsonl written", (job_dir / "trace" / "events.jsonl").is_file())
    check("ir blobs content-addressed", len(list((job_dir / "trace" / "ir").glob("*.json"))) == 2)

    print("\n[8] bad job ids")
    check("malformed id 400", client.get("/jobs/deadbeef/trace", headers=TENANT).status_code == 400)
    missing = "0" * 32
    check("unknown job 404", client.get(f"/jobs/{missing}/trace", headers=TENANT).status_code == 404)

    print()
    if _failures:
        print(f"SMOKE FAILED — {len(_failures)} check(s): {_failures}")
        return 1
    print("SMOKE PASSED — all trace API checks green")
    return 0


if __name__ == "__main__":
    raise SystemExit(main_smoke())
