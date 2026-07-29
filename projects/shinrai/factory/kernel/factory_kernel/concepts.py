"""Engineering concept vocabulary + ExpectedUnderstanding — the semantic layer.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: ADR-0008 §1/§4/§6. This is the *second* reasoning path's output type and the
closed vocabulary both paths are scored against.

**The invariant that makes this safe: ExpectedUnderstanding is semantics-only.**
It carries no coordinates, no exact dimensions, no CAD topology, and it is not a
SketchIR. That is structural, not a rule someone must remember — a type that cannot
express geometry cannot fabricate it, and cannot be quietly promoted to a fallback
generator the first time the pipeline fails (ADR-0008 §1).

    Pipeline                     Reasoner
      hole                         "upper mounting hole"
      x = 20                       "clearance hole"
      y = 35                       "likely part of a symmetric bolt pattern"
      diameter = 10

**The vocabulary is CLOSED and VERSIONED.** Adding a concept changes the denominator
of every coverage score and retroactively drops historic numbers, so it is a version
bump — never a silent edit. (ADR-0006's lesson: metrics must move in lockstep with the
IR, or additive detection reads as a regression.)
"""
from __future__ import annotations

import re
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from factory_kernel.trace import EvidenceRef, StageId

CONCEPT_VOCAB_VERSION = "v1"


class ConceptKind(str, Enum):
    """What sort of engineering claim a concept makes. Determines which stage owns
    it and how the comparator may check it."""

    DOCUMENT = "document"          # units, projection — Drawing Understanding
    PART = "part"                  # part family, process — Mechanical Understanding
    BASE = "base"                  # base profile, primary operation — Base Feature
    FEATURE = "feature"            # holes, chamfers, slots — Feature Recognition
    RELATIONSHIP = "relationship"  # bolt circle, symmetry — Relationship & Constraint
    OPERATION = "operation"        # extrude, revolve — CAD Planning


class Concept(BaseModel):
    """One member of the closed vocabulary."""

    model_config = ConfigDict(frozen=True)
    key: str
    kind: ConceptKind
    label_en: str
    label_ja: str
    #: stage whose job it is to establish this concept — the ownership map (ADR-0008 §3)
    owner: StageId
    #: absence in a drawing that has it is a geometry gap, not a cosmetic note
    structural: bool = False


def _c(key: str, kind: ConceptKind, en: str, ja: str, owner: StageId, structural: bool = False) -> Concept:
    return Concept(key=key, kind=kind, label_en=en, label_ja=ja, owner=owner, structural=structural)


#: CONCEPT_VOCAB_V1 — the closed list. Extending this is a VERSION BUMP.
CONCEPT_VOCAB: tuple[Concept, ...] = (
    # ── document level ──
    _c("units", ConceptKind.DOCUMENT, "Units", "単位", StageId.DRAWING_UNDERSTANDING),
    _c("projection", ConceptKind.DOCUMENT, "Projection", "投影法", StageId.DRAWING_UNDERSTANDING),
    _c("view_set", ConceptKind.DOCUMENT, "View segmentation", "ビュー分割", StageId.DRAWING_UNDERSTANDING),
    _c("title_block", ConceptKind.DOCUMENT, "Title block", "表題欄", StageId.DRAWING_UNDERSTANDING),
    # ── part level ──
    _c("part_family", ConceptKind.PART, "Part family", "部品種別", StageId.MECHANICAL_UNDERSTANDING),
    _c("manufacturing_process", ConceptKind.PART, "Manufacturing process", "製造工程", StageId.MECHANICAL_UNDERSTANDING),
    _c("material", ConceptKind.PART, "Material", "材質", StageId.MECHANICAL_UNDERSTANDING),
    # ── base feature ──
    _c("base_profile", ConceptKind.BASE, "Base profile", "基本形状", StageId.BASE_FEATURE, structural=True),
    _c("thickness", ConceptKind.BASE, "Thickness", "板厚", StageId.BASE_FEATURE, structural=True),
    # ── features ──
    _c("through_hole", ConceptKind.FEATURE, "Through hole", "貫通穴", StageId.FEATURE_RECOGNITION, structural=True),
    _c("blind_hole", ConceptKind.FEATURE, "Blind hole", "止まり穴", StageId.FEATURE_RECOGNITION, structural=True),
    _c("counterbore", ConceptKind.FEATURE, "Counterbore", "ザグリ", StageId.FEATURE_RECOGNITION, structural=True),
    _c("countersink", ConceptKind.FEATURE, "Countersink", "皿ザグリ", StageId.FEATURE_RECOGNITION, structural=True),
    _c("thread", ConceptKind.FEATURE, "Thread", "ねじ", StageId.FEATURE_RECOGNITION),
    _c("slot", ConceptKind.FEATURE, "Slot", "長穴", StageId.FEATURE_RECOGNITION, structural=True),
    _c("pocket", ConceptKind.FEATURE, "Pocket", "ポケット", StageId.FEATURE_RECOGNITION, structural=True),
    _c("chamfer", ConceptKind.FEATURE, "Chamfer", "面取り", StageId.FEATURE_RECOGNITION),
    _c("fillet", ConceptKind.FEATURE, "Fillet", "フィレット", StageId.FEATURE_RECOGNITION),
    _c("keyway", ConceptKind.FEATURE, "Keyway", "キー溝", StageId.FEATURE_RECOGNITION, structural=True),
    _c("groove", ConceptKind.FEATURE, "Groove", "溝", StageId.FEATURE_RECOGNITION),
    _c("taper", ConceptKind.FEATURE, "Taper", "テーパ", StageId.FEATURE_RECOGNITION),
    _c("boss", ConceptKind.FEATURE, "Boss", "ボス", StageId.FEATURE_RECOGNITION),
    # ── relationships ──
    _c("bolt_circle", ConceptKind.RELATIONSHIP, "Bolt circle", "ボルト円", StageId.RELATIONSHIP_CONSTRAINT),
    _c("hole_pattern", ConceptKind.RELATIONSHIP, "Hole pattern", "穴パターン", StageId.RELATIONSHIP_CONSTRAINT),
    _c("symmetry", ConceptKind.RELATIONSHIP, "Symmetry", "対称", StageId.RELATIONSHIP_CONSTRAINT),
    _c("concentricity", ConceptKind.RELATIONSHIP, "Concentricity", "同心", StageId.RELATIONSHIP_CONSTRAINT),
    # ── operations ──
    _c("extrude", ConceptKind.OPERATION, "Extrude", "押し出し", StageId.CAD_PLANNING),
    _c("revolve", ConceptKind.OPERATION, "Revolve", "回転", StageId.CAD_PLANNING),
    _c("sheet_bend", ConceptKind.OPERATION, "Sheet bend", "曲げ", StageId.CAD_PLANNING),
    # ── manufacturing metadata ──
    _c("surface_finish", ConceptKind.PART, "Surface finish", "表面処理", StageId.MECHANICAL_UNDERSTANDING),
    _c("tolerance", ConceptKind.PART, "Tolerance", "公差", StageId.MECHANICAL_UNDERSTANDING),
    _c("gdt", ConceptKind.PART, "GD&T", "幾何公差", StageId.MECHANICAL_UNDERSTANDING),
)

CONCEPTS: dict[str, Concept] = {c.key: c for c in CONCEPT_VOCAB}
CONCEPT_KEYS: frozenset[str] = frozenset(CONCEPTS)


def concept(key: str) -> Concept | None:
    return CONCEPTS.get(key)


def owner_of(key: str) -> StageId | None:
    c = CONCEPTS.get(key)
    return c.owner if c else None


# ── the engineering knowledge graph ───────────────────────────────────────────
# Concepts are not independent. A bolt pattern CONTAINS holes; a hole REQUIRES a
# diameter and a centre. Storing those relations lets the system say
# "hole present, diameter missing" deterministically — no second model needed.
#
# This also fixes a real weakness in the metrics: without required properties, a
# hole carrying no diameter scores as a capability HIT. It was detected but it is
# not usable, and the score should say so.

#: concept → properties an IR element must carry for the concept to be COMPLETE.
#: Checked against the element itself and its ``params`` block (ADR-0006 carriers).
REQUIRED_PROPERTIES: dict[str, tuple[str, ...]] = {
    "through_hole": ("diameter", "center"),
    "blind_hole": ("diameter", "center", "depth"),
    "counterbore": ("diameter", "center", "cbore_diameter", "cbore_depth"),
    "countersink": ("diameter", "center", "csink_diameter", "csink_angle"),
    "slot": ("length", "width"),
    "pocket": ("width", "height"),
    "chamfer": ("size",),
    "fillet": ("radius",),
    "thread": ("designation",),
    "keyway": ("width", "depth"),
    "bolt_circle": ("diameter", "count"),
    "taper": ("angle",),
    "groove": ("width", "depth"),
    "base_profile": (),
    "extrude": ("height",),
    "revolve": ("angle",),
}

#: concept → concepts it may contain. Used to explain a finding in engineering terms
#: ("the bolt circle is present but its holes are not") rather than as a flat list.
CONTAINS: dict[str, tuple[str, ...]] = {
    "bolt_circle": ("through_hole", "thread"),
    "hole_pattern": ("through_hole", "blind_hole", "thread"),
    "base_profile": ("through_hole", "blind_hole", "slot", "pocket", "chamfer", "fillet"),
}

#: property aliases — the IR spells the same engineering property several ways
#: depending on which lane produced the element.
_PROPERTY_ALIASES: dict[str, tuple[str, ...]] = {
    "diameter": ("diameter", "dia", "d", "hole_diameter"),
    "center": ("center", "centre", "position", "pos"),
    "depth": ("depth", "blind_depth", "z_depth"),
    "size": ("size", "length", "c", "chamfer_size"),
    "radius": ("radius", "r", "fillet_radius"),
    "length": ("length", "l", "slot_length"),
    "width": ("width", "w", "slot_width"),
    "height": ("height", "h"),
    "angle": ("angle", "deg", "angle_deg"),
    "count": ("count", "n", "qty"),
    "designation": ("designation", "spec", "thread_spec", "qualifier"),
    "cbore_diameter": ("cbore_diameter", "counterbore_diameter", "cb_dia"),
    "cbore_depth": ("cbore_depth", "counterbore_depth", "cb_depth"),
    "csink_diameter": ("csink_diameter", "countersink_diameter"),
    "csink_angle": ("csink_angle", "countersink_angle"),
}


def _has_property(item: dict[str, Any], prop: str) -> bool:
    params = item.get("params") if isinstance(item.get("params"), dict) else {}
    for name in _PROPERTY_ALIASES.get(prop, (prop,)):
        for source in (item, params):
            value = source.get(name)
            if value not in (None, "", [], {}):
                return True
    return False


def missing_properties(concept_key: str, item: dict[str, Any]) -> list[str]:
    """Required properties this element does not carry.

    A non-empty result means the concept was *detected but is not usable* — the
    distinction between "we saw a hole" and "we can machine it".
    """
    required = REQUIRED_PROPERTIES.get(concept_key, ())
    return [p for p in required if not _has_property(item, p)]


def incomplete_concepts(ir: dict[str, Any] | None) -> list[tuple[str, str, list[str]]]:
    """(concept, element_id, missing properties) for every incomplete element.

    Deterministic — the knowledge graph answers "hole exists but diameter doesn't"
    without a second model being asked an opinion.
    """
    out: list[tuple[str, str, list[str]]] = []
    if not ir:
        return out
    for feat in ir.get("features") or []:
        if not isinstance(feat, dict):
            continue
        raw = str(feat.get("feature_type") or feat.get("kind") or "").lower()
        key = _IR_FEATURE_TO_CONCEPT.get(raw)
        if key == "through_hole" and _blind(feat):
            key = "blind_hole"
        if not key:
            continue
        gaps = missing_properties(key, feat)
        if gaps:
            out.append((key, str(feat.get("id") or "?"), gaps))
    for op in ir.get("ops") or []:
        if not isinstance(op, dict):
            continue
        key = _IR_OP_TO_CONCEPT.get(str(op.get("kind") or "").lower())
        if key:
            gaps = missing_properties(key, op)
            if gaps:
                out.append((key, str(op.get("kind")), gaps))
    return out


# ── the reasoner's output type ────────────────────────────────────────────────

class ConceptClaim(BaseModel):
    """One asserted concept, with the evidence that grounds it.

    ``count`` is a cardinality (4 holes), never a coordinate. An unevidenced claim
    is a HYPOTHESIS: it is reported but ranks below a cited one and can never on its
    own be a root cause (ADR-0008 §Consequences).
    """

    model_config = ConfigDict(extra="ignore")
    key: str
    present: bool = True
    count: int | None = None
    qualifier: str = ""              # "M8" | "third_angle" | "SPHC" — a label, not geometry
    confidence: float = 0.0
    basis: str = ""                  # mandatory discipline, same as confidence_basis
    evidence: list[EvidenceRef] = Field(default_factory=list)

    @property
    def evidenced(self) -> bool:
        return bool(self.evidence)


class ExpectedUnderstanding(BaseModel):
    """What an independent reading believes the drawing communicates.

    Deliberately NOT a SketchIR and deliberately coordinate-free — see the module
    docstring. Nothing in this type can be handed to ``resolve()`` or an emitter.
    """

    model_config = ConfigDict(extra="ignore")

    schema_version: str = "expected-understanding/v1"
    vocab_version: str = CONCEPT_VOCAB_VERSION
    source: str = "deterministic"    # deterministic | vlm — which tier produced it
    claims: list[ConceptClaim] = Field(default_factory=list)

    # semantic summary — prose and labels only, never numbers that could be geometry
    part_family: str = "unknown"
    manufacturing_process: str = "unknown"
    intent_en: str = ""
    intent_ja: str = ""

    def keys(self) -> set[str]:
        return {c.key for c in self.claims if c.present}

    def claim(self, key: str) -> ConceptClaim | None:
        return next((c for c in self.claims if c.key == key), None)

    def evidenced_keys(self) -> set[str]:
        return {c.key for c in self.claims if c.present and c.evidenced}


# ── reading concepts OUT of a pipeline SketchIR ───────────────────────────────
# The comparator needs both sides expressed in the same vocabulary. This projects
# an IR down to concepts — deliberately lossy: coordinates are discarded, because
# comparison happens only on semantics (ADR-0008 §1).

_IR_FEATURE_TO_CONCEPT = {
    "hole": "through_hole",
    "counterbore": "counterbore",
    "countersink": "countersink",
    "thread": "thread",
    "tap": "thread",
    "slot": "slot",
    "obround": "slot",
    "pocket": "pocket",
    "rect_cutout": "pocket",
    "chamfer": "chamfer",
    "fillet": "fillet",
    "keyway": "keyway",
    "groove": "groove",
    "taper": "taper",
    "boss": "boss",
    "bolt_circle": "bolt_circle",
}

_IR_OP_TO_CONCEPT = {"extrude": "extrude", "revolve": "revolve", "sheet_bend": "sheet_bend"}


def _blind(item: dict[str, Any]) -> bool:
    """A hole is blind only when it carries a REAL depth.

    Checking key presence alone made ``{"blind_depth": None}`` classify as blind and
    then report its own depth as a missing required property — inventing an
    incompleteness. A null depth means the hole goes through.
    """
    params = item.get("params") if isinstance(item.get("params"), dict) else {}
    for source in (item, params):
        for key in ("depth", "blind_depth"):
            value = source.get(key)
            if isinstance(value, (int, float)) and value > 0:
                return True
    return False


def concepts_in_ir(ir: dict[str, Any] | None) -> dict[str, int]:
    """Concept → count, as expressed by a pipeline SketchIR.

    Carried-but-unrealised features count as PRESENT: ADR-0006 keeps a detected
    chamfer as ``proposed`` rather than dropping it, and detection is what the
    comparator measures. Whether it reached the solid is CAD Generation's concern.
    """
    out: dict[str, int] = {}
    if not ir:
        return out

    def bump(key: str, n: int = 1) -> None:
        if key in CONCEPT_KEYS:
            out[key] = out.get(key, 0) + n

    if ir.get("units"):
        bump("units")
    if ir.get("views"):
        bump("view_set")

    for feat in ir.get("features") or []:
        if not isinstance(feat, dict):
            continue
        raw = str(feat.get("feature_type") or feat.get("kind") or "").lower()
        key = _IR_FEATURE_TO_CONCEPT.get(raw)
        if key == "through_hole" and _blind(feat):
            key = "blind_hole"
        if key:
            bump(key)

    for op in ir.get("ops") or []:
        if isinstance(op, dict):
            key = _IR_OP_TO_CONCEPT.get(str(op.get("kind") or "").lower())
            if key:
                bump(key)
            if key == "extrude":
                bump("base_profile")
                if op.get("height"):
                    bump("thickness")

    for ent in ir.get("entities") or []:
        if isinstance(ent, dict) and ent.get("kind") in ("rect", "circle", "polygon"):
            bump("base_profile")
            break

    for rel in ir.get("relationships") or []:
        if isinstance(rel, dict):
            raw = str(rel.get("type") or rel.get("kind") or "").lower()
            for key in ("bolt_circle", "hole_pattern", "symmetry", "concentricity"):
                if key in raw:
                    bump(key)

    mfg = ir.get("manufacturing") if isinstance(ir.get("manufacturing"), dict) else {}
    meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
    if mfg.get("material") or meta.get("material"):
        bump("material")
    if mfg.get("surface_finish"):
        bump("surface_finish")
    if mfg.get("tolerance"):
        bump("tolerance")
    if mfg.get("gdt"):
        bump("gdt")
    if mfg.get("part_number") or mfg.get("drawing_number"):
        bump("title_block")

    family = str(meta.get("part_family") or "").lower()
    if family and family != "unknown":
        bump("part_family")

    return out


# ── OCR token vocabulary (Tier 0/1 evidence) ──────────────────────────────────
# Promoted here from trace_report so both the Tier-0 check and the Tier-1 reasoner
# read from ONE list. Deliberately conservative: a pattern ambiguous with a plain
# dimension (a bare ``R5`` radius) is omitted, because a false accusation costs more
# than a miss.

CONCEPT_TOKENS: tuple[tuple[str, str], ...] = (
    (r"(?<![A-Za-z0-9])C\d+(?:\.\d+)?(?![\d])", "chamfer"),
    (r"面取り", "chamfer"),
    (r"(?<![A-Za-z0-9])M\d+(?:\.\d+)?(?:\s*[x×]\s*\d)?", "thread"),
    (r"タップ|TAP\b", "thread"),
    (r"P\.?\s?C\.?\s?D\.?|ピッチ円", "bolt_circle"),
    (r"ザグリ|座ぐり|⌴|C['’]?BORE|COUNTERBORE|SPOT\s*FACING", "counterbore"),
    (r"皿もみ|皿ザグリ|CSK\b|COUNTERSINK", "countersink"),
    (r"キー溝|KEYWAY", "keyway"),
    (r"長穴|SLOT\b|OBROUND", "slot"),
    (r"止まり穴|BLIND\s*HOLE|深さ\s*\d", "blind_hole"),
    (r"対称|SYMMETRIC(?:AL)?", "symmetry"),
    (r"同心|CONCENTRIC", "concentricity"),
    (r"третий|THIRD\s*ANGLE|第三角法", "projection"),
    (r"第一角法|FIRST\s*ANGLE", "projection"),
    (r"曲げ|BEND\b|R曲げ", "sheet_bend"),
    (r"テーパ|TAPER\b", "taper"),
    (r"溝(?!.*キー)|GROOVE\b", "groove"),
)

_COMPILED_TOKENS = tuple((re.compile(p, re.IGNORECASE), k) for p, k in CONCEPT_TOKENS)


def concept_tokens_in_text(text: str) -> list[tuple[str, str]]:
    """(concept_key, matched token) for every concept the drawing text names."""
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for pattern, key in _COMPILED_TOKENS:
        match = pattern.search(text or "")
        if match and key not in seen:
            seen.add(key)
            found.append((key, match.group(0).strip()))
    return found
