# Factory API — :8420

The FastAPI job service (`main.py`): owns the `JobRecord` lifecycle
(`pending → extracting → needs_clarify | emitting → rendering → ready | failed`),
readiness (`draft / review_required / quote_ready`), artifact orchestration across the
render/compile/mesh sidecars, and the tenant IDOR wall (`X-Shinrai-Tenant` bound at
creation; mismatch → 404; uuid4-hex ids, regex-guarded).

Canonical pipeline: [`docs/factory/FACTORY-END-TO-END-PIPELINE.md`](../../../../docs/factory/FACTORY-END-TO-END-PIPELINE.md)
(18 steps). This service is steps **3** and **16–18**.

- Upload: `POST /jobs` (multipart) → 202 + fire-and-forget Qwen9B prewarm + background
  `run_factory_fugu_pipeline`. Always-emit-under-review is on this path: entities exist →
  draft STL even when `needs_clarify`.
- Operator loop: `GET /jobs/{id}` → `PATCH /jobs/{id}/ir` (nonce) →
  `POST /jobs/{id}/instruct` (NL copilot) → parts select/split.
- Artifacts: `/jobs/{id}/{ir,scad,cadquery}` (text) ·
  `/jobs/{id}/{source,preview,stl,step,dxf,mesh}` (binary, proxied + cached).
- Persistence: `FACTORY_DATA_DIR/<id>/job.json` + artifacts; BackgroundTasks are
  process-local — `_fail_orphaned_jobs()` marks in-flight jobs failed on restart.
- `quote_ready` ⇔ ready ∧ no HARD clarify codes ∧ no review notes ∧ scad+stl+step+dxf
  all present.

VLM extract is Qwen3.5-9B (`FACTORY_QWEN9B_VL_URL` / `:8009`). Genius `:8003` is look-only QA.

Run: `uv sync && uv run uvicorn main:app --port 8420` (or `api/Dockerfile`; the product
compose wires the sidecar URLs).

Docs: [api/factory](../../../../docs/api/factory.md) ·
[services/factory](../../../../docs/services/factory.md) ·
[pipelines/factory](../../../../docs/pipelines/factory.md)
