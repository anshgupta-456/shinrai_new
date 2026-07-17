# Factory API — :8420

The FastAPI job service (`main.py`): owns the `JobRecord` lifecycle
(`pending → extracting → needs_clarify | emitting → rendering → ready | failed`),
readiness (`draft / review_required / quote_ready`), artifact orchestration across the
render/compile/mesh sidecars, and the tenant IDOR wall (`X-Shinrai-Tenant` bound at
creation; mismatch → 404; uuid4-hex ids, regex-guarded).

- Upload: `POST /jobs` (multipart) → 202 + background `run_factory_fugu_pipeline`.
- Operator loop: `GET /jobs/{id}` → `PATCH /jobs/{id}/ir` (nonce) →
  `POST /jobs/{id}/instruct` (NL copilot) → parts select/split.
- Artifacts: `/jobs/{id}/{ir,scad,cadquery}` (text) ·
  `/jobs/{id}/{source,preview,stl,step,dxf,mesh}` (binary, proxied + cached).
- Persistence: `FACTORY_DATA_DIR/<id>/job.json` + artifacts; BackgroundTasks are
  process-local — `_fail_orphaned_jobs()` marks in-flight jobs failed on restart.
- `quote_ready` ⇔ ready ∧ no HARD clarify codes ∧ no review notes ∧ scad+stl+step+dxf
  all present.

Run: `uv sync && uv run uvicorn main:app --port 8420` (or `api/Dockerfile`; the product
compose wires the sidecar URLs).

Docs: [api/factory](../../../../docs/api/factory.md) ·
[services/factory](../../../../docs/services/factory.md) ·
[pipelines/factory](../../../../docs/pipelines/factory.md)
