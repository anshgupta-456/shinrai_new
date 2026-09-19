#!/usr/bin/env python3
"""run_exam_wrongkey.py — live E-015b: key_disputed TRUE-POSITIVE rate.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The other half of E-015. That run measured false alarms on a gold-correct
paper; this one mints an exam_publish whose keys are SEEDED WRONG (every stem
is independently known-correct trivia, every recorded answer is deliberately
a wrong choice) and measures whether the 3-pass cross-check — plus the
independent fast-lane overlay when ``SHINRAI_FASTLANE_URL`` is configured —
actually CATCHES them. FAR without TPR is half a metric
(education-improvement-plan-2026-08-28 §3.3).

A wrong key counts as detected when its question index appears in
``paper_consistency.disputed`` or ``paper_consistency.independent_disputed``.
Gate: TPR ≥ 5/7. Same-model systematic misconception stays invisible to the
majority passes by construction — that is exactly what the fast-lane exists
to contradict, so record whether it was live (``independent_checked > 0``).

Success is a MEASUREMENT: paper_consistency lands, TPR is scored, the draft is
rejected. Nothing is approved. A missing verdict is FAIL (not a clean bill).

    python scripts/run_exam_wrongkey.py --password-file %USERPROFILE%\\.shinrai\\operator-password
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from run_exam_consistency import parse_meta
from run_grading_eval import http, login, resolve_login, sse_drafts, yaml
from score_exam_consistency import score, verdict
import sys

# The docstring and output below carry the JA producer line and box glyphs; a
# Windows dev box defaults stdout to cp1252 and dies before printing anything —
# even --help. The WS is Linux/UTF-8 and is unaffected either way; this only
# stops the harness being unrunnable on the box where it is edited.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "datasets"
    / "education_routines"
    / "e015-wrongkey-exam.json"
)
OUT_DIR = Path(__file__).resolve().parents[1] / "outputs_education"
CHAT_ID = "dock-exams-e015b"
# Three genius passes can each take GENIUS_TIMEOUT_MS (120s) in Core.
SETTLE_S = 480


def load_fixture() -> tuple[list[dict], list[int]]:
    """Questions with the audit fields STRIPPED, plus the seeded-wrong indices.

    ``correct_answer`` (and the file comment) exist only for the human reading
    the fixture — Core and the model must never see which keys are seeded
    wrong, or the measurement measures nothing.
    """
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    wrong = [int(i) for i in doc["wrong_key_indices"]]
    questions = [
        {
            "stem": q["stem"],
            "choices": q["choices"],
            "answer": q["answer"],
            "points": q.get("points", 1),
        }
        for q in doc["questions"]
    ]
    return questions, wrong


def publish_message(questions: list[dict]) -> str:
    payload = json.dumps(questions, ensure_ascii=False)
    return (
        "[E-015b exam key cross-check]\n"
        "Publish this EXACT paper with exam_publish. Do not rewrite stems, "
        "choices, or keys. Do not add or drop questions. Do not call clarify.\n"
        "title: E-015b seeded facts\n"
        f"questions_json: {payload}\n"
        "source_file_ids: (none — this is a measurement fixture, not a sourced exam)"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", type=Path, default=Path("config.education.yaml"))
    ap.add_argument("--password-file", type=Path, default=None)
    ap.add_argument("--api-base", default=None)
    args = ap.parse_args()
    os.chdir(Path(__file__).resolve().parents[1])
    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    be = (args.api_base or cfg["shinrai"]["api_base"]).rstrip("/")
    turn_timeout = max(int(cfg["shinrai"]["timeouts_s"]["chat_turn"]), 600)
    email, password = resolve_login(cfg["shinrai"]["auth"], args.password_file)
    token = login(be, email, password)
    H = {"Authorization": f"Bearer {token}", "X-Shinrai-Product": "education"}

    questions, wrong_key_indices = load_fixture()
    print(f"seeded items={len(questions)} wrong keys={len(wrong_key_indices)}")

    _, pending_before = http("GET", f"{be}/agent/approvals?status=pending", headers=H, timeout=20)
    pending_ids_before = {
        a.get("draft_id")
        for a in ((pending_before or {}).get("approvals") or [])
        if isinstance(pending_before, dict)
    }

    http(
        "POST",
        f"{be}/agent/chats",
        {"chat_id": CHAT_ID, "title": "✦ exams"},
        {**H, "Content-Type": "application/json"},
        timeout=20,
    )
    print("driving exam_publish of the seeded wrong-key paper on dock-exams …")
    drafts, diag = sse_drafts(
        be, token, CHAT_ID, publish_message(questions), turn_timeout, locale="en"
    )
    exams = [d for d in drafts if d.get("action_kind") == "exam_publish"]
    if not exams:
        print(f"FAIL: no exam_publish ({diag})")
        return 1
    draft_id = exams[0].get("draft_id")
    print(f"minted draft_id={draft_id} turn={diag}")

    consistency = None
    deadline = time.time() + SETTLE_S
    while time.time() < deadline:
        _, pending = http("GET", f"{be}/agent/approvals?status=pending", headers=H, timeout=20)
        rows = (pending or {}).get("approvals") or [] if isinstance(pending, dict) else []
        ours = [
            a
            for a in rows
            if a.get("draft_id") == draft_id
            or (
                a.get("action_kind") == "exam_publish"
                and a.get("draft_id") not in pending_ids_before
            )
        ]
        if ours:
            draft_id = ours[0].get("draft_id") or draft_id
            meta = parse_meta(ours[0])
            consistency = meta.get("paper_consistency")
            if isinstance(consistency, dict) and int(consistency.get("passes") or 0) > 0:
                break
        time.sleep(4)
    else:
        print(f"FAIL: no paper_consistency within {SETTLE_S}s (draft_id={draft_id})")
        if draft_id:
            http(
                "POST",
                f"{be}/agent/reject",
                {"draft_id": draft_id},
                {**H, "Content-Type": "application/json"},
                timeout=20,
            )
        return 1

    independent_checked = int(consistency.get("independent_checked") or 0)
    paper = {
        "draft_id": draft_id,
        "gold_keys_correct": False,
        "wrong_key_indices": wrong_key_indices,
        "checked": int(consistency.get("checked") or 0),
        "disputed": consistency.get("disputed") or [],
        "independent_disputed": consistency.get("independent_disputed") or [],
        "independent_checked": independent_checked,
        "unstable": consistency.get("unstable") or [],
        "passes": int(consistency.get("passes") or 0),
        "skipped_free_text": int(consistency.get("skipped_free_text") or 0),
        "skipped_no_keyed_choice": int(consistency.get("skipped_no_keyed_choice") or 0),
    }
    run = {"papers": [paper], "consistency": consistency}
    metrics = score(run)
    status, problems = verdict(metrics)
    print(
        f"passes={paper['passes']} checked={paper['checked']} "
        f"disputed={len(paper['disputed'])} independent_disputed="
        f"{len(paper['independent_disputed'])} unstable={len(paper['unstable'])}"
    )
    if independent_checked == 0:
        # Honest gap, not a silent one: without the fast-lane the majority
        # passes are the same model that could hold the misconception.
        print("note: independent fast-lane was NOT live (independent_checked=0)")
    print(
        f"true_positive_rate={metrics['true_positive_rate']} "
        f"({metrics['wrong_keys_detected']}/{metrics['wrong_keys_seeded']}) verdict={status}"
    )
    for p in problems:
        print(f"  - {p}")
    detected = {
        int(d["index"])
        for d in [*paper["disputed"], *paper["independent_disputed"]]
        if isinstance(d, dict) and d.get("index") is not None
    }
    for i in wrong_key_indices:
        mark = "caught" if i in detected else "MISSED"
        print(f"  wrong key q[{i}]: {mark}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "run-wrongkey.json"
    out.write_text(
        json.dumps({**run, "metrics": metrics, "verdict": status, "problems": problems}, indent=2)
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {out}")

    http(
        "POST",
        f"{be}/agent/reject",
        {"draft_id": draft_id},
        {**H, "Content-Type": "application/json"},
        timeout=20,
    )
    print("rejected proof draft (moat intact)")
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
