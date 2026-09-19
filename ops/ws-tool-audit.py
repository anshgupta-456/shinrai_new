#!/usr/bin/env python3
"""ws-tool-audit.py — inventory + mint/read probe for every SHINRAI agent tool.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Run on Mac (registry only) or on the WS (registry + live runtime turns):
  python3 ops/ws-tool-audit.py [--live] [--be URL] [--fe URL]

--live runs short assistant turns that must produce tool_call_start for each
category (read + mint). Mint drafts are rejected after verification.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from lib.operator_auth import OperatorAuthError, load_operator_sessions

# The verdict glyphs below (✓ ✗ ○ ~) are UTF-8, and a Windows dev box defaults
# stdout to cp1252 — the script died on its first SKIP line before printing any
# result at all. The WS is Linux/UTF-8 and is unaffected either way; this only
# stops the audit being unrunnable on the box where it is edited.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent
AGENTS = REPO / "projects/shinrai/agents"
HERMES_PY = AGENTS / "hermes/.venv/bin/python"

MINT_TOOLS = frozenset({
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
})

READ_TOOLS = frozenset({
    "email_list",
    "email_search",
    "email_read",
    "calendar_list",
    "calendar_propose",
    "web_research",
})

MESH_TOOLS = frozenset({"agent_handover"})

RESULTS: list[tuple[str, str, str]] = []


def python_bin() -> Path | None:
    if HERMES_PY.is_file() and os.access(HERMES_PY, os.X_OK):
        try:
            r = subprocess.run([str(HERMES_PY), "-c", "print(1)"], capture_output=True, timeout=5)
            if r.returncode == 0:
                return HERMES_PY
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def record(name: str, verdict: str, evidence: str = "") -> None:
    RESULTS.append((name, verdict, evidence))
    tag = {"PASS": "✓", "FAIL": "✗", "SKIP": "○", "PARTIAL": "~"}.get(verdict, "?")
    line = f"  {tag} {name}"
    if evidence:
        line += f" — {evidence[:200]}"
    print(line, flush=True)


def registry_tools() -> dict[str, str]:
    """Return {tool_name: toolset} for all SHINRAI overlay tools."""
    py = python_bin()
    if py is None:
        return {}
    script = """
import json, sys
sys.path.insert(0, %r)
sys.path.insert(0, %r)
import shinrai.tools
import shinrai_read.tools
from tools.registry import registry
out = {}
for e in registry._snapshot_entries():
    ts = e.toolset or ""
    if ts.startswith("shinrai") or e.name in %r:
        out[e.name] = ts
print(json.dumps(out))
""" % (
        str(AGENTS / "hermes"),
        str(AGENTS),
        json.dumps(sorted(MINT_TOOLS | READ_TOOLS | MESH_TOOLS)),
    )
    r = subprocess.run(
        [str(py), "-c", script],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "MOAT_SECRET": "a" * 64, "SHINRAI_PRODUCT": "corporate"},
    )
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-500:])
    return json.loads(r.stdout.strip().split("\n")[-1])


def mint_probe(tool: str, tenant: str | None = None) -> tuple[bool, str]:
    """Try minting via the real Python handler (fail-closed without full args OK)."""
    # A per-run throwaway namespace, not a well-known demo tenant id from the
    # retired dev-login lane — the probe must never touch a real namespace.
    tenant = tenant or f"tool-audit-{uuid.uuid4().hex}"
    args_by_tool = {
        "email_send_reply_draft": {
            "thread_id": "t-audit",
            "to": "x@example.com",
            "subject": "Re: test",
            "body_text": "Thanks.",
        },
        "email_send_new_draft": {
            "to": "x@example.com",
            "subject": "Audit",
            "body_text": "Hello.",
        },
        "calendar_create_event": {
            "title": "Audit sync",
            "starts_at": "2026-07-02T10:00:00+09:00",
            "ends_at": "2026-07-02T10:30:00+09:00",
        },
        "calendar_update_event": {
            "event_id": "ev-audit",
            "title": "Updated",
            "starts_at": "2026-07-02T11:00:00+09:00",
            "ends_at": "2026-07-02T11:30:00+09:00",
            "notes": "Audit update",
        },
        "task_create": {"title": "Audit task", "due_at": "2026-07-03T09:00:00+09:00"},
        "task_update": {"task_id": "task-audit", "title": "Updated task", "notes": "Audit note"},
        "meeting_minutes_writeback": {
            "meeting_id": "mtg-audit",
            "minutes_md": "## Summary\nAudit minutes.",
        },
        "vault_put": {
            "path": "audit/doc.txt",
            "content_md": "audit payload",
            "reason": "tool audit",
        },
        "grading_commit": {
            "submission_id": "sub-audit",
            "score": "7",
            "per_question_json": '[{"question_id": "q1", "awarded": 7, "max": 10, "evidence_quote": "audit answer text"}]',
            "rubric_notes": "Needs work.",
        },
        "exam_publish": {
            "exam_id": "exam-audit",
            "audience": "class-audit",
            "title": "Audit Exam",
            "questions_json": '[{"stem": "Audit question?", "answer": "Yes", "points": 1}]',
        },
    }
    args = args_by_tool.get(tool, {})
    script = """
import json, os, sys
sys.path.insert(0, %r)
sys.path.insert(0, %r)
import shinrai.tools
from tools.registry import registry
from gateway.session_context import set_session_vars
set_session_vars(platform="api_server", user_id=%r)
entry = registry.get_entry(%r)
if entry is None:
    print(json.dumps({"ok": False, "err": "not registered"}))
    sys.exit(0)
try:
    raw = entry.handler(json.loads(%r))
    if isinstance(raw, str):
        parsed = json.loads(raw)
    elif isinstance(raw, dict):
        parsed = raw
    else:
        parsed = {"raw": str(raw)}
    ok = bool(parsed.get("draft_id") or parsed.get("__shinrai_approval_draft__"))
    print(json.dumps({"ok": ok, "parsed": {k: parsed.get(k) for k in ("draft_id", "action_kind", "error") if k in parsed}}))
except Exception as e:
    print(json.dumps({"ok": False, "err": str(e)[:200]}))
""" % (
        str(AGENTS / "hermes"),
        str(AGENTS),
        tenant,
        tool,
        json.dumps(args),
    )
    py = python_bin()
    if py is None:
        return False, "hermes venv unavailable"
    r = subprocess.run(
        [str(py), "-c", script],
        capture_output=True,
        text=True,
        timeout=30,
        env={
            **os.environ,
            "MOAT_SECRET": "a" * 64,
            "SHINRAI_PRODUCT": "corporate",
            "HERMES_HOME": "/tmp/shinrai-tool-audit-home",
        },
    )
    if r.returncode != 0:
        return False, r.stderr[-200:]
    try:
        body = json.loads(r.stdout.strip().split("\n")[-1])
    except json.JSONDecodeError:
        return False, r.stdout[-200:]
    return bool(body.get("ok")), json.dumps(body)[:160]


def http(method, url, body=None, headers=None, timeout=30):
    data = None
    h = {"User-Agent": "shinrai-tool-audit/1.0"}
    h.update(headers or {})
    if body is not None:
        data = json.dumps(body).encode()
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {"raw": e.read()[:200].decode("utf-8", "replace")}


def sse_turn(be: str, token: str, product: str, chat_id: str, message: str, timeout=300):
    url = f"{be.rstrip('/')}/agent/chats/{chat_id}/turns"
    req = urllib.request.Request(
        url,
        data=json.dumps({"message": message, "locale": "en"}).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "X-Shinrai-Product": product,
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        },
        method="POST",
    )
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
                                events.append(json.loads(line[6:]))
                            except ValueError:
                                pass
                    buf = b""
                    if events and events[-1].get("type") in ("run_finished", "run_error"):
                        return events
    except Exception as e:  # noqa: BLE001
        events.append({"type": "transport_error", "message": str(e)})
    return events


def tool_names(events: list) -> list[str]:
    names = []
    for e in events:
        if e.get("type") == "tool_call_start":
            n = e.get("name") or e.get("tool")
            if n:
                names.append(str(n))
        if e.get("type") == "tool.result" and e.get("tool"):
            names.append(str(e["tool"]))
    return names


MK_HOME = AGENTS / "runtime/mk-home.sh"
HOME_TEMPLATE = AGENTS / "runtime/home-template/config.yaml"


def _product_toolsets() -> dict[str, list[str]]:
    """Parse the per-product toolset allow-lists out of mk-home.sh.

    Parsed rather than restated: mk-home.sh is where Edu⟂Corp is actually
    enforced, and a snapshot that measured a COPY of those lists would keep
    reporting clean after the real ones changed. If the parse fails, the caller
    records a FAIL — a schema budget measured against a guess is worse than none.
    """
    text = MK_HOME.read_text(encoding="utf-8")
    out: dict[str, list[str]] = {}
    # TOOLSET_LINES=(a b c)  — the branch condition tells us which product.
    for m in re.finditer(r'(?:if|elif)\s+\[\[\s*"\$PRODUCT"\s*==\s*"(\w+)"\s*\]\]|^else$', text, re.M):
        product = m.group(1) or "education"  # the else-branch is Education
        tail = text[m.end():]
        am = re.search(r"TOOLSET_LINES=\(([^)]*)\)", tail)
        if am:
            out[product] = am.group(1).split()
    return out


def _platform_toolsets() -> list[str]:
    """The api_server platform toolsets from the home template (pre-substitution)."""
    text = HOME_TEMPLATE.read_text(encoding="utf-8")
    block = re.search(r"platform_toolsets:\s*\n\s*api_server:\s*\n((?:\s*-\s*\w+\n)+)", text)
    return re.findall(r"-\s*(\w+)", block.group(1)) if block else []


def _template_context_length() -> int:
    text = HOME_TEMPLATE.read_text(encoding="utf-8")
    m = re.search(r"^\s*context_length:\s*(\d+)", text, re.M)
    return int(m.group(1)) if m else 0


def schema_snapshot() -> None:
    """E2.3 schema-diet gate — the per-product tool-schema budget.

    ROADMAP-P9 P9·2.5 names the gate: "Schema-size snapshot per persona before/
    after tool_search". This is that snapshot, and it doubles as a GUARD: it
    fails when a SHINRAI mint or read tool is classified deferrable, i.e. when
    progressive disclosure would hide the moat's mint tools or the agent's eyes
    behind the tool_search/describe/call bridge.

    Everything is computed through the REAL registry and the REAL
    tool_search.classify_tools/should_activate — not a re-implementation — so
    the number reported is the number the model would actually get.
    """
    # Unlike the mint probes, this needs only the registry + tool_search + the
    # toolset dicts — all stdlib-only — so it runs on a dev box with the plain
    # interpreter when the hermes venv is absent. Worth the fallback: a guard
    # that only runs on the WS is a guard that runs rarely.
    py = python_bin() or Path(sys.executable)
    try:
        products = _product_toolsets()
        platform = _platform_toolsets()
        ctx = _template_context_length()
    except (OSError, AttributeError) as e:
        record("schema snapshot: config parse", "FAIL", str(e)[:160])
        return
    if not products or not platform:
        record("schema snapshot: config parse", "FAIL",
               f"products={sorted(products)} platform={platform}")
        return

    script = """
import json, sys
sys.path.insert(0, %r)
sys.path.insert(0, %r)
import shinrai.tools
import shinrai_read.tools
from tools.registry import registry
from tools import tool_search as ts
from toolsets import resolve_multiple_toolsets

products = json.loads(%r)
platform = json.loads(%r)
ctx = %d
cfg = ts.ToolSearchConfig.from_raw(None)   # the shipped default: auto @ 10%%

out = {}
for product, sets in products.items():
    names = resolve_multiple_toolsets(platform + sets)
    defs = registry.get_definitions(set(names))
    visible, deferrable = ts.classify_tools(defs)
    out[product] = {
        "tools": len(defs),
        "total_tokens": ts.estimate_tokens_from_schemas(defs),
        "visible": len(visible),
        "deferrable": sorted((d.get("function") or {}).get("name", "") for d in deferrable),
        "deferrable_tokens": ts.estimate_tokens_from_schemas(deferrable),
        "would_activate": ts.should_activate(cfg, ts.estimate_tokens_from_schemas(deferrable), ctx),
        "largest": sorted(
            ((ts.estimate_tokens_from_schemas([d]), (d.get("function") or {}).get("name", "")) for d in defs),
            reverse=True,
        )[:5],
    }
print(json.dumps(out))
""" % (
        str(AGENTS / "hermes"),
        str(AGENTS),
        json.dumps(products),
        json.dumps(platform),
        ctx,
    )
    r = subprocess.run(
        [str(py), "-c", script],
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "MOAT_SECRET": "a" * 64, "SHINRAI_PRODUCT": "corporate"},
    )
    if r.returncode != 0:
        # A missing dependency means "cannot measure here", not "the pin broke".
        # Anything else IS a failure and must stay red.
        missing_dep = "ModuleNotFoundError" in r.stderr or "ImportError" in r.stderr
        record(
            "schema snapshot",
            "SKIP" if missing_dep else "FAIL",
            r.stderr.strip().splitlines()[-1][:200] if r.stderr.strip() else "no output",
        )
        return
    try:
        snap = json.loads(r.stdout.strip().split("\n")[-1])
    except ValueError as e:
        record("schema snapshot", "FAIL", f"unparseable output: {e}")
        return

    threshold = int(ctx * 0.10)
    print(f"\n--- TOOL SCHEMA BUDGET (context_length={ctx}, tool_search auto threshold≈{threshold} tok) ---")
    for product in sorted(snap):
        s = snap[product]
        print(f"\n  {product}: {s['tools']} tools, ~{s['total_tokens']} tokens of schema "
              f"({s['total_tokens'] * 100 // max(ctx, 1)}% of declared context)")
        print(f"    largest: " + ", ".join(f"{n}={t}" for t, n in s["largest"]))
        if s["deferrable"]:
            print(f"    ⚠ DEFERRABLE: {', '.join(s['deferrable'])} (~{s['deferrable_tokens']} tok)")
        else:
            print("    deferrable: none — every SHINRAI tool is pinned (E2.3)")

        # The guard. A deferrable SHINRAI tool means tool_search is one tool-count
        # increment away from hiding the mint path behind a bridge.
        if s["deferrable"]:
            record(f"schema diet: {product} never-defer pin", "FAIL",
                   f"deferrable: {', '.join(s['deferrable'])}")
        else:
            record(f"schema diet: {product} never-defer pin", "PASS",
                   f"{s['tools']} tools, ~{s['total_tokens']} tok, 0 deferrable")
        if s["would_activate"]:
            record(f"schema diet: {product} tool_search dormant", "FAIL",
                   "tool_search WOULD activate for this home")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="Run live agent turns on BE")
    ap.add_argument("--schemas", action="store_true",
                    help="E2.3 schema-diet gate: per-product tool-schema budget + never-defer guard")
    ap.add_argument("--fe", default=os.environ.get("SHINRAI_FE", "https://shinrai.shristyverse.com"))
    ap.add_argument("--be", default=os.environ.get("SHINRAI_BE", "https://shinrai-api.shristyverse.com"))
    ap.add_argument("--operator-email")
    ap.add_argument("--operator-password-file")
    ap.add_argument("--operator-token-file")
    args = ap.parse_args()

    print("=== SHINRAI TOOL AUDIT ===\n")

    py = python_bin()

    # --schemas: the E2.3 gate on its own, for a fast focused check.
    if args.schemas:
        schema_snapshot()
        return finish()

    # 1. Registry inventory
    if py is None:
        record("registry + mint probes", "SKIP", "hermes venv unavailable on this host")
    else:
        try:
            reg = registry_tools()
            for t in sorted(MINT_TOOLS | READ_TOOLS | MESH_TOOLS):
                if t in reg:
                    record(f"registry: {t}", "PASS", f"toolset={reg[t]}")
                else:
                    record(f"registry: {t}", "FAIL", "not registered")
        except Exception as e:  # noqa: BLE001
            record("registry import", "FAIL", str(e)[:160])

        # 2. Mint handler probes (Python, no LLM)
        for tool in sorted(MINT_TOOLS):
            ok, ev = mint_probe(tool)
            record(f"mint handler: {tool}", "PASS" if ok else "FAIL", ev)

    # 2b. E2.3 schema-diet gate. Runs in the DEFAULT audit, not only behind its
    # flag: it is a guard against the moat's mint tools silently becoming
    # deferrable as the tool count grows, and a guard nobody runs is not one.
    schema_snapshot()

    # 3. Runtime health (loopback — WS only; skip quietly on Mac)
    for port, label in [(8801, "corporate"), (8802, "education")]:
        try:
            st, _ = http("GET", f"http://127.0.0.1:{port}/health", timeout=5)
            record(f"runtime {label} :{port}/health", "PASS" if st == 200 else "FAIL", f"status={st}")
        except (OSError, urllib.error.URLError) as e:
            record(f"runtime {label} :{port}/health", "SKIP", str(e)[:80])

    if not args.live:
        print("\n(registry + mint probes only; pass --live for agent turn tests)")
        return finish()

    be, fe = args.be.rstrip("/"), args.fe.rstrip("/")
    # Operator sessions only: a password file or a 0600 token file, verified
    # against Core, with the tenant binding returned by the server rather than
    # assumed. The previous helper accepted a password from the ENVIRONMENT and
    # otherwise fell back to a retired development route. (25779662^)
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
    edu = sessions["education"].token
    record("login corporate", "PASS", f"tenant={sessions['corporate'].tenant_id}")
    record("login education", "PASS", f"tenant={sessions['education'].tenant_id}")

    auth = lambda t, p: {"Authorization": f"Bearer {t}", "X-Shinrai-Product": p}

    probes = [
        ("live: email_list (read)", corp, "corporate",
         "Call email_list with limit 3 and show me the subject lines. Use the tool."),
        ("live: calendar_list (read)", corp, "corporate",
         "Call calendar_list for the next 7 days and list event titles. Use the tool."),
        ("live: email_send_new_draft (mint)", corp, "corporate",
         "Use email_send_new_draft NOW to draft email to audit@example.com subject 'Tool audit' "
         "body 'This is an audit draft.' Do not describe — call the tool."),
        ("live: calendar_create_event (mint)", corp, "corporate",
         "Use calendar_create_event NOW: title 'Tool audit meeting' tomorrow 14:00-14:30 JST. "
         "Call the tool."),
        ("live: brain RAG (pre-grounding)", corp, "corporate",
         "Search the knowledge base for any indexed documents and summarize with [1] citation."),
        ("live: grading_commit (mint, edu)", edu or corp, "education" if edu else "corporate",
         "Use grading_commit NOW for submission sub-audit-001: score 6/10, feedback 'audit'. "
         "Education grading tool only."),
        ("live: exam_publish (mint, edu)", edu or corp, "education" if edu else "corporate",
         "Use exam_publish NOW for exam exam-audit-001 titled 'Audit' with one question. "
         "Call the tool."),
    ]

    for label, token, product, prompt in probes:
        if not token:
            record(label, "SKIP", "no token")
            continue
        cid = f"tool-audit-{uuid.uuid4().hex[:10]}"
        http("POST", f"{be}/agent/chats", {"chat_id": cid, "title": label},
             headers=auth(token, product))
        evs = sse_turn(be, token, product, cid, prompt, timeout=360)
        names = tool_names(evs)
        drafts = [e for e in evs if e.get("type") == "approval_draft"]
        err = next((e for e in evs if e.get("type") == "run_error"), None)
        raw_leak = any("<|tool_call|>" in str(e.get("content", "")) for e in evs if e.get("type") == "message")
        if err:
            record(label, "FAIL", f"run_error: {err.get('message', err)[:120]} tools={names}")
        elif raw_leak:
            record(label, "FAIL", "raw <|tool_call|> leaked — tools not executed")
        elif "mint" in label and drafts:
            record(label, "PASS", f"tools={names} draft={drafts[0].get('action_kind')}")
            http("POST", f"{be}/agent/reject", {"draft_id": drafts[0]["draft_id"]}, headers=auth(token, product))
        elif "read" in label and names:
            record(label, "PASS", f"tools={names}")
        elif "RAG" in label:
            has_src = any(e.get("type") == "agent_sources" for e in evs)
            msg = next((e.get("content", "") for e in reversed(evs) if e.get("type") == "message"), "")
            record(label, "PASS" if has_src or re.search(r"\[\d+\]", msg) else "PARTIAL",
                   f"sources={has_src} tools={names} msg={msg[:80]}")
        elif names:
            record(label, "PARTIAL", f"tools={names} no draft")
        else:
            msg = next((e.get("content", "") for e in reversed(evs) if e.get("type") == "message"), "")
            record(label, "FAIL", f"no tool calls; msg={msg[:100]}")

    return finish()


def finish() -> int:
    counts = {}
    for _, v, _ in RESULTS:
        counts[v] = counts.get(v, 0) + 1
    print(f"\n=== SUMMARY {counts} ===")
    fails = counts.get("FAIL", 0)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
