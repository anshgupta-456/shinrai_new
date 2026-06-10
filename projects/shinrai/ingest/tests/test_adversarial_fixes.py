"""Regression gates for the P4·6 adversarial-verify confirmed findings
(INGEST-PLAN step 11). Each test goes RED if its fix is reverted.
"""
from __future__ import annotations

import io
import zipfile

import pytest

from shinrai_ingest.adapters.odl_tables import tables_from_odl_json
from shinrai_ingest.guards import GuardRejection, check_zip_bomb, require_ns


# ── F1: zip-bomb prefix bypass (tail-anchored zip) ───────────────────────────
def _bomb_zip(members=1, size=300 * 1024 * 1024) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("big.bin", b"\0" * 8)  # tiny stored; we forge file_size below
    raw = buf.getvalue()
    # simplest robust bomb: many members over the 5000 cap
    if members > 1:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for i in range(members):
                zf.writestr(f"m{i}", b"")
        raw = buf.getvalue()
    return raw


def test_zip_bomb_caught_even_with_non_pk_prefix():
    bomb = _bomb_zip(members=5001)
    # PK-led: rejected
    with pytest.raises(GuardRejection):
        check_zip_bomb(bomb)
    # prefixed with junk so byte[0:2] != 'PK' — STILL a valid tail-anchored
    # zip; the guard must NOT fail open
    prefixed = b"\xff\xd8\xff\xe0" + bomb
    assert not prefixed.startswith(b"PK")
    with pytest.raises(GuardRejection):
        check_zip_bomb(prefixed)


def test_non_zip_still_passes_cleanly():
    check_zip_bomb(b"%PDF-1.4 plain pdf bytes, not a zip at all")


# ── F2: require_ns rejects control chars (log injection) ─────────────────────
@pytest.mark.parametrize("evil", ["t\x1b[31m", "t\x07bell", "t\x85nel", "t\x1f", "t\x7f"])
def test_ns_rejects_control_chars(evil):
    with pytest.raises(GuardRejection) as e:
        require_ns(evil, "corporate")
    assert e.value.status_code == 422


def test_ns_still_accepts_normal_unicode():
    assert require_ns("学園-01_テナント", "education")[0] == "学園-01_テナント"


# ── F3: NUL scrubbed from structured table cells ─────────────────────────────
def test_nul_scrubbed_from_table_cells():
    raw = {
        "type": "document",
        "kids": [
            {
                "type": "table",
                "page number": 1,
                "bounding box": [10, 10, 50, 30],
                "rows": [
                    {
                        "type": "table row",
                        "cells": [
                            {"type": "cell", "column number": 1, "content": "売\x00上"},
                            {"type": "cell", "column number": 2, "content": "1\x00,000"},
                        ],
                    }
                ],
            }
        ],
    }
    tables = tables_from_odl_json(raw, {1: 100.0})
    assert tables[0].rows == [["売上", "1,000"]]
    assert "\x00" not in tables[0].markdown
