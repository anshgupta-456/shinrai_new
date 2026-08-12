# The Unified Action Layer (A3)

> Producer: **SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**
> Status: **built + source-verified** (BE green, live-verified against a real mailbox).
> Scope: the Action layer is a **permanent architectural component**, not an Email subsystem.

Before this milestone SHINRAI understood *information*: connectors normalized Gmail /
Calendar / GitHub into `NormalizedSignal`, and the Briefing counted those signals. What no
layer expressed was **work**. `Action` is that shared noun.

---

## 1. Where it sits

```
Connectors  (lib/connectors/*)          ← credentials live here, and ONLY here
      ↓ NormalizedSignal
ActionExtractor.collect  (lib/actions/extractors/*)   ← already-synced data, no new API calls
      ↓ ActionCandidate
Deterministic engine  (lib/actions/extract.ts + builder.ts)   ← pure functions, no model
      ↓ (only for compositional passages)
Reasoning layer  (lib/actions/reasoning.ts)   ← quote-verified, confidence-capped
      ↓ Action
Action service  (lib/actions/service.ts)   ← dedup · merge · lifecycle · order · search
      ↓
Assistant · Home · Email · Brain · Approvals · future Task Center
```

Two registries, the same fail-safe shape one layer apart:

| Layer | Registry | Failure becomes |
|---|---|---|
| Connectors | `lib/connectors/registry.ts` | `sync.state:"error"` + zero signals |
| Actions | `lib/actions/registry.ts` | zero candidates + a `failures[]` entry |

**No connector failure cascades.** A dead PAT yields zero GitHub Actions and leaves Gmail,
Calendar and every surface working — proven in `tests/unit/actions_failsafe.test.mts`.

---

## 2. The Action model

`lib/actions/types.ts` is the contract. Every surface consumes `Action` and nothing else; no
page ever learns what a Gmail thread or a GitHub PR is.

| Field | Note |
|---|---|
| `id` | The deterministic `actionKey` = `connector:kind:source_id:action_type`. Makes re-extraction **idempotent**. |
| `action_type` | `reply · review · approve · schedule · attend · follow_up · complete_task · read` — small and stable, so a new connector maps onto existing verbs rather than adding one. |
| `source_connector` / `source` / `source_reference` | Provenance. `source_reference` is `{kind,id,url?}` — not a URL alone, because on-prem sources may have none. |
| `deadline` | ISO, **or null**. Only ever a stated date. |
| `priority` | Deterministic: urgency wording, else deadline proximity. |
| `status` | `suggested → accepted → scheduled → completed / dismissed`. |
| `confidence` | structural `0.99` · explicit `0.90` · heuristic `0.75` · **inferred `0.55`**. |
| `evidence` | `{kind, ref, quote?, url?}[]` — **never empty**. |
| `reasoning` | One human sentence naming the signal that fired. |
| `suggested_by` | `deterministic` \| `llm`. |
| `owner` / `assignee` / `accepted_by` / `completed_at` / `created_at` / `updated_at` | Ownership + lifecycle audit. |

### Enforced invariants

1. **No evidence → no Action.** `buildAction` returns `null`. Unprovable suggestions are never surfaced.
2. **Never invent a deadline.** No stated date ⇒ `deadline: null`. There is no "probably end of week" path.
3. **Every Action explains itself.** `reasoning` is never empty.
4. **This layer only creates `suggested`.** Every other state requires a human act.
5. **ns separation.** Keyed by `(tenant_id, product)` like every other store; `product` never comes from a body.

---

## 3. Deterministic first

`lib/actions/extract.ts` is pure functions over text plus an **injected clock** (no `Date.now()`,
which is what makes `by Friday` reproducible in a test and in production).

| Input | Output | Model? |
|---|---|---|
| `Please review before Friday.` | `review`, deadline = that Friday | **no** |
| `Can you approve the purchase?` | `approve` | **no** |
| `見積書のご承認をお願いします。` | `approve` | **no** |
| `8月15日までに提出してください。` | deadline = Aug 15 | **no** |
| `Thanks, received.` | *no Action* | **no** |
| `Deploy after legal signs off and once QA confirms the regression tests.` | needs reasoning | **yes** |

Deadline forms understood: ISO dates, `8月15日`, `Aug 15` / `15 August`, today/EOD/本日中,
tomorrow/明日, named weekdays (EN + JA), `within N days` / `N日以内`. A stated day resolves to
**end of that day** — a deadline means the day's close.

The work-intent vocabularies (`APPROVAL_MARKER`, `REVIEW_MARKER`, `DIRECT_ASK_MARKER`,
`SCHEDULE_MARKER`, `URGENT_MARKER`) live **here** and are imported by
`lib/google/smartInbox.ts`, so inbox bucketing and Action extraction cannot drift apart. One
vocabulary, two consumers — the "do not duplicate action logic" rule in code.

---

## 4. When the model is allowed

`needsReasoning(text)` must be true, and it requires **both**:
* substance (≥ 80 chars), and
* a dependency phrase (`after … and/then/once`, `depends on`, `blocked by`, `してから`, `次第`, …).

It is **false** for everything a rule already handles — pinned in
`tests/unit/actions_extract.test.mts` so inference cannot creep in through the side door.
The service additionally skips candidates that already produced a deterministic Action and
hard-caps the run at `MAX_REASONING_CALLS = 3`.

### The guard

`ACTION_REASONING_SIG` requires a **verbatim** span for every proposed Action.
`quoteOccursIn()` verifies the quote literally occurs in the source; anything that does not is
**dropped**. A fabricated task with a convincing justification cannot survive, because the
justification is the thing being checked. Even a deadline inside an accepted quote is parsed
by the deterministic parser — **the model may direct attention, it may never supply facts.**

Model-derived Actions are marked `suggested_by:"llm"` and scored `0.55`, below every
deterministic floor, so dedup lets a rule always win the same work.

---

## 5. The shared service

`lib/actions/service.ts` — one implementation, every surface.

* **Dedup / merge** — identity is `actionKey`. On collision the higher-confidence Action wins
  its scalar fields, **evidence from both sides is unioned**, the earliest `created_at` is kept
  ("waiting since" must not reset), and a stated deadline survives a dateless duplicate.
* **The merge guarantee** — `upsertAction` preserves `status`, `accepted_by`, `completed_at`
  and `created_at` while refreshing extracted facts. **A human decision always beats
  re-extraction**; completed work is never resurrected as a fresh suggestion. A task list that
  forgets your decisions is worse than no task list.
* **Ordering** (`compareActions`) — open work, then priority, then soonest stated deadline,
  then newest. Undated work sorts *after* dated work. Defined once so Home and Email cannot
  disagree about what "most important" means.
* **Filter / search** — status, connector, type, priority, `due_before`, and a case-insensitive
  substring over title + description + reasoning.
* **Lifecycle** — validated against `ACTION_TRANSITIONS`; `completed` and `dismissed` are
  terminal. Every transition writes an `action_events` audit row **in the same transaction**.

---

## 6. API

| Route | Cost | Note |
|---|---|---|
| `GET /agent/actions` | store read only | No connector call, no model call — safe on every render. |
| `POST /agent/actions/extract` | connectors (+ model only with `?llm=1`) | Explicit, never automatic on render. |
| `GET /agent/actions/:id` | store read | Action + full lifecycle history. |
| `POST /agent/actions/:id/status` | store write | **Records intent only.** |

Query params on the list route: `status` (comma list), `connector`, `action_type`, `priority`,
`q`, `due_before`, `limit`.

**No automation.** Accepting *"Approve the purchase order"* does not approve anything — it
records that a human intends to. Real-world execution stays behind the HMAC approve-then-send
moat (mint → human approve → executor), untouched by this milestone.

---

## 7. Surfaces

* **Assistant** — `actionsBlock()` renders open work as one fenced `UNTRUSTED` context block,
  appended via `routes/chats.ts` `extraInstructions`, the identical path semantic / episodic /
  workspace / briefing context already travels. **One reasoning pipeline, one turn, one model.**
  Extraction is never triggered by a chat turn (that would put connector latency on the user's
  critical path); the block is a pure store read and is fail-soft.
* **Home / Email / Brain / future Task Center** — all render
  `components/actions/ActionSurfaces.tsx` (`useActions` + `ActionCenter`). Ordering, lifecycle
  and explainability come from the shared service, so no surface re-decides what matters.

### Explainability panel

Every card expands to: the reason, the **verbatim evidence quotes**, source refs and deep
links, the confidence, whether it was rule-extracted or inferred, and the timestamp. A failed
connector is **shown**, never silently treated as "no work" — the user must be able to tell
*"nothing to do"* from *"we couldn't look"*.

---

## 8. Security & performance

* Connector credentials are decrypted **only** inside the connector module. The GitHub
  extractor consumes `githubConnector.signals()` rather than the API, so no PAT can reach the
  Action layer, a prompt, a log or a route response.
* Only normalized signals and verbatim source spans ever enter a prompt, always fenced
  `UNTRUSTED`. Inference stays local (`llmComplete` on the existing fast lane).
* Email and Calendar extractors read the **synced store** — zero Gmail/Calendar API calls, so
  extraction cannot be rate-limited.
* Measured live: full 3-connector extraction in **95 ms**, zero model calls.

---

## 9. Tests

| File | Covers |
|---|---|
| `tests/unit/actions_extract.test.mts` (29) | deadlines (EN+JA), intent, priority, **the LLM gate** |
| `tests/unit/actions_builder.test.mts` (16) | evidence contract, no-fabrication, structural candidates |
| `tests/unit/actions_service.test.mts` (19) | dedup/merge, ordering, filter/search, lifecycle rules |
| `tests/unit/actions_hallucination.test.mts` (9) | verbatim-quote guard: invented, paraphrased, partial |
| `tests/unit/actions_failsafe.test.mts` (7) | connector failure isolation, no cascade |
| `tests/actions.smoke.mjs` (18, integration) | end-to-end over real SQLite: extraction → persistence → lifecycle → audit → **merge guarantee** → tenant/product separation |

`npm run test:actions` runs the integration smoke; it is wired into `npm test`.

---

## 10. Adding a connector

1. Implement `Connector` in `lib/connectors/` (owns credentials + normalization).
2. Implement `ActionExtractor` in `lib/actions/extractors/` — return `ActionCandidate[]` from
   **already-synced** data. Set `structural` when the source itself states the work; otherwise
   supply `text` and let the shared engine decide.
3. Add one line to each registry.

No Action consumer changes. No new `action_type`. No surface edit.

---

## 11. Known gaps

* The **Brain** surface renders `ActionCenter` via the shared component but has no
  Action-specific retrieval yet (Actions are not indexed into GBrain).
* `scheduled` is a valid lifecycle state but no surface sets it — it awaits the Calendar
  suggestion flow.
* The reasoning layer is implemented and unit-tested against its guard, but has **not** been
  exercised against a live compositional corpus; `?llm=1` is opt-in.
* FE work is typecheck- and compile-verified only — **not** browser-verified.
