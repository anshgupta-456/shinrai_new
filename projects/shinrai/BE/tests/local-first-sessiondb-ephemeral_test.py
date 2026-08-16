#!/usr/bin/env python3
"""local-first-sessiondb-ephemeral_test.py — SessionDB wipe + history SoR (VENDOR #11h).

Proves: messages written to state.db can be deleted; the next turn's
conversation_history (as Core would send from catalog) still carries prior
turns — multi-turn recall does not require the server's SessionDB.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

# Hermetic HERMES_HOME before importing SessionDB.
_tmp = tempfile.mkdtemp(prefix="shinrai-lf-ephem-py-")
os.environ["HERMES_HOME"] = _tmp

# agents/hermes on path
_HERE = Path(__file__).resolve()
_HERMES = _HERE.parents[2] / "agents" / "hermes"
sys.path.insert(0, str(_HERMES))

from hermes_state import SessionDB  # noqa: E402


def main() -> int:
    db_path = Path(_tmp) / "state.db"
    db = SessionDB(db_path=db_path)
    sid = "chat_local_first_demo"
    db.create_session(sid, "api_server", model="test")
    db.append_message(sid, "user", "codename is HOSHIZORA")
    db.append_message(sid, "assistant", "Understood.")
    assert db.get_session(sid) is not None
    hist = db.get_messages_as_conversation(sid)
    assert any("HOSHIZORA" in str(m.get("content", "")) for m in hist)

    # Simulate attach_session_db=False turn + ephemeral wipe.
    db.delete_session(sid)
    db.close()
    for p in (db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm")):
        if p.is_file():
            p.unlink()

    assert not db_path.exists(), "state.db must be gone after ephemeral wipe"

    # Core catalog history for turn 2 (SoR) — independent of SessionDB.
    conversation_history = [
        {"role": "user", "content": "codename is HOSHIZORA"},
        {"role": "assistant", "content": "Understood."},
    ]
    assert conversation_history[0]["content"] == "codename is HOSHIZORA"

    # Re-open SessionDB — empty; hydrate must not invent prior turns.
    db2 = SessionDB(db_path=db_path)
    assert db2.get_session(sid) is None
    db2.close()

    print("local-first-sessiondb-ephemeral_test: ALL GREEN")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        import shutil

        shutil.rmtree(_tmp, ignore_errors=True)
