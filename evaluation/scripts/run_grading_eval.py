#!/usr/bin/env python3
"""run_grading_eval.py — drive the real grading loop over a corpus (E4.2).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

For each sheet: upload it, ask the GRADING persona to grade it, read back the
minted draft's gradesheet and Core's evidence verdict, then REJECT the draft.

Nothing is ever approved. The moat's whole point is that a human seals a grade,
and an eval harness is not a human — approving here would write records into a
tenant and make the run destructive. Rejection also keeps the pending queue clean
between sheets, which matters because duplicate-detection (E2.5) reads it.

RUN THIS ON THE WS. It needs a live Core, a live genius, and GBrain.

    python scripts/make_answer_sheets.py --out datasets/education --sheets 20
    python scripts/run_grading_eval.py --config config.education.yaml
    python scripts/score_grading.py --run outputs_education/run.json \\
        --truth datasets/education/ground_truth.json

Failures are LOUD and per-sheet: one sheet that will not grade must not abort the
run, but it must not silently vanish either — it is recorded with its error and
counted against the score (score_grading keeps ungraded sheets in the denominator).
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - operator-facing
    raise SystemExit("pyyaml required: pip install -r requirements.txt")


def http(method: str, url: str, body=None, headers=None, timeout=300, raw_body: bytes | None = None):
    data = raw_body if raw_body is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - operator-supplied base
            text = r.read().decode("utf-8", "replace")
            try:
                return r.status, json.loads(text)
            except json.JSONDecodeError:
                return r.status, text
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return 0, str(e)


def login(be: str, auth: dict) -> str:
    st, resp = http("POST", f"{be}/auth/login", {
        "email": auth["email"], "password": auth["password"], "product": "education",
    }, {"Content-Type": "application/json"}, timeout=30)
    if st != 200 or not isinstance(resp, dict) or not resp.get("token"):
        raise SystemExit(f"login failed ({st}): {str(resp)[:200]}")
    return resp["token"]


def sse_drafts(be: str, token: str, chat_id: str, message: str, timeout: int) -> list[dict]:
    """Run one turn; return the approval_draft frames it emitted."""
    st, text = http("POST", f"{be}/agent/chats/{chat_id}/turns",
                    {"message": message, "locale": "ja"},
                    {"Authorization": f"Bearer {token}", "X-Shinrai-Product": "education",
                     "Content-Type": "application/json"}, timeout=timeout)
    if st != 200 or not isinstance(text, str):
        return []
    drafts = []
    for block in text.split("\n\n"):
        if not block.startswith("data: "):
            continue
        try:
            ev = json.loads(block[6:])
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "approval_draft":
            drafts.append(ev)
    return drafts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", type=Path, default=Path("config.education.yaml"))
    ap.add_argument("--limit", type=int, default=0, help="grade only the first N sheets")
    args = ap.parse_args()

    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    be = cfg["shinrai"]["api_base"].rstrip("/")
    corpus = Path(cfg["education"]["corpus_dir"])
    out_dir = Path(cfg["education"]["output_dir"])
    turn_timeout = int(cfg["shinrai"]["timeouts_s"]["chat_turn"])
    settle = float(cfg["education"].get("evidence_settle_s", 8))

    truth = json.loads((corpus / "ground_truth.json").read_text(encoding="utf-8"))
    sheets = truth["sheets"][: args.limit] if args.limit else truth["sheets"]
    token = login(be, cfg["shinrai"]["auth"])
    H = {"Authorization": f"Bearer {token}", "X-Shinrai-Product": "education"}

    # The rubric is uploaded ONCE: every sheet is graded against the same one, as
    # a class would be. Without it the agent invents criteria and the run measures
    # nothing repeatable.
    rubric = (corpus / "rubric.txt").read_bytes()
    st, up = http("POST", f"{be}/agent/ingest?filename=rubric.txt&kind=exam_source",
                  headers={**H, "Content-Type": "application/octet-stream"}, raw_body=rubric)
    rubric_id = ((up or {}).get("file") or {}).get("file_id") if isinstance(up, dict) else None
    print(f"rubric uploaded: {rubric_id} (status {st})")

    graded, errors = [], []
    for n, sheet in enumerate(sheets, 1):
        student = sheet["student"]
        body = (corpus / sheet["sheet"]).read_bytes()
        name = f"{student}-{uuid.uuid4().hex[:6]}.txt"
        st, up = http("POST", f"{be}/agent/ingest?filename={urllib.parse.quote(name)}&kind=submission",
                      headers={**H, "Content-Type": "application/octet-stream"}, raw_body=body)
        file_id = ((up or {}).get("file") or {}).get("file_id") if isinstance(up, dict) else None
        if not file_id:
            errors.append({"student": student, "stage": "upload", "detail": f"{st} {str(up)[:160]}"})
            print(f"[{n}/{len(sheets)}] {student}: UPLOAD FAILED ({st})")
            continue

        chat = f"dock-grading-{uuid.uuid4().hex[:8]}"
        http("POST", f"{be}/agent/chats", {"chat_id": chat, "title": f"eval {student}"},
             {**H, "Content-Type": "application/json"})
        drafts = sse_drafts(be, token, chat, (
            f"file_id {file_id} の答案を採点してください。"
            f"採点基準は file_id {rubric_id} のルーブリックです。"
            "まずツールで両方を読み、設問ごとに配点し、加点の根拠として答案からの"
            "逐語引用を必ず添えて、grading_commit で確定してください。"
        ), turn_timeout)
        grading = [d for d in drafts if d.get("action_kind") == "grading_commit"]
        if not grading:
            errors.append({"student": student, "stage": "grade", "detail": "no grading_commit draft"})
            print(f"[{n}/{len(sheets)}] {student}: NO DRAFT")
            continue

        # gradeEvidence is fire-and-forget; give the verdict a moment to land.
        time.sleep(settle)
        _, lst = http("GET", f"{be}/agent/approvals?status=pending", headers=H, timeout=60)
        row = next((a for a in ((lst or {}).get("approvals") or [])
                    if a.get("draft_id") == grading[0]["draft_id"]), None) if isinstance(lst, dict) else None
        body_fields = (row or {}).get("body") or {}
        try:
            meta = json.loads((row or {}).get("meta") or "{}")
        except json.JSONDecodeError:
            meta = {}
        ev = meta.get("evidence") or {}
        try:
            items = json.loads(body_fields.get("per_question_json") or "[]")
        except json.JSONDecodeError:
            items = []

        graded.append({
            "student": student, "file_id": file_id,
            "score": body_fields.get("score"),
            "items": items,
            "flagged": ev.get("flagged") or [],
            "evidence_state": ev.get("state"),
            "duplicate_of": ev.get("duplicate_of") or [],
        })
        print(f"[{n}/{len(sheets)}] {student}: score={body_fields.get('score')} "
              f"items={len(items)} evidence={ev.get('state')} flagged={len(ev.get('flagged') or [])}")

        # Never approve. Reject so nothing lands and the queue stays clean.
        http("POST", f"{be}/agent/reject", {"draft_id": grading[0]["draft_id"]},
             {**H, "Content-Type": "application/json"}, timeout=60)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "run.json").write_text(
        json.dumps({"graded": graded, "errors": errors}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print(f"\n{len(graded)} graded, {len(errors)} failed -> {out_dir / 'run.json'}")
    if errors:
        print("failures are counted against the score, not dropped:")
        for e in errors[:10]:
            print(f"  {e['student']} [{e['stage']}] {e['detail']}")


if __name__ == "__main__":
    main()
