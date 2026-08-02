"""Citation ladder verification (P4-M9) — before grounded claims."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_CITE_RE = re.compile(r"\[(\d+)\]")


@dataclass(frozen=True, slots=True)
class CitationVerdict:
    ok: bool
    cited_indices: tuple[int, ...]
    missing_indices: tuple[int, ...]
    incomplete_sidecar: tuple[int, ...]
    uncited_when_required: bool
    reason: str = ""


def extract_citation_indices(text: str) -> tuple[int, ...]:
    return tuple(int(m.group(1)) for m in _CITE_RE.finditer(text or ""))


def verify_citations(
    answer: str,
    citation_map: dict[int, Any] | dict[str, Any],
    citation_sidecar: dict[int, Any] | dict[str, Any] | None = None,
    *,
    citation_required: bool = False,
) -> CitationVerdict:
    """
    TRUST gate: every [n] in answer must resolve to map + usable sidecar
    (page and/or bbox). When citation_required, empty cites on non-empty
    answer is a failure.
    """
    cited = extract_citation_indices(answer)
    # Normalize map keys to int
    cmap: dict[int, Any] = {}
    for k, v in (citation_map or {}).items():
        cmap[int(k)] = v
    side: dict[int, Any] = {}
    for k, v in (citation_sidecar or {}).items():
        side[int(k)] = v

    missing = tuple(i for i in cited if i not in cmap)
    incomplete: list[int] = []
    for i in cited:
        if i in missing:
            continue
        meta = side.get(i)
        if meta is None:
            # Map-only without sidecar is incomplete for TRUST bbox claims
            incomplete.append(i)
            continue
        has_page = meta.get("page") is not None
        has_bbox = meta.get("bbox") is not None
        if not (has_page or has_bbox):
            incomplete.append(i)

    uncited_required = bool(citation_required and answer.strip() and not cited)
    ok = not missing and not incomplete and not uncited_required
    reason = ""
    if missing:
        reason = f"missing_citations:{missing}"
    elif incomplete:
        reason = f"incomplete_sidecar:{tuple(incomplete)}"
    elif uncited_required:
        reason = "citation_required_but_none"
    return CitationVerdict(
        ok=ok,
        cited_indices=cited,
        missing_indices=missing,
        incomplete_sidecar=tuple(incomplete),
        uncited_when_required=uncited_required,
        reason=reason,
    )
