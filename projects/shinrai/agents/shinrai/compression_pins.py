"""compression_pins.py — never-compress the moat and TRUST evidence (E2.5).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A 90-turn grading marathon will compress. If compression summarises a
`grading_commit` mint or a bbox citation into a one-line stub, the teacher
loses the only bytes that make the seal honest. This predicate is the pin:
the hermes compressor asks it before pruning a message (VENDOR.md #14).
Absent overlay → vanilla hermes, unchanged.
"""

from __future__ import annotations

from typing import Any

_DRAFT_MARKER = "__shinrai_approval_draft__"


def _blob(msg: dict[str, Any]) -> str:
    parts: list[str] = []
    content = msg.get("content")
    if isinstance(content, str):
        parts.append(content)
    for tc in msg.get("tool_calls") or []:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        parts.append(str(fn.get("name") or ""))
        parts.append(str(fn.get("arguments") or ""))
    return "\n".join(parts)


def is_protected_message(msg: dict[str, Any] | None) -> bool:
    """True when compressing this message would drop a mint or a TRUST cite."""
    if not isinstance(msg, dict):
        return False
    blob = _blob(msg)
    if _DRAFT_MARKER in blob:
        return True
    if "grading_commit" in blob or "exam_publish" in blob:
        return True
    if "citation_verification" in blob:
        return True
    # Agent-sources / brain_search hits carry ingest-owned bboxes.
    if '"bbox"' in blob and "page_start" in blob:
        return True
    return False
