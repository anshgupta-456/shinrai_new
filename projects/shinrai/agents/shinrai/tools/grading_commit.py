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
    # NOTE: _mint builds the approval body from THESE keys only — an argument the
    # model sends that is not declared here is silently dropped. Every field the
    # grading cockpit reads back must therefore appear in this dict.
    properties={
        "submission_id": {"type": "string", "description": "The submission being graded (its file_id)."},
        "score": {"type": "string", "description": "Total score (as a string, e.g. '87'). Must equal the sum of per_question_json awards."},
        "per_question_json": {
            "type": "string",
            "description": (
                "The gradesheet as a JSON STRING (not an object): an array of "
                '{"question_id", "prompt", "awarded", "max", "evidence_quote", '
                '"rubric_criterion", "clarify_code"}. '
                "question_id MUST be the exact id from the sheet/rubric — never omit. "
                "evidence_quote MUST be a VERBATIM span copied from the submission — "
                "it is checked against the actual document, and an item whose quote is "
                "not found is flagged to the teacher as unevidenced. "
                "PARTIAL: if the student hedged (たぶん/maybe) or truncated (…), "
                "awarded MUST be strictly between 0 and max — never full marks. "
                "BLANK/unanswered items: awarded MUST be 0. Do not quote other "
                "writing on the page as if it answered that item. "
                "If you cannot quote the work for an item, set clarify_code "
                "(e.g. 'illegible', 'ambiguous_answer', 'no_rubric_criterion') "
                "instead of guessing a score. "
                "設問ごとの採点結果。evidence_quote は答案からの逐語引用。"
                "たぶん・途中答えに満点は付けない。"
            ),
        },
        "rubric_file_id": {
            "type": "string",
            "description": "file_id of the rubric this was graded against (optional but strongly preferred).",
        },
        "rubric_notes": {"type": "string", "description": "Per-criterion notes justifying the score."},
        "feedback_md": {"type": "string", "description": "Feedback to the student, in their language."},
    },
    required=["submission_id", "score", "per_question_json", "rubric_notes"],
    title_of=lambda a: f"Grade {a.get('score', '')} for {a.get('submission_id', '')}",
    summary_of=lambda a: (a.get("rubric_notes", "") or "")[:200],
    emoji="🎓",
)
