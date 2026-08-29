#!/usr/bin/env python3
"""run_grading_eval.py — drive the real grading loop over a corpus (E4.2).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

For each sheet: upload it, ask the GRADING persona to grade it, read back the
minted draft's gradesheet and Core's evidence verdict, then REJECT the draft.

Nothing is ever approved. The moat's whole point is that a human seals a grade,
and an eval harness is not a human — approving here would write records into a
tenant and make the run destructive. Rejection also keeps the pending queue clean
between sheets, which matters because duplicate-detection (E2.5) reads it.

RUN THIS ON THE LAPTOP (Core :3001 + Spark/H200 genius :8910 + GBrain). Not Product WS.

    python scripts/fetch_education_corpora.py
    python scripts/make_answer_sheets.py --out datasets/education --sheets 20 \\
        --source datasets/education/questions.jsonl
    python scripts/run_grading_eval.py --config config.education.yaml \\
        --password-file %USERPROFILE%/.shinrai/operator-password
    python scripts/score_grading.py --run outputs_education/run.json \\
        --truth datasets/education/ground_truth.json

Failures are LOUD and per-sheet: one sheet that will not grade must not abort the
run, but it must not silently vanish either — it is recorded with its error and
counted against the score (score_grading keeps ungraded sheets in the denominator).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
import sys

# The docstring and output below carry the JA producer line and box glyphs; a
# Windows dev box defaults stdout to cp1252 and dies before printing anything —
# even --help. The WS is Linux/UTF-8 and is unaffected either way; this only
# stops the harness being unrunnable on the box where it is edited.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


_ENV = re.compile(r"\$\{([A-Z0-9_]+)\}")


def interpolate(value: str) -> str:
    """Replace ``${VAR}`` from the process environment. Unset → empty string."""
    return _ENV.sub(lambda m: os.environ.get(m.group(1), ""), value)


def resolve_login(auth: dict, password_file: Path | None) -> tuple[str, str]:
    """Email + password for POST /auth/login. Never treat an unexpanded ${VAR} as a secret."""
    email = interpolate(str(auth.get("email") or "")).strip()
    if not email:
        email = (os.environ.get("SHINRAI_OPERATOR_BOOTSTRAP_EMAIL") or "").strip()

    password = ""
    file_path = password_file
    yaml_file = interpolate(str(auth.get("password_file") or "")).strip()
    if file_path is None and yaml_file:
        file_path = Path(yaml_file)
    if file_path is None:
        env_file = (os.environ.get("SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE") or "").strip()
        if env_file:
            file_path = Path(env_file)
    if file_path is not None:
        if not file_path.is_file():
            raise SystemExit(f"password file missing: {file_path}")
        password = file_path.read_text(encoding="utf-8").strip()
    else:
        password = interpolate(str(auth.get("password") or "")).strip()

    if not email:
        raise SystemExit(
            "login email missing: set shinrai.auth.email or SHINRAI_OPERATOR_BOOTSTRAP_EMAIL"
        )
    if not password or password.startswith("${"):
        raise SystemExit(
            "login password missing: --password-file, shinrai.auth.password_file, "
            "SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE, or SHINRAI_EVAL_PASSWORD"
        )
    return email, password

try:
    import yaml
except ImportError:  # pragma: no cover - operator-facing
    raise SystemExit("pyyaml required: pip install -r requirements.txt")


def http(method: str, url: str, body=None, headers=None, timeout=300, raw_body: bytes | None = None):
    data = raw_body if raw_body is not None else (json.dumps(body).encode() if body is not None else None)
    last_err: Exception | None = None
    for attempt in range(3):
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
            last_err = e
            # Core can drop mid-cohort (WinError 10054); brief backoff then retry.
            time.sleep(1.5 * (attempt + 1))
    return 0, str(last_err)


def login(be: str, email: str, password: str) -> str:
    st, resp = http("POST", f"{be}/auth/login", {
        "email": email, "password": password, "product": "education",
    }, {"Content-Type": "application/json"}, timeout=30)
    if st != 200 or not isinstance(resp, dict) or not resp.get("token"):
        raise SystemExit(f"login failed ({st}): {str(resp)[:200]}")
    return resp["token"]


def sse_drafts(
    be: str,
    token: str,
    chat_id: str,
    message: str,
    timeout: int,
    *,
    locale: str = "ja",
    document_id: str | None = None,
) -> tuple[list[dict], str]:
    """Run one turn; return (approval_draft frames, diagnostic)."""
    body: dict = {"message": message, "locale": locale}
    if document_id:
        # Pins the submission so Core attaches page images (E2.4 / E-004).
        body["document_id"] = document_id
    st, text = http(
        "POST",
        f"{be}/agent/chats/{chat_id}/turns",
        body,
        {
            "Authorization": f"Bearer {token}",
            "X-Shinrai-Product": "education",
            "Content-Type": "application/json",
        },
        timeout=timeout,
    )
    if st != 200:
        return [], f"turn_http_{st} {str(text)[:180]}"
    if not isinstance(text, str):
        return [], f"turn_not_sse {str(text)[:180]}"
    drafts = []
    types: list[str] = []
    tools: list[str] = []
    text_bits: list[str] = []
    for block in text.split("\n\n"):
        if not block.startswith("data: "):
            continue
        try:
            ev = json.loads(block[6:])
        except json.JSONDecodeError:
            continue
        t = str(ev.get("type") or "")
        if t:
            types.append(t)
        if t == "tool_call_start" and ev.get("name"):
            tools.append(str(ev["name"]))
        if t == "approval_draft":
            drafts.append(ev)
        if t == "text_delta":
            bit = ev.get("delta") or ev.get("text") or ""
            if isinstance(bit, str) and bit:
                text_bits.append(bit)
    if drafts:
        return drafts, "ok"
    preview = "".join(text_bits).replace("\n", " ").strip()
    if len(preview) > 220:
        preview = preview[:220] + "…"
    return [], f"no_draft tools={tools} types={types[:12]} text={preview!r}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", type=Path, default=Path("config.education.yaml"))
    ap.add_argument("--limit", type=int, default=0, help="grade only the first N sheets")
    ap.add_argument(
        "--start",
        type=int,
        default=1,
        help="1-based sheet index to begin at (resume a crashed cohort)",
    )
    ap.add_argument(
        "--password-file",
        type=Path,
        default=None,
        help="operator bootstrap password file (never pass the secret on the command line)",
    )
    args = ap.parse_args()

    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    be = cfg["shinrai"]["api_base"].rstrip("/")
    corpus = Path(cfg["education"]["corpus_dir"])
    out_dir = Path(cfg["education"]["output_dir"])
    turn_timeout = int(cfg["shinrai"]["timeouts_s"]["chat_turn"])
    settle = float(cfg["education"].get("evidence_settle_s", 8))

    truth = json.loads((corpus / "ground_truth.json").read_text(encoding="utf-8"))
    all_sheets = truth["sheets"][: args.limit] if args.limit else truth["sheets"]
    start = max(int(args.start or 1), 1)
    sheets = all_sheets[start - 1 :]
    email, password = resolve_login(cfg["shinrai"]["auth"], args.password_file)
    token = login(be, email, password)
    H = {"Authorization": f"Bearer {token}", "X-Shinrai-Product": "education"}

    # Per-sheet rubric: a class-wide dump of the whole corpus makes file_read
    # page forever and the agent never mints (E-003). Each sheet is a 5-item
    # quiz; grade it against those five criteria.
    out_dir.mkdir(parents=True, exist_ok=True)
    run_path = out_dir / "run.json"
    prev: dict = {}
    if run_path.is_file():
        try:
            prev = json.loads(run_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            prev = {}
    graded = list(prev.get("graded") or [])
    errors = list(prev.get("errors") or [])
    already = {g.get("student") for g in graded}

    def flush() -> None:
        run_path.write_text(
            json.dumps({"graded": graded, "errors": errors}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    total = len(all_sheets)
    for i, sheet in enumerate(sheets):
        n = start + i
        student = sheet["student"]
        if student in already:
            print(f"[{n}/{total}] {student}: SKIP (already in {run_path.name})")
            continue
        rubric_rel = sheet.get("rubric") or "rubric.txt"
        rubric = (corpus / rubric_rel).read_bytes()
        st, up = http(
            "POST",
            f"{be}/agent/ingest?filename={urllib.parse.quote(f'{student}-rubric.txt')}&kind=exam_source",
            headers={**H, "Content-Type": "application/octet-stream"},
            raw_body=rubric,
        )
        rubric_id = ((up or {}).get("file") or {}).get("file_id") if isinstance(up, dict) else None
        print(f"[{n}/{total}] {student}: rubric {rubric_id} (status {st})")
        if not rubric_id:
            errors.append({"student": student, "stage": "rubric", "detail": f"{st} {str(up)[:160]}"})
            flush()
            continue

        body = (corpus / sheet["sheet"]).read_bytes()
        sheet_path = Path(sheet["sheet"])
        ext = sheet_path.suffix.lower() or ".txt"
        name = f"{student}-{uuid.uuid4().hex[:6]}{ext}"
        st, up = http(
            "POST",
            f"{be}/agent/ingest?filename={urllib.parse.quote(name)}&kind=submission",
            headers={**H, "Content-Type": "application/octet-stream"},
            raw_body=body,
        )
        file_id = ((up or {}).get("file") or {}).get("file_id") if isinstance(up, dict) else None
        if not file_id:
            errors.append({"student": student, "stage": "upload", "detail": f"{st} {str(up)[:160]}"})
            print(f"[{n}/{total}] {student}: UPLOAD FAILED ({st})")
            flush()
            continue

        chat = f"dock-grading-{uuid.uuid4().hex[:8]}"
        http(
            "POST",
            f"{be}/agent/chats",
            {"chat_id": chat, "title": f"eval {student}"},
            {**H, "Content-Type": "application/json"},
        )
        handwritten = ext in {".jpg", ".jpeg", ".png", ".webp", ".pdf"} or bool(sheet.get("media"))
        locale = str(cfg.get("education", {}).get("locale") or ("en" if handwritten else "ja"))
        if handwritten:
            # Inline the rubric so the turn needs ONE tool: grading_commit.
            # Live handwritten runs were dying on file_read → chat scores without a mint
            # (E-004). Vision pixels are already attached via document_id.
            rubric_text = Path(corpus / sheet["rubric"]).read_text(encoding="utf-8")
            if len(rubric_text) > 6000:
                rubric_text = rubric_text[:6000] + "\n…(truncated)"
            prompt = (
                f"Grade HANDWRITTEN submission_id={file_id}. "
                "PAGE IMAGE(S) are already attached — read the pixels for evidence. "
                "The rubric is INLINE below (do NOT call file_read, vision_analyze, "
                "brain_search, files_list, or agent_handover). "
                "Your ONLY tool call this turn must be grading_commit with: "
                f"submission_id={file_id}, rubric_file_id={rubric_id}, "
                "score=sum of awards as a string, rubric_notes=short summary, "
                "per_question_json=JSON STRING array with one object per question_id "
                "(question_id, prompt, awarded, max, evidence_quote, rubric_criterion). "
                "Copy question_id values exactly from the rubric. "
                "Unanswered/blank rubric items: awarded MUST be 0 — do not quote "
                "other writing on the page as that item's evidence. "
                "Do NOT write scores only in chat — without grading_commit the grade is lost.\n\n"
                f"RUBRIC:\n{rubric_text}"
            )
        else:
            prompt = (
                f"file_id {file_id} の答案を採点してください。"
                f"採点基準は file_id {rubric_id} のルーブリックです。"
                "file_read で両方を最後のページまで読み、設問ごとに配点し、加点の根拠として答案からの"
                "逐語引用を必ず添えて、直ちに grading_commit で確定してください。"
                "本文を読めたあとに brain_search を繰り返さないこと。"
            )
        drafts, turn_diag = sse_drafts(
            be,
            token,
            chat,
            prompt,
            turn_timeout,
            locale=locale,
            document_id=file_id if handwritten else None,
        )
        grading = [d for d in drafts if d.get("action_kind") == "grading_commit"]
        if not grading:
            errors.append({"student": student, "stage": "grade", "detail": turn_diag or "no grading_commit draft"})
            print(f"[{n}/{total}] {student}: NO DRAFT ({turn_diag})")
            flush()
            continue

        # gradeEvidence is fire-and-forget. Keep the pending-list GET short:
        # a wedged Core is how the 20-sheet run died on student-013 (minted,
        # never flushed).
        time.sleep(settle)
        _, lst = http("GET", f"{be}/agent/approvals?status=pending", headers=H, timeout=20)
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
        already.add(student)
        print(f"[{n}/{total}] {student}: score={body_fields.get('score')} "
              f"items={len(items)} evidence={ev.get('state')} flagged={len(ev.get('flagged') or [])}")
        flush()

        # Never approve. Reject so nothing lands and the queue stays clean.
        http("POST", f"{be}/agent/reject", {"draft_id": grading[0]["draft_id"]},
             {**H, "Content-Type": "application/json"}, timeout=20)

    flush()
    print(f"\n{len(graded)} graded, {len(errors)} failed -> {run_path}")
    if errors:
        print("failures are counted against the score, not dropped:")
        for e in errors[:10]:
            print(f"  {e['student']} [{e['stage']}] {e['detail']}")


if __name__ == "__main__":
    main()
