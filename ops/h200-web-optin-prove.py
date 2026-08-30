#!/usr/bin/env python3
"""h200-web-optin-prove.py — prove the globe is the only thing that reaches the web.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Run ON the H200 (the Hermes gateways are loopback-only there):

    python3 ops/h200-web-optin-prove.py                 # education (:8802)
    python3 ops/h200-web-optin-prove.py --product corporate

Two runs of the SAME question, differing only in the ``web_enabled`` flag that
Core rides on POST /v1/runs — the exact byte the composer globe controls:

  · web_enabled=false → NO web tool may fire. The instruction gate says so, and
    the runtime overlay (agents/shinrai/runtime_hooks.py) refuses fail-closed
    even if the model is talked into calling one anyway.
  · web_enabled=true  → a web tool MUST fire and the answer must carry live
    content, which is only possible when SEARXNG_URL points at a live backend.

The second half is what makes this worth running: for weeks the gate said
"WEB ACCESS: ENABLED" while no SearXNG existed, so an enabled turn answered from
stale parametric memory and looked identical to a working one.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
import urllib.error
import urllib.request

PORTS = {"corporate": 8801, "education": 8802, "factory": 8805}
WEB_TOOL = ("web_research", "web_search", "web_extract", "deep_research")
# Deliberately un-answerable from a frozen model: a version number that moves.
QUESTION = (
    "What is the newest stable Kubernetes release version available today? "
    "Reply with just the version number and its source."
)


def post_run(base: str, key: str, product: str, web: bool, nonce: str) -> str:
    body = json.dumps(
        {
            "input": QUESTION,
            # A FRESH session every invocation. Reusing a fixed id let Hermes
            # hydrate the previous run's answer from SessionDB, so the second
            # half of the proof answered from history without calling any tool —
            # which reads exactly like "web is broken".
            "session_id": f"web-optin-prove-{product}-{'on' if web else 'off'}-{nonce}",
            "user_id": "web-optin-prove",
            "web_enabled": web,
        }
    ).encode()
    req = urllib.request.Request(
        f"{base}/v1/runs",
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["run_id"]


def drain(base: str, key: str, run_id: str, timeout: int) -> tuple[list[tuple[str, bool]], str]:
    """Return ([(tool name, succeeded)], final answer text).

    Completion, not invocation, is the honest signal. With the globe OFF the
    model may still *try* a web tool — the persona instruction is probabilistic
    by nature — and the ironclad ContextVar gate refuses it. Counting starts
    would score that correct refusal as a leak; counting successes measures
    whether anything actually reached the network.
    """
    req = urllib.request.Request(
        f"{base}/v1/runs/{run_id}/events",
        headers={"Authorization": f"Bearer {key}", "Accept": "text/event-stream"},
    )
    tools: list[tuple[str, bool]] = []
    answer: list[str] = []
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            try:
                ev = json.loads(line[5:].strip())
            except Exception:
                continue
            kind = ev.get("type") or ev.get("event")
            if kind == "tool.completed":
                tools.append((str(ev.get("tool", "?")), not ev.get("error")))
            elif kind in ("message.delta", "response.output_text.delta"):
                d = ev.get("delta") or ev.get("text") or ""
                if isinstance(d, str):
                    answer.append(d)
            elif kind in ("message.completed", "response.completed"):
                txt = ev.get("content") or ev.get("text")
                if isinstance(txt, str) and txt:
                    answer = [txt]
            elif kind in ("run.completed", "run.failed", "done"):
                break
    return tools, "".join(answer)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--product", default="education", choices=sorted(PORTS))
    ap.add_argument("--timeout", type=int, default=420)
    args = ap.parse_args()

    port = PORTS[args.product]
    base = f"http://127.0.0.1:{port}"
    key_file = os.path.expanduser(f"~/.shinrai/runtime-key-{args.product}.txt")
    try:
        key = open(key_file).read().strip()
    except OSError as exc:
        print(f"ERROR: cannot read {key_file}: {exc}", file=sys.stderr)
        return 2

    nonce = uuid.uuid4().hex[:8]
    failures = []
    for web in (False, True):
        label = "ON " if web else "OFF"
        try:
            run_id = post_run(base, key, args.product, web, nonce)
            tools, answer = drain(base, key, run_id, args.timeout)
        except urllib.error.URLError as exc:
            print(f"[globe {label}] ERROR reaching :{port}: {exc}", file=sys.stderr)
            return 2
        tried = [n for n, _ in tools if any(w in n for w in WEB_TOOL)]
        reached = [n for n, ok in tools if ok and any(w in n for w in WEB_TOOL)]
        print(f"[globe {label}] tools={[n for n, _ in tools] or '[]'}")
        print(f"[globe {label}] web attempted={tried or '[]'}  web SUCCEEDED={reached or '[]'}")
        print(f"[globe {label}] answer: {answer.strip()[:300] or '(empty)'}")
        if web and not reached:
            failures.append(
                "globe ON did not reach the web — no web tool COMPLETED. "
                "Check SEARXNG_URL in the runtime home and that :8230 is up."
            )
        if not web and reached:
            failures.append(f"globe OFF still reached the web via {reached} — the gate leaked")
        print()

    if failures:
        for f in failures:
            print(f"FAIL: {f}", file=sys.stderr)
        return 1
    print("PASS: web access follows the globe and nothing else")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
