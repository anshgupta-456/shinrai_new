"""Manufacturing document context from OCR — quote forms, order sheets, title blocks.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

DocTier = Literal["easy", "standard", "complex", "guide", "unknown"]
DocKind = Literal[
    "quote_request",
    "order_form",
    "technical_drawing",
    "hand_sketch",
    "mixed",
    "unknown",
]

_TIER_DIRS = {
    "簡単": "easy",
    "普通": "standard",
    "複雑": "complex",
}

#: Vocabulary that only appears on a page someone intends to be MANUFACTURED from.
#: The `technical_drawing` markers below it (図番・部品名称・材質・尺度・製図) are title-block
#: words, and a fax loses them: measured 2026-09-09, 3d_3_2's 図番 came back as 蒲番 while its
#: 発注 survived, so the page was filed as an order form and thrown away — a sheet carrying
#: 三角法, 穴公差, 普通許容差 and 表面処理. These terms are spread across the drawing body
#: rather than concentrated in one block, so OCR has to destroy all of them, not one.
_DRAWING_VOCAB = re.compile(
    r"三角法|第[一二三]角法"          # projection method — only ever on a drawing
    r"|公差|許容差"                    # tolerance / allowance
    r"|板厚|肉厚"                      # plate / wall thickness
    r"|表面処理|メッキ|めっき"          # surface treatment
    r"|溶断|溶接|切断"                  # flame-cutting / welding / shearing
    r"|バリ取り|面取り|仕上"            # deburr / chamfer / finish
    r"|キリ|リーマ"                    # drilled / reamed hole callouts
    r"|長穴|長孔|ながあな"              # slot / obround — a cut feature, stated in words
    r"|タップ|ザグリ|皿モミ|バーリング"   # tap / counterbore / countersink / burring
    r"|酸洗|脱脂|ショット"              # pickling / degreasing / shot-blast — finishing
    r"|レーザー|タレパン|プレス"         # laser / turret punch / press — how it is cut
    r"|リブ|曲げ|展開"                  # rib / bend / unfold
    r"|切板|穴は|L曲げ|Z曲げ|黒皮"        # faxed mail-sheet notes: cut plate / hole callout / formed
    r"|穴公差|穴径|穴位置",
    re.I,
)

_FORM_KIND_PATTERNS: list[tuple[DocKind, re.Pattern[str]]] = [
    ("quote_request", re.compile(r"部品見積依頼|見積依頼|見積書", re.I)),
    ("order_form", re.compile(r"連絡書|製作依頼|注文|発注", re.I)),
    ("technical_drawing", re.compile(r"図番|部品名称|材質|尺度|製図", re.I)),
    ("hand_sketch", re.compile(r"手書|ラフ|スケッチ", re.I)),
]

_MATERIAL = re.compile(
    r"(SUS\d{3}|SS\d{3,4}|A5052|アルミ|ステンレス|ミガキ|SS400|SCM\d{3}|SPHC|SPCC|SECC|SGCC)",
    re.I,
)
# Prefer material gauges (SPHC 3.2t) over bare t= that can false-match Height:
# Digit must be immediately before t (no newline) — "SUS304 No.1\nt8" must not → 1.
_THICKNESS = re.compile(
    r"(?:SPHC|SPCC|SECC|SGCC|SPH[A-Z]?|SS\d{3,4}|SUS\d{3}|SCM\d{3}|A\d{4})"
    r"[^\n\d]{0,16}?(\d+(?:\.\d+)?)[^\S\n]{0,2}[tｔT](?![A-Za-z])"
    r"|(?:(?<![A-Za-z])t\s*[=＝]?\s*|厚\s*[=＝]?\s*|板厚\s*)(\d+(?:\.\d+)?)\s*(?:mm)?",
    re.I,
)
_QTY = re.compile(r"(?:数量|個数|Qty)\s*[:：]?\s*(\d+)", re.I)
_PART_NAME = re.compile(r"(?:品名|部品名称|部品名)\s*[:：]?\s*([^\n\r]{2,80})")
_CUSTOMER = re.compile(r"(?:客先名|納入先|得意先)\s*[:：]?\s*([^\n\r]{2,60})")
_NOTES = re.compile(r"(?:注意事項|備考|特記)\s*[:：]?\s*([^\n\r]{2,120})")
_DRAWING_NO = re.compile(r"(?:図番|Drawing\s*No\.?)\s*[:：]?\s*([A-Za-z0-9\-_/]+)")
_DIM_DENSITY = re.compile(
    # The last alternative is JIS drill notation — "2-6.6キリ", "3-8リーマ". It carries no
    # φ, so every other alternative here is blind to it, and a page whose only geometry
    # is drilled sizes scored ZERO and was filed as a cover letter. Measured 2026-09-11
    # on the 9-page RFQ: page 5 states three drill callouts and scored 0.0 as a
    # "document". Same blind spot `hole_pattern._COUNT_DRILL` was carrying, and the two
    # readers have to agree about what a hole callout looks like.
    r"(?:φ|Ø|Φ|ø|\d+\s*mm|t\s*=|M\d+|R\d+|C\d+|\d+-\s*φ|\d+-\s*M\d+"
    r"|\d+\s*[-－ー‐–—〜～]\s*\d+(?:[.,．，]\d+)?\s*(?:キリ|リーマ))",
    re.I,
)
_FORM_NOISE = re.compile(r"(TEL|FAX|株式会社|有限会社|〒\d{3})", re.I)


@dataclass
class DocumentContext:
    tier: DocTier = "unknown"
    doc_kind: DocKind = "unknown"
    part_name: str = ""
    material: str = ""
    thickness_mm: float | None = None
    quantity: int | None = None
    customer: str = ""
    drawing_number: str = ""
    notes: str = ""
    raw_snippets: list[str] = field(default_factory=list)

    def to_metadata(self) -> dict[str, Any]:
        return {
            "document_tier": self.tier,
            "document_kind": self.doc_kind,
            "part_name": self.part_name,
            "material": self.material,
            "thickness_mm": self.thickness_mm,
            "quantity": self.quantity,
            "customer": self.customer,
            "drawing_number": self.drawing_number,
            "notes": self.notes,
        }

    def spec_context(self) -> str:
        """Human-readable block for spec_text / operator review."""
        lines: list[str] = []
        if self.part_name:
            lines.append(f"品名: {self.part_name}")
        if self.material:
            lines.append(f"材質: {self.material}")
        if self.thickness_mm is not None:
            lines.append(f"板厚: t={self.thickness_mm}mm")
        if self.quantity is not None:
            lines.append(f"数量: {self.quantity}")
        if self.customer:
            lines.append(f"客先: {self.customer}")
        if self.drawing_number:
            lines.append(f"図番: {self.drawing_number}")
        if self.notes:
            lines.append(f"注意: {self.notes}")
        return "\n".join(lines)


def tier_from_path(path: str) -> DocTier:
    for ja, en in _TIER_DIRS.items():
        if ja in path:
            return en  # type: ignore[return-value]
    if "図面をもとにした入力例" in path:
        return "guide"
    return "unknown"


def infer_doc_kind(text: str) -> DocKind:
    hits: list[DocKind] = []
    for kind, pat in _FORM_KIND_PATTERNS:
        if pat.search(text):
            hits.append(kind)
    if not hits:
        dim_hits = len(_DIM_DENSITY.findall(text))
        if dim_hits >= 8:
            return "technical_drawing"
        if dim_hits >= 3:
            return "hand_sketch"
        return "unknown"
    if len(hits) == 1:
        return hits[0]
    return "mixed"


#: Repetition over a document's SUBSTANTIVE lines beyond which it has stopped reading and
#: started looping. Measured across the corpus 2026-09-12: every drawing that reads
#: normally scores 0.0 to 0.125 -- and that 0.125 is a multi-part sheet which really does
#: repeat its part table -- while the one that looped scored 0.468. The gap is wide enough
#: that this is not a tuning knob.
DOC_LOOP_RATIO = 0.30
#: Below this many substantive lines the ratio means nothing: a short title block can
#: repeat a line innocently.
DOC_LOOP_MIN_LINES = 20
#: A line has to carry content to count. Table rules, borders and separator runs repeat by
#: design -- on the looping sheet one ASCII frame line appeared thirty-three times -- and
#: counting those would make every bordered table look degenerate.
_SUBSTANTIVE_LINE = re.compile("[0-9A-Za-z\u3040-\u30ff\u4e00-\u9fff]")
_RULE_LINE = re.compile(r"^[|+\-\s=_*]+$")


def line_has_content(line: str) -> bool:
    """Whether a line carries any letter, digit, kana or kanji at all."""
    return bool(_SUBSTANTIVE_LINE.search(line or ""))


def counts_toward_loop(line: str) -> bool:
    """Whether `doc_text_looped` counts this line: long enough to mean something, carrying
    content, and not a table rule or border."""
    ln = (line or "").strip()
    return len(ln) >= 12 and line_has_content(ln) and not _RULE_LINE.match(ln)


def doc_text_looped(text: str) -> tuple[bool, float]:
    """``(looped, ratio)`` -- whether the document lane has fallen into repeating itself.

    A vision model generating a long document can enter a loop and emit the same block
    over and over. What comes out still LOOKS like a reading, and every stage downstream
    treats it as one.

    MEASURED 2026-09-12 on 7098-TN, a plate with a diagonal corner. Its doc lane repeated
    a `Top Section / Bottom Section` block five times and an ASCII table frame
    thirty-three times, and from that the reader invented a two-section staircase outline
    the drawing does not contain, with hole coordinates contradicting the holes it had
    itself placed. The job was refused -- on the strength of the geometry disagreeing,
    not of the reading being junk -- so the operator was told to edit hole centres on a
    part whose entire outline was fiction.
    """
    lines = [ln.strip() for ln in (text or "").splitlines()]
    subs = [ln for ln in lines if counts_toward_loop(ln)]
    if len(subs) < DOC_LOOP_MIN_LINES:
        return False, 0.0
    ratio = 1.0 - (len(set(subs)) / len(subs))
    return ratio >= DOC_LOOP_RATIO, round(ratio, 3)


def parse_document_context(ocr_text: str, *, source_path: str = "") -> DocumentContext:
    """Extract manufacturing metadata an engineer would read before modeling."""
    text = (ocr_text or "").replace("\r", "\n")
    ctx = DocumentContext(tier=tier_from_path(source_path), doc_kind=infer_doc_kind(text))

    if m := _PART_NAME.search(text):
        ctx.part_name = m.group(1).strip()
    if m := _MATERIAL.search(text):
        ctx.material = m.group(1).strip()
    if m := _THICKNESS.search(text):
        try:
            raw = m.group(1) or m.group(2)
            val = float(raw)
            if 0.2 <= val <= 50.0:
                ctx.thickness_mm = val
        except (TypeError, ValueError):
            pass
    if m := _QTY.search(text):
        try:
            ctx.quantity = int(m.group(1))
        except ValueError:
            pass
    if m := _CUSTOMER.search(text):
        ctx.customer = m.group(1).strip()
    if m := _DRAWING_NO.search(text):
        ctx.drawing_number = m.group(1).strip()
    if m := _NOTES.search(text):
        ctx.notes = m.group(1).strip()

    for pat in (_PART_NAME, _MATERIAL, _CUSTOMER, _NOTES):
        if m := pat.search(text):
            snippet = m.group(0).strip()
            if snippet and snippet not in ctx.raw_snippets:
                ctx.raw_snippets.append(snippet[:160])

    return ctx


FORM_GEOMETRY_SCORE_MIN = 4.0


def form_without_drawing_geometry(ocr_text: str, *, source_path: str = "") -> bool:
    """True when OCR looks like a quote/order cover sheet without dimensioned geometry.

    The costs here are not symmetric, and the gate is written for that. Saying "form" about
    a drawing DISCARDS THE PART — the pipeline stops before it ever looks at the geometry.
    Saying "drawing" about a cover sheet costs one wasted extraction. So this answers True
    only when nothing on the page suggests something is meant to be made from it.

    MEASURED 2026-09-09: it cost three of the thirteen gate fixtures. Repairing the OCR lane
    turned the detector on for the first time, and 3d_4, 3d_4_1 and 3d_3_2 — Japanese faxed
    order sheets WITH THE PART DRAWN ON THEM — went PASS/FAIL to NO-CAD in ~5s, never
    reaching geometry. The score cannot save them: these are poor faxes whose digits arrive
    garbled and unitless, so `_DIM_DENSITY` finds nothing and every one scores 0.0.
    """
    kind = infer_doc_kind(ocr_text)
    if kind not in ("order_form", "quote_request"):
        # `mixed` lands here too — a page that is BOTH is a drawing with a cover block on
        # it, which is the ordinary shape of an RFQ in this corpus.
        return False
    # A form that specifies tolerances, a projection method, a thickness or a finish is a
    # form someone will make a part from. Checked before the score, because the score reads
    # dimension FORMATTING (φ, mm, M6) and a bad fax loses the formatting long before it
    # loses the words.
    if _DRAWING_VOCAB.search(ocr_text or ""):
        return False
    return score_page_for_drawing(ocr_text) < FORM_GEOMETRY_SCORE_MIN


def score_page_for_drawing(ocr_text: str) -> float:
    """Higher = more likely a geometry-bearing drawing page (not cover letter)."""
    text = ocr_text or ""
    dim_score = len(_DIM_DENSITY.findall(text)) * 2.0
    form_penalty = len(_FORM_NOISE.findall(text)) * 0.5
    if re.search(r"見積依頼|連絡書", text):
        form_penalty += 3.0
    if re.search(r"図番|尺度|部品名称", text):
        dim_score += 4.0
    return max(0.0, dim_score - form_penalty)


def merge_page_texts(page_texts: list[str]) -> str:
    return "\n\n--- page ---\n\n".join(t for t in page_texts if t.strip())
