"""Independent Mechanical Reasoner — Tier 1, deterministic.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: ADR-0008 §1/§8. The second reasoning path: it reads the DRAWING and says what
it believes should be there, **without ever reading the pipeline's IR or reasoning**.

That independence is the whole point. A critic can only find errors the pipeline left a
trace about — if Feature Recognition never perceived a chamfer, there is no reasoning
about a chamfer to critique. An independent reading has no such ceiling: it can assert
the existence of something the pipeline never mentioned.

**Tier 1 is deliberately deterministic** — no model, therefore no hallucination. It is
weaker at purely-geometric features (a chamfer drawn but never labelled is invisible to
it) and that is an accepted, documented limit: the point of Tier 1 is to validate the
comparator, the divergence taxonomy and the ownership mapping for free, before Tier 2
introduces a component that can invent things.

Everything it emits is semantics-only (:class:`ExpectedUnderstanding`) — no coordinates,
no exact dimensions, structurally incapable of reaching CAD.
"""
from __future__ import annotations

import re
from typing import Any, Protocol

from factory_kernel.concepts import (
    CONCEPT_VOCAB_VERSION,
    ConceptClaim,
    ExpectedUnderstanding,
    concept_tokens_in_text,
)
from factory_kernel.trace import EvidenceRef
from factory_kernel.ocr_alphabet import PHI_BARE, PHI_CLASS_ANCHORED

#: Confidence for a claim grounded in an explicit drawing token. High but not 1.0 —
#: OCR can misread, and a token can appear in a note that does not apply to this part.
TOKEN_CONFIDENCE = 0.85
#: Confidence for a claim inferred from counting/structure rather than a named token.
INFERRED_CONFIDENCE = 0.6


class MechanicalReasoner(Protocol):
    """Both tiers implement this. The comparator never knows which produced the input."""

    source: str

    def read(self, *, ocr_text: str, page_count: int = 1,
             cv: dict[str, Any] | None = None) -> ExpectedUnderstanding: ...


# ── part family / process inference (text only) ───────────────────────────────

from factory_kernel.verify import SHAFT_PATTERN as _SHAFT_PATTERN  # noqa: E402

_FAMILY_RULES: tuple[tuple[str, str, str], ...] = (
    (_SHAFT_PATTERN, "shaft", "turning"),
    (r"フランジ|FLANGE\b", "flange", "turning"),
    (r"ブラケット|BRACKET\b|曲げ|BEND\b|板金", "bracket", "sheet_metal_forming"),
    (r"円板|ディスク|DISK\b|DISC\b", "disk", "laser_cut_or_turning"),
    (r"板|PLATE\b|SPHC|SS400|SUS\d|A5052|t\s*=\s*\d", "plate", "machining_or_laser_cut"),
)

_MATERIAL_RE = re.compile(
    r"\b(SPHC|SPCC|SS400|S45C|SUS\s?\d{3}|A\s?5052|A\s?6063|AL\s?\d{4}|C\d{4}|FC\d{3})\b",
    re.IGNORECASE,
)
_THICKNESS_RE = re.compile(r"(?:t\s*=?\s*|板厚\s*)(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*t\b", re.IGNORECASE)
#: "4-φ7", "4-ø9" — a count of plain holes. Deliberately does NOT match "4-M8":
#: an M-callout is a THREADED hole, and conflating the two made through-hole
#: capability read 73% on a corpus where the pipeline was actually ~97%, because
#: thread-only drawings were being scored as missed through-holes.
_COUNT_RE = re.compile(r"(\d+)\s*[-×xX]\s*" + PHI_CLASS_ANCHORED + r"\s*\d", re.IGNORECASE)
#: "4-M8", "2×M6" — a count of threaded holes
_THREAD_COUNT_RE = re.compile(r"(\d+)\s*[-×xX]\s*M\s*\d", re.IGNORECASE)
_DIA_RE = re.compile(PHI_BARE + r"\s*\d+(?:\.\d+)?")


def _first(pattern: re.Pattern[str], text: str) -> str:
    m = pattern.search(text or "")
    return m.group(0).strip() if m else ""


class DeterministicReasoner:
    """Tier 1. Reads OCR text (+ optional CV primitives) and nothing else."""

    source = "deterministic"

    def read(
        self,
        *,
        ocr_text: str,
        page_count: int = 1,
        cv: dict[str, Any] | None = None,
    ) -> ExpectedUnderstanding:
        text = ocr_text or ""
        claims: list[ConceptClaim] = []

        def add(key: str, *, count: int | None = None, qualifier: str = "",
                conf: float, basis: str, token: str = "") -> None:
            claims.append(ConceptClaim(
                key=key, present=True, count=count, qualifier=qualifier,
                confidence=conf, basis=basis,
                evidence=[EvidenceRef(kind="ocr_span", text=token)] if token else [],
            ))

        # ── named concepts: an explicit drawing token is the strongest signal ──
        for key, token in concept_tokens_in_text(text):
            add(key, qualifier=token, conf=TOKEN_CONFIDENCE,
                basis=f"drawing text token {token!r}", token=token)

        named = {c.key for c in claims}

        # ── holes: counted from "4-φ7" style callouts, else from φ occurrences ──
        counts = [int(m.group(1)) for m in _COUNT_RE.finditer(text)]
        dia_hits = _DIA_RE.findall(text)
        if counts and "blind_hole" not in named:
            add("through_hole", count=sum(counts), conf=TOKEN_CONFIDENCE,
                basis="counted from n-φd callout(s)", token=_first(_COUNT_RE, text))
        elif dia_hits and "blind_hole" not in named:
            add("through_hole", count=len(dia_hits), conf=INFERRED_CONFIDENCE,
                basis="inferred from diameter callouts (no explicit count)",
                token=dia_hits[0])

        # threaded holes are counted on their own concept, never folded into holes
        thread_counts = [int(m.group(1)) for m in _THREAD_COUNT_RE.finditer(text)]
        if thread_counts:
            existing = next((c for c in claims if c.key == "thread"), None)
            if existing is not None:
                claims[claims.index(existing)] = existing.model_copy(
                    update={"count": sum(thread_counts)}
                )
            else:
                add("thread", count=sum(thread_counts), conf=TOKEN_CONFIDENCE,
                    basis="counted from n-Md callout(s)", token=_first(_THREAD_COUNT_RE, text))

        # a repeated hole callout implies a pattern even when never named
        counts = counts or thread_counts
        if counts and max(counts) >= 3 and "hole_pattern" not in named:
            add("hole_pattern", count=max(counts), conf=INFERRED_CONFIDENCE,
                basis="inferred: repeated hole callout of 3 or more")

        # ── part family + process ──
        family, process = "unknown", "unknown"
        for pattern, fam, proc in _FAMILY_RULES:
            m = re.search(pattern, text, re.IGNORECASE)
            if m:
                family, process = fam, proc
                add("part_family", qualifier=fam, conf=TOKEN_CONFIDENCE,
                    basis=f"family keyword {m.group(0)!r}", token=m.group(0))
                add("manufacturing_process", qualifier=proc, conf=INFERRED_CONFIDENCE,
                    basis=f"implied by part family {fam!r}")
                break

        # ── base profile + thickness ──
        thickness = _THICKNESS_RE.search(text)
        if thickness:
            add("thickness", qualifier=thickness.group(0).strip(), conf=TOKEN_CONFIDENCE,
                basis="thickness callout", token=thickness.group(0).strip())
        if family in ("plate", "disk", "bracket", "flange"):
            add("base_profile", qualifier=family, conf=INFERRED_CONFIDENCE,
                basis=f"a {family} implies a closed base profile")
            add("extrude", conf=INFERRED_CONFIDENCE,
                basis=f"a {family} is produced by extruding a profile")
        elif family == "shaft":
            add("base_profile", qualifier="revolved", conf=INFERRED_CONFIDENCE,
                basis="a shaft implies a revolved profile")
            add("revolve", conf=INFERRED_CONFIDENCE, basis="a shaft is produced by revolution")

        material = _MATERIAL_RE.search(text)
        if material:
            add("material", qualifier=material.group(0).strip(), conf=TOKEN_CONFIDENCE,
                basis="material designation", token=material.group(0).strip())

        # Units: JIS drawings are mm unless an inch marker says otherwise. Claiming
        # this keeps the comparator from reporting the pipeline's `units` as an
        # unsupported extra on every single sheet.
        if re.search(r'\b(?:INCH|inch)\b|"', text) or re.search(r"\d\s*in\b", text):
            add("units", qualifier="in", conf=TOKEN_CONFIDENCE,
                basis="inch marker in drawing text", token="inch")
        elif re.search(r"[φøΦ⌀]|mm|t\s*=?\s*\d|板厚", text, re.IGNORECASE):
            add("units", qualifier="mm", conf=INFERRED_CONFIDENCE,
                basis="metric callouts present; JIS drawings are mm by default")

        if page_count > 1:
            add("view_set", count=page_count, conf=INFERRED_CONFIDENCE,
                basis=f"{page_count} source pages implies multiple views")

        # ── optional CV primitives (independent of the VLM lane) ──
        if cv:
            claims.extend(self._from_cv(cv, already={c.key for c in claims}))

        return ExpectedUnderstanding(
            vocab_version=CONCEPT_VOCAB_VERSION,
            source=self.source,
            claims=claims,
            part_family=family,
            manufacturing_process=process,
            intent_en=self._intent(family, process, claims),
            intent_ja=self._intent_ja(family, process),
        )

    # ── helpers ──
    def _from_cv(self, cv: dict[str, Any], already: set[str]) -> list[ConceptClaim]:
        """Concepts from deterministic CV primitives (circle/line detection).

        Kept separate and additive: CV sees geometry the text never names, which is
        precisely the recall the token lane lacks.
        """
        out: list[ConceptClaim] = []
        circles = int(cv.get("circle_count") or 0)
        if circles and "through_hole" not in already:
            out.append(ConceptClaim(
                key="through_hole", count=circles, confidence=INFERRED_CONFIDENCE,
                basis="CV circle detection",
                evidence=[EvidenceRef(kind="bbox", text=f"{circles} circles")],
            ))
        if cv.get("bend_detected") and "sheet_bend" not in already:
            out.append(ConceptClaim(
                key="sheet_bend", confidence=INFERRED_CONFIDENCE,
                basis="CV bend-line detection",
                evidence=[EvidenceRef(kind="bbox", text="bend line")],
            ))
        return out

    def _intent(self, family: str, process: str, claims: list[ConceptClaim]) -> str:
        feats = sorted({c.key for c in claims if c.key in
                        {"through_hole", "blind_hole", "slot", "chamfer", "thread",
                         "counterbore", "countersink", "keyway"}})
        if family == "unknown" and not feats:
            return "The drawing text does not establish a part family or any named feature."
        parts = [f"A {family}" if family != "unknown" else "A part of undetermined family"]
        if process != "unknown":
            parts.append(f"produced by {process.replace('_', ' ')}")
        if feats:
            parts.append(f"carrying {', '.join(feats)}")
        return " ".join(parts) + "."

    def _intent_ja(self, family: str, process: str) -> str:
        if family == "unknown":
            return "図面テキストから部品種別を判定できませんでした。"
        return f"{family} と推定され、{process.replace('_', ' ')} により製造されると考えられます。"


def read_drawing(
    *, ocr_text: str, page_count: int = 1, cv: dict[str, Any] | None = None
) -> ExpectedUnderstanding:
    """Convenience entry point for the Tier-1 reasoner."""
    return DeterministicReasoner().read(ocr_text=ocr_text, page_count=page_count, cv=cv)
