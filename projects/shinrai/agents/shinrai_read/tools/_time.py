"""_time — the read tools give the model local times and each mail's age, never Core's UTC.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Core stores every time in UTC. Passed through, a model converts it itself — wrongly, and differently each run (one
21:00Z meeting was "09:30 UTC" on one run and "18:30 IST" on the next; 2026-11-17). And told only when a mail was
sent, it read a three-day-old "your interview today" as today (2026-11-25). The harness gateway fixed both for its own
tools (`gateway/src/tools.ts`: localIso, localWeekday, sentDay); these are the same rules for Hermes.

The zone: SHINRAI_TIME_ZONE when it names a zone (the bring-up passes Core's SHINRAI_DEFAULT_TZ), otherwise this
machine's — the same rule as the gateway, so both runtimes tell the model one zone.
"""
from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover — Python < 3.9
    ZoneInfo = None  # type: ignore[assignment]

_INSTANT = re.compile(r"T\d{2}:\d{2}.*(Z|[+-]\d{2}:?\d{2})$")
_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")

LOCAL_TIMES = (
    "Every time here is already in the user's local time; its UTC offset is part of the value. "
    "Report these times as written and do not convert them."
)
EMAIL_DATES = (
    'Words such as "today", "tomorrow" or "this Friday" inside a message are relative to the day that message was '
    'sent (its "sent" field), not to the current date. Work out the actual date from it before you state one, and never '
    'call something "today" because an older message said so.'
)


def now() -> datetime:
    """The current time (tests replace this)."""
    return datetime.now(timezone.utc)


def _zone_named(name: str) -> tzinfo | None:
    if not name or ZoneInfo is None or not re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+){0,2}", name):
        return None
    try:
        return ZoneInfo(name)
    except Exception:
        return None


def user_zone() -> tzinfo:
    """SHINRAI_TIME_ZONE when valid; else this machine's zone (by name where it can be read, so past dates get their
    own offset); else the machine's current offset."""
    z = _zone_named(os.environ.get("SHINRAI_TIME_ZONE", "").strip())
    if z is not None:
        return z
    z = _zone_named(os.environ.get("TZ", "").strip().lstrip(":"))
    if z is not None:
        return z
    try:
        z = _zone_named(Path("/etc/timezone").read_text(encoding="utf-8").strip())
        if z is not None:
            return z
    except OSError:
        pass
    try:
        link = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in link:
            z = _zone_named(link.split("zoneinfo/", 1)[1])
            if z is not None:
                return z
    except OSError:
        pass
    return datetime.now().astimezone().tzinfo or timezone.utc


def _parse_instant(value: str) -> datetime | None:
    text = str(value or "").strip()
    if not _INSTANT.search(text):
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def local_iso(value: str, tz: tzinfo) -> str:
    """`2026-11-19T02:30+05:30` — a stored instant as wall-clock time in `tz`. A bare date, a time with no offset or an
    unreadable value is returned unchanged (moving it would be a guess)."""
    d = _parse_instant(value)
    if d is None:
        return value
    local = d.astimezone(tz)
    off = local.strftime("%z") or "+0000"
    return f"{local.strftime('%Y-%m-%dT%H:%M')}{off[:3]}:{off[3:]}"


def local_weekday(value: str, tz: tzinfo) -> str:
    """The weekday in `tz` of an instant, or of a bare date; empty when unreadable."""
    text = str(value or "").strip()
    if _DATE_ONLY.match(text):
        try:
            return date.fromisoformat(text).strftime("%A")
        except ValueError:
            return ""
    d = _parse_instant(text)
    return d.astimezone(tz).strftime("%A") if d is not None else ""


def sent_day(value: str, at: datetime, tz: tzinfo) -> str:
    """`Sunday, 22 Nov 2026 — 3 days before today`: the day a message was sent in `tz` and how many calendar days
    before today that was (calendar days in `tz`, not 24-hour periods). Empty when the value is not an instant."""
    d = _parse_instant(value)
    if d is None:
        return ""
    sent = d.astimezone(tz).date()
    today = at.astimezone(tz).date()
    n = (today - sent).days
    rel = (
        "today" if n == 0 else "yesterday" if n == 1 else f"{n} days before today" if n > 1
        else "tomorrow" if n == -1 else f"{-n} days after today"
    )
    return f"{sent.strftime('%A')}, {sent.day} {sent.strftime('%b')} {sent.year} — {rel}"


__all__ = ["EMAIL_DATES", "LOCAL_TIMES", "local_iso", "local_weekday", "now", "sent_day", "timedelta", "user_zone"]
