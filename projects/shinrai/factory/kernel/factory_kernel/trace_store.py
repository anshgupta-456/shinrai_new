"""Engineering Trace persistence + the recorder stages write to.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-trace-observability.md §3.3 · ADR-0007.

Layout inside the already tenant-walled job dir (``_load_job`` checks tenancy
before any job dir is opened, so no new wall and no new hole):

    {job_dir}/trace/trace.json          the EngineeringTrace (IR by reference)
    {job_dir}/trace/ir/{sha256}.json    content-addressed IR snapshots
    {job_dir}/trace/events.jsonl        append-only stage events (crash-safe)

**Trace failure never fails the job.** Every filesystem operation here is
best-effort: an unwritable trace degrades observability, never the pipeline.
Errors from the *stage body* are a different matter — those are recorded and
re-raised so the orchestrator can decide.
"""
from __future__ import annotations

import contextlib
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from factory_kernel.trace import (
    Assumption,
    EngineeringTrace,
    EvidenceRef,
    IRVersion,
    ModelCall,
    NextAction,
    ReasoningNote,
    StageId,
    StageIO,
    StageStatus,
    StageTrace,
    TraceWarning,
    Uncertainty,
    diff_ir,
    ir_sha256,
)

TRACE_DIR = "trace"
TRACE_FILE = "trace.json"
IR_DIR = "ir"
EVENTS_FILE = "events.jsonl"


# ── persistence (all best-effort) ─────────────────────────────────────────────

def trace_dir(job_dir: Path) -> Path:
    return Path(job_dir) / TRACE_DIR


def save_trace(job_dir: Path, trace: EngineeringTrace) -> bool:
    """Atomic write of trace.json. Returns False on any failure — never raises."""
    try:
        root = trace_dir(job_dir)
        root.mkdir(parents=True, exist_ok=True)
        path = root / TRACE_FILE
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(trace.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(path)
        return True
    except Exception:  # noqa: BLE001 — observability must never break the job
        return False


def load_trace(job_dir: Path) -> EngineeringTrace | None:
    try:
        path = trace_dir(job_dir) / TRACE_FILE
        if not path.is_file():
            return None
        return EngineeringTrace.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001
        return None


def save_ir_blob(job_dir: Path, ir: dict[str, Any]) -> tuple[str, str]:
    """Content-address an IR snapshot. Returns (sha256, relative path).

    A stage that changed nothing hits an existing blob and writes nothing.
    """
    sha = ir_sha256(ir)
    rel = f"{TRACE_DIR}/{IR_DIR}/{sha}.json"
    try:
        path = trace_dir(job_dir) / IR_DIR / f"{sha}.json"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(ir, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
            tmp.replace(path)
    except Exception:  # noqa: BLE001
        pass
    return sha, rel


def load_ir_blob(job_dir: Path, sha: str) -> dict[str, Any] | None:
    try:
        path = trace_dir(job_dir) / IR_DIR / f"{sha}.json"
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def append_event(job_dir: Path, event: dict[str, Any]) -> None:
    try:
        root = trace_dir(job_dir)
        root.mkdir(parents=True, exist_ok=True)
        with (root / EVENTS_FILE).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
    except Exception:  # noqa: BLE001
        pass


def read_events(job_dir: Path) -> list[dict[str, Any]]:
    try:
        path = trace_dir(job_dir) / EVENTS_FILE
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except Exception:  # noqa: BLE001
        return []


# ── the recorder ──────────────────────────────────────────────────────────────

class StageRecorder:
    """The handle a stage writes to. Every setter is additive and total —
    a stage that reports nothing still produces a valid (empty) StageTrace."""

    def __init__(self, trace_rec: TraceRecorder, entry: StageTrace) -> None:
        self._rec = trace_rec
        self.entry = entry

    # inputs / outputs — refs, never blobs
    def set_input(self, *, refs: list[str] | None = None, **summary: Any) -> StageRecorder:
        self.entry.input = StageIO(refs=list(refs or []), summary=summary)
        return self

    def set_output(self, *, refs: list[str] | None = None, **summary: Any) -> StageRecorder:
        self.entry.output = StageIO(refs=list(refs or []), summary=summary)
        return self

    def set_understanding(self, understanding: dict[str, Any]) -> StageRecorder:
        self.entry.understanding = dict(understanding or {})
        return self

    def set_confidence(self, value: float | None, *, basis: str) -> StageRecorder:
        """``basis`` is mandatory — a number with no stated derivation is exactly
        what this system exists to remove."""
        if value is not None and not str(basis).strip():
            raise ValueError("set_confidence requires a non-empty basis")
        self.entry.confidence = None if value is None else max(0.0, min(1.0, float(value)))
        self.entry.confidence_basis = str(basis or "")
        return self

    def note(self, text_en: str, *, ja: str = "", kind: str = "derivation") -> StageRecorder:
        self.entry.reasoning.append(ReasoningNote(kind=kind, text_en=text_en, text_ja=ja))
        return self

    def assume(
        self, code: str, *, en: str = "", ja: str = "", basis: str = "",
        impact: str = "unknown", reversible: bool = True,
    ) -> StageRecorder:
        self.entry.assumptions.append(Assumption(
            code=code, statement_en=en, statement_ja=ja,
            basis=basis, impact=impact, reversible=reversible,
        ))
        return self

    def uncertain(
        self, code: str, *, en: str = "", ja: str = "",
        affected: list[str] | None = None, resolution: str = "ask",
    ) -> StageRecorder:
        self.entry.uncertainties.append(Uncertainty(
            code=code, statement_en=en, statement_ja=ja,
            affected=list(affected or []), resolution=resolution,
        ))
        return self

    def warn(self, code: str, *, severity: str = "warn", en: str = "", ja: str = "") -> StageRecorder:
        self.entry.warnings.append(
            TraceWarning(code=code, severity=severity, message_en=en, message_ja=ja)
        )
        return self

    def cite(
        self, *, kind: str = "ocr_span", page: int | None = None,
        bbox: list[float] | None = None, text: str = "", ref: str = "",
    ) -> StageRecorder:
        """Reference evidence a deterministic extractor already established.
        This never introduces a coordinate — the kernel owns those (TRUST law)."""
        self.entry.evidence.append(
            EvidenceRef(kind=kind, page=page, bbox=bbox, text=text, ref=ref)
        )
        return self

    def set_model(self, **fields: Any) -> StageRecorder:
        self.entry.model = ModelCall(**fields)
        return self

    def set_status(self, status: StageStatus) -> StageRecorder:
        self.entry.status = status
        return self

    def set_next_action(self, action: NextAction) -> StageRecorder:
        self.entry.next_action = action
        return self

    def set_cache_key(self, key: str) -> StageRecorder:
        self.entry.cache_key = key
        return self

    def set_ir(self, ir: dict[str, Any] | None) -> StageRecorder:
        """Record the IR this stage produced: snapshot it, version it, and diff
        it against the previous version. Pass None when the stage did not touch
        the IR (the delta stays absent rather than empty — those differ)."""
        if ir is None:
            return self
        self._rec._record_ir(self.entry, ir)
        return self


class TraceRecorder:
    """Builds an EngineeringTrace incrementally and persists as it goes.

    The recorder holds the last IR so each stage's delta is computed against the
    real previous state, not against the original upload.
    """

    def __init__(
        self,
        job_dir: Path | None,
        *,
        job_id: str = "",
        tenant_id: str | None = None,
        pipeline_sha: str | None = None,
        input_fingerprint: str = "",
        trace: EngineeringTrace | None = None,
        enabled: bool = True,
    ) -> None:
        self.job_dir = Path(job_dir) if job_dir else None
        self.enabled = enabled
        self.trace = trace or EngineeringTrace(
            job_id=job_id,
            tenant_id=tenant_id,
            pipeline_sha=pipeline_sha,
            input_fingerprint=input_fingerprint,
        )
        self._last_ir: dict[str, Any] | None = None
        if self.trace.ir_versions and self.job_dir:
            last = self.trace.ir_versions[-1]
            self._last_ir = load_ir_blob(self.job_dir, last.sha256)

    # ── stage lifecycle ──
    @contextlib.contextmanager
    def stage(
        self,
        stage: StageId,
        *,
        actor: str = "pipeline",
        attempt: int | None = None,
    ) -> Iterator[StageRecorder]:
        """Time a stage, capture failures, persist on exit.

        An exception raised by the stage body is recorded as ``FAIL``/``ABORT``
        and **re-raised** — the orchestrator decides what a failed stage means.
        Recorder-internal failures are swallowed.
        """
        prior = len(self.trace.attempts(stage))
        entry = StageTrace(
            stage=stage,
            attempt=attempt if attempt is not None else prior + 1,
            actor=actor,
        )
        rec = StageRecorder(self, entry)
        started = time.perf_counter()
        try:
            yield rec
        except Exception as exc:  # noqa: BLE001 — record, then re-raise
            entry.status = StageStatus.FAIL
            entry.next_action = NextAction.ABORT
            entry.error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            entry.duration_ms = (time.perf_counter() - started) * 1000.0
            entry.ended_at = _iso_now()
            if entry.confidence is not None and not entry.confidence_basis.strip():
                # Never silently store an underived number — drop it and say so.
                entry.confidence = None
                entry.warnings.append(TraceWarning(
                    code="confidence_basis_missing", severity="info",
                    message_en="Confidence was reported without a basis and was discarded.",
                    message_ja="根拠のない確信度は記録されませんでした。",
                ))
            self.trace.stages.append(entry)
            self._persist(entry)

    def skip(self, stage: StageId, *, reason_en: str = "", reason_ja: str = "") -> StageTrace:
        """Record a stage that legitimately did not apply to this drawing."""
        entry = StageTrace(
            stage=stage,
            attempt=len(self.trace.attempts(stage)) + 1,
            status=StageStatus.SKIPPED,
            ended_at=_iso_now(),
        )
        if reason_en or reason_ja:
            entry.reasoning.append(ReasoningNote(kind="derivation", text_en=reason_en, text_ja=reason_ja))
        self.trace.stages.append(entry)
        self._persist(entry)
        return entry

    def block(self, stage: StageId, *, code: str, en: str = "", ja: str = "") -> StageTrace:
        """Record a stage an upstream gate refused to let run (fail-closed)."""
        entry = StageTrace(
            stage=stage,
            attempt=len(self.trace.attempts(stage)) + 1,
            status=StageStatus.BLOCKED,
            next_action=NextAction.ASK_OPERATOR,
            ended_at=_iso_now(),
        )
        entry.warnings.append(TraceWarning(code=code, severity="error", message_en=en, message_ja=ja))
        self.trace.stages.append(entry)
        self._persist(entry)
        return entry

    def finish(self) -> EngineeringTrace:
        self.trace.ended_at = _iso_now()
        if self.job_dir and self.enabled:
            save_trace(self.job_dir, self.trace)
        return self.trace

    # ── internals ──
    def _record_ir(self, entry: StageTrace, ir: dict[str, Any]) -> None:
        try:
            delta = diff_ir(self._last_ir, ir)
            entry.ir_version_before = (
                self.trace.ir_versions[-1].version if self.trace.ir_versions else None
            )
            if self.job_dir and self.enabled:
                sha, rel = save_ir_blob(self.job_dir, ir)
            else:
                sha, rel = ir_sha256(ir), ""
            version = self.trace.next_ir_version()
            self.trace.ir_versions.append(IRVersion(
                version=version,
                stage=entry.stage,
                attempt=entry.attempt,
                sha256=sha,
                path=rel,
                created_at=_iso_now(),
            ))
            entry.ir_version_after = version
            entry.ir_delta = delta
            self._last_ir = ir
        except Exception:  # noqa: BLE001 — observability must never break the job
            pass

    def _persist(self, entry: StageTrace) -> None:
        if not (self.job_dir and self.enabled):
            return
        append_event(self.job_dir, {
            "ts": entry.ended_at,
            "stage": entry.stage.value,
            "attempt": entry.attempt,
            "status": entry.status.value,
            "duration_ms": round(entry.duration_ms, 2),
            "confidence": entry.confidence,
            "confidence_basis": entry.confidence_basis,
            "ir_version_after": entry.ir_version_after,
            "delta": entry.ir_delta.summary() if entry.ir_delta else None,
            "warnings": [w.code for w in entry.warnings],
            "next_action": entry.next_action.value,
            "error": entry.error,
        })
        save_trace(self.job_dir, self.trace)


def _iso_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


class NullRecorder(TraceRecorder):
    """Disabled recorder — same API, no I/O. Used when tracing is off so call
    sites never need a conditional."""

    def __init__(self) -> None:
        super().__init__(None, enabled=False)
