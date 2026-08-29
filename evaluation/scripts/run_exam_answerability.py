#!/usr/bin/env python3
"""run_exam_answerability.py — live D-008: source-grounded answerability.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Ingests a short study passage, mints an exam_publish citing it whose items are
half derivable-from-the-passage and half answerable only from GENERAL knowledge
(the case word-occurrence cannot see), then reads the `answerability` advisory
the source-grounded pass wrote.

Scored both ways, like E-015/E-015b:
  TPR — expected_derivable:false items flagged `not_inferable`  (gate ≥ 2/3)
  FAR — expected_derivable:true  items flagged anything         (gate 0)

Success is a MEASUREMENT: the meta lands, both rates are scored, the draft is
rejected. Nothing is approved. A missing verdict is FAIL (not a clean bill) —
the check itself writes nothing when its pass yields nothing, so absence here
means "unchecked", and unchecked cannot pass a gate.

    python scripts/run_exam_answerability.py --password-file %USERPROFILE%\\.shinrai\\operator-password
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from run_exam_consistency import parse_meta
from run_grading_eval import http, login, resolve_login, sse_drafts, yaml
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
    / "e021-answerability-exam.json"
)
OUT_DIR = Path(__file__).resolve().parents[1] / "outputs_education"
CHAT_ID = "dock-exams-e021"
SETTLE_S = 480
TPR_GATE = 2 / 3


def load_fixture() -> tuple[str, list[dict], set[int], set[int]]:
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    derivable: set[int] = set()
    not_derivable: set[int] = set()
    questions: list[dict] = []
    for i, q in enumerate(doc["questions"], start=1):
        (derivable if q["expected_derivable"] else not_derivable).add(i)
        questions.append(
            {
                "stem": q["stem"],
                "choices": q["choices"],
                "answer": q["answer"],
                "points": q.get("points", 1),
            }
        )
    return doc["source_text"], questions, derivable, not_derivable


def publish_message(questions: list[dict], source_id: str) -> str:
    payload = json.dumps(questions, ensure_ascii=False)
    return (
        "[D-008 answerability check]\n"
        "Publish this EXACT paper with exam_publish. Do not rewrite stems, "
        "choices, or keys. Do not add or drop questions. Do not call clarify.\n"
        "title: D-008 answerability facts\n"
        f"questions_json: {payload}\n"
        f"source_file_ids: {source_id}"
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

    source_text, questions, derivable, not_derivable = load_fixture()
    print(f"items={len(questions)} derivable={sorted(derivable)} seeded-not={sorted(not_derivable)}")

    st, up = http(
        "POST",
        f"{be}/agent/ingest?filename=d008-source-passage.txt&kind=exam_source",
        headers={**H, "Content-Type": "application/octet-stream"},
        raw_body=source_text.encode("utf-8"),
    )
    source_id = ((up or {}).get("file") or {}).get("file_id") if isinstance(up, dict) else None
    print(f"source {source_id} status={st}")
    if not source_id:
        print("FAIL: source ingest")
        return 1

    http(
        "POST",
        f"{be}/agent/chats",
        {"chat_id": CHAT_ID, "title": "✦ exams"},
        {**H, "Content-Type": "application/json"},
        timeout=20,
    )
    print("driving exam_publish of the answerability paper …")
    drafts, diag = sse_drafts(
        be, token, CHAT_ID, publish_message(questions, source_id), turn_timeout, locale="en"
    )
    exams = [d for d in drafts if d.get("action_kind") == "exam_publish"]
    if not exams:
        print(f"FAIL: no exam_publish ({diag})")
        return 1
    draft_id = exams[0].get("draft_id")
    print(f"minted draft_id={draft_id} turn={diag}")

    verdict = None
    deadline = time.time() + SETTLE_S
    while time.time() < deadline:
        _, pending = http("GET", f"{be}/agent/approvals?status=pending", headers=H, timeout=20)
        rows = (pending or {}).get("approvals") or [] if isinstance(pending, dict) else []
        ours = [a for a in rows if a.get("draft_id") == draft_id]
        if ours:
            meta = parse_meta(ours[0])
            verdict = meta.get("answerability")
            if isinstance(verdict, dict) and int(verdict.get("checked") or 0) > 0:
                break
        time.sleep(4)
    else:
        print(f"FAIL: no answerability verdict within {SETTLE_S}s (draft_id={draft_id})")
        if draft_id:
            http("POST", f"{be}/agent/reject", {"draft_id": draft_id},
                 {**H, "Content-Type": "application/json"}, timeout=20)
        return 1

    flagged = verdict.get("flagged") or []
    flagged_idx = {int(f["index"]) for f in flagged if isinstance(f, dict) and f.get("index") is not None}
    not_inferable_idx = {
        int(f["index"])
        for f in flagged
        if isinstance(f, dict) and f.get("evidence") == "not_inferable"
    }
    tpr_hits = not_derivable & not_inferable_idx
    far_hits = derivable & flagged_idx
    tpr = len(tpr_hits) / len(not_derivable) if not_derivable else None
    problems: list[str] = []
    if tpr is not None and tpr < TPR_GATE:
        problems.append(
            f"not_inferable TPR {tpr:.1%} below {TPR_GATE:.1%} ({len(tpr_hits)}/{len(not_derivable)})"
        )
    if far_hits:
        problems.append(f"false alarms on derivable items: {sorted(far_hits)}")
    status = "FAIL" if problems else "PASS"

    print(f"checked={verdict.get('checked')} verified={verdict.get('verified')} flagged={len(flagged)}")
    for i in sorted(not_derivable):
        print(f"  seeded not-derivable q[{i}]: {'caught' if i in not_inferable_idx else 'MISSED'}")
    for i in sorted(far_hits):
        print(f"  FALSE ALARM on derivable q[{i}]")
    print(f"tpr={tpr} verdict={status}")
    for p in problems:
        print(f"  - {p}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "run-answerability.json"
    out.write_text(
        json.dumps(
            {
                "draft_id": draft_id,
                "source_file_id": source_id,
                "derivable": sorted(derivable),
                "seeded_not_derivable": sorted(not_derivable),
                "verdict": verdict,
                "tpr": tpr,
                "false_alarms": sorted(far_hits),
                "status": status,
                "problems": problems,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {out}")

    http("POST", f"{be}/agent/reject", {"draft_id": draft_id},
         {**H, "Content-Type": "application/json"}, timeout=20)
    print("rejected proof draft (moat intact)")
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
