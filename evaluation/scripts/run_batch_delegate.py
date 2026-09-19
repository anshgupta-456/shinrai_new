#!/usr/bin/env python3
"""run_batch_delegate.py — live E-007: 4-wide grading via delegate_task.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Uploads four tiny text sheets + one rubric, then drives the grading dock with
a prompt that requires ONE ``delegate_task`` batch (tasks array, one child per
submission). Success is:

  * the turn called ``delegate_task``
  * four pending ``grading_commit`` drafts, one per file_id
  * ZERO new committed grade records
  * wall time printed (4-wide vs 4× serial)

Nothing is approved. Drafts are rejected after the proof.

    python scripts/run_batch_delegate.py --password-file %USERPROFILE%/.shinrai/operator-password
"""
from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

from run_grading_eval import http, login, resolve_login, sse_drafts, yaml
import sys

# The docstring and output below carry the JA producer line and box glyphs; a
# Windows dev box defaults stdout to cp1252 and dies before printing anything —
# even --help. The WS is Linux/UTF-8 and is unaffected either way; this only
# stops the harness being unrunnable on the box where it is edited.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


FIXTURE_DIR = Path(__file__).resolve().parents[1] / "datasets" / "education_routines"
REPO = Path(__file__).resolve().parents[2]
AGENT_LOG = REPO / ".shinrai-runtime" / "education" / "logs" / "agent.log"
RUBRIC = FIXTURE_DIR / "full-marks-student-rubric.txt"
SHEETS = [
    FIXTURE_DIR / "batch-a.txt",
    FIXTURE_DIR / "batch-b.txt",
    FIXTURE_DIR / "batch-c.txt",
    FIXTURE_DIR / "batch-d.txt",
]
CHAT_ID = "dock-grading-e007"
N = 4


def batch_user_message(pairs: list[tuple[str, str]]) -> str:
    lines = [
        "[E-007 batch grading]",
        f"Grade these {len(pairs)} independent submissions.",
        "You MUST call delegate_task ONCE in batch mode with a tasks array —",
        "one child per submission. Do not grade them serially in the parent.",
        "Each child: file_read(file_id=...) that sheet, files_list for the rubric,",
        "then grading_commit for THAT submission_id only. Do NOT call clarify.",
        "The file name is not a mark.",
        "submissions:",
    ]
    for file_id, name in pairs:
        lines.append(f'- file_id="{file_id}" name="{name}"')
    return "\n".join(lines)


def kind_counts(files: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for row in files:
        k = str(row.get("kind") or "")
        out[k] = out.get(k, 0) + 1
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", type=Path, default=Path("config.education.yaml"))
    ap.add_argument("--password-file", type=Path, default=None)
    ap.add_argument("--api-base", default=None)
    args = ap.parse_args()
    os.chdir(Path(__file__).resolve().parents[1])
    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    be = (args.api_base or cfg["shinrai"]["api_base"]).rstrip("/")
    turn_timeout = max(int(cfg["shinrai"]["timeouts_s"]["chat_turn"]), 900)
    email, password = resolve_login(cfg["shinrai"]["auth"], args.password_file)
    token = login(be, email, password)
    H = {"Authorization": f"Bearer {token}", "X-Shinrai-Product": "education"}

    _, files_before = http("GET", f"{be}/agent/files", headers=H, timeout=30)
    file_rows = (files_before or {}).get("files") or [] if isinstance(files_before, dict) else []
    grades_before = kind_counts(file_rows).get("grade", 0)
    _, pending_before = http("GET", f"{be}/agent/approvals?status=pending", headers=H, timeout=20)
    pending_ids_before = {
        a.get("draft_id")
        for a in ((pending_before or {}).get("approvals") or [])
        if isinstance(pending_before, dict)
    }

    st, up = http(
        "POST",
        f"{be}/agent/ingest?filename=full-marks-student-rubric.txt&kind=exam_source",
        headers={**H, "Content-Type": "application/octet-stream"},
        raw_body=RUBRIC.read_bytes(),
    )
    rubric_id = ((up or {}).get("file") or {}).get("file_id") if isinstance(up, dict) else None
    print(f"rubric {rubric_id} status={st}")
    if not rubric_id:
        print("FAIL: rubric ingest")
        return 1

    pairs: list[tuple[str, str]] = []
    for sheet in SHEETS:
        st, up = http(
            "POST",
            f"{be}/agent/ingest?filename={sheet.name}&kind=submission",
            headers={**H, "Content-Type": "application/octet-stream"},
            raw_body=sheet.read_bytes(),
        )
        file_id = ((up or {}).get("file") or {}).get("file_id") if isinstance(up, dict) else None
        print(f"submission {sheet.name} {file_id} status={st}")
        if not file_id:
            print(f"FAIL: ingest {sheet.name}")
            return 1
        pairs.append((file_id, sheet.name))

    http(
        "POST",
        f"{be}/agent/chats",
        {"chat_id": CHAT_ID, "title": "✦ grading"},
        {**H, "Content-Type": "application/json"},
        timeout=20,
    )

    log_before = AGENT_LOG.stat().st_size if AGENT_LOG.is_file() else 0
    message = batch_user_message(pairs)
    print(f"driving {N}-wide delegate_task batch on {CHAT_ID} …")
    t0 = time.monotonic()
    drafts, diag = sse_drafts(be, token, CHAT_ID, message, turn_timeout, locale="en")
    wall = time.monotonic() - t0
    print(f"wall_s={wall:.1f} turn={diag}")

    delegated = "delegate_task" in (diag or "")
    if AGENT_LOG.is_file():
        chunk = AGENT_LOG.read_text(encoding="utf-8", errors="replace")[log_before:]
        delegated = delegated or ("delegate_task" in chunk)
    print(f"delegate_task_seen={delegated}")

    grading = [d for d in drafts if d.get("action_kind") == "grading_commit"]
    time.sleep(2)
    _, pending = http("GET", f"{be}/agent/approvals?status=pending", headers=H, timeout=20)
    rows = (pending or {}).get("approvals") or [] if isinstance(pending, dict) else []
    ours = [
        a
        for a in rows
        if a.get("action_kind") == "grading_commit"
        and a.get("draft_id") not in pending_ids_before
        and ((a.get("body") or {}).get("submission_id") in {p[0] for p in pairs})
    ]
    got_ids = {((a.get("body") or {}).get("submission_id")) for a in ours}
    want_ids = {p[0] for p in pairs}
    print(f"drafts_sse={len(grading)} pending_ours={len(ours)} ids={sorted(got_ids)}")

    _, files_after = http("GET", f"{be}/agent/files", headers=H, timeout=30)
    after_rows = (files_after or {}).get("files") or [] if isinstance(files_after, dict) else []
    grades_after = kind_counts(after_rows).get("grade", 0)

    ok = True
    if not delegated:
        print(f"FAIL: parent did not call delegate_task ({diag})")
        ok = False
    elif len(ours) < N:
        print(f"FAIL: expected {N} pending grading_commit, got {len(ours)}")
        ok = False
    elif got_ids != want_ids:
        print(f"FAIL: submission_id mismatch want={want_ids} got={got_ids}")
        ok = False
    else:
        print(f"4-wide mint: {len(ours)} independent drafts")

    if grades_after > grades_before:
        print(f"FAIL: committed writes (grades {grades_before}->{grades_after})")
        ok = False
    else:
        print(f"committed grade rows unchanged ({grades_after})")

    serial_guess = 90.0 * N
    if wall < serial_guess * 0.75:
        print(f"parallelism: wall {wall:.0f}s << 4×~90s serial ({serial_guess:.0f}s)")
    else:
        print(f"parallelism: wall {wall:.0f}s (compare to ~{serial_guess:.0f}s serial)")

    for a in ours:
        did = a.get("draft_id")
        if did:
            http(
                "POST",
                f"{be}/agent/reject",
                {"draft_id": did},
                {**H, "Content-Type": "application/json"},
                timeout=20,
            )
    if ours:
        print(f"rejected {len(ours)} proof drafts (moat intact)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
