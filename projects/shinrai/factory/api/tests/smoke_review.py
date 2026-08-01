"""Engineering Review API smoke — end-to-end through the real FastAPI app.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

Runs the deterministic ``/jobs/from-ir`` path (no OCR, no GPU, no sidecars) and
asserts the Engineering Review surfaces behave: the review is persisted by the
pipeline, served read-only, recomputable, tenant-walled, aggregable across the
corpus, and — the load-bearing one — that it changed nothing about the job.

The API venv has no pytest, so this is a plain script, the same shape as the
other Factory API smokes::

    PYTHONPATH="kernel;vision;adapters;api" api/.venv/Scripts/python.exe api/tests/smoke_review.py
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

os.environ.setdefault("FACTORY_DATA_DIR", tempfile.mkdtemp(prefix="factory-review-smoke-"))
os.environ["FACTORY_TRACE"] = "1"
os.environ["FACTORY_COMPILE_ENABLED"] = "0"      # no compile sidecar in a smoke env
os.environ.setdefault("FACTORY_HITL", "0")

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402

TENANT = {"X-Shinrai-Tenant": "smoke-tenant"}
OTHER_TENANT = {"X-Shinrai-Tenant": "other-tenant"}

#: A plate whose sizes are all OCR-sourced — the clean case.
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
    "metadata": {"ocr_text": "PLATE 120 x 80  t3.2  2-ø9  SPHC"},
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

    print("[1] create a job from IR")
    res = client.post("/jobs/from-ir", json=PLATE_IR, headers=TENANT)
    check("job accepted", res.status_code in (200, 202),
          f"status={res.status_code} body={res.text[:200]}")
    if res.status_code not in (200, 202):
        print("cannot continue without a job")
        return 1
    job_id = res.json()["id"]
    job = client.get(f"/jobs/{job_id}", headers=TENANT).json()
    print(f"      job={job_id} status={job['status']} readiness={job['readiness']}")
    job_dir = Path(os.environ["FACTORY_DATA_DIR"]) / str(job_id)

    print("\n[2] the pipeline persisted a review")
    review_path = job_dir / "trace" / "engineering_review.json"
    check("engineering_review.json written", review_path.is_file(), str(review_path))

    print("\n[3] GET /jobs/{id}/review")
    res = client.get(f"/jobs/{job_id}/review", headers=TENANT)
    check("review served", res.status_code == 200, f"status={res.status_code}")
    if res.status_code != 200:
        print(f"body={res.text[:400]}")
        return 1
    review = res.json()["review"]
    check("no-store on a tenant-private read",
          res.headers.get("cache-control") == "no-store",
          f"cache-control={res.headers.get('cache-control')}")
    check("review ran", review.get("ran") is True, f"skipped={review.get('skipped_reason')}")

    print("\n[4] the document carries every required section")
    for key in (
        "summary", "root_cause", "propagation", "trust", "findings", "near_misses",
        "element_provenance", "artifact_flow", "rule_violations", "counterfactuals",
        "recovery", "missing_information", "capability", "observability", "learning",
        "risk", "verdict",
    ):
        check(f"section {key!r} present", key in review)

    print("\n[5] the trust ladder is geometry-first")
    metrics = {m["level"]: m for m in review["trust"]["metrics"]}
    check("eight trust levels", len(metrics) == 8, f"got {len(metrics)}")
    for metric in metrics.values():
        if not metric["measured"]:
            continue
        check(f"{metric['level']} states how it was measured", bool(metric["basis_en"].strip()))
        if metric["capped_by"]:
            check(f"{metric['level']} not above its support",
                  metric["effective"] <= metrics[metric["capped_by"]]["effective"] + 1e-9)
    check("bands supplied by the kernel", len(review.get("trust_bands") or {}) == 8)

    print("\n[6] every propagation edge states a mechanism")
    for edge in review["propagation"]["edges"]:
        check(f"edge {edge['source']}->{edge['target']} has a mechanism",
              bool(edge["mechanism_en"].strip()))

    print("\n[7] every rule violation carries a consequence and a repair")
    for violation in review["rule_violations"]:
        check(f"{violation['code']} has a consequence", bool(violation["consequence_en"].strip()))
        check(f"{violation['code']} has a repair", bool(violation["repair_en"].strip()))

    print("\n[8] the review is advisory — the job is untouched")
    before = client.get(f"/jobs/{job_id}", headers=TENANT).json()
    client.get(f"/jobs/{job_id}/review?refresh=1", headers=TENANT)
    after = client.get(f"/jobs/{job_id}", headers=TENANT).json()
    check("readiness unchanged by a review", before.get("readiness") == after.get("readiness"),
          f"{before.get('readiness')} -> {after.get('readiness')}")
    check("status unchanged by a review", before.get("status") == after.get("status"),
          f"{before.get('status')} -> {after.get('status')}")

    print("\n[9] refresh recomputes deterministically")
    a = client.get(f"/jobs/{job_id}/review?refresh=1", headers=TENANT).json()["review"]
    b = client.get(f"/jobs/{job_id}/review?refresh=1", headers=TENANT).json()["review"]
    a["meta"]["reviewed_at"] = b["meta"]["reviewed_at"] = ""
    check("two recomputes agree", a == b)

    print("\n[10] tenant wall")
    for path in (f"/jobs/{job_id}/review", f"/jobs/{job_id}/review?refresh=1"):
        res = client.get(path, headers=OTHER_TENANT)
        check(f"foreign tenant blocked on {path.split('?')[0]}", res.status_code == 404,
              f"status={res.status_code}")

    print("\n[11] corpus aggregation")
    res = client.get("/corpus/review", headers=TENANT)
    check("corpus served", res.status_code == 200, f"status={res.status_code}")
    corpus = res.json()
    check("this drawing counted", corpus.get("drawings", 0) >= 1, f"drawings={corpus.get('drawings')}")
    check("heatmap present", "heatmap" in corpus)
    check("filter values offered", bool(corpus.get("available")))
    check("cells below the minimum render grey",
          all(c["band"] == "grey" for c in corpus["heatmap"] if not c["sufficient"]))

    print("\n[12] corpus filters")
    res = client.get("/corpus/review?difficulty=complex", headers=TENANT)
    check("filter applied", res.status_code == 200 and res.json()["drawings_matched"] == 0,
          f"matched={res.json().get('drawings_matched') if res.status_code == 200 else res.status_code}")
    check("unfiltered total stays visible", res.json()["drawings"] >= 1)

    print("\n[13] a foreign tenant sees an empty corpus")
    res = client.get("/corpus/review", headers=OTHER_TENANT)
    check("corpus tenant-scoped", res.status_code == 200 and res.json()["drawings"] == 0,
          f"drawings={res.json().get('drawings') if res.status_code == 200 else res.status_code}")

    print("\n[14] bad job ids")
    check("malformed id 400",
          client.get("/jobs/deadbeef/review", headers=TENANT).status_code == 400)
    missing = "0" * 32
    check("unknown job 404",
          client.get(f"/jobs/{missing}/review", headers=TENANT).status_code == 404)

    print()
    if _failures:
        print(f"SMOKE FAILED — {len(_failures)} check(s): {_failures}")
        return 1
    print("SMOKE PASSED — all engineering review API checks green")
    return 0


if __name__ == "__main__":
    raise SystemExit(main_smoke())
