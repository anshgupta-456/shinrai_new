"""stages/vision_eud.py — produce the EUD/SketchIR prediction (the stage under test).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Two paths, one status contract:
  * offline_pred — load a pre-emitted ``<sample_id>.sketchir.json`` (no GPU; laptop +
    CI). Missing file → SKIPPED; unparseable/ill-shaped → JSON_ERROR; valid → PASS.
  * live         — call the configured OpenAI-compatible VLM with the drawing image,
    parse the JSON it returns, and apply the SAME status contract. Timeouts →
    TIMEOUT, connection/5xx → INFRA_ERROR, empty/refusal → MODEL_ERROR.

The live path is WS-only (needs the model stack) and PDF rendering is deferred to a
later phase, so PDF-only samples SKIP here rather than pretend. The prediction lands
in ``ctx.artifacts['prediction']`` for the metrics layer (Phase 5).
"""
from __future__ import annotations

import base64
from pathlib import Path

from ...records import StageResult
from ..base import InfraError, JsonError, ModelError, SkipSample, Stage, StageContext, StageTimeout
from ..prediction import extract_json, load_prediction, validate_sketchir_envelope

_PRED_SUFFIXES_DEFAULT = [".sketchir.json", ".json"]

_SYSTEM_PROMPT = (
    "You are an engineering-drawing understanding model. Extract the drawing as a "
    "SketchIR JSON object with keys: units, entities[] (each with kind + geometry), "
    "features[] (holes), ops[] (extrude/revolve with height), dimensions[]. "
    "Respond with ONLY the JSON object."
)


class VisionEudStage(Stage):
    name = "vision_eud"

    # ── offline ──────────────────────────────────────────────────────────────
    def _pred_dir(self, ctx: StageContext) -> Path | None:
        raw = str(ctx.cfg.get("pipeline.offline.pred_dir") or "").strip()
        return ctx.cfg.resolve(raw) if raw else None

    def _find_prediction(self, ctx: StageContext) -> Path | None:
        pred_dir = self._pred_dir(ctx)
        if pred_dir is None:
            raise InfraError("offline_pred needs pipeline.offline.pred_dir (or --pred-dir)")
        suffixes = ctx.cfg.get("pipeline.offline.pred_suffixes") or _PRED_SUFFIXES_DEFAULT
        for suf in suffixes:
            p = pred_dir / f"{ctx.sample.sample_id}{suf}"
            if p.is_file():
                return p
        return None

    def _run_offline(self, ctx: StageContext) -> StageResult:
        path = self._find_prediction(ctx)
        if path is None:
            raise SkipSample(f"no prediction file for '{ctx.sample.sample_id}' in the pred dir")
        try:
            pred = load_prediction(path)
        except FileNotFoundError as exc:
            raise SkipSample(f"prediction vanished: {exc}") from exc
        except ValueError as exc:
            raise JsonError(str(exc)) from exc
        ctx.artifacts["prediction"] = pred
        return self.ok(source="offline_pred", pred_path=str(path))

    # ── live ─────────────────────────────────────────────────────────────────
    def _model_url(self, ctx: StageContext) -> str:
        import os
        key = str(ctx.cfg.get("models.default"))
        reg = ctx.cfg.get(f"models.registry.{key}") or {}
        env = reg.get("url_env")
        url = (os.environ.get(env) if env else None) or reg.get("default_url")
        if not url:
            raise InfraError(f"model '{key}' has no URL configured")
        return url

    def _run_live(self, ctx: StageContext) -> StageResult:
        if not ctx.sample.images:
            raise SkipSample("no rendered image (PDF rendering lands in a later phase)")
        try:
            import httpx
        except ImportError as exc:
            raise InfraError("httpx not installed for the live lane: pip install '.[live]'") from exc

        img_path = ctx.sample.images[0]
        b64 = base64.b64encode(Path(img_path).read_bytes()).decode("ascii")
        payload = {
            "model": str(ctx.cfg.get("models.default")),
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": [
                    {"type": "text", "text": "Extract this drawing as SketchIR JSON."},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                ]},
            ],
            "temperature": 0,
            "max_tokens": 4096,
        }
        url = self._model_url(ctx).rstrip("/") + "/chat/completions"
        budget = ctx.budget("vision_eud") or 600
        try:
            resp = httpx.post(url, json=payload, timeout=budget)
            resp.raise_for_status()
        except httpx.TimeoutException as exc:
            raise StageTimeout(f"vision timed out after {budget}s") from exc
        except httpx.HTTPStatusError as exc:
            raise InfraError(f"vision endpoint HTTP {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            raise InfraError(f"vision endpoint error: {exc}") from exc

        content = (((resp.json().get("choices") or [{}])[0]).get("message") or {}).get("content") or ""
        if not str(content).strip():
            raise ModelError("model returned empty content")
        try:
            pred = extract_json(content)
            validate_sketchir_envelope(pred)
        except ValueError as exc:
            raise JsonError(str(exc)) from exc
        ctx.artifacts["prediction"] = pred
        return self.ok(source="live", model=str(ctx.cfg.get("models.default")),
                       chars=len(str(content)))

    def run(self, ctx: StageContext) -> StageResult:
        if ctx.mode == "offline_pred":
            return self._run_offline(ctx)
        return self._run_live(ctx)
