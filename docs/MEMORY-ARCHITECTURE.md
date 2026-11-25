# SHINRAI MEMORY ARCHITECTURE — design of record (P8·8)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Synthesized 2026-06-11 from SOTA research (MemGPT/Letta, Mem0, Zep, MemoryBank patterns)
> + the live codebase. v1 (episodic tier) implemented same day; v2 items marked.

> **2026-11-24 — project turns.** A turn asked from a Corporate project page keeps only memory from that project:
> durable facts whose `source_ref` is one of the project's chats (this one included), open actions on the project's own
> email threads and meetings, and no handovers; this chat's rolling summary stays. Ordinary turns are unchanged.
> Code: `BE/src/lib/projects/turnMemory.ts`, `MemoryScope` in `BE/src/lib/memory.ts`; details in `docs/PROJECTS-PLAN.md`.

# SHINRAI Design: Tiered Memory + Dynamic Suggestions + Product Split (v1)

Verified against worktree `/Users/shivashish/Desktop/SHINRAI-WS/.claude/worktrees/audit-fixes-20260611` (paths below are repo-relative to `projects/shinrai/` unless noted).

---

## 1. SHINRAI MEMORY ARCHITECTURE v1

### Tier mapping (reuse existing walls; nothing new crosses Edu⟂Corp)

| Tier | Store | Status |
|---|---|---|
| **Working** | hermes live transcript + `agent/conversation_compression.py` (`compacted` event) + curated `MEMORY.md`/`USER.md` (`tools/memory_tool.py`, 2,200/1,375-char hard budgets, frozen-snapshot injection) | **Exists. Touch nothing.** |
| **Episodic** | NEW `chat_summaries` table in `BE/src/db/shinraiDb.ts` — one rolling summary row per chat, ns-gated via the existing `Handle` PK pattern `(tenant_id, product, chat_id)` | New |
| **Semantic** | GBrain (`brain/shinrai_gbrain`) as retrieval mirror of a NEW canonical `memory_facts` table in `shinraiDb.ts` | New promotion path |

**Why BE-side, not hermes-side:** BE already owns the pre-stream grounding hook (`groundInBrain`, `BE/src/routes/chats.ts:158`), the post-turn hook (`onAssistantFinal`, `chats.ts:170-205`), structural ns binding, and the SSE frame mapper (`BE/src/lib/agentRuntime.ts`) — so BE can finally **emit the spec'd-but-never-produced `memories_used` event** (`events/protocol.ts:295-305` → `frontend/src/lib/turnReducer.ts:114` already render it). Hermes's `MemoryProvider` interface stays the v2 path; no plugin ships in-repo today anyway.

### Episodic tier — rolling per-chat summaries

- **Schema** (`shinraiDb.ts`, additive migration): `chat_summaries(tenant_id, product, chat_id, user_id, version, summary TEXT, key_facts JSON, last_summarized_seq, embedding BLOB, strength REAL, last_accessed_at, archived INT DEFAULT 0)` — PK `(tenant_id, product, chat_id)`, all access via `Handle`.
- **When summarization runs:** post-turn, async, fire-and-forget from `onAssistantFinal` in `chats.ts` when `seq - last_summarized_seq >= 6` (plus an idle flush: any chat untouched >10 min with pending turns, swept by a `setInterval` in BE). Never blocks the SSE stream.
- **How:** *holistic regeneration* (recursive-summarization pattern, O(1) size forever): genius at `:8003` (llama.cpp `/v1/chat/completions`, `response_format: json_schema`) gets `previous summary + turns since last_summarized_seq` and returns `{summary: ≤1,200 chars, key_facts: ≤12 strings, candidate_semantic_facts: []}`. Repeated facts collapse on every rewrite — this IS the episodic dedup. Embed the summary via llm-embed `:8220` and store the blob inline.
- **Genius contention:** single low-priority queue, concurrency 1, in new `BE/src/lib/memory.ts`; summaries are output-token-small so jobs are seconds, and they run after stream end when the genius is idle.

### Semantic tier — consolidation into GBrain

- **Canonical store:** `memory_facts(tenant_id, product, user_id, fact_id, content, first_seen, last_seen, last_used, invalidated_at NULL)` in `shinraiDb.ts`. **Invalidation-over-deletion** (Zep pattern): contradicted facts get `invalidated_at`, never `DELETE` — auditable.
- **Promotion (consolidation job):** triggered every 10th episodic summary update per user OR nightly sweep, in `memory.ts`. Mem0-style: feed genius the user's **full active fact list + accumulated `candidate_semantic_facts`**, JSON-schema output is the rewritten complete list (ADD/UPDATE/DELETE/NOOP semantics implicit in the rewrite). Diff against the table → set `invalidated_at` on dropped facts, insert new ones.
- **GBrain mirror:** after each consolidation, re-index the active fact list wholesale as one reserved document `memory://user/<user_id>` with `evidence_type="memory"` via existing `/index` + `/documents/delete` (`brain/shinrai_gbrain/server.py`). Small GBrain change: add an `evidence_types` filter param to `/search` (`server.py` + `nsstore.py`) and **exclude `evidence_type="memory"` from default document search** so memory never pollutes doc RAG or the brain console.
- **Injection at turn time:** in `chats.ts`, alongside `groundInBrain`, fetch (a) this chat's episodic summary (direct row read) and (b) top-3 semantic facts (GBrain `/search` with `evidence_types=["memory"]`, or brute cosine over ≤100 facts in SQLite — both fine), shape into the hermes instructions as an UNTRUSTED-labelled block, bump `last_used`, and **emit `memories_used {count, items:[{kind:"episodic"|"semantic", preview}]}`** on the SSE stream.

### No-bloat policy (hard numbers)

| Tier | Budget | Consolidation cadence | Decay/eviction |
|---|---|---|---|
| Working | existing: 2,200 + 1,375 chars curated; compression threshold | model-driven replace/remove (existing) | existing eviction via compaction |
| Episodic | ≤1,200 chars + ≤12 key_facts **per chat**; ≤500 active summaries per user | holistic rewrite every 6 turns / idle flush | MemoryBank-style `strength = e^(-Δt/S)` reinforced on access; `archived=1` (not deleted) when strength < 0.1 and chat archived; archived rows excluded from retrieval |
| Semantic | **hard cap 100 active facts / user / ns**, ~30k chars | full-list rewrite every 10 summary updates or nightly | rewrite prompt drops facts with `last_used` > 90 days unless reinforced; contradictions → `invalidated_at`; over-cap → genius must merge before adding (Letta pattern) |

### Files to touch (v1) / defer

**Touch:** `BE/src/db/shinraiDb.ts` (2 tables + Handle methods), **new** `BE/src/lib/memory.ts` (summarizer, consolidator, embed client, queue), `BE/src/routes/chats.ts` (post-turn trigger, pre-stream injection, `memories_used` emit), `brain/shinrai_gbrain/server.py` + `nsstore.py` (evidence_type filter + default exclusion). FE/protocol: **zero changes** — already spec'd.

**Defer to v2:** hermes `MemoryProvider` plugin (per-turn `<memory-context>` injection path in `agent/memory_manager.py` — interface-complete, use it once BE-side proves the loop), Zep-style graph (GBrain graph layer is DDL-only behind `SHINRAI_GBRAIN_GRAPH=1`), cross-chat episodic injection into hermes context, unifying the `chat_turns` ↔ SessionDB dual-transcript drift, Ebbinghaus parameter tuning, answer prefetch.

---

## 2. DYNAMIC SUGGESTIONS

**Pattern 1 (separate post-response task call) — the dominant production pattern, and the only one that never blocks the stream.**

- **Endpoint:** `POST /api/chats/:chatId/suggestions` in `BE/src/routes/chats.ts` (ns-gated like everything else; product from `X-Shinrai-Product` as usual). FE fires it on stream end (`run.completed`), renders chips under the latest message only, chips vanish on next turn.
- **Conditioning context:** (1) the chat's `chat_summaries.summary` + `key_facts` (episodic memory — this is what makes them *memory-conditioned*, the founder mandate), (2) last user+assistant exchange truncated to ~2k chars, (3) persona/product name, (4) the user's prior questions in this chat (from `chat_turns`) with an explicit "do not repeat" instruction (M365 Copilot dedup pattern).
- **Generation:** genius `:8003` with llama.cpp `json_schema` grammar → `{"follow_ups": ["…?","…?","…?"]}` — **exactly 3**, ≤15 words each, `max_tokens≈120`. Grammar-constrained output makes parse failures structurally rare.
- **Latency strategy:** answer streams first, suggestions are pure bonus. Output tokens dominate latency → tiny output → typically ~1s on an idle genius. Client timeout 3s; on timeout show nothing. Same low-priority queue in `memory.ts` so suggestion calls never starve a live chat turn.
- **Fallbacks (in order):** genius busy/timeout → per-product static starter chips (corporate: inbox/calendar/meetings-flavored; education: grading/exams-flavored — Copilot Studio starter-prompt pattern); JSON invalid → one retry → empty. **Suppress entirely** (Gmail quality bar: nothing > generic) when: chat <1 exchange with no summary, last turn ended in tool error, or an approval is pending (never suggest around the HMAC approve-then-send moat).
- **Safety:** chips render as plain text only; clicking sends the text as a normal user message — suggestions can never trigger a write action directly, so the moat is untouched.

---

