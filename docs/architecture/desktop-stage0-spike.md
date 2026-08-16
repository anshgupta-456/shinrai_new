---
title: Desktop Stage 0 — platform spike
description: >-
  Falsifier spike before Desktop Stages 1–12: SQLCipher+WAL+mmap, Sudachi parity,
  utilityProcess/MessagePort throughput, and OS keychain on win/mac/linux.
date: 2026-08-03
last_updated: 2026-08-03
---

# Desktop Stage 0 — platform spike

!!! abstract "Purpose"
    Same role as the [Spark P0 spike](spark-p0-spike.md): measure load-bearing
    assumptions **before** building Stages 1–12. Per
    [desktop-runtime §29](desktop-runtime.md#29-build-sequence).

    **Venue = the user's laptop/desktop (win32 / darwin / desktop linux).**  
    **Not** the Spark/H200 GPU server. H200 is the compute plane; Stage 0 proves
    Electron + SQLCipher + keychain + Sudachi on the **local client**.

    **Duration:** ~1 week. **Output:** filled results table + go/no-go on encryption
    and process model. Code: `projects/shinrai/desktop/stage0/`.

---

## 1. Falsifiers

| # | Question | If YES | If NO — architecture changes |
|---|---|---|---|
| **Q1** | Does **SQLCipher + WAL + `mmap`** work correctly on Windows, macOS, and Linux? | Stage 1 encryption design stands | Change encryption / WAL posture **now** (do not discover in month three) |
| **Q2** | Does **native Sudachi** match Python Sudachi tokenization on the JA fixture set? | Desktop FTS/JA path stands | Revisit tokenizer binding or keep Python worker for JA index |
| **Q3** | Do Electron **`utilityProcess` + `MessagePort`** sustain required IPC throughput without drop? | Stage 3 process model stands | Revisit Core isolation / IPC transport |
| **Q4** | Does **OS keychain** (DPAPI / Keychain / libsecret) round-trip workspace keys on all three OSes? | Stage 1 key manager stands | Redesign key custody before storing secrets |

---

## 2. Scope

**In scope:** measurement harnesses, fixture corpora, results JSON, go/no-go notes.

**Out of scope:** full workspace manager, ingest, GBrain migration, moat signer, agent orchestrator, UI chrome. Resist turning the spike into Stage 1–3 implementation.

**Q1 authority:** Core uses `better-sqlite3` (+ SQLCipher cipher). Authoritative probe is
`npm run probe:sqlcipher` (`better-sqlite3-multiple-ciphers` with `cipher='sqlcipher'`).

**Q2 honesty:** Stage 0 establishes the **Python Sudachi mode-C golden** fixture. A native
(index-worker) binding is asserted later (Stage 5) against this golden — not claimed here.

---

## 3. Harness layout

```text
projects/shinrai/desktop/
  README.md
  stage0/
    README.md
    package.json
    requirements.txt
    harness/
      sqlcipher_wal_mmap.mjs     # Q1 (Node / Core path)
      sqlcipher_wal_mmap.py      # Q1 optional Python note
      sudachi_parity.py          # Q2
      utility_process_electron.cjs + utility_process_child.cjs  # Q3
      keychain_roundtrip.py      # Q4
      run_all.py
    fixtures/
      ja_tokens.jsonl
    results/
      stage0-win32-2026-08-03.json
```

---

## 4. Results table

| ID | OS | Result | Notes | Evidence |
|---|---|---|---|---|
| Q1 | win32 | **pass** | SQLCipher + WAL + mmap; wrong-key sealed | `stage0-win32-2026-08-03.json` |
| Q1 | linux | **pass** | H200 · same driver · sealed | `stage0-linux-2026-08-03.json` |
| Q1 | darwin | ⬜ | | |
| Q2 | win32 | **pass** | Python mode-C golden · 3/3 · native deferred Stage 5 | win32 JSON |
| Q2 | linux | **pass** | H200 · 3/3 match same fixture | linux JSON |
| Q3 | win32 | **pass** | Electron 33.4.11 · 2000 rtt · ~16.8k msg/s | win32 JSON |
| Q3 | linux | **blocked** | H200 headless: no xvfb; Electron needs `libasound.so.2` (no sudo) | linux JSON |
| Q3 | darwin | ⬜ | | |
| Q4 | win32 | **pass** | DPAPI CryptProtectData round-trip | win32 JSON |
| Q4 | linux | **blocked** | No Secret Service on bare GPU box (not crypto fail) | linux JSON |
| Q4 | darwin | ⬜ | | |

### win32 go / no-go (2026-08-03)

| Falsifier | Ruling |
|---|---|
| Q1 | **GO** — Stage 1 SQLCipher design stands on Windows |
| Q2 | **GO (baseline)** — Python golden locked; native parity = Stage 5 gate |
| Q3 | **GO** — utilityProcess + MessagePort viable |
| Q4 | **GO** — DPAPI custody viable |

### linux / H200 (2026-08-03)

| Falsifier | Ruling |
|---|---|
| Q1 | **GO** |
| Q2 | **GO (baseline)** |
| Q3 | **BLOCKED (host)** — re-run on desktop linux with xvfb + ALSA libs, or founder-waive |
| Q4 | **BLOCKED (host)** — re-run with libsecret session, or founder-waive |

darwin rows remain open. Stage 0 programme exit still needs Q3/Q4 on a real desktop linux **or** an explicit waive — H200 proved encryption + Sudachi on linux, not Electron/keychain.

---

## 5. Exit criteria → Stage 1

- All Q1–Q4 rows filled for the target ship OS set (at minimum **win32 + linux**; darwin before GA).
- Any NO has an explicit architecture amendment ADR before Stage 1 coding.
- Results JSON committed under `stage0/results/` (no secrets).

**Partial progress:** **win32 laptop is the Stage 0 authority** (Q1–Q4 GO, re-verified).  
H200/Spark is **not** used to close Stage 0. darwin/desktop-linux rows can wait until pre-GA multi-OS soak.

---

## Related

- [desktop-runtime §29](desktop-runtime.md#29-build-sequence)
- [spark-phase6-agent-brief](../implementation/spark-phase6-agent-brief.md)
- [spark-phase6-progress](../implementation/spark-phase6-progress.md)
- [Phase 5 exit ARB B](sil-phase5-exit-arb-2026-08-02.md)
