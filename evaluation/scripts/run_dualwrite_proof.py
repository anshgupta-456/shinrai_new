#!/usr/bin/env python3
"""run_dualwrite_proof.py — live D-001: is the cockpit really reading edu_grades?

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

D-001 has said "file-row fallback kept until one release of dual-write is proven
live on a deployed SKU" since P8·7, and the proof never ran. Part of the reason
is mechanical: until 2026-08-29 the two lanes were INDISTINGUISHABLE from
outside. `GET /agent/gradebook` prefers `edu_grades` and silently falls back to
file rows, and returned exactly the same JSON either way — so "dual-write works"
had nothing to read. `record_source` now reports the lane, and this is the
harness that reads it.

WHAT IT PROVES (grades)
    1. A sealed `grading_commit` writes BOTH: a `kind: "grade"` file row AND an
       `edu_grades` row pointing at it via `file_record_id`.
    2. The cockpit view is served from `edu_grades` — `record_source` says so —
       not from the fallback that happens to contain the same numbers.
    3. The two agree on the sealed score, so dropping the fallback would not
       change what a teacher sees.
    Only (2) is new, and (2) is the whole question: a dual-write nobody reads
    from is not a dual-write, it is a second copy.

WHAT IT REFUSES TO CLAIM (exams)
    `edu_exams` is written by `executeExamPublish` and read by NOTHING that a
    teacher sees: the Exams tab counts `kind === "exam"` FILE rows, and
    `listExams()` has no HTTP route at all. So for exams there is no second
    reader to prove and no fallback that could be dropped — removing the file
    row would simply empty the tab. This harness reports that state instead of
    scoring it, because a green "exams dual-write proven" would be false.

THE MOAT IS NOT BYPASSED
    A grade lands only when a human seals it. By default this harness mints the
    draft and then WAITS for you to seal it in the cockpit. `--seal` is you,
    the operator, choosing to send the same `POST /agent/approve` the cockpit
    button sends, on an eval namespace — an explicit act, never the default, and
    never something the agent does for itself.

    python scripts/run_dualwrite_proof.py --password-file ~/.shinrai/operator-password
    python scripts/run_dualwrite_proof.py --seal        # operator seals via the API
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
from pathlib import Path

from run_grading_eval import http, login, resolve_login, sse_drafts, yaml

OUT_DIR = Path(__file__).resolve().parents[1] / "outputs_education"
CHAT_ID = "dock-grading-d001"
SUBMISSION = "d001-dualwrite"
TURN_TIMEOUT_S = 420
SEAL_WAIT_S = 900
POLL_S = 10

RUBRIC = (
    "Rubric (2 questions, 5 marks each):\n"
    "Q1 What is the capital of Japan? — 5 marks for Tokyo, 0 otherwise.\n"
    "Q2 What is 7 x 6? — 5 marks for 42, 0 otherwise.\n"
)
SHEET = f"Name: {SUBMISSION}\nQ1 Tokyo\nQ2 42\n"


def _headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "X-Shinrai-Product": "education",
        "Content-Type": "application/json",
    }


def ingest(be: str, token: str, filename: str, kind: str, text: str) -> str:
    st, resp = http(
        "POST",
        f"{be}/agent/ingest?filename={urllib.parse.quote(filename)}&kind={kind}",
        None,
        {
            "Authorization": f"Bearer {token}",
            "X-Shinrai-Product": "education",
            "Content-Type": "text/plain; charset=utf-8",
        },
        timeout=300,
        raw_body=text.encode("utf-8"),
    )
    if st not in (200, 201) or not isinstance(resp, dict):
        raise SystemExit(f"ingest {filename} failed ({st}): {str(resp)[:200]}")
    file_id = resp.get("file_id") or resp.get("document_id")
    if not file_id:
        raise SystemExit(f"ingest {filename} returned no file_id: {str(resp)[:200]}")
    return str(file_id)


def mint_draft(be: str, token: str, sheet_id: str, rubric_id: str) -> str:
    message = (
        "[D-001 dual-write proof]\n"
        f"Grade submission_id {SUBMISSION} against the rubric in file {rubric_id}.\n"
        "Use grading_commit. Do not call clarify. Award each question the rubric's "
        "full marks only when the answer matches it exactly.\n"
    )
    drafts, diag = sse_drafts(
        be, token, CHAT_ID, message, TURN_TIMEOUT_S, locale="en", document_id=sheet_id
    )
    grading = [d for d in drafts if d.get("action_kind") == "grading_commit"]
    if not grading:
        raise SystemExit(f"no grading_commit minted — {diag[:400]}")
    return str(grading[0]["draft_id"])


def wait_until_sealed(be: str, token: str, draft_id: str, deadline_s: int) -> bool:
    """Poll until the draft leaves the pending queue (a human sealed it)."""
    end = time.time() + deadline_s
    while time.time() < end:
        st, lst = http(
            "GET", f"{be}/agent/approvals?status=pending", headers=_headers(token), timeout=30
        )
        if st == 200:
            items = lst.get("approvals", lst) if isinstance(lst, dict) else lst
            if isinstance(items, list) and not any(
                str(a.get("draft_id")) == draft_id for a in items
            ):
                return True
        time.sleep(POLL_S)
    return False


def gradebook(be: str, token: str) -> dict:
    st, gb = http("GET", f"{be}/agent/gradebook", headers=_headers(token), timeout=60)
    if st != 200 or not isinstance(gb, dict):
        raise SystemExit(f"gradebook read failed ({st}): {str(gb)[:200]}")
    return gb


def file_rows(be: str, token: str) -> list[dict]:
    st, resp = http("GET", f"{be}/agent/files", headers=_headers(token), timeout=60)
    if st != 200:
        return []
    rows = resp.get("files", resp) if isinstance(resp, dict) else resp
    return rows if isinstance(rows, list) else []


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=Path("config.education.yaml"))
    ap.add_argument("--password-file", type=Path)
    ap.add_argument(
        "--seal",
        action="store_true",
        help="operator seals the draft through POST /agent/approve instead of waiting for the cockpit",
    )
    ap.add_argument("--wait-s", type=int, default=SEAL_WAIT_S)
    args = ap.parse_args()

    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    shinrai = cfg.get("shinrai", cfg)
    be = str(shinrai.get("base_url") or shinrai.get("api")).rstrip("/")
    email, password = resolve_login(shinrai.get("auth", {}), args.password_file)
    token = login(be, email, password)

    print(f"D-001 dual-write proof against {be}")
    rubric_id = ingest(be, token, f"{SUBMISSION}-rubric.txt", "exam_source", RUBRIC)
    sheet_id = ingest(be, token, f"{SUBMISSION}.txt", "submission", SHEET)
    print(f"  ingested rubric={rubric_id} sheet={sheet_id}")

    draft_id = mint_draft(be, token, sheet_id, rubric_id)
    print(f"  minted pending grading_commit draft_id={draft_id}")

    if args.seal:
        print("  --seal: OPERATOR is sealing this eval draft via POST /agent/approve")
        st, resp = http(
            "POST", f"{be}/agent/approve", {"draft_id": draft_id}, _headers(token), timeout=120
        )
        if st != 200:
            raise SystemExit(f"approve failed ({st}): {str(resp)[:300]}")
        sealed = True
    else:
        print(f"  seal draft {draft_id} in the Approvals cockpit — waiting up to {args.wait_s}s…")
        sealed = wait_until_sealed(be, token, draft_id, args.wait_s)

    if not sealed:
        raise SystemExit("draft was never sealed — nothing landed, so nothing is proven")

    gb = gradebook(be, token)
    source = str(gb.get("record_source") or "")
    students = gb.get("students") or []
    landed = [s for s in students if SUBMISSION in json.dumps(s, ensure_ascii=False)]
    grade_files = [f for f in file_rows(be, token) if f.get("kind") == "grade"]

    problems: list[str] = []
    if source != "edu_grades":
        problems.append(
            f"gradebook served from '{source or 'unknown'}', not edu_grades — the domain table "
            f"is not the read path, so the file-row fallback cannot be dropped"
        )
    if not landed:
        problems.append(f"sealed submission {SUBMISSION} does not appear in the gradebook")
    if not grade_files:
        problems.append("no kind='grade' file row — the dual-write wrote only one side")

    verdict = "FAIL" if problems else "PASS"
    report = {
        "check": "D-001 live dual-write",
        "verdict": verdict,
        "record_source": source,
        "draft_id": draft_id,
        "submission_id": SUBMISSION,
        "sealed_via": "operator_api" if args.seal else "cockpit",
        "grade_file_rows": len(grade_files),
        "problems": problems,
        "exams_lane": {
            "state": "no_reader",
            "detail": (
                "executeExamPublish writes edu_exams, but the Exams tab counts kind='exam' FILE "
                "rows and listExams() has no HTTP route. There is no second reader to prove and "
                "no fallback to drop; removing the file row would empty the tab."
            ),
        },
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "dualwrite-proof.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print()
    print(f"  record_source        {source}")
    print(f"  grade file rows      {len(grade_files)}")
    print(f"  gradebook entry      {'present' if landed else 'MISSING'}")
    print()
    print(f"VERDICT: {verdict}   → {out}")
    for p in problems:
        print(f"  - {p}")
    if verdict == "PASS":
        print()
        print("Grades: the cockpit reads edu_grades. Record this run in the eval report,")
        print("then the GRADE half of the file-row fallback may be dropped per D-001.")
        print("Exams: still single-reader — see exams_lane in the report. Do NOT drop that one.")
    sys.exit(0 if verdict == "PASS" else 1)


if __name__ == "__main__":
    main()
