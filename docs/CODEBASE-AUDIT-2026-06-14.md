# CODEBASE AUDIT — 2026-06-14 (158-agent opus verification fleet)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Fleet `wf_21ca2887-3bd`: 149 source files, ~158 agents, adversarially verified.
> Confirmed high/critical/medium bugs + 126 cruft items + 141 unverified low/med.

## Confirmed bugs (adversarially verified)

### [CRITICAL] BE/src/db/shinraiDb.ts — ✅ FIXED 2026-06-14
- **Demo user is unconditionally created on EVERY DB open, including production**  (line 1053, 1082-1110)
- Verified by reading the file. The reviewer's cited line numbers (1053, 1082-1110) are wrong — those lines are unrelated handover/run code — but the substance is correct and confirmed. The ShinraiDatabase constructor (line 1182) unconditionally calls ensureDemoUser() with NO env gate (no NODE_ENV / SHINRAI_ALLOW_DEV_LOGIN check). ensureDemoUser() (lines 1211-1239) INSERT OR IGNOREs user 'user@shinrai.shristyverse.com' (user_id demo-user-0001) with a hard-coded, source-committed bcryptjs cost-10 hash of "password123" ($2b$10$HHae6TtjH.cWfVDsTook/e4YDTpPtDjeM5L3ucCeIQmUpxc3G6nFy, line 1216), and 

### [HIGH] BE/src/routes/inbox.ts — ✅ FIXED 2026-06-14
- **JSON.parse on stored DB fields can throw an uncaught synchronous exception inside the async handler → process crash**  (line 67, 71 (storeThreads); 104 (storeThread); reached from async handlers at 115-117 and 128-129)
- Verified against the source. storeThreads (lines 67, 71) and storeThread (line 104) call JSON.parse on persisted columns (t.participants, t.labels, m.to_addrs) with no try/catch, and are invoked synchronously at the top of the async handlers (lines 117, 129) BEFORE the only try/catch, which wraps just the live Gmail proxy (lines 120-125, 132-137). Express is confirmed ^4.21.2 in package.json; Express 4 does NOT forward exceptions thrown inside async handlers to error middleware — they surface as unhandled promise rejections. That is exactly the process-fatal failure mode the file's own comment

### [HIGH] frontend/src/components/email/EmailShell.tsx — ✅ FIXED 2026-06-14
- **Regex-only HTML sanitization is incomplete and bypassable; relied on as a real defense**  (line 180-186)
- Verified against lines 172-193. Provider HTML (m.body_html) is rendered in an iframe whose only sanitization is three regexes (strip <script>...</script>, strip on*= handlers, neutralize 'javascript:'). The reviewer's script-XSS argument is partly a false positive: sandbox="allow-same-origin allow-popups" (line 175) omits allow-scripts, so <script>, on*= handlers, javascript: URIs and SVG event vectors cannot execute regardless of the regexes — the sandbox already neutralizes active code. However the reviewer's core point is correct and independent of script execution: NONE of the three regexe

### [MEDIUM] BE/src/lib/google/calendar.ts — ▶ open
- **updateEvent hardcodes www.googleapis.com, bypassing the GCAL_BASE test seam / on-prem override**  (line 141 (vs the GCAL_BASE pattern used at 29/50/101))
- Verified by reading the file. GCAL_BASE is defined at line 29 (process.env.SHINRAI_GCAL_API_BASE || "https://www.googleapis.com") and explicitly documented as the test seam. listEvents (line 50) and createEvent (line 101) both build their URLs from `${GCAL_BASE}/calendar/v3/...`. updateEvent at line 141 instead hardcodes a literal `https://www.googleapis.com/calendar/v3/calendars/primary/events/${...}`, ignoring GCAL_BASE. The reviewer's claim is accurate: the PATCH path cannot be redirected to the smoke/local fake, so the calendar_update_event moat executor is the one mutating calendar path t

### [MEDIUM] BE/src/routes/auth.ts — ✅ FIXED 2026-06-14
- **Signup grants membership to BOTH products (corporate AND education) for every new user, weakening Edu⟂Corp separation**  (line 159-166)
- Verified by reading auth.ts. At lines 159-166, the signup handler loops over `demoTenants` (corp + edu) and calls `db.addUserMembership` for BOTH `tenant-corp-0001`/corporate AND `tenant-edu-0001`/education, ignoring the `product` the visitor actually signed up for (resolved at lines 119-128, used only later at line 169 for auto-login). Because `resolveMembership` (lines 41-49, line 46) matches ANY product the caller requests, a user who signed up for education can subsequently POST /auth/login with `product: "corporate"`, get a valid corporate membership match, and be minted a JWT carrying `t

### [MEDIUM] agents/kaizen/kaizen.py — ▶ open
- **Default behavior pushes unreviewed model-generated content to BOTH remotes (incl. public GitHub)**  (line 272-273)
- VERIFIED REAL. Line 272 (`if not args.no_push:`) makes push opt-out: a default kaizen run with no flags pushes the auto-built `kaizen/<ts>` branch. `git remote -v` confirms `origin` has dual pushurls — `https://github.com/jaishy0x/SHINRAI.git` AND `http://localhost:13000/.../shinrai-ws.git` — so the push lands on BOTH the off-site GitHub remote and on-prem Forgejo. The branch content is 26B-generated verbatim (line 263 writes `p["new_content"]` straight from the genius JSON). The design's "human approves via merge" guardrail (docstring lines 8-12, commit msg line 268) only gates LANDING on mai

### [MEDIUM] frontend/src/components/dock/AssistantDock.tsx — ▶ open
- **In-flight stream not aborted on chat switch/new — stale stream + busy-lock leak**  (line 145-158, 168-221)
- Verified by reading the file. switchChat (145-151) and newChat (153-158) both replace chatId/turns (and newChat resets chatReady.current=false at 157) but neither calls abortRef.current?.abort() nor resets busy. The in-flight postTurn started at line 188 captures the OLD assistantId (177) and OLD chatId in its closure. Its stream callback does setTurns(prev => prev.map(t => t.id === assistantId ? ...)) (190-191); after switch/new the turns array has been replaced (hydrated ids p_${seq} or empty []), so the old assistantId matches nothing and streamed tokens for the old turn silently vanish — a

### [MEDIUM] frontend/src/components/email/EmailShell.tsx — ✅ FIXED 2026-06-14
- **iframe sandbox includes allow-same-origin, defeating the sandbox and exposing same-origin data to email HTML**  (line 172-193 (sandbox attr line 175))
- Confirmed at line 175: the rich-email iframe renders untrusted provider HTML (srcDoc from m.body_html, sanitized only by bypassable regex) with sandbox="allow-same-origin allow-popups". allow-same-origin is genuinely the wrong default for untrusted content and should be removed (safe value sandbox="" or only allow-popups) so the frame is a unique opaque origin — correct fail-closed hardening for this project's zero-egress posture. HOWEVER the reviewer's stated mechanism is overstated: allow-scripts is OMITTED, so no JavaScript executes in the frame. Per the HTML sandbox model, allow-same-origi

## Cruft / unnecessary inventory (by file)

### BE/src/app.ts
- `stale-comment` (line 31, 75, 114): BOOT_MARKER = "shinrai-be-skeleton-p4s3" (line 31) and the /health boot_marker field (line 75) still advertise the P4s3 'skeleton' phase, but the project is at P9/GA. It is exported (line 114) and ret

### BE/src/db/shinraiDb.ts
- `dead-code` (line 286-295, 313-323): Tables memory_facts (lines 286-295) and workspace_facts (lines 313-323) are created in ensureSchema but have NO methods on Handle or ShinraiDatabase and NO references anywhere in the BE source (grep a
- `dead-code` (line 297-311, 992-1036): Table agent_artifacts (297-309) plus methods upsertAgentArtifact (992-1015) and listRecentHandovers (1018-1036) have no callers in BE src (grep finds no references outside shinraiDb.ts). The agent tea
- `stale-comment` (line 1049): db.pragma("foreign_keys = ON") is set (line 1049) but no table declares any FOREIGN KEY constraint, so the pragma is a no-op. Not harmful, but misleading — implies referential integrity enforcement th
- `duplicate` (line 864-868): likePattern() (348-351) exists as a private helper, but searchInboxMessages (867-868) inlines the identical escape+wrap logic (`query.replace(/[\\%_]/g, ...)` + `%...%`) instead of calling this.likePa

### BE/src/lib/actionExecutors.ts
- `unused-symbol` (line 30-33): unregisterActionExecutor() is exported and its doc comment claims it is for tests, but a project-wide search (src + tests, excluding node_modules) finds zero callers anywhere. It is dead. The companio

### BE/src/lib/agentRuntime.ts
- `duplicate` (line 21, 28): The POST /v1/runs contract is documented twice in the header comment with conflicting body shapes: line 21 `{input, instructions?, session_id?}` and line 28 `{input, instructions?, session_id?, user_i
- `stale-comment` (line 592): Comment on the approval.request case says "(Mint-only HMAC drafts arrive in P4·5.)" — P4·5 is long shipped (drafts are handled in the tool.result case above, lines 525-570). The forward-looking phrasi
- `unused-symbol` (line 154-172): HermesEvent declares `choices?: unknown` and it is consumed (line 584), but `output` and several optional fields are only ever read in one branch each — not cruft. However the interface comment block 

### BE/src/lib/blobStore.ts
- `stale-comment` (line 6-7): The header (lines 6-7) claims paths are built from the 'VERIFIED principal ... never from user input', implying the module guarantees this. The module does not validate tenant/product at all, so the c

### BE/src/lib/brainClient.ts
- `unused-symbol` (line 48): BrainResult.score (declared line 48) is never read anywhere in the file — not in validResult, not in the citations map, not in the context lines. The brain returns it but the BE seam ignores it. Eithe

### BE/src/lib/citationLadder.ts
- `unused-symbol` (line 27): Re-export `export type { CitationVerificationEvent };` is unused. The type is already exported from events/protocol.ts; no module imports CitationVerificationEvent from citationLadder.ts (the only ext
- `dead-code` (line 37): The early-return guard `if (citations.length === 0) return [];` is unreachable in practice: the sole caller (agentRuntime.ts:601) already gates the call behind `grounding.citations.length > 0`, so ver

### BE/src/lib/consistency.ts
- `stale-comment` (line 40, 62): The doc/comments (lines 6-7 're-grade the same material', line 62 'carries the submissions + answer key') overstate fidelity: regrade truncates material to material.slice(0,8000) (line 40), so for lon

### BE/src/lib/google/calendar.ts
- `stale-comment` (line 28-29 vs 141): The comment at line 28 says GCAL_BASE is the test seam and is honored by the adapter, but updateEvent (line 141) ignores it and hardcodes the production host — making the comment misleading about the 

### BE/src/lib/google/extraction.ts
- `stale-comment` (line 60-61): CollectorEmitter's sink defines `headersSent: false` and `writableEnded: false` (lines 60-61), but SseEmitter only ever calls writeHead, flushHeaders, write, and end on res — it never reads headersSen
- `unused-symbol` (line 59-60): The sink's `on` and `once` methods (lines 59-60) return the sink, but SseEmitter never registers listeners on res (no .on/.once calls in emitter.ts). They are defensive stubs for an interface the cons

### BE/src/lib/google/gmail.ts
- `dead-code` (line 160-163): `unread = detail.messages.some((m) => false)` is dead logic — the callback ignores its parameter and returns constant false. Replace with `unread: false` or wire real UNREAD-label data; the .some() lo
- `stale-comment` (line 161-162): Inline comment 're-fetch raw for labels — use thread list metadata shortcut' describes an intended optimization that was never implemented; the code under it does nothing. Misleading.
- `over-complex` (line 45-57, 79-91): decodeBody and decodeHtml each make two passes over part.parts (explicit-mimetype loop, then a recursive catch-all loop). In decodeBody the first text/plain loop (47-52) is largely subsumed by the rec
- `duplicate` (line 178-201): getThreadMeta and getThread are near-identical (fetch thread, map messages, derive subject from messages[0]); they differ only in URL format param and error-detail verbosity. Could share one helper pa

### BE/src/lib/google/oauth.ts
- `duplicate` (line 37-58): verifyOAuthState parses the state JSON twice: line 38 decodes base64url->utf8 into `json`, and line 55 calls JSON.parse(json). The HMAC is computed over `json` (line 42) so this is correct, but the bo
- `dead-code` (line 21,24): signOAuthState accepts an optional `exp?` override (line 21, used line 24). No caller passes exp — routes/oauth.ts:70 omits it — so the override branch is never exercised. Harmless flexibility but cur

### BE/src/lib/google/sync.ts
- `stale-comment` (line 7-10): Header comment (lines 7-10) describes the quota doctrine as 'steady state = history.list (2 units) + getProfile (1 unit) per cycle'. The actual delta path calls listHistory + up to DELTA_FULL_THREADS 
- `stale-comment` (line 96): Comment 'metadata-level upsert for every listed thread (cheap)' (line 96) is misleading given the immediately-following detail pass re-upserts the newest BOOTSTRAP_FULL_THREADS and overwrites the meta
- `unused-symbol` (line 84): delta.history_id from listHistory (line 84) is never used — only delta.changed_thread_ids is read, and the cursor is always taken from getProfile (line 114/119). The history_id field of the listHistor

### BE/src/lib/memory.ts
- `dead-code` (line 259-282 (dead body 273-281)): workspaceBlock() can never return a non-null block: facts is hardcoded to const facts: string[] = [] (line 273) with a TODO, so the if (!facts.length) return null guard always fires. Lines 274-281 (bl
- `stale-comment` (line 7, 264-272): Module docstring claims the episodic summary budget is "hard: ≤1200 chars" (line 7), but no code enforces 1200 (the prompt even asks for ≤1100, line 71, and nothing truncates). The comment overstates 

### BE/src/lib/recordExecutors.ts
- `duplicate` (line 15-38): bodyOf() (lines 27-38) is a byte-for-byte duplicate of parseBody() in src/lib/googleExecutors.ts (lines 12-23): same missing-body throw, same JSON.parse, same undefined/null skip + String() coercion. 
- `stale-comment` (line 1-9, 42): The header docblock (lines 1-9) describes the file as 'grading/exam/minutes executors' and the v1 doctrine lists 'kind: grade | exam | minutes'. The file now also ships task_create, task_update, and v

### BE/src/middleware/auth.ts
- `over-complex` (line 129): Redundant `as string` assertion. The ternary `(typeof payload.tid === "string" && payload.tid.length > 0 ? payload.tid : sub)` already yields a string in both branches (payload.tid narrowed to string,

### BE/src/routes/approvals.ts
- `dead-code` (line 89-94): After a successful claimDraft() (which matches the row by tenant_id+product+draft_id+status='pending' and asserts changes===1), getDraft(draftId) in the same ns provably returns the row. The null bran

### BE/src/routes/auth.ts
- `stale-comment` (line 139-141): Comment claims 'the only write path for user creation in Phase A; the façade stays minimal' and justifies a 'throwaway connection to the same SQLite file', but the façade already performs the identica
- `duplicate` (line 141): The default DB path literal `'./.dev-data/shinrai.db'` is hardcoded here, duplicating `DEFAULT_DB_PATH` ('./.dev-data/shinrai.db') and the `dbPath()` resolver in src/db/shinraiDb.ts. Two sources of tr
- `over-complex` (line 35,142): `const DatabaseCtor: any = DatabaseMod;` plus the raw `new DatabaseCtor(path)` connection exists only to work around not using the façade. The entire raw-connection block (lines 138-150) plus the `bet
- `duplicate` (line 61-72,119-128): The product-resolution try/catch block (body.product || currentProduct, catching InvalidProductError → 400) is copied verbatim between the login and signup handlers. Could be a shared helper.

### BE/src/routes/calendar.ts
- `unused-symbol` (line 5): `Request` and `Response` are imported as types from "express" but never referenced in the file. The handler at line 13 uses untyped `(req, res)` parameters (types inferred from Express's router overlo

### BE/src/routes/chats.ts
- `duplicate`: product is derived twice in the POST /:chat_id/turns handler: once via handleFor(req,res) at line 126 (which calls productOf internally) and again via productOf(req,res) at lines 140-141. currentProdu
- `unused-dep`: Divergent default for SHINRAI_GENIUS_URL: chats.ts:300 defaults to 'http://host.docker.internal:8003/v1' while every other module (lib/memory.ts:32, lib/consistency.ts:19, lib/google/triage.ts:23) def
- `over-complex`: thinkingAcc capture (lines 191-205) monkey-patches emitter.emit by reassigning the bound method on the instance. It works, but mutating a class instance's method to intercept frames is fragile (any fu

### BE/src/routes/files.ts
- `stale-comment` (line 1-3): Header says files.ts is a '6-pt pattern; mirror of chats.ts' with the 'Same guarantees as chats' description, but this router has diverged substantially from a simple CRUD mirror: it adds /content (bl
- `unused-symbol` (line 15): blobStore.ts exports putBlob and extOf which are imported/used elsewhere, but within files.ts the imported MIME_BY_EXT, blobInfo, blobStream, deleteBlob are all used — no unused imports in this file. 
- `over-complex` (line 62-64, 94-96): The pattern `const ext = row ? blobExtOf(row) : null; const info = row && ext !== null ? blobInfo(...) : null; if (!row || ext === null || !info) {404}` is duplicated verbatim in the /content and /pag

### BE/src/routes/inbox.ts
- `duplicate` (line 15, 52, 89): productOf(req, res) is resolved twice per request on the fallback path. storeThreads/storeThread each call productOf() (lines 52, 89), and when they return false the handler immediately calls access()
- `over-complex` (line 62-63): storeThreads does an N+1 query per thread for triage enrichment: for every returned thread row it calls listThreadMessages(thread_id) (a full SELECT) then getEmailAiCache(last.message_id). For limit u

### BE/src/routes/ingest.ts
- `over-complex` (line 45): getDb().open(tenant, product as never) uses an `as never` cast to bypass the Product type, unlike the other open() call sites in this same file (line 170, 322) which pass `product` untyped/string. aud
- `duplicate` (line 104-120, 280-307): The brain-index fetch block is implemented twice with near-identical logic (audio lane lines 104-120 and doc lane lines 280-307): same `${brainBase.replace(/\/+$/,"")}/index` URL, same POST + Content-
- `duplicate`: extOf(filename) is computed twice for the doc path concept: earlyExt at line 160 (audio branch) and ext at line 311 (doc branch). Minor — they are on mutually exclusive branches, but the blob-store + 

### BE/src/routes/meetings.ts
- `over-complex` (line 60): `form.set("language", "auto" as never)` — the `as never` cast is a hack to silence a type error from FormData.set's value type. A plain string "auto" is the correct value; the cast is misleading and s
- `stale-comment` (line 8, 110, 134): Header comment says transcript meta carries 'language/speakers/segments' but the actual insert also stores model, diarization, and duration_s; minor doc drift. Also the comment 'segments capped for me
- `duplicate` (line 49-50, 85-86): The 'delete then re-insert with new meta' pattern is written out three times (fail() lines 49-50, recording-done lines 85-86, and implicitly the create at 175). This update-by-replace idiom is duplica

### BE/src/routes/oauth.ts
- `unused-symbol` (line 73): The OAuth `nonce` is functionally dead code in this flow: newOAuthNonce() is called at line 73 and travels inside the signed state, but verifyOAuthState (lib/google/oauth.ts:31-62) and the callback (l

### BE/src/routes/omnisearch.ts
- `duplicate` (line 15 + 50): productOf(req,res) is called twice per request. handleFor() (line 15) computes the product, uses it to open the handle, then discards it; the route handler calls productOf(req,res) again at line 50 to
- `duplicate` (line 27, 30): searchBrain reads process.env.SHINRAI_BRAIN_URL directly and re-implements trailing-slash stripping + the /search POST body. The BE already has a shared brain client (src/lib/brainClient.ts: brainUrl(
- `dead-code` (line 72): m.snippet || m.body_text.slice(0,160): the DB searchInboxMessages does SELECT * so body_text is present, but the response projection only ever feeds the brain/other lanes through narrow maps while thi

### BE/src/server.ts
- `stale-comment` (line 5, 16): Header comment and the coded default both use PORT 3051, but the project's canonical BE port everywhere else is 3001 (CLAUDE.md / deploy memory: core-be:3001, BE skeleton default). The default is env-

### BE/src/types/shinraiDb.d.ts
- `stale-comment` (line 367-369): The JSDoc on line 367 reads 'Terminal transition (approved|rejected); null if not in this ns.' but it sits on setApprovalMeta(draftId, meta): number — whose return type is `number` (rows affected), no
- `stale-comment` (line 41-43): Two stacked JSDoc blocks precede TurnRow (line 44). The first (lines 41-42) reads 'Fields a caller may set when upserting a chat (ns columns are NOT accepted — they are fixed by the handle).' which de

### agents/kaizen/kaizen.py
- `stale-comment` (line 150-153, 164): Comment block in ask_genius claims 'finish_reason is checked' (line 153) but the function never checks/branches on finish_reason — it only prints it to stderr (173-178). Misleading comment vs actual b
- `dead-code` (line 182-192): parse_proposals uses a greedy regex `\{.*\}` (re.DOTALL) to extract a JSON object, but ask_genius requests response_format json_object so the content is already a bare JSON object. The regex extractio
- `over-complex` (line 94): SSE detection mixes a file-suffix check (f.suffix == '.sse') with a substring probe for '"type":"text_delta"' in the raw text, yet distill_sse handles only event types message/tool_call_start/approval

### agents/shinrai/toolsets.py
- `stale-comment` (line 39): shinrai_brain description says '(read-only RAG; populated in P4·7)'. P4·7 GBrain shipped (per AGENTS.md/MEMORY) and brain access is implemented BE-side as automatic groundInBrain grounding, not as a m

### brain/shinrai_gbrain/backends.py
- `stale-comment` (line 8 (vs 95-100)): The module docstring documents the rerank request body as {"query","documents","top_n"}, but the actual request (lines 95-100) also sends a "model":"shinrai-rerank" field. The documented contract is i

### brain/shinrai_gbrain/guards.py
- `stale-comment` (line 99-100): require_facts docstring (lines 99-100) states 'Garbage -> 422 (the producer is OUR BE; a malformed batch means a bug)', but the source_ref handling at lines 122-124 does NOT 422 on an invalid source_r

### brain/shinrai_gbrain/nsstore.py
- `dead-code` (line 160-186, 210-211): _GRAPH_SCHEMA (lines 162-186) and the graph_enabled()-gated executescript (lines 210-211) create brain_nodes/brain_edges tables, but nsstore.py exposes NO method to read or write them — the only consu
- `unused-symbol` (line 94): MemFactRow.score field (line 94, `score: float | None = None`) is never populated by any NsStore method: mem_fetch (lines 482-486) and list_facts (lines 510-514) construct MemFactRow without score, an
- `stale-comment` (line 14-20): Module docstring (lines 14-16) and the lock comment (lines 38-40) describe only the chunks/FTS doc lane; the file now also carries the mem_facts memory-v2 lane and the graph DDL. The class docstring '

### brain/shinrai_gbrain/server.py
- `unused-symbol` (line 16): import numpy as np (line 16) is never referenced in server.py — no `np.` usage exists (grep-confirmed). Query/content vectors come from embed.embed() and pass straight through to the store with no num
- `duplicate` (line 225-254 vs 335-357): The retrieve→fuse→fetch→rerank→assemble pipeline in /search (lines 225-254) and /memory/recall (lines 335-357) is near-identical: dense lane with EmbedUnavailable honest-degrade, bm25 lane, rrf_fuse, 
- `over-complex` (line 120): Table rows set chunk_index=len(rows) (line 120), which can collide with a real chunk's chunk_index. chunk_id stays unique ({doc}:table:{ti} vs {doc}:chunk:{idx}) so it is not a DB-uniqueness bug, but 

### events/protocol.ts
- `stale-comment` (line 337-339): Orphaned/misplaced JSDoc block. Lines 337-339 ("EMIT: BE after a tool effect lands (agent acts → cockpit updates)... target/payload are action-specific") describe UiControlEvent, but are physically at

### frontend/src/app/(shell)/[product]/assistant/page.tsx
- `unused-symbol` (line 57-60): `heroSuggestions` (lines 57-60, useMemo over starterSuggestions) is computed but the hero block at lines 258-268 maps over `heroSuggestions` — actually used. NOT cruft. (Verified used at line 258.)
- `stale-comment` (line 67, 93, 104, 127): Five `// eslint-disable-line react-hooks/exhaustive-deps` suppressions (lines 67, 93, 104, 127) hide that `opts`, `messages`, `openChat`, `startNewChat`, `refreshChats` are real deps omitted from the 

### frontend/src/app/(shell)/[product]/brain/page.tsx
- `duplicate` (line 34-38 and 54-58): The actions array (lines 34-38) and the suggestions array (lines 54-58) are byte-identical literals — same three {label, prompt} entries (agentBrainGap, dockExplainChunk, dockFindContradictions). They

### frontend/src/app/(shell)/[product]/calendar/page.tsx
- `stale-comment` (line 51-56): The useMemo for apiOpts (lines 53-56) returns a brand-new object literal {token, product} on every render where session is truthy and the deps changed; the comment claims referential stability. It IS 
- `duplicate`: The week-window filter predicate is duplicated: weekEvents in this file (lines 60-63: s >= weekStart && s < addDays(weekStart,7)) reimplements the exact same range filter that WeekGrid already perform

### frontend/src/app/(shell)/[product]/email/page.tsx
- `stale-comment` (line 115): Variable shadowing: the params effect declares `const thread = params.get('thread')` which shadows the component's `thread` state (InboxThreadDetail | null). The local string `thread` is only used ins

### frontend/src/app/(shell)/[product]/settings/page.tsx
- `stale-comment` (line 19-24): The comment at lines 19-20 claims apiOpts is the render-loop guard ('apiOpts must be referentially stable or every effect depending on it refetches forever'), but no effect or callback actually depend

### frontend/src/app/api/dev-login/route.ts
- `stale-comment` (line 22-23): Lines 22-23 comment ("Mint a rich token (tid present) so the new requireAuth + tenantOf/principalOf treat it cleanly... Legacy consumers that only looked at sub still see the tenant id") implies prd p

### frontend/src/app/login/page.tsx
- `unused-symbol` (line 50): The response is typed with `displayName?: string` but the field is never read or stored into the session (setSession at lines 51-57 omits it). Either the session should carry it or the type annotation
- `duplicate` (line 35-91): submit (35-64) and submitDev (66-91) are near-identical: same setBusy/setError/try/catch/finally scaffold, same setSession+router.replace(productPath(...,'assistant')) tail. The two handlers could sha
- `stale-comment` (line 22, 216): Comment says 'kept for continuity with SHINRAI_ALLOW_DEV_LOGIN' and 'only useful when the BE allows dev login', but submitDev posts to the local Next route /api/dev-login (route.ts), not the BE — the 

### frontend/src/components/brain/BrainSearch.tsx
- `dead-code` (line 126-127): r.bbox ?? null on the PageEvidence bbox prop is redundant: the surrounding JSX is already gated by `r.bbox &&` (line 126), so r.bbox is always truthy here and the `?? null` fallback can never execute.

### frontend/src/components/calendar/EventModal.tsx
- `stale-comment` (line 19-23): Function named todayISO() actually returns TOMORROW's date: it does d.setDate(d.getDate() + 1) before formatting. The name (and any reader's expectation) says 'today' but the value is today+1. Either 

### frontend/src/components/dock/AssistantDock.tsx
- `stale-comment` (line 104): Line 104 eslint-disable comment claims 'openDock is stable enough for toggle' but the effect deps are [open]; openDock closes over open/hydrated/listChats etc. and is recreated each render. The justif
- `over-complex` (line 107): opts is recreated as a new object literal on every render (line 107), defeating the always-truthy guards at 382 and 387 and forcing the disabled/onAttach conditionals to be effectively constant. Could
- `dead-code` (line 351): onCitationClick={() => undefined} passed to AgentThread (line 351) makes all citation [n] clicks in the dock no-ops — the bbox TRUST overlay (PageEvidence) does not function inside the dock. If intent

### frontend/src/components/education/ExamRecords.tsx
- `unused-symbol` (line 16): The `answer` field on the `ExamQuestion` interface is declared but never read anywhere in this file. The published-exam render (lines 107-125) shows only stem/question, choices, and points. The field 

### frontend/src/components/education/GradingCockpit.tsx
- `dead-code` (line 92-99): The entire `.filter(...)` on the grades list (lines 92-99) is dead logic: the predicate is short-circuited by `|| true`, so it never filters anything. Both the `gradeMeta(g).submission === selected.fi
- `stale-comment`: The TSDoc header (lines 8-11) says committed grades 'read back from the ns-gated files store (kind:"grade")' and implies the cockpit reviews grades for a selection, but the `selected` prop is rendered

### frontend/src/components/email/EmailShell.tsx
- `over-complex` (line 281-299): The triage rail reads triage data via (t as any).triage repeated 6 times (lines 281,285,287,291,293,295). InboxThreadSummary should carry an optional triage field so the cast is unnecessary; the repea
- `stale-comment` (line 167-179): Comment on lines 167-171 and 176-179 describes the iframe as the "primary defense" / "strong iframe sandbox" and downplays the regex strip as "basic client-side stripping ... For stronger guarantees w

### frontend/src/components/files/FilesView.tsx
- `stale-comment` (line 3-8): Header comment says 'FilesTable + UploadDropzone (P8·7 slice 2)' but there is no FilesTable or UploadDropzone component — the table and dropzone are inlined into this single FilesView component. The n

### frontend/src/components/google/GoogleConnectPanel.tsx
- `unused-symbol` (line 17, 22-32, interface vs component): onConnected prop is declared in GoogleConnectPanelProps (line 17) with a doc comment 'Called after successful connect detection (parent may refresh data)', but it is NOT destructured in the component 
- `unused-symbol` (line 14, 64, 110-112): title prop is destructured and rendered (lines 64, 110-112) but no caller ever passes it — all four call sites (settings, calendar, meetings, EmailShell) pass only description and variant. Combined wi
- `unused-symbol` (line 24, coreClient.ts:351): redirect_uri_alternate is set in FALLBACK_HINT (line 24) and exists in the GoogleOAuthSetupHint type, but the component never reads/renders it (it renders redirect_uri, redirect_uris_recommended, java
- `stale-comment` (line 12-13): The 'description' prop doc says 'email vs calendar copy' but the prop is generic free text used by email, calendar, meetings, and settings — mildly misleading, minor.

### frontend/src/components/meetings/MeetingsView.tsx
- `duplicate` (line 56,77,98,226,231): `minutes` state is a redundant derived subset of `allFiles`. It is set in both refresh() (line 77) and refreshLocal() (line 98) as allFiles.filter(f => f.kind === 'minutes'), and then minutesFor() (li
- `over-complex` (line 226,231): minutesFor(minutes, selected.event_id) is computed twice in the render path — once for the length check (line 226) and once for the map (line 231) — re-parsing every file's meta JSON twice per render.
- `duplicate` (line 75-83,96-104): The files+approvals fetch-and-set block is duplicated verbatim between refresh() (lines 75-83) and refreshLocal() (lines 96-104): same Promise.allSettled handling, same setAllFiles/setMinutes, same ap

### frontend/src/components/shell/DockLauncher.tsx
- `unused-symbol` (line 9): DOCK_TOGGLE_EVENT is imported on line 9 but never referenced in this component. The button calls toggleAssistantDock() (which internally dispatches DOCK_TOGGLE_EVENT), and the effect listens only for 

### frontend/src/components/shell/GlobalSearch.tsx
- `stale-comment` (line 247-268): `show: true` is hardcoded on the page/chat/knowledge/file column entries (lines 247-255) and then immediately filtered by `.filter((c) => c.show)` on line 268. The constant-true `show` fields plus the
- `unused-symbol` (line 91-97): OmnisearchEmailHit.message_id exists in the type but the email FlatHit uses `id: m.thread_id` (line 92-93). Not a bug, but message_id is never read anywhere in this component despite the type being im

### frontend/src/components/sources/SourcesPanel.tsx
- `dead-code` (line 89-104): VerdictBadge component is defined but never used anywhere in the codebase (grep confirms the only occurrence is its own definition). It was superseded by TrustScoreBadge (imported line 6, used line 60

### frontend/src/components/trace/AgentThread.tsx
- `unused-symbol` (line 240-253): `useEmptyTurn` (exported hook) is defined and exported but imported nowhere in the codebase (grep across src and the whole repo returns only its definition). Dead export.
- `stale-comment` (line 408 (prop), 413 (void turnId)): `void turnId;` plus the `turnId` prop on ClarifyCard exist only to suppress an unused-var lint — turnId is never used inside ClarifyCard. The prop is passed at line 223 but consumed nowhere; either dr

### frontend/src/components/ui/Modal.tsx
- `stale-comment` (line 3-4): The doc comment claims "body scroll stays frozen by the shell (no body scroll by doctrine)" but this component does nothing to lock/freeze body scroll — it neither sets overflow on body nor depends on

### frontend/src/components/ui/NavIcons.tsx
- `duplicate` (line 51-67): NavIconSearch (lines 60-67) and NavIconBrain (lines 51-58) render byte-identical SVGs (a circle + diagonal line / magnifier glyph). Same markup duplicated under two names; one could alias the other or
- `unused-symbol` (line 79-86): NavIconBell is exported (lines 79-86) but not registered in the NAV_ICONS map (lines 116-127), so unlike every other icon it cannot be reached through the NavIcon dispatcher and is reachable only via 
- `duplicate` (line 131): NavIcon wrapper (line 131) hardcodes 'h-4 w-4' even though each icon component already defaults its className to 'h-4 w-4' (e.g. line 5). The size literal is duplicated between dispatcher and componen

### frontend/src/lib/coreClient.ts
- `duplicate` (line 558): answerClarify spreads ...headers(opts) and then re-sets "Content-Type": "application/json", but headers() already sets that exact header (line 18). The override is a redundant no-op.
- `duplicate` (line 134-138, 156-160, 292-296): The octet-stream header block { Authorization, [PRODUCT_HEADER], 'Content-Type': 'application/octet-stream' } is hand-duplicated verbatim three times (ingestFile, transcribeAudio, uploadMeetingAudio) 

### frontend/src/lib/i18n.ts
- `unused-symbol` (line 17-21, 25-26): Password-login strings (`email`, `password`, `signIn`, `signUp`, `demoCredentials`, `authEmail`, `authPassword`, plus the literal demo credential `user@shinrai.shristyverse.com / password123`) describ
- `stale-comment` (line 60): `stubPage: "Coming in the next vertical slice"` (and ja line 408 「次の垂直スライスで提供予定」) is a placeholder/dev-scaffold string. Per project status all FE pages are shipped (P8/P9 complete), so this 'coming so
- `duplicate` (line 245, 149, 72): `jumpToToday: "Today"`, `todayMeetings: "Today"`, and `today: "Today"` all carry the identical English value (ja: 今日/今日/今日). Three distinct keys for the same surface label — consolidatable, though dis

### frontend/src/middleware.ts
- `duplicate` (line 5-14, 31-43): The eight legacy route paths are declared twice and must be kept in sync by hand: once as keys of LEGACY_CORP (lines 6-13) and again as literal strings in config.matcher (lines 34-41). If a route is a

### ingest/shinrai_ingest/adapters/liteparse_text.py
- `dead-code` (line 95-134): find_phrase_boxes() (lines 95-134, ~40 lines including the adjacent-merge window logic) is never called by any production code path. grep shows it is referenced ONLY from tests/test_liteparse_text.py 
- `duplicate` (line 185): Redundant local re-import of pypdfium2: 'import pypdfium2 as pdfium' at line 185 inside _parse_image_via_ocr duplicates the module-level import at line 26 (which is already used by _guard_pdf_pixels a
- `stale-comment` (line 8-12): The class docstring (line 8-12) and _engine() comment (line 171) describe the bundled-Tesseract OCR fail-closed doctrine ('A11'), but the standalone-image path _parse_image_via_ocr (line 176) and the 
- `over-complex` (line 293-296): In the text_items loop, the OCR-confidence check (line 293, sets ocr_seen) runs for every item even after len(regions) >= MAX_REGIONS short-circuits region appending at line 295-296. Past the cap the 

### ingest/shinrai_ingest/adapters/odl_tables.py
- `stale-comment` (line 211-213): Comment on lines 211-212 says 'the markdown/raw_text scrub below does NOT cover rows[][]' implying a gap, but line 213 directly above DOES scrub_nul every cell, and markdown/raw_text on lines 222-223 
- `over-complex` (line 140-152): _extract_table_rows sources row candidates from both node['rows'] and node['kids'] (line 142), then has a recursive elif branch (150-151) for arbitrary intermediate node types, while _cells_from_nodes

### ingest/shinrai_ingest/chunker.py
- `unused-symbol` (line 39-41): `token_count` property (a char-count, per the docstring) is defined on Chunk but is not emitted in the /ingest payload (server.py serializes index/content/primary_content/char_start/char_end/page_star

### ingest/shinrai_ingest/coords.py
- `unused-symbol` (line 61-66): points_to_pixels (lines 61-66) has no caller within this module; the docstring says it exists 'for crops / overlay rendering'. If overlay/crop code does not import it, it is dead. Note it is also the 

### ingest/shinrai_ingest/server.py
- `stale-comment` (line 1-3): Module docstring says "FastAPI :8209" but the package docstring/plan elsewhere and INGEST-PLAN reference :8210/:8211 sidecars; the chunks[] shape documented in the docstring (lines 4-5) also omits pri
- `over-complex` (line 72-74): field() returns vals[0] for a single value, else (vals or None) — i.e. the raw list on duplicate fields or None when empty. This relies on require_ns/the file-type check downstream to reject lists. It

## Cruft by kind
- stale-comment: 43
- duplicate: 27
- unused-symbol: 24
- over-complex: 16
- dead-code: 15
- unused-dep: 1