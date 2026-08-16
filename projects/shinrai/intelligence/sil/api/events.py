"""SSE-style event read API (buffer from RunStore)."""

from __future__ import annotations

from sil.api.classify import authorize_intel
from sil.errors import ValidationError
from sil.ports.runstore import RunStorePort


def handle_run_events(
    run_id: str,
    *,
    auth_header: str | None,
    store: RunStorePort,
    after: int = 0,
) -> tuple[int, dict[str, object]]:
    try:
        authorize_intel(auth_header)
        state = store.get(run_id)
        if state is None:
            raise ValidationError("sil.run.not_found", "run not found", field="run_id")
        events = state.events[after:]
        return 200, {
            "ok": True,
            "run_id": run_id,
            "events": events,
            "next_cursor": after + len(events),
            "status": state.status,
        }
    except ValidationError as exc:
        if exc.code.startswith("sil.auth."):
            status = 401
        elif "not_found" in exc.code:
            status = 404
        else:
            status = 400
        return status, {
            "ok": False,
            "error": {"code": exc.code, "message": exc.message, "field": exc.field},
        }
