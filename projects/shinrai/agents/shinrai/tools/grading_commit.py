"""grading_commit — mint-only grade commit (shinrai_grading, Education ONLY).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
from shinrai.tools._mint import register_mint_tool

register_mint_tool(
    action_kind="grading_commit",
    toolset="shinrai_grading",
    description=(
        "Draft a grade commit for a student's submission, for the teacher's approval. "
        "採点結果のコミットドラフトを作成します（教師の承認後にのみ確定）。"
    ),
    properties={
        "submission_id": {"type": "string", "description": "The submission being graded."},
        "score": {"type": "string", "description": "The score (as a string, e.g. '87')."},
        "rubric_notes": {"type": "string", "description": "Per-criterion notes justifying the score."},
        "feedback_md": {"type": "string", "description": "Feedback to the student, in their language."},
    },
    required=["submission_id", "score", "rubric_notes"],
    title_of=lambda a: f"Grade {a.get('score', '')} for {a.get('submission_id', '')}",
    summary_of=lambda a: (a.get("rubric_notes", "") or "")[:200],
    emoji="🎓",
)
