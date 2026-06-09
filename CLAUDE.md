# CLAUDE.md — shristyverse workspace root

> 🧠 **Read `AGENTS.md` first, every session** — §0 RESUME (the 2026-06-10 wipe + salvage + rebuild state),
> invariants, gotchas, decisions. Then `ROADMAP.md` (the from-zero rebuild, P0–P8) and
> `docs/ARCHITECTURE.md` (Mac↔WS contract + drive doctrine + blast-radius rules).

@AGENTS.md

## Zones
```
ROADMAP.md            the rebuild plan (P0 salvage → P8 hardening)
docs/ARCHITECTURE.md  machines, drives, Forgejo remote, backups, agent blast-radius rules
salvage/              recovered artifacts (Codex 28-file harvest tar, fixtures)
projects/             company projects — shinrai/ (corporate + education products) + future siblings
products/             legacy slot: shinrai-frozen-oracle lands here read-only (P3)
research/             OSS pattern references (hermes-agent, odysseus — re-cloned, never shipped)
ops/                  campus scripts (backup/doctor/bootstrap — restored from the WS)
```

## Non-negotiables (full list: AGENTS.md §2)
- HMAC moat byte-parity · Edu⟂Corp separation · on-prem only · fail-closed · brand engraving
- **Survivability**: commit+push to Forgejo at every green step; restic snapshot before destructive ops;
  archives move to `/mnt/e/archive/`, never delete; verify-state before asserting.

## Session start
1. `AGENTS.md` §0 → 2. `~/.claude/projects/<this-cwd>/memory/MEMORY.md` → 3. pick the next ROADMAP item → execute → chrome-verify → commit+push.
