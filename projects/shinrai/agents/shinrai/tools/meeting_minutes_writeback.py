"""meeting_minutes_writeback — mint-only minutes write-back (shinrai_meetings).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
from shinrai.tools._mint import register_mint_tool

register_mint_tool(
    action_kind="meeting_minutes_writeback",
    toolset="shinrai_meetings",
    description=(
        "Draft meeting minutes to write back to the meeting record, for human approval. "
        "議事録の書き戻しドラフトを作成します（人間の承認後にのみ保存）。"
    ),
    properties={
        "meeting_id": {"type": "string", "description": "The meeting these minutes belong to."},
        "minutes_md": {"type": "string", "description": "The minutes, markdown, in the meeting's language."},
        "action_items": {"type": "string", "description": "Action items, one per line (optional)."},
    },
    required=["meeting_id", "minutes_md"],
    title_of=lambda a: f"Minutes for meeting {a.get('meeting_id', '')}",
    summary_of=lambda a: (a.get("minutes_md", "") or "")[:200],
    emoji="📝",
)
