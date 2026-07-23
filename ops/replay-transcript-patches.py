#!/usr/bin/env python3
"""Replay Write/StrReplace patches from agent transcript onto workspace files."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"D:\Ansh Gupta\downloads\SHINRAI")
TRANSCRIPT = Path(
    r"C:\Users\Ansh Gupta\.cursor\projects\d-Ansh-Gupta-downloads-SHINRAI\agent-transcripts"
    r"\2ad42f01-2dac-4cd5-a82e-c5cead5d076f\2ad42f01-2dac-4cd5-a82e-c5cead5d076f.jsonl"
)

# logical key -> relative path from repo root
TARGETS: dict[str, Path] = {
    "files/page.tsx": ROOT / "projects/shinrai/frontend/src/app/(shell)/[product]/files/page.tsx",
    "CorporateFilesKB.tsx": ROOT / "projects/shinrai/frontend/src/components/files/CorporateFilesKB.tsx",
    "globals.css": ROOT / "projects/shinrai/frontend/src/app/globals.css",
    "email/page.tsx": ROOT / "projects/shinrai/frontend/src/app/(shell)/[product]/email/page.tsx",
    "calendar/page.tsx": ROOT / "projects/shinrai/frontend/src/app/(shell)/[product]/calendar/page.tsx",
    "coreClient.ts": ROOT / "projects/shinrai/frontend/src/lib/coreClient.ts",
    "i18n.ts": ROOT / "projects/shinrai/frontend/src/lib/i18n.ts",
    "mailProviders.ts": ROOT / "projects/shinrai/frontend/src/lib/mailProviders.ts",
    "MailProviderConnectCard.tsx": ROOT / "projects/shinrai/frontend/src/components/mail/MailProviderConnectCard.tsx",
    "GoogleConnectPanel.tsx": ROOT / "projects/shinrai/frontend/src/components/google/GoogleConnectPanel.tsx",
    "productState.ts": ROOT / "projects/shinrai/frontend/src/lib/productState.ts",
    "env.ts": ROOT / "projects/shinrai/frontend/src/lib/env.ts",
    "BE/calendar.ts": ROOT / "projects/shinrai/BE/src/routes/calendar.ts",
    "BE/oauth.ts": ROOT / "projects/shinrai/BE/src/routes/oauth.ts",
    "BE/calendarEventApi.ts": ROOT / "projects/shinrai/BE/src/lib/calendarEventApi.ts",
    "BE/google/oauth.ts": ROOT / "projects/shinrai/BE/src/lib/google/oauth.ts",
    "BE/google/config.ts": ROOT / "projects/shinrai/BE/src/lib/google/config.ts",
    "BE/server.ts": ROOT / "projects/shinrai/BE/src/server.ts",
}


def key_for(path: str) -> str | None:
    p = path.replace("\\", "/")
    if "files/page.tsx" in p:
        return "files/page.tsx"
    if "CorporateFilesKB.tsx" in p:
        return "CorporateFilesKB.tsx"
    if p.endswith("/globals.css") or p.endswith("app/globals.css"):
        return "globals.css"
    if "email/page.tsx" in p:
        return "email/page.tsx"
    if "calendar/page.tsx" in p:
        return "calendar/page.tsx"
    if p.endswith("/coreClient.ts"):
        return "coreClient.ts"
    if p.endswith("/i18n.ts"):
        return "i18n.ts"
    if p.endswith("/mailProviders.ts"):
        return "mailProviders.ts"
    if "MailProviderConnectCard.tsx" in p:
        return "MailProviderConnectCard.tsx"
    if "GoogleConnectPanel.tsx" in p:
        return "GoogleConnectPanel.tsx"
    if p.endswith("/productState.ts"):
        return "productState.ts"
    if p.endswith("/env.ts") and "frontend" in p:
        return "env.ts"
    if p.endswith("/routes/calendar.ts"):
        return "BE/calendar.ts"
    if p.endswith("/routes/oauth.ts"):
        return "BE/oauth.ts"
    if p.endswith("/calendarEventApi.ts"):
        return "BE/calendarEventApi.ts"
    if p.endswith("/lib/google/oauth.ts"):
        return "BE/google/oauth.ts"
    if p.endswith("/lib/google/config.ts"):
        return "BE/google/config.ts"
    if p.endswith("/server.ts") and "BE" in p:
        return "BE/server.ts"
    return None


def main() -> int:
    line_ranges = [(45, 120), (360, 480)]
    if len(sys.argv) > 1:
        line_ranges = [(int(a), int(b)) for a, b in (r.split("-") for r in sys.argv[1:])]

    state: dict[str, str | None] = {}
    for k, fp in TARGETS.items():
        state[k] = fp.read_text(encoding="utf-8") if fp.exists() else None

    applied: dict[str, int] = {k: 0 for k in TARGETS}
    skipped: list[tuple[int, str, str]] = []

    for i, line in enumerate(open(TRANSCRIPT, encoding="utf-8"), 1):
        if not any(lo <= i <= hi for lo, hi in line_ranges):
            continue
        obj = json.loads(line)
        for part in obj.get("message", {}).get("content", []):
            if part.get("type") != "tool_use":
                continue
            name = part.get("name")
            inp = part.get("input", {})
            k = key_for(str(inp.get("path", "")))
            if not k:
                continue
            if name == "Write" and "contents" in inp:
                state[k] = inp["contents"]
                applied[k] += 1
                print(f"L{i} Write {k} ({len(state[k])} chars)")
            elif name == "StrReplace" and state[k] is not None:
                old = inp.get("old_string", "")
                new = inp.get("new_string", "")
                if old in state[k]:
                    state[k] = state[k].replace(old, new, 1)
                    applied[k] += 1
                else:
                    skipped.append((i, k, old[:60]))

    out_dir = ROOT / ".tmp-restore"
    out_dir.mkdir(exist_ok=True)
    for k, content in state.items():
        if content is None:
            continue
        target = TARGETS[k]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        (out_dir / k.replace("/", "__")).write_text(content, encoding="utf-8")
        print(f"WROTE {target} patches={applied[k]} len={len(content)}")

    print(f"skipped={len(skipped)}")
    for s in skipped[:20]:
        print(f"  skip L{s[0]} {s[1]} {s[2]!r}...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
