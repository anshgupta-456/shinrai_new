"""Qwen3.5-9B vision fast tier — SketchIR via on-prem llama-server (:8009).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx

from extract_sketch import (
    SYSTEM_PROMPT,
    USER_PROMPT,
    _as_image_paths,
    _extract_assistant_text,
    _normalize_vision_ir,
    _parse_json_content,
    parse_model_json_recorded,
    _stability_kwargs,
    _vision_content,
)
from factory_kernel.ir import ValidationResult, parse_sketch_ir
from sketchir_grammar import (
    dangling_targets,
    extraction_json_schema,
    grammar_mode,
    is_schema_rejection,
    response_format_for,
    violations,
)
from ir_self_consistency import repair_self_consistency
from undeclared_features import apply_located, locate_undeclared_features
from view_crops import count_view_crops

DEFAULT_QWEN9B_URL = os.environ.get("FACTORY_QWEN9B_VL_URL", "")
DEFAULT_QWEN9B_MODEL = os.environ.get("FACTORY_QWEN9B_VL_MODEL", "qwen35-9b-vision")
TIMEOUT_S = float(os.environ.get("FACTORY_QWEN9B_VL_TIMEOUT", "240"))
MAX_OUTPUT_TOKENS = int(os.environ.get("FACTORY_QWEN9B_VL_MAX_TOKENS", "4096"))

# ── The runaway-dimension fix (measured 2026-09-03 on a real customer drawing) ──
#
# On a busy sheet this model reads the part CORRECTLY and then cannot stop. Measured on
# a 495 x 660 x 6 base plate with ~100 dimension callouts: the first 200 tokens are
# right (`{"kind":"rect","width":495,"height":660}` — exactly the customer's ground-truth
# STL), and then it enumerates dimension entries forever — d114, d115, d116 ... — until
# the context is full. At a 40 960-token window it produced 24 576 completion tokens and
# 49 456 characters WITHOUT ever closing the JSON. The caller saw only
# `qwen9b_vision_truncated: token budget exhausted before JSON`, so a perfect reading was
# reported as a vision failure and the job fell back to OCR-only.
#
# It is not a budget problem, and raising max_tokens makes it worse rather than better:
# it is a degenerate repetition loop, and the loop has no natural end. Two changes
# together, because neither is sufficient alone:
#
#   1. A DIMENSION BUDGET in the prompt. The IR does not need every number on the sheet —
#      it needs the overall size, the thickness, and enough to place the features. Asking
#      for 100 dimensions and getting a loop is asking for the loop.
#   2. A LIGHT FREQUENCY PENALTY. The budget alone still produced malformed JSON; the
#      penalty is what actually breaks the token-level repetition.
#
# The penalty must stay SMALL. At 0.5 the loop stops but the model starts suppressing the
# quote character itself — `{ type: linear, id: d1 }` with unquoted keys — because `"` is
# by far the most repeated token in JSON. That is a valid-looking answer that no parser
# accepts, which is worse than a truncation because it looks like a model problem rather
# than a sampling one. 0.15 breaks the loop and leaves the quotes alone.
#
# Measured, same drawing, same image:
#   no change              124 s, finish=length, 24 576 tok, JSON never closed
#   freq 0.5 only            8 s, finish=stop,      839 tok, unquoted keys, unparseable
#   budget only              8 s, finish=stop,    1 036 tok, still unparseable
#   budget + freq 0.15       8 s, finish=stop,      978 tok, VALID, entities (495, 660) OK
#
# Both knobs are env-tunable: set FACTORY_QWEN9B_VL_FREQ_PENALTY=0 and
# FACTORY_QWEN9B_VL_DIM_BUDGET=0 to restore the previous behaviour exactly.
# One more measured fact, and the reason the two knobs above are not the whole fix:
# JSON VALIDITY IS LEFT TO CHANCE. `response_format: {"type": "json_object"}` is NOT
# enforcing a grammar on this build — if it were, the unquoted keys seen at
# frequency_penalty 0.5 would have been impossible to emit. So the model is merely being
# ASKED for JSON, and at temperature 0.1 it usually complies and occasionally does not:
# four identical requests returned four valid documents, and the run before them died on
# `Expecting ',' delimiter: line 5 column 84`. Same payload, same image.
#
# THE GRAMMAR (sketchir_grammar.py). The budgets above are the prompt's ask; the grammar
# is the same numbers as a constraint the sampler cannot exceed: `response_format`
# `json_schema` with `maxItems` on every array, compiled to GBNF by llama.cpp. The
# 2026-09-04 re-score (pass C, complex_1) showed the ask alone is not enough — 152 holes
# against a FEATURE_BUDGET of 20. Whether the server actually enforced it is recorded on
# every attempt (`schema_violations` in the extraction record); a build that rejects the
# schema outright is downgraded ONCE to the old ask and re-sent on the same attempt.
#
# Until a grammar is proven in force, one bad sample must not cost the drawing. Retry —
# but a retry at a FIXED seed re-draws the same tokens and is not a retry at all, so each
# attempt varies the seed. Truncation is retried too: it is the same class of event (the
# sampler wandered) and the budget prompt makes a second attempt genuinely likely to land.
ATTEMPTS = int(os.environ.get("FACTORY_QWEN9B_VL_ATTEMPTS", "3"))
FREQUENCY_PENALTY = float(os.environ.get("FACTORY_QWEN9B_VL_FREQ_PENALTY", "0.15"))
DIM_BUDGET = int(os.environ.get("FACTORY_QWEN9B_VL_DIM_BUDGET", "12"))
FEATURE_BUDGET = int(os.environ.get("FACTORY_QWEN9B_VL_FEATURE_BUDGET", "20"))


def residual_dangling(doc: dict[str, Any]) -> list[str]:
    """`dangling_targets` asked of the answer as it will actually be used.

    The rename in `repair_self_consistency` is deterministic and always applied, so a
    target it can resolve is not a reason to spend another sample on the same image.
    Operates on a copy: this is a question, not the repair.
    """
    import copy as _copy

    try:
        repaired, _ = repair_self_consistency(_copy.deepcopy(doc))
    except Exception:  # noqa: BLE001 -- a question must never break the sample
        return dangling_targets(doc)
    return dangling_targets(repaired)


def budgeted_user_prompt(base: str) -> str:
    """The extraction ask, with an explicit output budget.

    Phrased as a BUDGET rather than a prohibition because the model obeys a count and
    argues with a "do not". The ordering matters too: naming overall-size and thickness
    FIRST means the tokens that decide the part's family and scale are spent before any
    budget can run out, so even a truncated answer carries the numbers that matter most.
    """
    if DIM_BUDGET <= 0:
        return base
    return (
        f"{base}\n\nBUDGET (hard): emit AT MOST {DIM_BUDGET} dimensions[] entries and "
        f"AT MOST {FEATURE_BUDGET} features[]. Give the OVERALL width, the OVERALL height "
        "and the THICKNESS first, then only the dimensions needed to place features. Do "
        "NOT enumerate every dimension printed on the sheet. Close the JSON properly."
    )


def grammar_payload_fields() -> tuple[str, dict[str, Any] | None, dict[str, Any]]:
    """``(mode, schema, response_format fields)`` for this lane's request.

    One place, so the payload the lane sends and the schema the record is scored against
    are the same object. ``off`` sends no ``response_format`` at all.
    """
    mode = grammar_mode()
    schema = (
        extraction_json_schema(dim_budget=DIM_BUDGET, feature_budget=FEATURE_BUDGET)
        if mode == "json_schema"
        else None
    )
    rf = response_format_for(mode, schema)
    return mode, schema, ({"response_format": rf} if rf is not None else {})


async def extract_sketch_ir_qwen9b(
    image_path: Path | list[Path],
    *,
    qwen9b_url: str | None = None,
    model: str | None = None,
    seed_offset: int = 0,
) -> ValidationResult:
    """Call Spark-managed Qwen3.5-9B vision (factory-vlm) for SketchIR JSON.

    ``seed_offset`` (best-of-N): proposal k uses seeds ``1000 + 100 k + attempt``, so
    every proposal's retries stay comparable across passes and no two proposals share a
    seed. Offset 0 is exactly the seeds the lane has always sent.
    """
    from factory_vlm_spark import (
        assert_approved_model,
        assert_response_model,
        ensure_factory_vlm_ready,
        openai_auth_headers,
    )

    base = (qwen9b_url or DEFAULT_QWEN9B_URL).rstrip("/")
    if not base:
        # Legacy auto-warm (:8009) only when Spark-managed URL is unset.
        try:
            from qwen_auto_warm import ensure_qwen9b_warm

            if await ensure_qwen9b_warm(reason="extract_sketch_qwen9b_empty_url"):
                base = "http://host.docker.internal:8009/v1"
        except Exception:  # noqa: BLE001
            base = ""
    if not base:
        return ValidationResult(
            ok=False,
            errors=["qwen9b_vision_unavailable: FACTORY_QWEN9B_VL_URL unset (optional sidecar off)"],
        )

    model_name = model or DEFAULT_QWEN9B_MODEL
    model_err = assert_approved_model(model_name)
    if model_err:
        return ValidationResult(ok=False, errors=[model_err])

    # Spark residency gate (alias factory-vlm) — controlled error if Spark down.
    ready, ready_detail = await ensure_factory_vlm_ready()
    if not ready:
        return ValidationResult(
            ok=False,
            errors=[f"factory_vlm_spark_unavailable: {ready_detail}"],
        )

    try:
        from qwen_auto_warm import ensure_qwen9b_warm, probe_qwen9b, spark_managed_vlm_url

        if not spark_managed_vlm_url(base) and not await probe_qwen9b(base):
            await ensure_qwen9b_warm(reason="extract_sketch_qwen9b")
    except Exception:  # noqa: BLE001 — never block extract on warm-agent errors
        pass
    url = base + "/chat/completions"

    grammar, schema, rf_fields = grammar_payload_fields()
    payload: dict[str, Any] = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _vision_content(budgeted_user_prompt(USER_PROMPT), image_path)},
        ],
        **rf_fields,
        "reasoning_effort": "none",
        "temperature": 0.1,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "chat_template_kwargs": {"enable_thinking": False},
        # See the FREQUENCY_PENALTY note above — this is what stops the loop.
        **({"frequency_penalty": FREQUENCY_PENALTY} if FREQUENCY_PENALTY > 0 else {}),
        **_stability_kwargs(),
    }

    headers = openai_auth_headers()
    last_error = "qwen9b_vision_failed: no attempt was made"

    for attempt in range(max(1, ATTEMPTS)):
        attempt_payload = dict(payload)
        # Every attempt carries an explicit seed, attempt 0 included. Measured on the
        # 2026-09-04 re-score: with attempt 0 unseeded, three passes over one drawing
        # read its holes three different ways at temperature 0.1, so no two passes
        # were comparable and a pipeline change could not be told from sampling
        # noise. A retry still re-samples — the seed advances with the attempt —
        # and the recorded seed is now exactly what was sent, on every attempt.
        attempt_payload["seed"] = 1000 + 100 * max(0, int(seed_offset)) + attempt

        body: dict[str, Any] | None = None
        # At most ONE re-send per attempt: a server that refuses the grammar is told
        # again without it, on the same seed. A refusal is not a sample and must not
        # spend one of the drawing's attempts.
        for send in range(2):
            try:
                async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
                    resp = await client.post(url, headers=headers or None, json=attempt_payload)
                    resp.raise_for_status()
                    body = resp.json()
                break
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code if exc.response is not None else 0
                detail = exc.response.text[:500] if exc.response is not None else str(exc)
                if schema is not None and send == 0 and is_schema_rejection(status, detail):
                    print(
                        f"[factory] qwen9b grammar rejected by the server ({status}): "
                        f"{detail[:160]!r} — re-sending attempt {attempt + 1} as json_object",
                        flush=True,
                    )
                    grammar, schema = "json_object_fallback", None
                    payload["response_format"] = response_format_for("json_object", None)
                    attempt_payload["response_format"] = payload["response_format"]
                    continue
                paths = _as_image_paths(image_path)
                if len(paths) > 1:
                    return await extract_sketch_ir_qwen9b(paths[0], qwen9b_url=qwen9b_url, model=model, seed_offset=seed_offset)
                # A transport/HTTP failure is not a sampling problem — retrying an HTTP
                # 400 with a new seed just asks the same wrong question again.
                return ValidationResult(
                    ok=False,
                    errors=[f"qwen9b_vision_failed: {status} {detail}"],
                )
            except Exception as exc:  # noqa: BLE001
                return ValidationResult(ok=False, errors=[f"qwen9b_vision_failed: {exc}"])
        if body is None:
            return ValidationResult(ok=False, errors=["qwen9b_vision_failed: no response body"])

        identity_err = assert_response_model(body if isinstance(body, dict) else {}, model_name)
        if identity_err:
            # Serving the wrong model is a deployment fault; another sample cannot fix it.
            return ValidationResult(ok=False, errors=[identity_err])

        choice = body["choices"][0]
        finish_reason = choice.get("finish_reason")
        content = _extract_assistant_text(choice.get("message", {}))

        try:
            if not content:
                raise ValueError("empty model response")
            _paths = _as_image_paths(image_path)
            _crops = count_view_crops(_paths)
            raw_doc = parse_model_json_recorded(
                content, lane="qwen9b", model=model_name, url=url,
                attempt=attempt,
                # As SENT — never reconstructed. Every attempt now carries one.
                seed=attempt_payload.get("seed"),
                finish_reason=finish_reason,
                pages=len(_paths) - _crops,
                crops=_crops,
                grammar=grammar,
                # Asked of the answer AS IT WILL BE USED -- after the rename below.
                # `plate.t` against an entity called `outline` is a naming slip with
                # exactly one possible reading, and re-sampling for it spent a whole
                # attempt to be told the same thing again (MEASURED 2026-09-15: 2 of the
                # corpus's 29 self-inconsistent answers are exactly that).
                conformance=(
                    (lambda d, s=schema: violations(s, d) + residual_dangling(d))
                    if schema is not None
                    else (lambda d: residual_dangling(d))
                ),
            )
            if schema is not None:
                bad = violations(schema, raw_doc)
                if bad:
                    # The answer does not have the shape the grammar would have forced,
                    # so the server did not sample under it. Said once, loudly: every
                    # bracket bug after this line is a serving fact, not a model one.
                    print(
                        f"[factory] qwen9b grammar NOT enforced by the server: "
                        f"{len(bad)} violation(s), first {bad[0]!r}",
                        flush=True,
                    )
            # Schema-conformant and still self-inconsistent: a dimension that targets a
            # hole the model never created. Recorded on EVERY attempt, grammar or not,
            # because it is a property of the answer rather than of the serving build.
            # MAKE THE ANSWER AGREE WITH ITSELF FIRST. A target naming an id the answer
            # never declared has two very different causes and only one is repairable
            # here: a NAMING slip (exactly one candidate, nothing invented) is renamed; a
            # feature the model measured and never emitted is reported and left alone,
            # because placing it needs a centre nobody wrote down.
            raw_doc, _consistency = repair_self_consistency(raw_doc)
            if _consistency.get("rebound_targets"):
                print(
                    f"[factory] qwen9b self-consistency: rebound "
                    f"{len(_consistency['rebound_targets'])} target(s) — "
                    f"{_consistency['rebound_targets'][0]}",
                    flush=True,
                )
            # AND ASK FOR WHAT IS STILL MISSING. What survives the rename is a feature
            # the model measured and did not emit -- ks225's `h1`..`h4`, cut ops and all.
            # Nothing here can compute a centre for those, so one small question does,
            # and every answer is guarded against introducing anything new.
            _located = await locate_undeclared_features(
                raw_doc, _paths[0] if _paths else None
            )
            if _located:
                raw_doc = apply_located(raw_doc, _located)
                print(
                    f"[factory] qwen9b located {len(_located)} feature(s) it had "
                    f"referenced and not declared: "
                    f"{', '.join(str(f.get('id')) for f in _located)}",
                    flush=True,
                )
                _consistency["located_undeclared"] = [
                    str(f.get("id")) for f in _located
                ]
            loose = dangling_targets(raw_doc)
            if loose:
                print(
                    f"[factory] qwen9b returned {len(loose)} dimension(s) targeting "
                    f"nothing it declared — first {loose[0]!r}",
                    flush=True,
                )
            data = _normalize_vision_ir(raw_doc)
            if _consistency and isinstance(data, dict):
                _meta = data.setdefault("metadata", {})
                if isinstance(_meta, dict):
                    _meta["ir_self_consistency"] = _consistency
        except Exception as exc:  # noqa: BLE001 — a bad sample is retryable
            last_error = (
                "qwen9b_vision_truncated: token budget exhausted before JSON"
                if finish_reason == "length"
                else f"qwen9b_vision_parse_failed: {exc}"
            )
            print(
                f"[factory] qwen9b attempt {attempt + 1}/{max(1, ATTEMPTS)} unusable: "
                f"{last_error[:120]}",
                flush=True,
            )
            continue

        return parse_sketch_ir(data)

    # Every attempt produced something unparseable. Report the LAST reason rather than a
    # generic failure: "truncated" and "malformed" send an operator to different places.
    return ValidationResult(ok=False, errors=[f"{last_error} (after {max(1, ATTEMPTS)} attempts)"])
