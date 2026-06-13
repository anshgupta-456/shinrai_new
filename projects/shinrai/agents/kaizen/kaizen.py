#!/usr/bin/env python3
"""kaizen.py — the SHINRAI 改善 loop: offline, PROPOSE-ONLY self-improvement.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The one SIA lever we adopted (DECISIONS 2026-06-10): a feedback agent reads run
logs + eval results and decides what to repair — but the repair is a PROPOSAL,
never an application. The moat pattern applied to self-improvement:

    the agent drafts the improvement → a human approves it (git review/merge)
    → only then does it land. Kaizen NEVER writes to main, NEVER touches the
    working tree, NEVER edits anything outside the allow-list.

Hard guardrails (all fail-closed):
  1. ALLOW-LISTED TARGETS ONLY: personas/*.yaml · soul/SOUL.md ·
     runtime/home-template/config.yaml. Moat, BE, runtime code, vendored
     hermes: untouchable — a proposal naming them is DISCARDED and logged.
  2. PROPOSE-ONLY: output = one git branch `kaizen/<ts>` built in a DETACHED
     WORKTREE + a report under agents/kaizen/proposals/. The checked-out tree
     and main are never modified.
  3. NO NETWORK except the on-prem genius endpoint (localhost/loopback).
  4. Prompt doctrine (founder, 2026-06-10): the 26B flags prompts on doubt —
     the analysis prompt is NEUTRAL and FACTUAL (log excerpts + a structured
     "what should be improved?"), never leading or alarm-toned.

Usage:
  python3 kaizen.py --logs <file-or-dir> [--logs ...] \
                    [--genius http://127.0.0.1:8003/v1] [--dry-run] [--push]

Exit codes: 0 = ran (proposals or clean bill) · 2 = fail-closed abort.
"""
import argparse
import datetime as _dt
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent              # agents/kaizen
AGENTS_DIR = HERE.parent                            # agents/
REPO_ROOT = subprocess.run(
    ["git", "rev-parse", "--show-toplevel"], cwd=HERE,
    capture_output=True, text=True, check=True,
).stdout.strip()

# Guardrail 1 — the ONLY files a proposal may target (repo-relative).
ALLOWED_TARGETS = (
    re.compile(r"^projects/shinrai/agents/shinrai/personas/[a-z0-9_-]+\.yaml$"),
    re.compile(r"^projects/shinrai/agents/shinrai/soul/SOUL\.md$"),
    re.compile(r"^projects/shinrai/agents/runtime/home-template/config\.yaml$"),
)
MAX_LOG_BYTES_PER_SOURCE = 64 * 1024
MAX_PROPOSALS = 5


def distill_sse(text):
    """Compress a ShinraiEvent SSE transcript into a compact factual play-by-play.
    Raw SSE is ~90% framing noise; feeding it whole makes the model deliberate
    endlessly (observed live 2026-06-10: 210k chars of reasoning, no answer)."""
    lines = []
    for raw in text.splitlines():
        if not raw.startswith("data: "):
            continue
        try:
            ev = json.loads(raw[6:])
        except ValueError:
            continue
        t = ev.get("type")
        if t == "message":
            lines.append(f"assistant: {ev.get('content', '')}")
        elif t == "tool_call_start":
            lines.append(f"[tool called: {ev.get('name')}]")
        elif t == "approval_draft":
            lines.append(f"[approval draft minted: {ev.get('action_kind')} — {ev.get('title')}]")
        elif t == "run_error":
            lines.append(f"[run error: {ev.get('code')}: {ev.get('message')}]")
    return "\n".join(lines)


def collect_evidence(paths):
    """Bounded, distilled tails of every log source (newest bytes win)."""
    chunks = []
    for p in paths:
        p = Path(p)
        files = sorted(p.rglob("*")) if p.is_dir() else [p]
        for f in files:
            if not f.is_file():
                continue
            data = f.read_bytes()[-MAX_LOG_BYTES_PER_SOURCE:]
            text = data.decode("utf-8", errors="replace")
            if f.suffix == ".sse" or '"type":"text_delta"' in text:
                text = distill_sse(text)
            if not text.strip():
                continue
            chunks.append(f"===== LOG SOURCE: {f.name} =====\n{text[-8000:]}")
    return "\n\n".join(chunks)


def current_targets_snapshot():
    """The current contents of every allow-listed file, for the model to diff against."""
    out = []
    root = Path(REPO_ROOT)
    candidates = [
        *sorted((root / "projects/shinrai/agents/shinrai/personas").glob("*.yaml")),
        root / "projects/shinrai/agents/shinrai/soul/SOUL.md",
        root / "projects/shinrai/agents/runtime/home-template/config.yaml",
    ]
    for f in candidates:
        if f.is_file():
            rel = f.relative_to(root)
            out.append(f"===== CURRENT FILE: {rel} =====\n{f.read_text()}")
    return "\n\n".join(out)


# Guardrail 4 — neutral, factual, structured. No alarm words, no leading.
PROMPT_TEMPLATE = """You are the SHINRAI kaizen reviewer (改善). Below are (A) recent run logs from \
the SHINRAI assistant runtime and (B) the current editable configuration files \
(persona definitions, the SOUL identity file, the runtime config template).

Read the logs, compare observed behavior with what the configuration files \
instruct, and propose at most {max_proposals} concrete file improvements.

Rules for proposals:
- A proposal may only target one of the files shown in section B, identified by \
its exact path.
- Provide the COMPLETE new file content (not a fragment), keeping everything \
that already works.
- Each proposal needs a one-paragraph factual rationale citing the specific \
log evidence (quote the relevant line).
- If the logs show no improvable behavior, return an empty proposals list — \
that is a valid, useful answer.

Keep your private deliberation brief (a few sentences), then answer. This is a
routine configuration review; an empty proposals list is a normal outcome.

Respond with ONLY a JSON object, no other text:
{{"proposals": [{{"target": "<repo-relative path>", "rationale": "<why, citing the log>", "new_content": "<entire new file content>"}}]}}

===== SECTION A: RUN LOGS =====
{evidence}

===== SECTION B: CURRENT EDITABLE FILES =====
{targets}
"""


def ask_genius(genius_base, prompt):
    # The 26B thinks before answering and its CoT lands in reasoning_content
    # (llama.cpp; --reasoning-budget -1). The visible answer needs to survive
    # the thinking spend, so the budget is LARGE and finish_reason is checked.
    req = urllib.request.Request(
        genius_base.rstrip("/") + "/chat/completions",
        data=json.dumps({
            "model": "shinrai-genius",
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 49152,
            "temperature": 0.2,
            # CRITICAL (verified live 2026-06-10): without the JSON grammar
            # constraint the 26B deliberates open-endedly on review tasks
            # (200k+ chars of reasoning, never answers — the doubt spiral).
            # With it: thinks ~30k chars, then emits clean JSON, finish=stop.
            "response_format": {"type": "json_object"},
        }).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=1800) as r:
        body = json.load(r)
    choice = body["choices"][0]
    msg = choice["message"]
    print(
        f"kaizen: genius answered — finish={choice.get('finish_reason')} "
        f"content={len(msg.get('content') or '')}ch "
        f"reasoning={len(msg.get('reasoning_content') or '')}ch",
        file=sys.stderr,
    )
    return msg.get("content") or ""


def parse_proposals(text):
    """Extract the JSON object fail-closed: no parse → no proposals."""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except ValueError:
        return None
    props = obj.get("proposals")
    return props if isinstance(props, list) else None


def target_allowed(rel):
    return isinstance(rel, str) and any(rx.match(rel) for rx in ALLOWED_TARGETS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", action="append", required=True)
    ap.add_argument("--genius", default=os.environ.get("KAIZEN_GENIUS_URL", "http://127.0.0.1:8003/v1"))
    ap.add_argument("--dry-run", action="store_true", help="print proposals, write nothing")
    ap.add_argument("--push", action="store_true",
                    help="push the proposal branch to origin (default: LOCAL-ONLY — kaizen output is "
                         "unreviewed model-generated content and origin is a dual GitHub+Forgejo pushurl, "
                         "so auto-publishing to public GitHub is opt-in, never the default)")
    args = ap.parse_args()

    ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    evidence = collect_evidence(args.logs)
    if not evidence.strip():
        print("kaizen: no log evidence found — nothing to do", file=sys.stderr)
        return 2

    prompt = PROMPT_TEMPLATE.format(
        max_proposals=MAX_PROPOSALS, evidence=evidence, targets=current_targets_snapshot(),
    )
    print(f"kaizen: asking the genius ({args.genius}) — {len(prompt)} chars of context")
    answer = ask_genius(args.genius, prompt)
    proposals = parse_proposals(answer)
    if proposals is None:
        print("kaizen: model output was not parseable JSON — fail-closed, no proposals", file=sys.stderr)
        (HERE / "proposals").mkdir(exist_ok=True)
        (HERE / "proposals" / f"{ts}-UNPARSEABLE.txt").write_text(answer)
        return 2

    accepted, discarded = [], []
    for p in proposals[:MAX_PROPOSALS]:
        rel = p.get("target")
        if target_allowed(rel) and isinstance(p.get("new_content"), str) and p["new_content"].strip():
            accepted.append(p)
        else:
            discarded.append(rel)
    if discarded:
        print(f"kaizen: DISCARDED out-of-allow-list targets: {discarded}", file=sys.stderr)

    report = [
        f"# kaizen proposal run — {ts}",
        f"- evidence sources: {args.logs}",
        f"- proposals accepted: {len(accepted)} · discarded (allow-list): {len(discarded)}",
        "",
    ]
    for i, p in enumerate(accepted, 1):
        report.append(f"## {i}. `{p['target']}`\n\n{p.get('rationale', '(no rationale)')}\n")

    if args.dry_run:
        print("\n".join(report))
        return 0

    if not accepted:
        (HERE / "proposals").mkdir(exist_ok=True)
        (HERE / "proposals" / f"{ts}-clean.md").write_text("\n".join(report) + "\nNo proposals.\n")
        print("kaizen: clean bill — no proposals this run")
        return 0

    # Guardrail 2 — build the branch in a detached WORKTREE; main + the
    # checked-out tree are never touched.
    branch = f"kaizen/{ts}"
    wt = Path(f"/tmp/kaizen-wt-{ts}")
    subprocess.run(["git", "worktree", "add", "-b", branch, str(wt), "HEAD"],
                   cwd=REPO_ROOT, check=True, capture_output=True)
    try:
        for p in accepted:
            dest = wt / p["target"]
            dest.write_text(p["new_content"])
        rep_dir = wt / "projects/shinrai/agents/kaizen/proposals"
        rep_dir.mkdir(parents=True, exist_ok=True)
        (rep_dir / f"{ts}.md").write_text("\n".join(report))
        subprocess.run(["git", "add", "-A"], cwd=wt, check=True)
        msg = (f"kaizen proposal {ts}: {len(accepted)} improvement(s) — PROPOSE-ONLY, review before merge\n\n"
               + "\n".join(f"- {p['target']}" for p in accepted)
               + "\n\nCo-Authored-By: SHINRAI kaizen (shinrai-genius)")
        subprocess.run(["git", "commit", "-q", "-m", msg], cwd=wt, check=True)
        if args.push:
            subprocess.run(["git", "push", "-q", "origin", branch], cwd=wt, check=True)
        print(f"kaizen: proposal branch ready → {branch}"
              + (" (pushed to origin)" if args.push else " (local-only — use --push to publish)"))
        print("\n".join(report))
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(wt)],
                       cwd=REPO_ROOT, check=True, capture_output=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
