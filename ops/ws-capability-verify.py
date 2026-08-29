#!/usr/bin/env python3
"""ws-capability-verify.py — the FULL product capability matrix, live.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Verifies, against the LIVE stack (public domains + WS loopback), that SHINRAI
actually does what the product promises: chat EN/JA · tool-calling →
mint→approve/reject (moat) · email-reply + calendar drafts · doc parsing
(PDF→chunks/tables via the real ingest sidecar) · brain RAG with [n] citations
+ verification · report generation · session memory · vision (genius+mmproj) ·
Education grading + exam authoring · Edu⟂Corp separation.

Run ON the WS (loopback services needed for ingest/vision legs):
  python3 ops/ws-capability-verify.py [--fe https://shinrai.shristyverse.com]
                                      [--be https://shinrai-api.shristyverse.com]

Read-only on the product except: dev chats, one ingest doc indexed under the
dev tenants, approval drafts approved/rejected (Google executors fail-closed
without OAuth — that IS the expected verdict).
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import urllib.error
import uuid
from pathlib import Path

from lib.operator_auth import OperatorAuthError, load_operator_sessions

REPO = Path(__file__).resolve().parent.parent
RESULTS = []
TURN_TIMEOUT = 420


def record(name, verdict, evidence=""):
    RESULTS.append((name, verdict, evidence))
    print(f"[{verdict}] {name}" + (f" — {evidence[:160]}" if evidence else ""), flush=True)


def http(method, url, body=None, headers=None, timeout=30, raw=False):
    data = None
    h = {"User-Agent": "shinrai-capability-verify/1.0"}
    h.update(headers or {})
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload = r.read()
            return r.status, payload if raw else json.loads(payload or b"{}")
    except urllib.error.HTTPError as e:
        payload = e.read()
        try:
            return e.code, json.loads(payload or b"{}")
        except ValueError:
            return e.code, {"raw": payload[:300].decode("utf-8", "replace")}
    except Exception as e:  # noqa: BLE001
        return 0, {"error": str(e)}



def auth_headers(token, product):
    return {"Authorization": f"Bearer {token}", "X-Shinrai-Product": product}


def sse_turn(be, token, product, chat_id, message, timeout=TURN_TIMEOUT):
    """POST a turn, collect every SSE event until run_finished/run_error."""
    url = f"{be}/agent/chats/{chat_id}/turns"
    req = urllib.request.Request(
        url, data=json.dumps({"message": message}).encode(),
        headers={**auth_headers(token, product), "Content-Type": "application/json",
                 "Accept": "text/event-stream",
                 "User-Agent": "shinrai-capability-verify/1.0"}, method="POST")
    events = []
    deadline = time.time() + timeout
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            buf = b""
            while time.time() < deadline:
                chunk = r.read(1)
                if not chunk:
                    break
                buf += chunk
                if buf.endswith(b"\n\n"):
                    for line in buf.decode("utf-8", "replace").splitlines():
                        if line.startswith("data: "):
                            try:
                                ev = json.loads(line[6:])
                                events.append(ev)
                            except ValueError:
                                pass
                    buf = b""
                    if events and events[-1].get("type") in ("run_finished", "run_error"):
                        return events
    except Exception as e:  # noqa: BLE001
        events.append({"type": "transport_error", "message": str(e)})
    return events


def ev_types(events):
    return [e.get("type") for e in events]


def final_message(events):
    msgs = [e for e in events if e.get("type") == "message"]
    return msgs[-1].get("content", "") if msgs else ""


def drafts_in(events):
    return [e for e in events if e.get("type") == "approval_draft"]


def ensure_chat(be, token, product, title):
    cid = f"cap-{uuid.uuid4().hex[:12]}"
    http("POST", f"{be}/agent/chats", {"chat_id": cid, "title": title},
         headers=auth_headers(token, product))
    return cid


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fe", default="https://shinrai.shristyverse.com")
    ap.add_argument("--be", default="https://shinrai-api.shristyverse.com")
    ap.add_argument("--operator-email")
    ap.add_argument("--operator-password-file")
    ap.add_argument("--operator-token-file")
    ap.add_argument("--skip-vision", action="store_true")
    args = ap.parse_args()
    fe, be = args.fe.rstrip("/"), args.be.rstrip("/")

    # ── 0. logins ───────────────────────────────────────────────────────────
    # Previously posted to a retired development login route with hardcoded
    # tenant identifiers. That route's file is asserted absent by the auth
    # boundary gate, so this probe could not authenticate at all.
    # Restored to the operator path: password file or a 0600 token file, tenant
    # binding returned by Core, never assumed. (25779662^)
    try:
        sessions = load_operator_sessions(
            http,
            be,
            ("corporate", "education"),
            email=args.operator_email,
            password_file=args.operator_password_file,
            token_file=args.operator_token_file,
        )
    except OperatorAuthError as exc:
        record("operator authentication input", "FAIL", str(exc))
        return finish()
    corp = sessions["corporate"].token
    corp_tenant = sessions["corporate"].tenant_id
    edu = sessions["education"].token
    record("login corporate", "PASS", f"tenant={sessions['corporate'].tenant_id}")
    record("login education", "PASS", f"tenant={sessions['education'].tenant_id}")

    CH = lambda t=corp, p="corporate": auth_headers(t, p)  # noqa: E731

    # ── 1. chat EN ──────────────────────────────────────────────────────────
    cid = ensure_chat(be, corp, "corporate", "cap EN")
    evs = sse_turn(be, corp, "corporate", cid, "What is 17*23? Reply with just the number.")
    msg = final_message(evs)
    record("chat EN (assistant turn)", "PASS" if "391" in msg else "FAIL",
           f"events={set(ev_types(evs))} msg={msg[:80]}")

    # ── 2. chat JA ──────────────────────────────────────────────────────────
    cid_ja = ensure_chat(be, corp, "corporate", "cap JA")
    evs = sse_turn(be, corp, "corporate", cid_ja, "個人情報保護法を一文で説明してください。")
    msg = final_message(evs)
    has_ja = bool(re.search(r"[぀-ヿ㐀-䶿一-鿿]", msg))
    record("chat JA (language mirroring)", "PASS" if has_ja and len(msg) > 10 else "FAIL", msg[:100])

    # ── 3. email reply → tool mint → approve (fail-closed without Google) ──
    cid_em = ensure_chat(be, corp, "corporate", "cap email")
    evs = sse_turn(be, corp, "corporate", cid_em,
                   "Use your email draft tool to draft a NEW email to taro@example.com with subject "
                   "'Meeting confirmation' saying: I confirm attendance at tomorrow's meeting. "
                   "Mint the draft now.")
    tool_starts = [e for e in evs if e.get("type") == "tool_call_start"]
    ds = drafts_in(evs)
    record("tool calling (email_send mint)",
           "PASS" if ds and any("email" in (d.get("action_kind") or "") for d in ds) else "FAIL",
           f"tools={[t.get('name') for t in tool_starts]} drafts={[(d.get('action_kind'), d.get('draft_id')) for d in ds]}")
    if ds:
        did = ds[0]["draft_id"]
        st, body = http("POST", f"{be}/agent/approve", {"draft_id": did}, headers=CH())
        # Google not connected → executor must FAIL CLOSED (501/502), never silent-send
        if st == 200:
            record("moat approve→execute (email)", "PASS", "executor landed (Google connected)")
        elif st in (501, 502):
            record("moat approve→execute (email)", "PASS",
                   f"fail-closed without Google OAuth: {st} {json.dumps(body)[:120]}")
        else:
            record("moat approve→execute (email)", "FAIL", f"{st} {json.dumps(body)[:160]}")
        # replay must 409
        st2, _ = http("POST", f"{be}/agent/approve", {"draft_id": did}, headers=CH())
        record("moat replay blocked (409)", "PASS" if st2 in (409, 404) else
               ("PASS" if st in (501,) and st2 in (200, 409) else "FAIL"), f"replay={st2}")

    # ── 4. calendar mint → REJECT (no side effect) ─────────────────────────
    cid_cal = ensure_chat(be, corp, "corporate", "cap cal")
    evs = sse_turn(be, corp, "corporate", cid_cal,
                   "Create a calendar event titled 'PM sync' tomorrow 10:00-10:30 JST using your "
                   "calendar tool. Mint the draft.")
    ds = drafts_in(evs)
    record("tool calling (calendar_create_event mint)",
           "PASS" if ds and any("calendar" in (d.get("action_kind") or "") for d in ds) else "FAIL",
           f"drafts={[(d.get('action_kind')) for d in ds]}")
    if ds:
        st, body = http("POST", f"{be}/agent/reject", {"draft_id": ds[0]["draft_id"]}, headers=CH())
        record("moat reject (no side effect)", "PASS" if st == 200 else "FAIL", f"{st}")

    # ── 5. doc parsing: REAL ingest of the MHLW PDF (tables + JA) ──────────
    doc_id = f"cap-mhlw-{uuid.uuid4().hex[:8]}"
    pdf = REPO / "projects/shinrai/datasets/fixtures/ja_mhlw_koukokukisei_index_c.pdf"
    chunks = []
    if pdf.is_file():
        boundary = uuid.uuid4().hex
        def form_field(name, value):
            return (f"--{boundary}\r\nContent-Disposition: form-data; "
                    f"name=\"{name}\"\r\n\r\n{value}\r\n").encode()
        part = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
                f"filename=\"{pdf.name}\"\r\nContent-Type: application/pdf\r\n\r\n").encode()
        body = (form_field("tenant_id", corp_tenant) + form_field("product", "corporate")
                + part + pdf.read_bytes() + f"\r\n--{boundary}--\r\n".encode())
        st, resp = http("POST", "http://127.0.0.1:8209/ingest", body=body, headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        }, timeout=300, raw=False)
        chunks = (resp or {}).get("chunks") or []
        tables = (resp or {}).get("tables") or []
        record("doc parsing (PDF→chunks via ingest sidecar)",
               "PASS" if st == 200 and chunks else "FAIL",
               f"status={st} chunks={len(chunks)} tables={len(tables)}")
        # index into gbrain under the corp ns
        if chunks:
            idx_chunks = [{"index": i,
                           "content": c.get("text") or c.get("content") or "",
                           "char_start": c.get("char_start", 0), "char_end": c.get("char_end", 0),
                           "page_start": c.get("page_start", 1), "page_end": c.get("page_end", 1)}
                          for i, c in enumerate(chunks[:40]) if (c.get("text") or c.get("content"))]
            st, resp = http("POST", "http://127.0.0.1:8210/index", {
                "tenant_id": corp_tenant, "product": "corporate",
                "document_id": doc_id, "title": "MHLW 広告規制索引C",
                "chunks": idx_chunks}, timeout=300)
            record("brain index (ingest→GBrain)",
                   "PASS" if st == 200 else "FAIL", f"{st} {json.dumps(resp)[:120]}")
    else:
        record("doc parsing (PDF→chunks via ingest sidecar)", "SKIP", f"fixture missing: {pdf}")

    # ── 6. grounded RAG turn with citations + verification ─────────────────
    cid_rag = ensure_chat(be, corp, "corporate", "cap RAG")
    evs = sse_turn(be, corp, "corporate", cid_rag,
                   "ナレッジに基づいて、広告規制に関する索引文書の内容を要約してください。出典を [n] 形式で引用してください。")
    types = set(ev_types(evs))
    msg = final_message(evs)
    has_src = "agent_sources" in types
    has_ver = "citation_verification" in types
    has_ref = bool(re.search(r"\[\d+\]", msg))
    record("RAG grounding (agent_sources)", "PASS" if has_src else "FAIL", f"types={types}")
    record("citation ladder ([n] + verification frames)",
           "PASS" if (has_ref and has_ver) else ("PARTIAL" if (has_src or has_ref) else "FAIL"),
           f"refs={has_ref} verification={has_ver} msg={msg[:80]}")

    # ── 7. report generation ────────────────────────────────────────────────
    cid_rep = ensure_chat(be, corp, "corporate", "cap report")
    evs = sse_turn(be, corp, "corporate", cid_rep,
                   "Generate a structured report in Japanese (見出し + 箇条書き) summarizing what you "
                   "know about Japanese advertising regulation guidance. Keep it under 400 words.")
    msg = final_message(evs)
    record("report generation (structured long-form)",
           "PASS" if len(msg) > 200 and ("#" in msg or "・" in msg or "-" in msg or "●" in msg) else
           ("PARTIAL" if len(msg) > 100 else "FAIL"), f"{len(msg)}ch")

    # ── 8. session memory ───────────────────────────────────────────────────
    cid_mem = ensure_chat(be, corp, "corporate", "cap memory")
    sse_turn(be, corp, "corporate", cid_mem,
             "Remember this: my favorite project codename is TSUBAME-9. Just acknowledge briefly.")
    evs = sse_turn(be, corp, "corporate", cid_mem, "What is my favorite project codename?")
    msg = final_message(evs)
    record("session memory (recall within chat)",
           "PASS" if "TSUBAME-9" in msg or "tsubame" in msg.lower() else "FAIL", msg[:100])

    # ── 9. vision (genius + mmproj, loopback) ───────────────────────────────
    if not args.skip_vision:
        png_b64 = None
        rast = REPO / "projects/shinrai/ingest"
        if pdf.is_file() and (rast / ".venv").exists():
            code = ("import pypdfium2,base64,io;d=pypdfium2.PdfDocument(r'%s');p=d[0].render(scale=1.5)"
                    ".to_pil();b=io.BytesIO();p.save(b,format='PNG');print(base64.b64encode(b.getvalue()).decode())"
                    % str(pdf))
            r = subprocess.run(["uv", "run", "python", "-c", code], cwd=rast,
                               capture_output=True, text=True, timeout=180)
            png_b64 = r.stdout.strip() if r.returncode == 0 else None
        if png_b64:
            st, resp = http("POST", "http://127.0.0.1:8003/v1/chat/completions", {
                "model": "shinrai-genius",
                "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{png_b64}"}},
                    {"type": "text", "text": "この画像は何の文書ですか？一文で。"}]}],
                "max_tokens": 4096, "reasoning_effort": "none"}, timeout=300)
            content = ((resp.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            record("vision (genius+mmproj reads document image)",
                   "PASS" if st == 200 and re.search(r"[぀-ヿ㐀-䶿一-鿿]", content) else "FAIL",
                   content[:120])
        else:
            record("vision (genius+mmproj)", "SKIP", "could not rasterize fixture page")

    # ── 10. EDUCATION: grade an UPLOADED answer sheet ──────────────────────
    # The old probe graded an answer typed INTO THE CHAT, which is the one path
    # that always worked — the agent had no way to read a document at all until
    # E0. This uploads a real submission and checks the agent grounded its grade
    # in THAT file: the evidence verdict Core computes (gradeEvidence.ts) is
    # written from the stored document, so items>0 with state!="unreadable"
    # means the quotes it awarded points for actually occur in the work.
    #
    # Plain text on purpose: this probe asks "can the agent read an uploaded
    # submission", not "can the genius read handwriting". The latter needs real
    # photographed sheets and is a separate gate (Factory K-012: a corpus of
    # printed-text renders proves nothing about handwriting).
    SHEET = (
        """
期末テスト 解答用紙  氏名: 山田太郎
設問1: 光合成とは何か。
解答: 植物が光エネルギーを使って二酸化炭素と水から糖をつくる反応です。
設問2: 2x + 1 = 7 のとき x は。
解答: x = 3
設問3: 鎌倉幕府が成立した年は。
解答: 1600年
"""
    )
    # 設問3 is deliberately WRONG (1600 is Sekigahara, not 1192/1185): a sheet
    # where everything is correct proves far less — the agent must mark a real
    # error, and its evidence quote for that deduction must still be the
    # student's own words.

    sheet_name = f"cap-answersheet-{uuid.uuid4().hex[:8]}.txt"
    st, up = http(
        "POST",
        f"{be}/agent/ingest?filename={sheet_name}&kind=submission",
        body=SHEET.encode("utf-8"),
        headers={**auth_headers(edu, "education"), "Content-Type": "application/octet-stream"},
        timeout=300,
    )
    file_id = ((up or {}).get("file") or {}).get("file_id")
    record("education submission upload (ingest→GBrain, edu ns)",
           "PASS" if st in (200, 201) and file_id else "FAIL",
           f"status={st} file_id={file_id} chunks={(up or {}).get('chunks_indexed')}")

    if file_id:
        # dock-grading* selects the GRADING persona (personaKeyForChat), the one
        # carrying the read-before-you-grade doctrine and the read tools.
        cid_gr = ensure_chat(be, edu, "education", "cap grading")
        gr_chat = f"dock-grading-{uuid.uuid4().hex[:8]}"
        http("POST", f"{be}/agent/chats", {"chat_id": gr_chat, "title": "cap grading"},
             headers=auth_headers(edu, "education"))
        evs = sse_turn(
            be, edu, "education", gr_chat,
            f"Grade the submission with file_id {file_id}. Read it first with your "
            f"tools, mark each question, quote the student's own words as evidence "
            f"for every award, then commit the grade with grading_commit.",
        )
        ds = drafts_in(evs)
        msg = final_message(evs)
        graded = [d for d in ds if "grading" in (d.get("action_kind") or "")]
        record("education grading of an UPLOADED sheet (read → evidence → mint)",
               "PASS" if graded else ("PARTIAL" if re.search(r"\b\d{1,2}\s*/\s*\d|[0-9]点", msg) else "FAIL"),
               f"drafts={[d.get('action_kind') for d in ds]} msg={msg[:80]}")

        # THE ONE THAT MATTERS: did Core verify the quotes against the real file?
        # gradeEvidence runs fire-and-forget, so give it a moment to land.
        if graded:
            time.sleep(6)
            st, lst = http("GET", f"{be}/agent/approvals?status=pending",
                           headers=auth_headers(edu, "education"))
            row = next((a for a in ((lst or {}).get("approvals") or [])
                        if a.get("draft_id") == graded[0].get("draft_id")), None)
            ev = {}
            try:
                ev = (json.loads(row.get("meta") or "{}") or {}).get("evidence") or {}
            except Exception:
                ev = {}
            state, items, verified = ev.get("state"), ev.get("items"), ev.get("verified")
            if state == "unreadable":
                verdict = "FAIL"   # the agent graded a document Core could not read
            elif items and verified:
                verdict = "PASS"
            elif items:
                verdict = "PARTIAL"  # a sheet, but no quote survived verification
            else:
                verdict = "FAIL"
            record("education grade evidence verified against the stored file",
                   verdict, f"state={state} items={items} verified={verified}")

        for d in ds:
            http("POST", f"{be}/agent/reject", {"draft_id": d["draft_id"]},
                 headers=auth_headers(edu, "education"))
    # ── 11. EDUCATION: exam authoring ──────────────────────────────────────
    cid_ex = ensure_chat(be, edu, "education", "cap exams")
    evs = sse_turn(be, edu, "education", cid_ex,
                   "Author 3 short exam questions on basic Japanese privacy-law concepts, then publish "
                   "them as exam exam-cap-001 titled 'Privacy Basics' using your exam tool.")
    ds = drafts_in(evs)
    msg = final_message(evs)
    record("education exam authoring (questions + exam_publish mint)",
           "PASS" if ds and any("exam" in (d.get("action_kind") or "") for d in ds) else
           ("PARTIAL" if msg.count("?") + msg.count("？") >= 2 else "FAIL"),
           f"drafts={[d.get('action_kind') for d in ds]} q-marks={msg.count('?') + msg.count('？')}")
    for d in ds:
        http("POST", f"{be}/agent/reject", {"draft_id": d["draft_id"]}, headers=auth_headers(edu, "education"))

    # ── 12. separation spot-checks ─────────────────────────────────────────
    # marker-based: the corp token must never see the EDU TENANT's chats —
    # its own (corp-tenant, education) ns legitimately exists via the product
    # switcher, so emptiness is NOT the right assertion.
    marker = f"sep-marker-{uuid.uuid4().hex[:8]}"
    http("POST", f"{be}/agent/chats", {"chat_id": marker, "title": "edu marker"},
         headers=auth_headers(edu, "education"))
    st, body = http("GET", f"{be}/agent/chats", headers=auth_headers(corp, "education"))
    cross = [c for c in ((body or {}).get("chats") or []) if c.get("chat_id") == marker]
    record("separation: corp token × edu header sees NO foreign-tenant data",
           "PASS" if st in (401, 403) or (st == 200 and not cross) else "FAIL",
           f"{st} foreign_marker_visible={bool(cross)} (JWT product claim = GA-auth hardening)")
    st, body = http("GET", f"{be}/agent/chats/{cid}", headers=auth_headers(edu, "education"))
    record("separation: corp chat invisible to edu ns",
           "PASS" if st == 404 else "FAIL", f"{st}")

    return finish()


def finish():
    print("\n===== CAPABILITY MATRIX =====")
    counts = {"PASS": 0, "PARTIAL": 0, "FAIL": 0, "SKIP": 0}
    for name, verdict, _ in RESULTS:
        counts[verdict] = counts.get(verdict, 0) + 1
        print(f"  {verdict:7s} {name}")
    print(f"===== {counts} =====")
    return 1 if counts.get("FAIL") else 0


if __name__ == "__main__":
    sys.exit(main())
