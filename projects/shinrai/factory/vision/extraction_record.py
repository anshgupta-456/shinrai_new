"""Keep what the model actually said, before anything repaired it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY THIS EXISTS (STL-RESCORE-2026-09-04). The headline defect of the vision lane was ONE
CHARACTER — an object closed with ``]`` instead of ``}`` at byte 137, identically on three
retries with three seeds. When it was time to show the exact bytes, they were gone: every
lane handed the raw text to ``_parse_json_content`` and kept nothing but a 120-character
error prefix on stdout. The repair that fixed it left a one-line print. For a lane whose
worst bug was a byte, not retaining the bytes is the wrong thing to be economical about.

WHAT IS KEPT, per extraction attempt:

    raw model response      verbatim, content-addressed (identical retries share a blob)
    repaired response       what the parser actually parsed, if repair ran
    repair rules applied    which of json_repair's stages changed the text
    parsed JSON             the dict the pipeline went on to use, or null
    seed / attempt          as SENT — attempt 0 sends no seed, and is recorded as none,
                            because inventing one would be provenance fabrication
    model / lane / pass     which extractor, which model, which of the four EUD passes

WHERE. ``<job_dir>/trace/extractions/<sha256(raw)>.json`` plus one line per attempt in the
existing ``trace/events.jsonl``. Nothing serves these files: every trace read goes through
``_load_job`` with the tenant header, and there is no route for this directory until one is
written on purpose. The job dir already holds the customer's drawing, its OCR text and the
CAD — a model transcript is not a new class of data, but it IS a new copy, and it stays
behind the same wall.

HOW THE SINK IS FOUND. The extraction functions do not receive a job dir and adding one
to eight signatures — three of which recurse — is churn that a merge will silently undo.
The pipeline binds the sink in a context variable for the duration of one run;
``parse_model_json_recorded`` reads it. Unbound (eval harnesses, unit tests, the
``FACTORY_TRACE=0`` NullRecorder) means every call is a plain parse and writes nothing.

RULES. Write-only, like the rest of the trace: nothing downstream reads these blobs, so
tracing on and tracing off yield identical geometry, and the raw text can never become a
second extraction path. Every write is best-effort — a full disk must not fail the job it
was describing (that failure mode has already been seen once, from a log line).
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Iterator

from factory_kernel.trace_store import append_event, trace_dir
from json_repair import repair_json_detailed

EXTRACTIONS_DIR = "extractions"

#: A measured runaway was 49 456 characters. This is a sanity bound twenty times that,
#: not a budget: past it the head is kept and the record says so.
MAX_RAW_CHARS = 1_000_000

_SINK: contextvars.ContextVar[Path | None] = contextvars.ContextVar(
    "factory_extraction_sink", default=None
)


@contextlib.contextmanager
def recording(job_dir: Path | str | None) -> Iterator[None]:
    """Bind the extraction sink for the duration of the block. ``None`` disables it."""
    token = _SINK.set(Path(job_dir) if job_dir else None)
    try:
        yield
    finally:
        _SINK.reset(token)


def bound_sink() -> Path | None:
    return _SINK.get()


def raw_sha256(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def record_extraction(
    *,
    lane: str,
    raw: str,
    model: str | None = None,
    url: str | None = None,
    attempt: int = 0,
    seed: int | None = None,
    finish_reason: str | None = None,
    pass_name: str | None = None,
    pages: int | None = None,
    repaired: str | None = None,
    repair_stages: list[str] | None = None,
    parsed: dict[str, Any] | None = None,
    parse_error: str | None = None,
    grammar: str | None = None,
    schema_violations: list[str] | None = None,
    crops: int | None = None,
) -> str | None:
    """Persist one attempt. Returns the raw sha, or ``None`` when nothing was written.

    Never raises. A blob that already exists (an identical retry) is not rewritten; the
    event line is always appended, because the attempt happened even if its bytes did not
    change.

    ``grammar`` is the response_format mode the attempt was SENT with (``json_schema``,
    ``json_object``, ``json_object_fallback``, ``off``); ``schema_violations`` is where the
    parsed answer departs from that schema. Together they say whether the server enforced
    the grammar — a non-empty list on a ``json_schema`` attempt means it did not.
    """
    job_dir = _SINK.get()
    if job_dir is None:
        return None
    try:
        sha = raw_sha256(raw)
        truncated = len(raw) > MAX_RAW_CHARS
        root = trace_dir(job_dir) / EXTRACTIONS_DIR
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{sha}.json"
        if not path.exists():
            blob = {
                "raw_sha256": sha,
                "raw_chars": len(raw),
                "truncated": truncated,
                "raw": raw[:MAX_RAW_CHARS],
                "repaired": (
                    None if repaired is None or repaired == raw else repaired[:MAX_RAW_CHARS]
                ),
                "repair_stages": list(repair_stages or []),
                "parsed": parsed,
                "parse_error": parse_error,
                "grammar": grammar,
                "schema_violations": list(schema_violations or []),
            }
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(blob, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(path)
        append_event(
            job_dir,
            {
                "type": "extraction",
                "lane": lane,
                "pass": pass_name,
                "model": model,
                "url": url,
                "attempt": attempt,
                "seed": seed,
                "finish_reason": finish_reason,
                "pages": pages,
                # §5.2 per-view crops the attempt saw after its pages (None = not counted).
                "crops": crops,
                "raw_sha256": sha,
                "raw_chars": len(raw),
                "truncated": truncated,
                "repair_stages": list(repair_stages or []),
                "parse_ok": parse_error is None and parsed is not None,
                "parse_error": parse_error,
                "grammar": grammar,
                "schema_violations": list(schema_violations or []),
            },
        )
        return sha
    except Exception:  # noqa: BLE001 — observability must never break the job
        return None


def parse_model_json_recorded(
    raw: str,
    *,
    lane: str = "unattributed",
    model: str | None = None,
    url: str | None = None,
    attempt: int = 0,
    seed: int | None = None,
    finish_reason: str | None = None,
    pass_name: str | None = None,
    pages: int | None = None,
    grammar: str | None = None,
    conformance: Callable[[dict[str, Any]], list[str]] | None = None,
    crops: int | None = None,
) -> dict[str, Any]:
    """Parse the model's answer — repairing SYNTAX, never content — and record the attempt.

    The raw text is recorded whether or not the parse succeeds, and a failed parse is
    re-raised unchanged after recording, so every caller's existing error handling keeps
    its meaning. Values are never invented: the numbers still belong to OCR (invariant #2),
    and the record is evidence about the model, not an input to anything.

    ``conformance`` (optional) scores the PARSED answer against the grammar the attempt
    was sent with; its result is recorded, never acted on — a document that violates the
    schema still goes on to the normaliser exactly as before.
    """
    try:
        data, stages, repaired = repair_json_detailed(raw)
    except Exception as exc:
        record_extraction(
            lane=lane, raw=raw, model=model, url=url, attempt=attempt, seed=seed,
            finish_reason=finish_reason, pass_name=pass_name, pages=pages, crops=crops,
            parse_error=f"{type(exc).__name__}: {exc}", grammar=grammar,
        )
        raise
    if stages:
        print(f"[factory] vision JSON repaired via {', '.join(stages)}", flush=True)
    if not isinstance(data, dict):
        err = f"model returned {type(data).__name__}, not a JSON object"
        record_extraction(
            lane=lane, raw=raw, model=model, url=url, attempt=attempt, seed=seed,
            finish_reason=finish_reason, pass_name=pass_name, pages=pages, crops=crops,
            repaired=repaired, repair_stages=stages, parse_error=err, grammar=grammar,
        )
        raise ValueError(err)
    violations: list[str] = []
    if conformance is not None:
        try:
            violations = list(conformance(data))
        except Exception:  # noqa: BLE001 — a scorer bug must not cost the reading
            violations = ["conformance_check_failed"]
    record_extraction(
        lane=lane, raw=raw, model=model, url=url, attempt=attempt, seed=seed,
        finish_reason=finish_reason, pass_name=pass_name, pages=pages, crops=crops,
        repaired=repaired, repair_stages=stages, parsed=data,
        grammar=grammar, schema_violations=violations,
    )
    return data
