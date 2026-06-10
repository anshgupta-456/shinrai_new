"""exam_publish — mint-only exam publication (shinrai_exams, Education ONLY).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
from shinrai.tools._mint import register_mint_tool

register_mint_tool(
    action_kind="exam_publish",
    toolset="shinrai_exams",
    description=(
        "Draft the publication of an authored exam, for the teacher's approval. "
        "作成済み試験の公開ドラフトを作成します（教師の承認後にのみ公開）。"
    ),
    properties={
        "exam_id": {"type": "string", "description": "The exam to publish."},
        "audience": {"type": "string", "description": "Class/group the exam is published to."},
        "opens_at": {"type": "string", "description": "When the exam opens, ISO-8601 (optional)."},
        "notes": {"type": "string", "description": "Publication notes (optional)."},
    },
    required=["exam_id", "audience"],
    title_of=lambda a: f"Publish exam {a.get('exam_id', '')}",
    summary_of=lambda a: f"To {a.get('audience', '')}" + (f", opens {a['opens_at']}" if a.get("opens_at") else ""),
    emoji="🎓",
)
