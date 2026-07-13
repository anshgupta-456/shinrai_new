"""stages/ocr.py — OCR/ingest stage (live lanes only).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Calls the configured OCR engine (the ingest sidecar's ``/ingest``) and stashes the
extracted text in ``ctx.artifacts['ocr_text']`` for the vision stage. It does NOT
apply in ``offline_pred`` (no OCR needed) — recorded ``SKIPPED``, pipeline continues.
A sidecar outage raises :class:`OcrError` (infra), never a wrong-answer.
"""
from __future__ import annotations

from ...records import StageResult
from ..base import OcrError, SkipSample, Stage, StageContext, StageTimeout


class OcrStage(Stage):
    name = "ocr"

    def applies(self, ctx: StageContext) -> bool:
        if ctx.mode == "offline_pred":
            return False
        if "ocr" not in (ctx.cfg.get("pipeline.stages") or []):
            return False
        return str(ctx.cfg.get("ocr_engines.default")) not in ("none", "None", "")

    def _ocr_url(self, ctx: StageContext) -> str:
        import os
        key = str(ctx.cfg.get("ocr_engines.default"))
        reg = ctx.cfg.get(f"ocr_engines.registry.{key}") or {}
        env = reg.get("url_env")
        url = (os.environ.get(env) if env else None) or reg.get("default_url")
        if not url:
            raise OcrError(f"ocr engine '{key}' has no URL configured")
        return url

    def run(self, ctx: StageContext) -> StageResult:
        src = ctx.sample.images[0] if ctx.sample.images else ctx.sample.source
        if src is None:
            raise SkipSample("no image/source for OCR")
        try:
            import httpx
        except ImportError as exc:
            raise OcrError("httpx not installed for the OCR lane: pip install '.[live]'") from exc

        url = self._ocr_url(ctx).rstrip("/") + "/ingest"
        budget = ctx.budget("ocr") or 180
        data = src.read_bytes()
        files = {"file": (src.name, data, "application/octet-stream")}
        form = {"tenant_id": "benchmark", "product": "factory"}
        try:
            resp = httpx.post(url, data=form, files=files, timeout=budget)
            resp.raise_for_status()
        except httpx.TimeoutException as exc:
            raise StageTimeout(f"ocr timed out after {budget}s") from exc
        except httpx.HTTPError as exc:
            raise OcrError(f"ocr sidecar error: {exc}") from exc

        payload = resp.json()
        text = "\n".join(str(c.get("content") or "") for c in (payload.get("chunks") or []))
        ctx.artifacts["ocr_text"] = text
        return self.ok(chars=len(text), chunks=len(payload.get("chunks") or []))
