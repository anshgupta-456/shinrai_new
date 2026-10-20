"""calendar_create_event — mint-only event creation (shinrai_calendar).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
from shinrai.tools._mint import register_mint_tool

register_mint_tool(
    action_kind="calendar_create_event",
    toolset="shinrai_calendar",
    description=(
        "Draft a NEW calendar event for human approval. "
        "新規カレンダー予定のドラフトを作成します（人間の承認後にのみ登録）。"
    ),
    properties={
        "title": {"type": "string", "description": "Event title."},
        "starts_at": {"type": "string", "description": "Start, ISO-8601 with timezone."},
        "ends_at": {"type": "string", "description": "End, ISO-8601 with timezone."},
        "location": {"type": "string", "description": "Location or meeting URL (optional)."},
        "attendees": {"type": "string", "description": "Attendee emails, comma-separated (optional)."},
        "notes": {"type": "string", "description": "Event description/notes (optional)."},
        "attach_meet": {
            "type": "string",
            "description": "Set true (default) to attach a Google Meet video room. Set false for in-person-only events.",
        },
    },
    required=["title", "starts_at", "ends_at"],
    title_of=lambda a: f"New event: {a.get('title', '')}",
    # The approver must see who will be emailed an invitation when they approve.
    summary_of=lambda a: f"{a.get('title', '')} — {a.get('starts_at', '')} → {a.get('ends_at', '')}"
    + (f" · invites: {a['attendees']}" if str(a.get("attendees", "")).strip() else ""),
    emoji="📅",
)
