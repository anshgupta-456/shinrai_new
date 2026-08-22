"""exam_publish — mint-only exam publication (shinrai_exams, Education ONLY).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
import json

from shinrai.tools._mint import register_mint_tool


def _question_count(raw) -> int:
    """Best-effort count for the card summary. Display only — never a gate."""
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(value, dict):
            value = value.get("questions") or value.get("items") or []
        return len(value) if isinstance(value, list) else 0
    except Exception:  # noqa: BLE001 — a summary must never break a mint
        return 0


def _summary(a: dict) -> str:
    """'5 questions · To 3年B組 · opens …' — skipping whatever is absent, so an
    exam with no audience reads as an exam, not as a dangling 'To '."""
    parts = []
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
                '{"stem", "choices" (array, optional), "answer", "points"}. '
                "This is the exam itself — it is what the teacher reviews and what "
                "the published record shows."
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
