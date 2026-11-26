"""calendar_tools — calendar_list / calendar_propose (READ-only, ns-bound).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

calendar_propose is DETERMINISTIC: free slots are computed from the synced
events, never invented by a model. Booking stays mint-only
(calendar_create_event — the moat).
"""
from datetime import datetime, timedelta, timezone

from shinrai_read.tools import _time
from shinrai_read.tools._read import ReadChannelError, core_read, fence
from tools.registry import registry, tool_error, tool_result


def _parse_iso(s: str) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def _calendar_list(from_iso: str, to_iso: str, **_kw) -> str:
    a, b = _parse_iso(from_iso), _parse_iso(to_iso)
    if a is None or b is None or b <= a:
        return tool_error("from_iso/to_iso must be valid ISO-8601 with from < to")
    if b - a > timedelta(days=62):
        return tool_error("window too large (max 62 days)")
    try:
        data = core_read("calendar/events", {"from": from_iso, "to": to_iso})
    except ReadChannelError as e:
        return tool_error(str(e))
    # Only the local form goes to the model: with the UTC value beside it, it could still pick that one (_time.py).
    tz = _time.user_zone()
    events = [
        {
            "event_id": ev["event_id"],
            "title": fence(ev.get("title", ""), cap=200),
            "weekday": _time.local_weekday(ev.get("starts_at", ""), tz),
            "starts_at": _time.local_iso(ev.get("starts_at", ""), tz),
            "ends_at": _time.local_iso(ev.get("ends_at", ""), tz),
            "location": fence(ev.get("location", ""), cap=200),
            "origin": ev.get("origin", ""),
        }
        for ev in data.get("events", [])
    ]
    return tool_result({"events": events, "count": len(events), "times": _time.LOCAL_TIMES})


def _calendar_propose(
    from_iso: str,
    to_iso: str,
    duration_minutes: int = 60,
    day_start_hour: int = 9,
    day_end_hour: int = 18,
    max_slots: int = 5,
    **_kw,
) -> str:
    a, b = _parse_iso(from_iso), _parse_iso(to_iso)
    if a is None or b is None or b <= a:
        return tool_error("from_iso/to_iso must be valid ISO-8601 with from < to")
    if b - a > timedelta(days=31):
        return tool_error("window too large (max 31 days)")
    try:
        dur = timedelta(minutes=max(15, min(int(duration_minutes or 60), 480)))
        day_start = max(0, min(int(day_start_hour), 23))
        day_end = max(day_start + 1, min(int(day_end_hour), 24))
        want = max(1, min(int(max_slots or 5), 10))
    except ValueError:
        return tool_error("numeric arguments invalid")
    try:
        # busy=1: in a project chat Core still gives every event's times (a slot is free only if no meeting holds it).
        data = core_read("calendar/events", {"from": from_iso, "to": to_iso, "busy": 1})
    except ReadChannelError as e:
        return tool_error(str(e))

    busy = []
    for ev in data.get("events", []):
        s, e = _parse_iso(ev.get("starts_at", "")), _parse_iso(ev.get("ends_at", ""))
        if s and e and e > s:
            busy.append((s, e))
    busy.sort()

    tz = a.tzinfo or timezone.utc
    slots = []
    day = a
    while day < b and len(slots) < want:
        ws = day.replace(hour=day_start, minute=0, second=0, microsecond=0)
        we = day.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=day_end)
        cursor = max(ws, a)

        def fill(until):
            # Every slot a free stretch holds, back to back (an empty day is nine one-hour slots, not one).
            nonlocal cursor
            while len(slots) < want and until - cursor >= dur:
                slots.append((cursor, cursor + dur))
                cursor = cursor + dur

        for s, e in busy:
            if e <= cursor or s >= we:
                continue
            fill(min(s, b))
            if len(slots) >= want:
                break
            cursor = max(cursor, e)
        fill(min(we, b))
        day = (day + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(tz)

    iso = lambda d: d.isoformat(timespec="minutes")  # noqa: E731
    return tool_result(
        {
            "proposals": [{"starts_at": iso(s), "ends_at": iso(e)} for s, e in slots[:want]],
            "based_on_events": len(busy),
            "note": "Deterministic free-slot proposals from the synced calendar. Booking requires calendar_create_event (human-approved).",
        }
    )


registry.register(
    name="calendar_list",
    toolset="shinrai_calendar_read",
    schema={
        "name": "calendar_list",
        "description": (
            "List calendar events in a window (read-only, from the synced store). "
            "指定期間のカレンダー予定一覧を取得します。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "from_iso": {"type": "string", "description": "Window start, ISO-8601."},
                "to_iso": {"type": "string", "description": "Window end, ISO-8601."},
            },
            "required": ["from_iso", "to_iso"],
        },
    },
    handler=lambda args, **kw: _calendar_list(from_iso=args.get("from_iso", ""), to_iso=args.get("to_iso", "")),
)

registry.register(
    name="calendar_propose",
    toolset="shinrai_calendar_read",
    schema={
        "name": "calendar_propose",
        "description": (
            "Propose free meeting slots in a window (deterministic, from synced events; "
            "booking still requires the human-approved calendar_create_event draft). "
            "空き時間の候補を提案します（確定は承認必須のドラフト経由）。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "from_iso": {"type": "string", "description": "Window start, ISO-8601."},
                "to_iso": {"type": "string", "description": "Window end, ISO-8601."},
                "duration_minutes": {"type": "integer", "description": "Slot length (default 60)."},
                "day_start_hour": {"type": "integer", "description": "Workday start hour (default 9)."},
                "day_end_hour": {"type": "integer", "description": "Workday end hour (default 18)."},
                "max_slots": {"type": "integer", "description": "Max proposals (default 5)."},
            },
            "required": ["from_iso", "to_iso"],
        },
    },
    handler=lambda args, **kw: _calendar_propose(from_iso=args.get("from_iso", ""), to_iso=args.get("to_iso", ""), duration_minutes=args.get("duration_minutes", 60), day_start_hour=args.get("day_start_hour", 9), day_end_hour=args.get("day_end_hour", 18), max_slots=args.get("max_slots", 5)),
)
