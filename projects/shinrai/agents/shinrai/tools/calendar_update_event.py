"""calendar_update_event — mint-only event update (shinrai_calendar).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
from shinrai.tools._mint import register_mint_tool

register_mint_tool(
    action_kind="calendar_update_event",
    toolset="shinrai_calendar",
    description=(
        "Draft an UPDATE to an existing calendar event for human approval. "
        "既存カレンダー予定の変更ドラフトを作成します（人間の承認後にのみ反映）。"
    ),
    properties={
        "event_id": {"type": "string", "description": "The event being updated."},
        "title": {"type": "string", "description": "New title (optional)."},
        "starts_at": {"type": "string", "description": "New start, ISO-8601 with timezone (optional)."},
        "ends_at": {"type": "string", "description": "New end, ISO-8601 with timezone (optional)."},
        "location": {"type": "string", "description": "New location (optional)."},
        "attendees": {"type": "string", "description": "Attendee emails, comma-separated, ONLY when the guest list changes (optional)."},
        "notes": {"type": "string", "description": "What changed and why."},
    },
    required=["event_id", "notes"],
    title_of=lambda a: f"Update event {a.get('event_id', '')}",
    summary_of=lambda a: a.get("notes", ""),
    emoji="📅",
)
