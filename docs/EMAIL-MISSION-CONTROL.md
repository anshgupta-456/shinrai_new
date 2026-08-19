# Email → Mission Control (A4)

> Producer: **SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**
> Status: **built + source-verified**; BE live-verified against a real mailbox.
> FE is typecheck- and compile-verified only — **not browser-verified**.

The critique that drove this: *"the backend is getting very strong, but the frontend still
presents itself like a modern Gmail clone."* That was accurate. Smart buckets, conversation
summaries with citation-verified evidence, and the whole Action layer already existed in the
BE — the page simply never surfaced them.

**Nothing here competes with Gmail on mail management.** The reframe is that folders stop
being the organising idea.

---

## 1. The layout

```
┌─────────────────────────────────────────────────────────────────────────┐
│ Intelligence header — briefing · insights · health score                │
└─────────────────────────────────────────────────────────────────────────┘
┌────────────┬──────────────┬────────────────────┬───────────────────────┐
│ Work Queue │ Thread list  │ Reader             │ Context               │
│ (2 cols)   │ (3 cols)     │ (4 cols)           │ (3 cols)              │
│            │              │                    │                       │
│ Needs Reply│              │                    │ Summary               │
│ Urgent     │              │                    │ Work                  │
│ Waiting On │              │                    │ Evidence              │
│ Approvals  │              │                    │                       │
│ ─ Folders ─│              │                    │                       │
└────────────┴──────────────┴────────────────────┴───────────────────────┘
```

Left = *what should I work on?* · Middle = *the mail* · Right = *what SHINRAI knows*.

---

## 2. Work Queue replaces the folder rail

`WorkQueueRail` in `components/email/MissionControl.tsx`, driven by the deterministic buckets
that already shipped (`lib/google/smartInbox.ts`):

`Needs Reply · Urgent · Waiting On · Approvals · Team Updates · Newsletters · FYI`

* **Empty buckets are not rendered.** A bucket with nothing in it is clutter, not navigation.
* **Folders are demoted, not deleted** — Inbox / Sent / Drafts / Trash sit below under a
  "Folders" heading. You still need them to find a sent message; they are just no longer the
  frame you start your day in.
* **`Starred` and `Archive` were removed**: both were decorative `NavItem`s with no `onClick`.
  Per the standing UI rule, non-functional controls come out rather than shipping as stubs.

---

## 3. Intelligence header

One strip carrying three deterministic surfaces:

| Surface | Source | Model? |
|---|---|---|
| Briefing lines | `GET /agent/inbox/briefing` | no |
| Insights | `GET /agent/inbox/insights` | no |
| Health score | `GET /agent/inbox/health` | no |

**Every chip is a filter.** Clicking "6 need a reply" or "2 conversations relate to complete
Amazon Assessment" scopes the list to the exact threads that line was counted from — the claim
and its evidence are the same object, so "why does it say that?" is answered by clicking it.

### Inbox Health (`lib/google/inboxHealth.ts`)

Measured, never generated:

* **Blocking other people** — *they* asked, and my silence is now the bottleneck (≥3 days).
  This is the metric that reframes an inbox from "my mess" to "my effect on others".
* Overdue replies (≥2 days) · Approvals pending · Waiting on others · Newsletters filtered
* **Median reply time** — median, not mean: one holiday-delayed thread would drag a mean into
  meaninglessness. Returns `-1` for "not enough data", rendered as such. **A fabricated `0`
  would claim instant replies the data never showed.**

Score = `100 − (blocking×8 + overdue×5 + approvals×4)`, floored at 0. Deliberately simple so a
user can predict why it moved. Waiting-on-others and newsletters cost nothing — neither is a
failure on the user's part.

### AI Insights — deterministic, despite the name

Themes come from subject-token and participant overlap across the synced store. Asking an LLM
to "find themes" would invent plausible ones and cost a call per render.

Three rules were added after **real data exposed weak output** (`com`, `Welcome`, `account`
ranked as "themes"):

1. Domain fragments (`com`, `org`, `io`, `www`, …) are stopwords — `2 conversations relate to
   com` is worse than no insight.
2. A token in **>34%** of threads is *background*, not a theme: it describes the mailbox, not
   a piece of work.
3. Multi-word phrases outrank lone words; a single word needs ≥3 threads to qualify.

Live result on the connected mailbox went from `com` / `Welcome` at the top to
`complete Amazon Assessment` and `Software Engineer Intern`.

---

## 4. Context panel — the third column

`ThreadContextPanel`, three tabs:

* **Summary** — the whole-thread summary (`POST .../conversation-summary`): narrative, next
  action, decisions and open questions each carrying `[n]` message citations, plus a
  deterministic timeline read straight off the message rows. Explicitly requested by a button,
  because it is the one surface here that costs a model call.
  It reports `N unverifiable claim(s) withheld` when the citation guard fires — **the guard is
  only trustworthy if you can watch it working.**
* **Work** — Actions scoped to this thread from the shared Action store (`?source_id=`), each
  with its type, deadline, confidence and reasoning, and Accept / Dismiss. The panel states
  plainly: *accepting records intent — nothing is sent or scheduled.*
* **Evidence** — the verbatim quotes behind everything above.

---

## 5. New BE surface

| Route | Cost | Note |
|---|---|---|
| `GET /agent/inbox/health` | store read | deterministic metrics + score |
| `GET /agent/inbox/insights` | store read | deterministic thematic grouping |
| `GET /agent/actions?source_id=` | store read | thread-scoped work for the reader |

All three are pure store reads — no Gmail quota, no inference — so they are safe on every
render.

---

## 6. Tests

`tests/unit/inbox_health.test.mts` (17): reply-latency measurement (median behaviour,
immediately-preceding-message rule, out-of-order timestamps, **null rather than a fake 0**),
the score formula's ordering and floor, and the subject tokenizer.

Full BE suite: **1524 pass / 14 fail** — the same 14 pre-existing auth failures.

---

## 6b. Related Context (A5) — `lib/google/threadContext.ts`

`GET /agent/inbox/threads/:id/context` — the Context column. **Deterministic joins over
already-synced stores; no model, and no live Calendar/GitHub call**, so opening an email costs
nothing (measured: 76 ms).

| Section | Match rule | Says why |
|---|---|---|
| Related events | calendar attendee ∩ thread participants, else distinctive shared subject token | `matched_by` + `matched_on` |
| Related work | Action store (GitHub work already extracted) by token overlap | `matched_by` + `matched_on` |
| People in thread | senders + recipients off the message rows | — |
| History with X | emails, meetings, **per-person** median reply latency, last contact | — |

Matching is deliberately conservative: tokens must be ≥5 chars, because a wrong "related" item
is worse than a missing one — it teaches the user to distrust the panel. Related work reads the
**Action store rather than querying GitHub**, so no credential is on this path and no API call
happens per render.

Two regressions found on the **live mailbox** and now pinned in
`tests/thread-context.smoke.mjs` (11 checks, `npm run test:thread-context`):

1. A counterpart who never wrote produced no relationship — but "I sent, they owe me" is exactly
   when history is most useful. The counterpart now falls back to a recipient.
2. The counterpart of the *open* thread could show `0 emails`, a visible self-contradiction:
   involvement checked senders only. It now includes To/Cc.

Per-person latency returns `null` (rendered `—`) when unmeasurable — never a flattering `0`.

## 7. Not built (from the original 15)

* **Related Context** (Calendar / GitHub / Docs beside a thread) — the connector signals exist;
  the cross-source matching does not.
* **Natural-language search** — `/agent/search` exists but is not NL.
* **Relationship intelligence** (click a sender), **Smart Compose** tones, **Meeting
  intelligence** (free/busy → draft), **AI Memory** strip, **Thread timeline as a visual rail**
  (data is in the Summary tab; the vertical timeline UI is not built), **Smart labels**.
