"""What a fail-soft rescue says when it cannot run.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Every rescue in this pipeline catches broadly and returns its empty value, and that is
correct: a rescue that raises turns a degraded job into a failed one. What is not correct is
returning in silence, and it has now cost two debugging cycles in one day:

* 2026-09-06, `_render_pdf_pages_for_job`: the ingest sidecar accepted the connection and
  dropped it, raising `RemoteProtocolError` past a catch that listed three other transport
  errors. Three of five drawings died in ~5 s with "Server disconnected without sending a
  response" and no clue which call had made it.
* 2026-09-06, `direct_ocr_items`: the OCR service came back from an outage bound only to
  `192.168.2.69`, so `host.docker.internal:8829` — reachable from the container earlier the
  same day — no longer was. Every job silently lost its regions and the container read 0/5.
  The fix was one URL, and finding it took a rebuild with a traceback bolted on.

Both were one log line away from obvious. So a rescue that gives up now says WHICH endpoint
and WHICH error, exactly once per distinct failure, with a count for the repeats.

WHAT IT IS NOT. Not a metric, not a retry, and not a way for a rescue to fail loudly: the
caller's contract is unchanged and this can never raise. It only makes the silence speak.
"""
from __future__ import annotations

import threading
from typing import Any

#: (lane, endpoint, error type) -> how many times it has happened this process.
_SEEN: dict[tuple[str, str, str], int] = {}
_LOCK = threading.Lock()
#: After the first, report again on these counts — enough to show a failure is systemic
#: without one bad endpoint writing a line per crop.
_REPORT_AT = (10, 100, 1000)


def note_rescue_failure(lane: str, endpoint: str, exc: BaseException) -> str:
    """Report a fail-soft rescue that could not run, and return the note text.

    The first of each distinct failure prints in full; repeats are counted and reported
    at intervals, so a page whose forty crops all fail costs two lines rather than forty.
    """
    try:
        kind = type(exc).__name__
        detail = str(exc).strip().replace("\n", " ")[:160]
        key = (lane, endpoint or "(no endpoint)", kind)
        with _LOCK:
            _SEEN[key] = n = _SEEN.get(key, 0) + 1
        note = f"{lane}_unavailable:{kind}"
        if n == 1:
            print(
                f"[factory] {lane}: giving up on {key[1]} — {kind}"
                + (f": {detail}" if detail else ""),
                flush=True,
            )
        elif n in _REPORT_AT:
            print(f"[factory] {lane}: {key[1]} still failing ({kind}) x{n}", flush=True)
        return note
    except Exception:  # noqa: BLE001 — a reporter must never become the failure
        return f"{lane}_unavailable"


def rescue_failures() -> list[dict[str, Any]]:
    """Every distinct rescue failure so far, for a caller that wants it on the record."""
    with _LOCK:
        return [
            {"lane": lane, "endpoint": endpoint, "error": kind, "count": n}
            for (lane, endpoint, kind), n in sorted(_SEEN.items())
        ]


def reset_rescue_failures() -> None:
    """Forget what has been reported. For tests; a process otherwise reports once."""
    with _LOCK:
        _SEEN.clear()
