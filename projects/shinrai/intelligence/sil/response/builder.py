"""Response Builder — merge streams + citation ladder + frame emit (P4-M10)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sil.observability.metrics import MetricsPort, get_metrics
from sil.response.citation_ladder import CitationVerdict, verify_citations
from sil.response.frames import (
    approval_draft_frame,
    citation_frame,
    degraded_frame,
    done_frame,
    error_frame,
    token_frame,
)


@dataclass(frozen=True, slots=True)
class ResponseBuildInput:
    run_id: str
    text: str
    citation_map: dict[int, Any] = field(default_factory=dict)
    citation_sidecar: dict[int, Any] = field(default_factory=dict)
    citation_required: bool = False
    approval_drafts: tuple[dict[str, str], ...] = ()
    degraded_reasons: tuple[str, ...] = ()
    status: str = "completed"
    error: str | None = None
    already_streamed: bool = False
    """True when spark.generate already emitted incremental token frames."""


@dataclass(frozen=True, slots=True)
class ResponseBuildResult:
    events: tuple[dict[str, Any], ...]
    text: str
    grounded: bool
    citation: CitationVerdict
    ok: bool


class ResponseBuilder:
    """
    Final L6 Response Builder.
    Emits token / citation / approval_draft / degraded / error / done.
    Never lands moat; never claims groundedness without citation ladder pass.
    """

    def __init__(self, metrics: MetricsPort | None = None) -> None:
        self.metrics = metrics or get_metrics()

    def build(self, inp: ResponseBuildInput) -> ResponseBuildResult:
        events: list[dict[str, Any]] = []

        for reason in inp.degraded_reasons:
            events.append(degraded_frame(reason=reason, run_id=inp.run_id))

        if inp.error:
            events.append(error_frame(message=inp.error, run_id=inp.run_id))
            events.append(done_frame(status=inp.status or "failed", run_id=inp.run_id))
            return ResponseBuildResult(
                events=tuple(events),
                text=inp.text,
                grounded=False,
                citation=CitationVerdict(
                    ok=False,
                    cited_indices=(),
                    missing_indices=(),
                    incomplete_sidecar=(),
                    uncited_when_required=False,
                    reason=inp.error,
                ),
                ok=False,
            )

        # When generate streamed deltas live, the client already has the text —
        # re-emitting it here would duplicate the whole answer.
        if inp.text and not inp.already_streamed:
            events.append(token_frame(text=inp.text, run_id=inp.run_id))

        verdict = verify_citations(
            inp.text,
            inp.citation_map,
            inp.citation_sidecar,
            citation_required=inp.citation_required,
        )
        if not verdict.ok:
            self.metrics.inc_citation_verify_fail()
            events.append(
                error_frame(
                    message=f"citation_verify_failed:{verdict.reason}",
                    run_id=inp.run_id,
                    code="sil.citation.verify_fail",
                )
            )
            events.append(done_frame(status="failed", run_id=inp.run_id))
            return ResponseBuildResult(
                events=tuple(events),
                text=inp.text,
                grounded=False,
                citation=verdict,
                ok=False,
            )

        for idx in verdict.cited_indices:
            meta = dict(inp.citation_map.get(idx) or {})
            side = dict(inp.citation_sidecar.get(idx) or {})
            events.append(
                citation_frame(
                    index=idx,
                    run_id=inp.run_id,
                    text=str(meta.get("text") or ""),
                    page=side.get("page"),
                    bbox=side.get("bbox"),
                    doc_id=str(meta.get("doc_id") or "") or None,
                )
            )

        for draft in inp.approval_drafts:
            events.append(
                approval_draft_frame(
                    draft_id=str(draft.get("draft_id") or ""),
                    action_kind=str(draft.get("action_kind") or ""),
                    tool_name=str(draft.get("tool_name") or ""),
                    run_id=inp.run_id,
                )
            )

        grounded = bool(inp.citation_required and verdict.ok and verdict.cited_indices)
        events.append(done_frame(status=inp.status, run_id=inp.run_id, grounded=grounded))
        return ResponseBuildResult(
            events=tuple(events),
            text=inp.text,
            grounded=grounded,
            citation=verdict,
            ok=True,
        )
