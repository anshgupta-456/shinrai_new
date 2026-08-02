"""Feature extraction helpers for SIL L1 (no intent / no LLM)."""

from __future__ import annotations

from sil.dto.request import AttachmentFeature, AttachmentInput


def mime_family_of(mime_type: str) -> str:
    """Map MIME type/subtype → coarse family used as a feature, not a decision."""
    primary = mime_type.strip().lower().split(";", 1)[0].strip()
    if "/" not in primary:
        return "unknown"
    typ, subtype = primary.split("/", 1)
    typ = typ.strip()
    subtype = subtype.strip()
    if typ == "application" and subtype in {"pdf", "x-pdf"}:
        return "pdf"
    if typ == "application" and (
        subtype
        in {
            "msword",
            "vnd.openxmlformats-officedocument.wordprocessingml.document",
            "vnd.oasis.opendocument.text",
            "rtf",
        }
        or "word" in subtype
        or "document" in subtype
    ):
        return "document"
    if typ == "application" and ("spreadsheet" in subtype or subtype in {"vnd.ms-excel", "csv"}):
        return "spreadsheet"
    if typ in {"image", "audio", "video", "text"}:
        return typ
    if typ == "application":
        return "application"
    return typ or "unknown"


def extract_attachment_features(
    attachments: tuple[AttachmentInput, ...],
) -> tuple[AttachmentFeature, ...]:
    out: list[AttachmentFeature] = []
    for att in attachments:
        out.append(
            AttachmentFeature(
                mime_family=mime_family_of(att.mime_type),
                size=att.size,
                doc_id=att.doc_id.strip() if att.doc_id else None,
            )
        )
    return tuple(out)


def primary_mime_family(features: tuple[AttachmentFeature, ...]) -> str | None:
    if not features:
        return None
    families = {f.mime_family for f in features}
    if len(families) == 1:
        return next(iter(families))
    return "mixed"
