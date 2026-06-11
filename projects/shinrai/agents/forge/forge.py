#!/usr/bin/env python3
"""forge.py — the SHINRAI FORGE loop: the project builds itself, PROPOSE-ONLY.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Kaizen's sibling for CODE. The coder model is whatever chat LLM is live on
:8003/v1 — in practice North-Mini-Code (`ops/ws-llm-switch.sh north`), the
coding genius. FORGE takes ONE task from the PM-curated BACKLOG, has the model
write the patch, applies it in a DETACHED WORKTREE on a `forge/<ts>` branch,
runs the REAL gates inside that worktree, and feeds failures back to the model
for self-repair (bounded rounds). The moat pattern applied to self-building:

    the model drafts the change → the gates verify it → the PM/founder
    reviews + merges (git review = the approval). FORGE NEVER writes to main,
    NEVER touches the checked-out tree, NEVER edits anything deny-listed.

Hard guardrails (all fail-closed — the 2026-06-10 wipe lesson):
  1. DENY-LISTED PATHS (model may never target): the moat, the frozen event
     protocol, vendored hermes, kaizen+forge themselves (no scaffolding
     self-rewrite — the rejected SIA lever), ops/, deploy/, dotfiles.
  2. PROPOSE-ONLY: output = one branch `forge/<ts>` built in a detached
     worktree + a report under agents/forge/proposals/. Main is never modified.
  3. GATES ARE THE JUDGE: the branch is only kept if every gate the task
     declares passes inside the worktree. No green, no branch.
  4. NO NETWORK except the on-prem coder endpoint (loopback).
  5. Bounded: ≤{MAX_FILES} files, ≤{MAX_TOTAL_BYTES} bytes, ≤--max-rounds
     repair rounds, paths resolved + contained inside the repo (no traversal,
     no symlink escape).

Usage (on the WS, with north live on :8003 — see ops/ws-forge-cycle.sh):
  python3 forge.py [--backlog <path>] [--task "<inline spec>"]
                   [--coder http://127.0.0.1:8003/v1] [--max-rounds 3]
                   [--dry-run] [--no-push]

Exit codes: 0 = branch ready (or clean no-op) · 2 = fail-closed abort.
"""
import argparse
import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent              # agents/forge
REPO_ROOT = Path(subprocess.run(
    ["git", "rev-parse", "--show-toplevel"], cwd=HERE,
    capture_output=True, text=True, check=True,
).stdout.strip())

# Guardrail 1 — prefixes the model may NEVER target (repo-relative, fail-closed).
DENY_PREFIXES = (
    "projects/shinrai/moat/",
    "projects/shinrai/events/protocol.ts",     # frozen append-only union
    "projects/shinrai/agents/hermes/",          # vendored — pattern-steal, never edit
    "projects/shinrai/agents/kaizen/",          # no scaffolding self-rewrite
    "projects/shinrai/agents/forge/",           # no self-rewrite (this tool)
    "ops/", "deploy/", ".github/", ".gitignore", "salvage/", "research/",
)
MAX_FILES = 10
MAX_TOTAL_BYTES = 200 * 1024
MAX_GATE_OUTPUT = 6000          # chars of failing gate output fed back per round
MAX_CONTEXT_FILE_BYTES = 64 * 1024

# Gate commands per declared gate key, run with cwd = <worktree>/<dir>.
# BE: the worktree-runnable subset — moat-loop.smoke needs the live checkout's
# python mint env and is NOT included here (cycle-5 lesson); the FULL `npm run
# test` chain runs at PM merge time on the real checkout.
GATES = {
    "BE":      ("projects/shinrai/BE",
                [["npm", "run", "typecheck"], ["npm", "run", "test:store"],
                 ["npm", "run", "test:separation"], ["npm", "run", "test:turn"],
                 ["npm", "run", "test:brain-grounding"], ["npm", "run", "test:citation-ladder"]]),
    "FE":      ("projects/shinrai/frontend", [["npm", "run", "typecheck"]]),
    "ingest":  ("projects/shinrai/ingest",   [["uv", "run", "pytest", "-q"]]),
    "brain":   ("projects/shinrai/brain",    [["uv", "run", "pytest", "-q"]]),
}
# Heavy dirs reused from the live checkout (symlinked into the worktree).
# projects/shinrai is an npm WORKSPACES root — deps hoist to ITS node_modules
# (tsc lives there, not under BE/); both levels must be linked (cycle-4 lesson).
REUSE_DIRS = {
    "BE": ["projects/shinrai/node_modules", "projects/shinrai/BE/node_modules"],
    "FE": ["projects/shinrai/node_modules", "projects/shinrai/frontend/node_modules"],
    "ingest": ["projects/shinrai/ingest/.venv"],
    "brain": ["projects/shinrai/brain/.venv"],
}

PROMPT_TEMPLATE = """You are the SHINRAI forge coder — a precise senior engineer. You receive ONE \
bounded task and the current content of the files it concerns. Produce the \
COMPLETE new content of every file you change or create (never a fragment, \
never a diff). Change as little as possible; match the surrounding style; keep \
everything that already works. Bilingual JA+EN product — never break either.

TASK:
{task}

Rules:
- Only touch files needed for THIS task. You may create new files.
- Reproduce every part of a file you are NOT changing BYTE-FOR-BYTE: same key \
order, same fields, same formatting, same trailing newline. Removing or \
reordering anything outside the task is a defect.
- NEVER touch: the moat (projects/shinrai/moat/), events/protocol.ts, vendored \
hermes, agents/kaizen/, agents/forge/, ops/, deploy/ — proposals naming them \
are discarded.
- Respond in EXACTLY this format, with NO other commentary before or after:

SUMMARY: <one line describing the change>
=== EDIT: <repo-relative path> ===
<<<<<<< SEARCH
<exact text copied verbatim from the current file — including whitespace>
=======
<the replacement text>
>>>>>>> REPLACE
=== END EDIT ===

Rules for EDIT blocks: the SEARCH text must match the current file EXACTLY ONCE
(copy it character-for-character — include enough surrounding lines to be
unique). Use several small EDIT blocks rather than one big one. Only for
CREATING a brand-new file, use instead:
=== FILE: <repo-relative path> ===
<entire new file content>
=== END FILE ===

{feedback}
===== CURRENT FILES =====
{context}
"""

FEEDBACK_TEMPLATE = """===== PREVIOUS ATTEMPT FAILED ITS GATES =====
Your previous patch was applied and the gates below FAILED. Fix the patch.
The files shown in CURRENT FILES already include your previous changes.
{gate_output}
"""


def log(msg):
    print(f"[forge] {msg}", file=sys.stderr)


SYSTEM_PROMPT = (
    "You are the SHINRAI forge coder, a precise senior engineer. You respond "
    "in exactly the output format the task specifies — no extra commentary, "
    "no markdown fences, no reasoning text outside the format."
)


def ask_coder(base, prompt):
    """One structured synth call. North (cohere2) verified live 2026-06-11:
    json_object grammar is NOT enforced by its image and JSON-escaping whole
    file bodies makes it ramble to ctx-end — the sectioned format + system
    message is the reliable dialect. FORGE_JSON_MODE=1 re-adds the grammar for
    gemma-backed runs (the 2026-06-10 deliberation-spiral gotcha)."""
    payload = {
        "model": "forge-coder",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": int(os.environ.get("FORGE_MAX_TOKENS", "16384")),
    }
    # Sampling: do NOT override by default — the serve config carries the
    # model's recommended params (north: temp 1.0/top-p 0.95 per the HF card;
    # temp 0.2 sent it into repetition loops, verified live 2026-06-11).
    if os.environ.get("FORGE_TEMP"):
        payload["temperature"] = float(os.environ["FORGE_TEMP"])
    if os.environ.get("FORGE_JSON_MODE") == "1":
        payload["response_format"] = {"type": "json_object"}
    req = urllib.request.Request(
        base.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=1800) as r:
        body = json.load(r)
    choice = body["choices"][0]
    msg = choice["message"]
    log(f"coder answered — finish={choice.get('finish_reason')} "
        f"content={len(msg.get('content') or '')}ch "
        f"reasoning={len(msg.get('reasoning_content') or '')}ch")
    return msg.get("content") or ""


FILE_BLOCK_RE = re.compile(
    r"^=== FILE: (?P<path>\S+) ===\n(?P<content>.*?)\n=== END FILE ===",
    re.MULTILINE | re.DOTALL,
)
EDIT_BLOCK_RE = re.compile(
    r"^=== EDIT: (?P<path>\S+) ===\n<<<<<<< SEARCH\n(?P<search>.*?)\n=======\n"
    r"(?P<replace>.*?)\n>>>>>>> REPLACE\n=== END EDIT ===",
    re.MULTILINE | re.DOTALL,
)


def parse_patch(text):
    """Fail-closed: no parse → no patch. Primary dialect = EDIT (search/replace)
    blocks — north's reliable mode (whole-file rewrites collapse on multi-file
    tasks, verified cycles 7-10); FILE blocks create new files; JSON accepted
    as legacy fallback. Leaked special tokens are stripped first."""
    text = re.sub(r"<\|[A-Za-z0-9_]+\|>", "", text)
    edits = [{"path": p, "search": s, "replace": r}
             for p, s, r in EDIT_BLOCK_RE.findall(text)]
    files_raw = FILE_BLOCK_RE.findall(text)
    if edits or files_raw:
        sm = re.search(r"^SUMMARY:[ \t]*(.+)$", text, re.MULTILINE)
        dedup = {}
        for p, c in files_raw:
            dedup[p] = c
        return {
            "summary": sm.group(1).strip() if sm else "",
            "files": [{"path": p, "content": c} for p, c in dedup.items()],
            "edits": edits,
        }
    dec = json.JSONDecoder()
    for m in re.finditer(r"\{", text):
        try:
            obj, _ = dec.raw_decode(text, m.start())
        except ValueError:
            continue
        if isinstance(obj, dict):
            files = obj.get("files")
            if isinstance(files, list) and files:
                obj.setdefault("edits", [])
                return obj
    return None


def path_allowed(rel, worktree):
    """Repo-relative, normalized, inside the worktree, not deny-listed."""
    if not isinstance(rel, str) or not rel or rel.startswith(("/", "~")) or ".." in rel.split("/"):
        return False
    if any(rel == p.rstrip("/") or rel.startswith(p) for p in DENY_PREFIXES):
        return False
    resolved = (worktree / rel).resolve()
    try:
        resolved.relative_to(worktree.resolve())
    except ValueError:
        return False
    return True


def validate_patch(patch, worktree):
    files = patch.get("files", [])[:MAX_FILES]
    edits = patch.get("edits", [])[:MAX_FILES * 4]
    total = 0
    for f in files:
        rel, content = f.get("path"), f.get("content")
        if not isinstance(content, str) or not path_allowed(rel, worktree):
            return None, None, f"rejected path or content: {f.get('path')!r}"
        total += len(content.encode())
    for e in edits:
        if not isinstance(e.get("search"), str) or not isinstance(e.get("replace"), str) \
                or not e["search"].strip() or not path_allowed(e.get("path"), worktree):
            return None, None, f"rejected edit block for: {e.get('path')!r}"
        total += len(e["replace"].encode())
    if not files and not edits:
        return None, None, "patch contains no files or edits"
    if total > MAX_TOTAL_BYTES:
        return None, None, f"patch too large: {total} bytes > {MAX_TOTAL_BYTES}"
    return files, edits, None


def apply_edits(worktree, edits):
    """Apply SEARCH/REPLACE edits in order. Returns (touched_paths, error)."""
    touched = []
    for e in edits:
        f = worktree / e["path"]
        if not f.is_file():
            return touched, f"EDIT target does not exist: {e['path']} (use a FILE block to create files)"
        text = f.read_text()
        n = text.count(e["search"])
        if n == 0:
            return touched, (f"SEARCH text not found in {e['path']} — copy it from CURRENT FILES "
                             f"character-for-character. Failed SEARCH began: {e['search'][:120]!r}")
        if n > 1:
            return touched, (f"SEARCH text matches {n} places in {e['path']} — add surrounding "
                             f"lines so it is unique. SEARCH began: {e['search'][:120]!r}")
        f.write_text(text.replace(e["search"], e["replace"], 1))
        touched.append(e["path"])
    return touched, None


def parse_backlog(path):
    """First unchecked task block:  - [ ] TASK: <title>\\n  context: a, b\\n  gates: BE, FE\\n  spec: ..."""
    text = Path(path).read_text()
    m = re.search(
        r"^- \[ \] TASK: (?P<title>.+?)\n(?P<body>(?:^[ \t]+\S.*\n?)+)",
        text, re.MULTILINE,
    )
    if not m:
        return None
    body = m.group("body")
    def field(name):
        fm = re.search(rf"^[ \t]+{name}:[ \t]*(.+(?:\n[ \t]+(?!context:|gates:|spec:)\S.*)*)", body, re.MULTILINE)
        return re.sub(r"\n[ \t]+", " ", fm.group(1)).strip() if fm else ""
    return {
        "title": m.group("title").strip(),
        "context": [c.strip() for c in field("context").split(",") if c.strip()],
        "gates": [g.strip() for g in field("gates").split(",") if g.strip()],
        "spec": field("spec"),
        "raw_line": f"- [ ] TASK: {m.group('title').strip()}",
    }


def snapshot_files(worktree, rels):
    """Context entries are `path` (whole file) or `path#A-B` (1-based line
    excerpt) — north degrades hard above ~8K-char prompts (cycles 10-11), so
    the PM scopes big files down to the regions a task actually touches."""
    out = []
    for rel in rels:
        rng = None
        if "#" in rel:
            rel, _, spec = rel.partition("#")
            m = re.fullmatch(r"(\d+)-(\d+)", spec.strip())
            if m:
                rng = (int(m.group(1)), int(m.group(2)))
        f = worktree / rel
        if not f.is_file():
            out.append(f"===== FILE: {rel} ===== (does not exist yet)")
            continue
        text = f.read_bytes()[:MAX_CONTEXT_FILE_BYTES].decode("utf-8", errors="replace")
        if rng:
            lines = text.split("\n")
            a, b = max(1, rng[0]), min(len(lines), rng[1])
            excerpt = "\n".join(lines[a - 1:b])
            out.append(f"===== FILE: {rel} (EXCERPT lines {a}-{b} of {len(lines)} — "
                       f"the file continues outside this excerpt) =====\n{excerpt}")
        else:
            out.append(f"===== FILE: {rel} =====\n{text}")
    return "\n\n".join(out)


def link_reuse_dirs(worktree, gate_keys):
    for key in gate_keys:
        for rel in REUSE_DIRS.get(key, []):
            src, dst = REPO_ROOT / rel, worktree / rel
            if src.is_dir() and not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.symlink_to(src)


def run_gates(worktree, gate_keys):
    """Run every declared gate inside the worktree. Returns (ok, transcript)."""
    transcript = []
    for key in gate_keys:
        if key not in GATES:
            return False, f"unknown gate key: {key!r} (fail-closed)"
        rel, cmds = GATES[key]
        cwd = worktree / rel
        for cmd in cmds:
            log(f"gate [{key}] {' '.join(cmd)}")
            r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=1200)
            tail = (r.stdout + "\n" + r.stderr)[-MAX_GATE_OUTPUT:]
            transcript.append(f"$ ({rel}) {' '.join(cmd)} → exit {r.returncode}\n{tail}")
            if r.returncode != 0:
                return False, "\n\n".join(transcript)
    return True, "\n\n".join(transcript)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backlog", default=str(HERE / "BACKLOG.md"))
    ap.add_argument("--task", help="inline task spec (overrides backlog)")
    ap.add_argument("--gates", default="", help="comma gate keys for --task mode")
    ap.add_argument("--context", default="", help="comma context paths for --task mode")
    ap.add_argument("--coder", default=os.environ.get("FORGE_CODER_URL", "http://127.0.0.1:8003/v1"))
    ap.add_argument("--max-rounds", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true", help="ask + validate only; write nothing")
    ap.add_argument("--no-push", action="store_true")
    args = ap.parse_args()

    if args.task:
        task = {"title": args.task[:80], "spec": args.task,
                "context": [c for c in args.context.split(",") if c.strip()],
                "gates": [g for g in args.gates.split(",") if g.strip()],
                "raw_line": None}
    else:
        task = parse_backlog(args.backlog)
        if task is None:
            log("backlog has no unchecked TASK — clean no-op")
            return 0
    if not task["gates"]:
        log("task declares NO gates — fail-closed (every forge task must name its judge)")
        return 2

    ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    branch = f"forge/{ts}"
    wt = Path(f"/tmp/forge-wt-{ts}")
    log(f"task: {task['title']} · gates: {task['gates']} · branch: {branch}")

    subprocess.run(["git", "worktree", "add", "-b", branch, str(wt), "HEAD"],
                   cwd=REPO_ROOT, check=True, capture_output=True)
    ok = False
    try:
        link_reuse_dirs(wt, task["gates"])
        feedback = ""
        rounds_used = 0
        applied_summary = ""
        for rnd in range(1, args.max_rounds + 1):
            rounds_used = rnd
            prompt = PROMPT_TEMPLATE.format(
                task=f"{task['title']}\n\n{task['spec']}",
                feedback=feedback,
                context=snapshot_files(wt, task["context"]),
            )
            log(f"round {rnd}/{args.max_rounds}: asking the coder ({args.coder}) — {len(prompt)} chars")
            answer = ask_coder(args.coder, prompt)
            run_dir = HERE / "proposals" / ts
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / f"r{rnd}-answer.txt").write_text(answer)
            patch = parse_patch(answer)
            if patch is None:
                log(f"coder output not parseable (round {rnd}) — burning a repair round")
                (HERE / "proposals").mkdir(exist_ok=True)
                (HERE / "proposals" / f"{ts}-UNPARSEABLE-r{rnd}.txt").write_text(answer)
                feedback = ("===== PREVIOUS ATTEMPT REJECTED =====\n"
                            "Your previous reply did not follow the required output format. "
                            "Respond with ONLY: a SUMMARY line, then EDIT blocks "
                            "(=== EDIT: <path> === <<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE "
                            "=== END EDIT ===) for changes, or FILE blocks only for new files. "
                            "No other text.\n")
                ok = False
                continue
            files, edits, err = validate_patch(patch, wt)
            if err:
                log(f"patch validation failed: {err} (round {rnd}) — burning a repair round")
                feedback = ("===== PREVIOUS ATTEMPT REJECTED =====\n"
                            f"Your previous patch was rejected before any gate ran: {err}. "
                            "Only repo-relative paths outside the deny-list, within size caps.\n")
                ok = False
                continue
            if args.dry_run:
                log(f"DRY-RUN: files={[f['path'] for f in files]} edits={[e['path'] for e in edits]}")
                print(json.dumps({"summary": patch.get("summary"),
                                  "files": [f["path"] for f in files],
                                  "edits": [e["path"] for e in edits]}, indent=2))
                return 0
            for f in files:
                dest = wt / f["path"]
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(f["content"])
            touched, edit_err = apply_edits(wt, edits)
            if edit_err:
                log(f"edit application failed (round {rnd}): {edit_err[:120]}")
                # roll the worktree back to a clean state before the next attempt
                subprocess.run(["git", "checkout", "--", "."], cwd=wt, check=False, capture_output=True)
                feedback = ("===== PREVIOUS ATTEMPT REJECTED =====\n" + edit_err + "\n")
                ok = False
                continue
            applied_summary = patch.get("summary", "")
            all_paths = [f["path"] for f in files] + touched
            log(f"applied {len(all_paths)} change(s): {all_paths}")
            ok, gate_out = run_gates(wt, task["gates"])
            (run_dir / f"r{rnd}-gates.txt").write_text(gate_out)
            if ok:
                break
            log(f"gates RED (round {rnd}) — feeding failure back")
            feedback = FEEDBACK_TEMPLATE.format(gate_output=gate_out)
            # context files now include the applied (failing) patch — re-snapshot
            task["context"] = sorted(set(task["context"]) | set(all_paths))

        if not ok:
            log(f"gates still RED after {args.max_rounds} round(s) — NO branch kept (guardrail 3)")
            return 2

        # tick the backlog box in the BRANCH copy (scripted, not model content)
        if task["raw_line"]:
            bl = wt / Path(args.backlog).resolve().relative_to(REPO_ROOT)
            if bl.is_file():
                bl.write_text(bl.read_text().replace(task["raw_line"], task["raw_line"].replace("- [ ]", "- [x]"), 1))
        rep_dir = wt / "projects/shinrai/agents/forge/proposals"
        rep_dir.mkdir(parents=True, exist_ok=True)
        report = (f"# forge proposal {ts}\n\n- task: {task['title']}\n- summary: {applied_summary}\n"
                  f"- gates: {task['gates']} → ALL GREEN (rounds used: {rounds_used})\n"
                  f"- PROPOSE-ONLY: review + merge = the approval.\n")
        (rep_dir / f"{ts}.md").write_text(report)
        subprocess.run(["git", "add", "-A"], cwd=wt, check=True)
        # the reuse symlinks must never enter git
        reuse_paths = [p for k in task["gates"] for p in REUSE_DIRS.get(k, [])]
        if reuse_paths:
            subprocess.run(["git", "reset", "-q", "--", *reuse_paths],
                           cwd=wt, check=False, capture_output=True)
        msg = (f"forge proposal {ts}: {task['title']} — PROPOSE-ONLY, gates green, review before merge\n\n"
               f"{applied_summary}\n\nCo-Authored-By: SHINRAI forge (north-mini-code)")
        subprocess.run(["git", "commit", "-q", "-m", msg], cwd=wt, check=True)
        if not args.no_push:
            subprocess.run(["git", "push", "-q", "origin", branch], cwd=wt, check=True)
        log(f"proposal branch ready → {branch}" + ("" if args.no_push else " (pushed)"))
        print(report)
        return 0
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(wt)],
                       cwd=REPO_ROOT, check=False, capture_output=True)


if __name__ == "__main__":
    sys.exit(main())
