"""stages/factory.py — the full pipeline via the Factory API (Phase 7).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

In ``full`` mode the benchmark is a PURE CLIENT of the shipping Factory service
(``factory:8420``): submit the drawing, poll the job, and hand the *whole job dict*
(ir · verify_report · readiness · step/dxf · geometry_metrics) to the metric context.
That job is exactly what ``geometry_honesty`` (false-ready detection) and
``pipeline_outcome`` (ready/clarify/verify_fail) consume — so ``full`` mode measures
what actually ships, never a reimplementation.

Reliability vs quality stays clean: a job that reaches ANY terminal state
(ready/needs_clarify/failed) is a successful RUN (PASS) — the metrics then judge
whether that CAD is actually good. Only a wedged/never-terminal job (TIMEOUT) or a
transport/5xx fault (INFRA_ERROR) is a reliability failure.

Two sources, one contract:
  * ``pipeline.full.job_dir`` set → replay a captured ``<sample_id>.job.json`` (no live
    stack; laptop + CI can score real WS captures).
  * else → the live Factory API (WS-only; needs httpx + the running service).
"""
from __future__ import annotations

import json
import os
import time

from ...records import StageResult
from ..base import InfraError, SkipSample, Stage, StageContext, StageTimeout, content_type_for

_TERMINAL = {"ready", "failed", "needs_clarify"}
_NON_TERMINAL = {None, "", "queued", "processing", "running", "pending"}


class FactoryStage(Stage):
    name = "factory"

    def run(self, ctx: StageContext) -> StageResult:
        job = self._offline_job(ctx)
        if job is None:
            job = self._live_job(ctx)
            self._maybe_capture(ctx, job)      # persist live jobs for offline replay
        status = job.get("status")
        if status not in _TERMINAL:
            raise StageTimeout(f"job did not reach a terminal state (status={status!r})")
        ctx.artifacts["job"] = job
        ir = job.get("ir")
        if isinstance(ir, dict):
            ctx.artifacts["prediction"] = ir      # so eud_facets/geometry_prf can score too
        return self.ok(job_status=status, readiness=job.get("readiness"),
                       quote_ready=bool(job.get("quote_ready")))

    # ── captured-job replay (offline) ────────────────────────────────────────
    def _offline_job(self, ctx: StageContext) -> dict | None:
        raw = str(ctx.cfg.get("pipeline.full.job_dir") or "").strip()
        if not raw:
            return None
        path = ctx.cfg.resolve(raw) / f"{ctx.sample.sample_id}.job.json"
        if not path.is_file():
            raise SkipSample(f"no captured job for '{ctx.sample.sample_id}' in the job dir")
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            # a corrupt capture is a benchmark-data fault, never a model verdict
            raise InfraError(f"corrupt job capture {path.name}: {exc}") from exc

    def _maybe_capture(self, ctx: StageContext, job: dict) -> None:
        """Save a live job to ``pipeline.full.capture_dir`` so a WS run can be
        replayed / re-gated offline (the WS→laptop reproducibility bridge)."""
        raw = str(ctx.cfg.get("pipeline.full.capture_dir") or "").strip()
        if not raw:
            return
        cap = ctx.cfg.resolve(raw)
        cap.mkdir(parents=True, exist_ok=True)
        (cap / f"{ctx.sample.sample_id}.job.json").write_text(
            json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")

    # ── live Factory API (WS-only) ───────────────────────────────────────────
    def _live_job(self, ctx: StageContext) -> dict:
        try:
            import httpx
        except ImportError as exc:
            raise InfraError("httpx not installed for the live full lane: pip install '.[live]'") from exc

        src = ctx.sample.source or (ctx.sample.images[0] if ctx.sample.images else None)
        if src is None:
            raise SkipSample("no source PDF/image to submit to the Factory API")
        base = str(ctx.cfg.get("pipeline.full.factory_url") or os.environ.get("FACTORY_URL")
                   or "http://127.0.0.1:8420").rstrip("/")
        tenant = str(ctx.cfg.get("pipeline.full.tenant_id") or "benchmark")
        headers = {"X-Shinrai-Tenant": tenant, "X-Shinrai-Product": "factory"}
        budget = float(ctx.cfg.get("pipeline.full.timeout_s", 1800))
        poll = float(ctx.cfg.get("pipeline.full.poll_interval_s", 3))

        try:
            with httpx.Client(timeout=budget) as client:
                r = client.post(f"{base}/jobs", headers=headers,
                                files={"file": (src.name, src.read_bytes(), content_type_for(src))})
                if r.status_code not in (200, 202):
                    raise InfraError(f"factory submit HTTP {r.status_code}: {r.text[:200]}")
                job = r.json()
                job_id = job.get("id")
                deadline = time.monotonic() + budget
                while time.monotonic() < deadline:
                    g = client.get(f"{base}/jobs/{job_id}", headers=headers)
                    g.raise_for_status()
                    job = g.json()
                    if job.get("status") in _TERMINAL:
                        return job
                    time.sleep(poll)
                raise StageTimeout(f"factory job {job_id} not terminal within {budget}s")
        except httpx.TimeoutException as exc:
            raise StageTimeout(f"factory api timed out after {budget}s") from exc
        except httpx.HTTPError as exc:
            raise InfraError(f"factory api error: {exc}") from exc
