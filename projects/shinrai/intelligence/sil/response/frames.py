"""SIL event frame helpers (P4-M10)."""

from __future__ import annotations

from typing import Any

from sil.dto.events import SIL_EVENT_TYPES
from sil.errors import ValidationError


def frame(event_type: str, **payload: Any) -> dict[str, Any]:
    if event_type not in SIL_EVENT_TYPES:
        raise ValidationError(
            "sil.events.unknown_type",
            f"unknown SIL event type: {event_type!r}",
            field="type",
        )
    out: dict[str, Any] = {"type": event_type}
    out.update(payload)
    return out


def token_frame(*, text: str, run_id: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"text": text}
    if run_id:
        payload["run_id"] = run_id
    return frame("token", **payload)


def citation_frame(
    *,
    index: int,
    text: str = "",
    page: Any = None,
    bbox: Any = None,
    doc_id: str | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"index": index, "text": text}
    if page is not None:
        payload["page"] = page
    if bbox is not None:
        payload["bbox"] = bbox
    if doc_id:
        payload["doc_id"] = doc_id
    if run_id:
        payload["run_id"] = run_id
    return frame("citation", **payload)


def approval_draft_frame(
    *,
    draft_id: str,
    action_kind: str = "",
    tool_name: str = "",
    run_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "draft_id": draft_id,
        "action_kind": action_kind,
        "tool_name": tool_name,
    }
    if run_id:
        payload["run_id"] = run_id
    return frame("approval_draft", **payload)


def degraded_frame(*, reason: str, run_id: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"reason": reason}
    if run_id:
        payload["run_id"] = run_id
    return frame("degraded", **payload)


def error_frame(
    *,
    message: str,
    run_id: str | None = None,
    code: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"message": message}
    if code:
        payload["code"] = code
    if run_id:
        payload["run_id"] = run_id
    return frame("error", **payload)


def done_frame(
    *,
    status: str,
    run_id: str | None = None,
    grounded: bool | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"status": status}
    if grounded is not None:
        payload["grounded"] = grounded
    if run_id:
        payload["run_id"] = run_id
    return frame("done", **payload)
