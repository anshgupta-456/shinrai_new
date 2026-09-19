"""exam_publish — mint-only exam publication (shinrai_exams, Education ONLY).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
import json
import re

from shinrai.tools._mint import register_mint_tool


_TF_KEYS = frozenset(
    {
        "true",
        "false",
        "t",
        "f",
        "yes",
        "no",
        "正しい",
        "誤り",
        "はい",
        "いいえ",
    }
)


def _question_count(raw) -> int:
    """Best-effort count for the card summary. Display only — never a gate."""
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(value, dict):
            value = value.get("questions") or value.get("items") or []
        return len(value) if isinstance(value, list) else 0
    except Exception:  # noqa: BLE001 — a summary must never break a mint
        return 0


def _norm_key(s: str) -> str:
    """Mirrors educationContract.ts::sameTextKey — whitespace REMOVED, not
    collapsed, because Japanese carries no inter-word spaces."""
    return "".join(s.split()).lower()


# THE BLANK RULE IS SHARED. This mirrors educationContract.ts::questionTypeOf
# character for character, and both sides are pinned by
# shared/exam-question-type-cases.json.
#
# It has drifted once already, and the drift was invisible: Python matched only
# "___", so 「明治維新は（　）年に始まった。」 read as short_answer in the summary
# on the approval card the teacher SEALS, and fill_blank on the published record
# and the Exams tab. Two readings of one paper, disagreeing on the JA notation,
# in a JA-first product. Change one of these and the fixture fails the other.
_BLANK_MARK = re.compile(r"_{3,}|（\s*）|\(\s*\)|【\s*】")
_BLANK_WORD = re.compile(r"blank|空欄|fill.?in", re.IGNORECASE)


def _item_type(q: dict) -> str:
    declared = q.get("type")
    if isinstance(declared, str) and declared.strip():
        return declared.strip()
    raw = q.get("choices") or q.get("options") or []
    choices = [str(c).strip() for c in raw] if isinstance(raw, list) else []
    choices = [c for c in choices if c]
    if len(choices) == 2 and all(_norm_key(c) in _TF_KEYS for c in choices):
        return "true_false"
    if len(choices) >= 2:
        return "mcq"
    stem = str(q.get("stem") or q.get("question") or "")
    if _BLANK_MARK.search(stem) or _BLANK_WORD.search(stem):
        return "fill_blank"
    return "short_answer"


def _paper_bits(raw) -> list:
    """Count · types present · total pts. Fail-soft: any parse error → []."""
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(value, dict):
            value = value.get("questions") or value.get("items") or []
        if not isinstance(value, list) or not value:
            return []
        counts = {}
        total = 0.0
        all_pts = True
        for q in value:
            if not isinstance(q, dict):
                continue
            kind = _item_type(q)
            counts[kind] = counts.get(kind, 0) + 1
            p = q.get("points")
            if p is None or p == "":
                all_pts = False
                continue
            try:
                n = float(p)
            except (TypeError, ValueError):
                all_pts = False
                continue
            if n != n:  # NaN
                all_pts = False
                continue
            total += n
        bits = [f"{len(value)} question" if len(value) == 1 else f"{len(value)} questions"]
        for kind, n in counts.items():
            bits.append(f"{n} {kind.replace('_', ' ')}")
        if all_pts:
            pts = int(total) if total == int(total) else total
            bits.append(f"{pts} pts")
        return bits
    except Exception:  # noqa: BLE001
        return []


def _summary(a: dict) -> str:
    """Count · types · pts from the paper itself, plus audience/opens when set."""
    parts = _paper_bits(a.get("questions_json"))
    if not parts:
        count = _question_count(a.get("questions_json"))
        if count:
            parts.append(f"{count} question" if count == 1 else f"{count} questions")
    if a.get("audience"):
        parts.append(f"To {a['audience']}")
    if a.get("opens_at"):
        parts.append(f"opens {a['opens_at']}")
    return " · ".join(parts) or "Exam publication"

register_mint_tool(
    action_kind="exam_publish",
    toolset="shinrai_exams",
    description=(
        "Draft the publication of an authored exam, for the teacher's approval. "
        "作成済み試験の公開ドラフトを作成します（教師の承認後にのみ公開）。"
    ),
    # NOTE: _mint builds the approval body from THESE keys only — an argument the
    # model sends that is not declared here is silently dropped. `title` and
    # `questions_json` are what the Exams cockpit reads back off the landed
    # record (executeExamPublish → files.meta), so they must be declared or a
    # published exam lands with no title and zero questions.
    properties={
        "exam_id": {"type": "string", "description": "The exam to publish."},
        "title": {"type": "string", "description": "Exam title, in the teacher's language."},
        "questions_json": {
            "type": "string",
            "description": (
                "The exam questions as a JSON STRING (not an object): an array of "
                '{"type" (kind of that item, as the source or teacher named it), '
                '"stem", "choices" (array when the item has options, else omit), '
                '"answer", "points" (that item\'s numeric weight)}. Follow the '
                "source or the teacher's spec for count, types, and marks — do not "
                "invent a house mix. This is the exam itself — it is what the "
                "teacher reviews and what the published record shows."
            ),
        },
        "source_file_ids": {
            "type": "string",
            "description": (
                "Comma-separated file_ids of the source material these questions were "
                "authored from. Links the exam to what was taught. 出題元の教材ID。"
            ),
        },
        "audience": {"type": "string", "description": "Class/group the exam is published to (e.g. '3年B組')."},
        "opens_at": {"type": "string", "description": "When the exam opens, ISO-8601 (optional)."},
        "notes": {"type": "string", "description": "Publication notes (optional)."},
    },
    # `audience` is NOT required: no UI, prompt or persona asks the teacher for a
    # class name, so requiring it only made the model invent one to get past the
    # gate. `questions_json` IS required — an exam without questions is not an exam.
    required=["exam_id", "questions_json"],
    title_of=lambda a: f"Publish exam {a.get('exam_id', '')}",
    summary_of=_summary,
    emoji="🎓",
)
