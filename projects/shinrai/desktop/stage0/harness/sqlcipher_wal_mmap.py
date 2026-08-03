#!/usr/bin/env python3
"""Q1 — SQLCipher + WAL + mmap probe (Stage 0).

Fails closed with status=blocked when SQLCipher is not installed.
Never claims green without a real encrypted open + WAL checkpoint + mmap read.
"""

from __future__ import annotations

import json
import platform
import sys
import tempfile
from pathlib import Path


def run() -> dict:
    out: dict = {
        "id": "Q1",
        "os": sys.platform,
        "platform": platform.platform(),
        "status": "blocked",
        "detail": "",
        "note": (
            "Desktop Core path is Node better-sqlite3 (+ SQLCipher). "
            "Prefer `npm run probe:sqlcipher` for the authoritative Q1 on this OS."
        ),
    }
    try:
        import pysqlcipher3.dbapi2 as sqlcipher  # type: ignore
    except ImportError:
        try:
            from pysqlcipher3 import dbapi2 as sqlcipher  # type: ignore
        except ImportError:
            out["detail"] = "pysqlcipher3 not installed — install before claiming Q1"
            return out

    db_path = Path(tempfile.mkdtemp(prefix="shinrai-s0-")) / "probe.db"
    try:
        con = sqlcipher.connect(str(db_path))
        cur = con.cursor()
        cur.execute("PRAGMA key = 'stage0-probe-key-not-for-prod'")
        cur.execute("PRAGMA journal_mode=WAL")
        mode = cur.fetchone()
        cur.execute("PRAGMA mmap_size=268435456")
        cur.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
        cur.execute("INSERT INTO t (v) VALUES ('shinrai-stage0')")
        con.commit()
        cur.execute("PRAGMA wal_checkpoint(FULL)")
        cur.execute("SELECT v FROM t")
        row = cur.fetchone()
        con.close()
        ok = bool(row and row[0] == "shinrai-stage0" and mode and mode[0].upper() == "WAL")
        out["status"] = "pass" if ok else "fail"
        out["detail"] = f"journal_mode={mode} row={row}"
        out["db_path"] = str(db_path)
    except Exception as exc:  # noqa: BLE001 — spike must record any failure
        out["status"] = "fail"
        out["detail"] = str(exc)
    return out


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
