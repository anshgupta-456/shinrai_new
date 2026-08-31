"""Engineering Understanding Document (EUD) — the AI-stage reasoning structure.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The EUD is an INTERMEDIATE structure that lives ONLY inside the vision (AI) stage.
Gemma 4 E4B Vision reads an engineering drawing plus its surrounding context
(OCR markdown, retrieved GBrain engineering context, previous-page context,
title block, revision notes) and produces an EUD: a rich description of what the
drawing MEANS — geometry topology, dimensions, handwritten instructions,
revisions, annotations, title block, material, and PER-FEATURE confidence.

The EUD NEVER crosses the trust boundary. Before any deterministic code runs it is
converted (``eud_to_sketchir.py``) into a strict, schema-valid SketchIR. From that
point on the existing TRUST pipeline is unchanged:

    OCR owns numbers · kernel owns coordinates · vision owns topology only
    SketchIR is the boundary · verify.py is the final authority

This module is deliberately LENIENT: the VLM emits loose JSON, so every field has
a safe default and ``parse_eud`` never raises — a malformed EUD degrades to a
low-confidence document with an ``ambiguities`` note, never a crash.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# ── vocabularies (advisory — the VLM may emit others; we keep them as strings) ──
DocumentType = Literal[
    "engineering_drawing",
    "scanned_pdf",
    "handwritten_instruction",
    "revision_markup",
    "order_form",
    "photo",
    "unknown",
]

# Handwritten manufacturing instruction → a structured operation the operator/kernel
# can reason about instead of free text. These are INTENT, not executable geometry.
InstructionOp = Literal[
    "modify_dimension",   # "Increase Ø10 to Ø12"
    "add_feature",        # "Add 2 more holes here"
    "remove_feature",     # "Delete this slot"
    "mirror",             # "Mirror this side"
    "chamfer",            # "Chamfer all edges"
    "fillet",             # "Round these corners R2"
    "drill",              # "Drill after bending"
    "bend",               # "Bend 90° here"
    "deburr",             # "Deburr all edges"
    "finish",             # "Anodize black"
    "sequence",           # ordering note: "Drill after bending"
    "ignore_revision",    # "Ignore previous revision"
    "note",               # generic manufacturing note
    "unknown",
]


class DetectedView(BaseModel):
    """One drawing view the model recognised, with its manufacturing role."""

    model_config = ConfigDict(extra="ignore")
    kind: str = "unknown"  # front|top|side|section|detail|isometric|dimension_sheet|unknown
    page: int = 1
    role: str = ""         # primary_profile | auxiliary | dimensions | title_block | ...
    description: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class EntityProposal(BaseModel):
    """A TOPOLOGY proposal only — shape + rough position. Numbers here are the
    model's reading; OCR/the deterministic parser own the authoritative values."""

    model_config = ConfigDict(extra="allow")  # keep rect/circle/polygon-specific fields
    id: str = ""
    kind: str = ""         # rect|circle|polygon|line|arc|hole
    role: str = ""         # profile | hole | cutout | reference
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class GeometryUnderstanding(BaseModel):
    model_config = ConfigDict(extra="ignore")
    part_family: str = "unknown"     # plate|bracket|shaft|disk|flange|sheet_metal_bend|unknown
    primary_view: str = "unknown"
    profile_summary: str = ""        # natural-language topology description
    entities: list[EntityProposal] = Field(default_factory=list)
    # Either prose ("4 holes symmetric about center") or structured objects
    # ({"type":"symmetric","members":[...]}) — tolerate both at the boundary.
    relationships: list[Any] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class DimensionReading(BaseModel):
    """A dimension the model saw. ``source`` records printed vs handwritten so the
    converter and merge step know that OCR (printed) is authoritative for numbers."""

    model_config = ConfigDict(extra="ignore")
    raw: str = ""
    kind: str = "linear"   # linear|diameter|radius|thickness|angle|chamfer
    value: float | None = None
    target: str = ""       # feature/entity id the dimension applies to
    source: Literal["printed", "handwritten", "unknown"] = "printed"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class HandwrittenInstruction(BaseModel):
    """A handwritten manufacturing instruction parsed into a structured operation."""

    model_config = ConfigDict(extra="ignore")
    raw: str = ""
    operation: str = "unknown"       # one of InstructionOp (kept loose)
    target: str | None = None        # affected feature / edge / side
    params: dict[str, Any] = Field(default_factory=dict)  # {"from":10,"to":12} etc.
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class AnnotationNote(BaseModel):
    model_config = ConfigDict(extra="ignore")
    raw: str = ""
    kind: str = "note"     # note|correction|qty|material|finish|symbol|tolerance|other
    target: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class RevisionNote(BaseModel):
    model_config = ConfigDict(extra="ignore")
    raw: str = ""
    revision: str | None = None      # "Rev C", "△2"
    change: str = ""
    supersedes: str | None = None    # dimension/feature id this revision overrides
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class TitleBlock(BaseModel):
    model_config = ConfigDict(extra="ignore")
    part_name: str | None = None
    part_number: str | None = None
    material: str | None = None
    quantity: str | None = None
    scale: str | None = None
    date: str | None = None
    drawer: str | None = None
    revision: str | None = None
    company: str | None = None


class FeatureConfidence(BaseModel):
    """Per-feature confidence — replaces a single global number for evaluation."""

    model_config = ConfigDict(extra="ignore")
    feature: str = ""
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    """None = the model did not say. NOT the same as 0.0, and not the same as good.

    It defaulted to 0.0, which made "unknown" and "certainly wrong" the same value and
    reported unknown as a real reading of zero in the trace. Both must fail closed; only
    one of them is something the model actually claimed."""


class Ambiguity(BaseModel):
    """An uncertain region — becomes a SketchIR clarify item at the boundary."""

    model_config = ConfigDict(extra="ignore")
    code: str = "ambiguous_region"
    message_en: str = ""
    message_ja: str = ""


class EngineeringUnderstandingDocument(BaseModel):
    """The full EUD. AI-stage only; converted to SketchIR before the trust boundary."""

    model_config = ConfigDict(extra="ignore")

    @model_validator(mode="before")
    @classmethod
    def _tolerate_nulls(cls, data: Any) -> Any:
        """The VLM often emits ``null`` for a field it has nothing to say about
        (e.g. ``"title_block": null`` on a sketch with no title block, or
        ``"views": null``). A ``default_factory`` only fills an ABSENT key, so an
        explicit null would raise and collapse the whole EUD into salvage. Drop
        null values for any field that has a default, and strip null elements from
        list fields, so a single empty section never discards a good understanding.
        """
        if not isinstance(data, dict):
            return data
        for name, field in cls.model_fields.items():
            if name not in data:
                continue
            val = data[name]
            if val is None and (
                field.default_factory is not None or field.default is not None
            ):
                # let the field's own default win instead of failing on null
                del data[name]
            elif isinstance(val, list):
                data[name] = [item for item in val if item is not None]
        return data

    document_type: str = "unknown"
    units: str = "mm"                # mm|in|unknown
    part_family: str = "unknown"
    material: str | None = None

    views: list[DetectedView] = Field(default_factory=list)
    geometry: GeometryUnderstanding = Field(default_factory=GeometryUnderstanding)
    dimensions: list[DimensionReading] = Field(default_factory=list)
    handwritten_notes: list[HandwrittenInstruction] = Field(default_factory=list)
    annotations: list[AnnotationNote] = Field(default_factory=list)
    revision_notes: list[RevisionNote] = Field(default_factory=list)
    manufacturing_notes: list[str] = Field(default_factory=list)
    title_block: TitleBlock = Field(default_factory=TitleBlock)

    feature_confidence: list[FeatureConfidence] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    ambiguities: list[Ambiguity] = Field(default_factory=list)

    # provenance of the sources fed to the model (filled by extract_eud, not the VLM)
    sources_used: dict[str, Any] = Field(default_factory=dict)

    def min_feature_confidence(self) -> float:
        """Lowest per-feature confidence, or the global confidence if none tracked.

        Unknown counts as 0.0. A feature nobody scored cannot raise the floor of a
        document's confidence, and treating it as absent would let one unread feature
        sit inside a number that says everything was read.
        """
        if not self.feature_confidence:
            return self.confidence
        return min(
            (0.0 if fc.confidence is None else fc.confidence)
            for fc in self.feature_confidence
        )


def parse_eud(data: Any) -> EngineeringUnderstandingDocument:
    """Fail-soft parse of a VLM's loose EUD JSON into the typed document.

    Never raises: an unparseable payload becomes a near-empty, zero-confidence EUD
    carrying an ``ambiguities`` note, so the caller can route to clarify rather than
    crash the pipeline.
    """
    if not isinstance(data, dict):
        return EngineeringUnderstandingDocument(
            document_type="unknown",
            confidence=0.0,
            ambiguities=[Ambiguity(
                code="eud_unparseable",
                message_en="The model did not return a structured understanding document.",
                message_ja="構造化された理解ドキュメントを取得できませんでした。",
            )],
        )
    try:
        return EngineeringUnderstandingDocument.model_validate(data)
    except Exception:  # noqa: BLE001 — lenient by design; partial-salvage below
        salvaged: dict[str, Any] = {}
        for key in ("document_type", "units", "part_family", "material", "confidence"):
            if key in data:
                salvaged[key] = data[key]
        salvaged.setdefault("ambiguities", []).append({
            "code": "eud_partial",
            "message_en": "Understanding document was partially malformed — review needed.",
            "message_ja": "理解ドキュメントの一部が不正でした。確認が必要です。",
        })
        try:
            return EngineeringUnderstandingDocument.model_validate(salvaged)
        except Exception:  # noqa: BLE001
            return EngineeringUnderstandingDocument(confidence=0.0)
