"""stages/ocr.py — OCR/ingest stage (live lanes only).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Calls the configured OCR engine (the ingest sidecar's ``/ingest``) and stashes the
extracted text in ``ctx.artifacts['ocr_text']`` for the vision stage. It does NOT
apply in ``offline_pred`` (no OCR needed) — recorded ``SKIPPED``, pipeline continues.
A sidecar outage raises :class:`OcrError` (infra), never a wrong-answer.
"""
from __future__ import annotations

from ...records import StageResult
from ..base import OcrError, SkipSample, Stage, StageContext, StageTimeout, content_type_for


class OcrStage(Stage):
    name = "ocr"

    def applies(self, ctx: StageContext) -> bool:
        # The product's full pipeline (extractor=product_pipeline) runs its OWN OCR
        # internally and is fail-soft about it (ingest_degraded -> continue). Running a
        # separate OCR stage first would duplicate the work AND hard-fail the sample on
        # an OCR outage the product itself would have tolerated.
        if str(ctx.cfg.get("pipeline.vision.extractor") or "") == "product_pipeline":
            return False
        # Otherwise: skip only when OCR is explicitly disabled (engine "none").
        return str(ctx.cfg.get("ocr_engines.default")) not in ("none", "None", "")

    def _ocr_url(self, ctx: StageContext) -> str:
        from ...config import resolve_registry_url
        url, err = resolve_registry_url(ctx.cfg, "ocr_engines", str(ctx.cfg.get("ocr_engines.default")))
        if err:
            raise OcrError(err)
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
        files = {"file": (src.name, data, content_type_for(src))}
        form = {"tenant_id": "benchmark", "product": "factory"}
        try:
            resp = httpx.post(url, data=form, files=files, timeout=budget)
        except httpx.TimeoutException as exc:
            raise StageTimeout(f"ocr timed out after {budget}s") from exc
        except httpx.HTTPError as exc:
            raise OcrError(f"ocr sidecar unreachable: {exc}") from exc
        if resp.status_code >= 400:
            # Carry the sidecar's OWN message — a bare status code turns a 10-second
            # diagnosis ("OCR could not process this document's pages" = no OCR engine
            # configured) into a guessing game.
            raise OcrError(f"ocr sidecar HTTP {resp.status_code}: {resp.text[:300]}")

        payload = resp.json()
        text = "\n".join(str(c.get("content") or "") for c in (payload.get("chunks") or []))
        ctx.artifacts["ocr_text"] = text
        return self.ok(chars=len(text), chunks=len(payload.get("chunks") or []))
