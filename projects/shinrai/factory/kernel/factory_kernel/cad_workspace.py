"""Evidence-backed CAD global workspace for the Factory pipeline.

This is the functional analogue of a shared reasoning workspace: specialists
publish evidence and unresolved constraints, then CAD emission is allowed only
after the workspace says the task is understood. It is deliberately explicit
and auditable; it is not a claim to expose a model's private chain of thought.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from factory_kernel.clarify_policy import is_hard

WorkspaceAction = Literal[
    "emit_cad_ir_then_validate",
    "need_review",
    "ask_operator",
]


class WorkspaceEvidence(BaseModel):
    id: str
    kind: str
    value: float
    unit: str | None = None
    page: int = Field(default=1, ge=1)
    bbox: list[float] | None = None
    source: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class WorkspaceFact(BaseModel):
    id: str
    kind: str
    evidence_ids: list[str] = Field(default_factory=list)
    status: Literal["confirmed", "candidate", "conflict", "unknown"]


class CADWorkspace(BaseModel):
    version: Literal["1"] = "1"
    source_page_count: int = Field(default=1, ge=1)
    pages_read: list[int] = Field(default_factory=list)
    evidence: list[WorkspaceEvidence] = Field(default_factory=list)
    facts: list[WorkspaceFact] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)
    next_action: WorkspaceAction
    task_understood: bool
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)

    def blocking_codes(self) -> list[str]:
        return sorted({code for code in self.unresolved if is_hard(code)})

    def clarify_items(self) -> list[dict[str, str]]:
        return [
            {
                "code": code,
                "message_en": (
                    "All source pages must be read before CAD generation."
                    if code == "source_pages_unread"
                    else "The drawing contains an unresolved manufacturing constraint."
                ),
                "message_ja": (
                    "CAD生成の前に、すべての原稿ページを読み取る必要があります。"
                    if code == "source_pages_unread"
                    else "図面に未解決の製造条件があります。"
                ),
            }
            for code in self.blocking_codes()
        ]


def build_cad_workspace(
    graph: Any,
    *,
    source_page_count: int,
    pages_read: list[int] | None = None,
    confidence: float | None = None,
) -> CADWorkspace:
    """Build a shared workspace before `ir_from_constraints` can emit CAD."""
    expected = max(1, int(source_page_count))
    read = sorted({int(page) for page in (pages_read or []) if 1 <= int(page) <= expected})
    unresolved = [str(code) for code in (getattr(graph, "unresolved", None) or []) if code]
    if read != list(range(1, expected + 1)):
        unresolved.append("source_pages_unread")

    graph_confidence = float(getattr(graph, "confidence", 0.0) or 0.0)
    evidence: list[WorkspaceEvidence] = []
    facts: list[WorkspaceFact] = []
    for index, node in enumerate(getattr(graph, "nodes", None) or [], start=1):
        evidence_id = f"constraint-{index}"
        evidence.append(
            WorkspaceEvidence(
                id=evidence_id,
                kind=str(getattr(node, "kind", "unknown")),
                value=float(getattr(node, "value", 0.0)),
                unit=getattr(node, "unit", None),
                page=max(1, int(getattr(node, "page", 1) or 1)),
                bbox=getattr(node, "bbox", None),
                source=str(getattr(node, "source", "")),
                confidence=graph_confidence,
            )
        )
        facts.append(
            WorkspaceFact(
                id=f"fact-{index}",
                kind=str(getattr(node, "kind", "unknown")),
                evidence_ids=[evidence_id],
                status="confirmed" if evidence[-1].page in read else "unknown",
            )
        )

    blocking = sorted({code for code in unresolved if is_hard(code)})
    task_understood = not blocking
    action: WorkspaceAction
    if "source_pages_unread" in blocking:
        action = "ask_operator"
    elif blocking:
        action = "need_review"
    else:
        action = "emit_cad_ir_then_validate"

    return CADWorkspace(
        source_page_count=expected,
        pages_read=read,
        evidence=evidence,
        facts=facts,
        unresolved=sorted(set(unresolved)),
        next_action=action,
        task_understood=task_understood,
        confidence=max(0.0, min(1.0, confidence if confidence is not None else graph_confidence)),
    )
