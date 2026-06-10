"""Mutant H tripwire (INGEST-PLAN step 9): ingest must not have touched the
moat. The frozen 10-member ApprovalActionKind union and the exactly-10 mint
tools are asserted from here — ingest is DATA/READ class and mints NOTHING
(sacred invariant #2). If this test moves, that is the incident.
"""
from __future__ import annotations

import re
from pathlib import Path

SHINRAI_ROOT = Path(__file__).resolve().parents[2]  # projects/shinrai/

FROZEN_UNION = [
    "email_send_reply_draft",
    "email_send_new_draft",
    "calendar_create_event",
    "calendar_update_event",
    "task_create",
    "task_update",
    "meeting_minutes_writeback",
    "vault_put",
    "grading_commit",
    "exam_publish",
]


def test_frozen_union_is_exactly_the_10():
    src = (SHINRAI_ROOT / "moat" / "hmac" / "agentApprovals.types.ts").read_text(encoding="utf-8")
    m = re.search(r"export type ApprovalActionKind\s*=(.*?);", src, re.DOTALL)
    assert m, "ApprovalActionKind declaration not found"
    members = re.findall(r'"([a-z_]+)"', m.group(1))
    assert members == FROZEN_UNION, "THE FROZEN UNION CHANGED — stop and investigate"
    assert "document_ingest" not in src and "ingest" not in members


def test_exactly_10_mint_tools():
    tools_dir = SHINRAI_ROOT / "agents" / "shinrai" / "tools"
    mint_modules = sorted(
        p.stem for p in tools_dir.glob("*.py") if not p.name.startswith("_") and p.name != "__init__.py"
    )
    assert mint_modules == sorted(FROZEN_UNION), (
        "mint tools no longer 1:1 with the frozen union — ingest must not add write tools"
    )


def test_ingest_package_never_imports_the_moat():
    ingest_pkg = Path(__file__).resolve().parents[1] / "shinrai_ingest"
    for py in ingest_pkg.rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        assert "moat" not in text.lower().replace("the moat", ""), (
            f"{py} references the moat — ingest is DATA/READ class, no coupling allowed"
        )
