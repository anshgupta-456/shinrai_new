/**
 * routes/chats.ts — the ns-gated chat store route (6-pt pattern: requireAuth →
 * open(tenant, product) → no-store → in-ns CRUD).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Every handler:
 *   - runs behind `requireAuth` (tenant = the verified `res.locals.userId`),
 *   - derives `product` ONLY from the X-Shinrai-Product header (default-DENY),
 *   - opens a handle locked to (tenant, product) — NO ns value comes from the body,
 *   - sets `Cache-Control: no-store` (tenant-private; a 304 would leak stale data),
 *   - 404-as-separation: a getX/rename/delete for an id outside THIS ns behaves
 *     exactly like a missing id (null → 404; 0 rows). We never confirm existence
 *     across the wall.
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getDb } from "../db/shinraiDb.ts";
import { openNs } from "../lib/nsDb.ts";
import { sse } from "../events/emitter.ts";
import {
    AgentRuntimeUnavailable,
    loadPersona,
    runChatTurn,
    runtimeFor,
} from "../lib/agentRuntime.ts";
import { ensureHermesRuntime, HermesSkuWarmError } from "../lib/hermesSkuWarm.ts";
import { groundInBrain } from "../lib/brainClient.ts";
import { localeGate, webGate } from "../lib/turnGates.ts";
import { loadOcrPageImages } from "../lib/ocrPageVision.ts";
import { briefingBlock, getBriefingCached } from "../lib/connectors/briefing.ts";
import { actionsBlock } from "../lib/actions/assistantBlock.ts";
import { listActions as listOpenActions } from "../lib/actions/service.ts";
import { rubricGuidanceBlock } from "../lib/rubricLearning.ts";
import { transcribeSheetPages, visionTranscriptBlock } from "../lib/educationVision.ts";
import { episodicBlock, handoverBlock, workspaceBlock, maybeSummarize, recallSemantic } from "../lib/memory.ts";
import { llmComplete } from "../lib/llm.ts";
import { planTurn } from "../lib/conductor.ts";
import { runSilChatTurn, silConfigured, SilUnavailable } from "../lib/silClient.ts";
import {
    armTurn,
    detectSearchIntent,
    detectToolHeavyIntent,
    DualOrchestratorError,
    ownerForRecipe,
    selectRecipeForChatTurn,
    silOrchestratorEnabled,
} from "../lib/silStrangler.ts";
import {
    isLocalFirst,
    LocalFirstConfigError,
    openLocalChatStore,
    buildConversationHistory,
    priorTurnsForHistory,
    type LocalChatStore,
} from "../lib/localFirst/index.ts";

/** UI chrome locale (the FE's EN/JA toggle) — drives ALL assistant answer language.
 *  Injected each turn so the model writes entirely in EN or JA per the user's
 *  language setting (see persona LANGUAGE POLICY). Fail-closed to "en". */
function parseTurnLocale(raw: unknown): "en" | "ja" {
    return raw === "ja" ? "ja" : "en";
}

/**
 * Web-intent heuristic. SUPERSEDED as a gate: it no longer enables web on its own.
 *
 * The 2026-07-02 directive ("web should be always enabled or auto-enabled whenever
 * the query needs it") was reversed — web is now strictly operator-controlled and
 * defaults OFF. This function survives only as an INPUT to the conductor's plan,
 * which still decides local GBrain grounding; the returned boolean never reaches
 * the web gate. See the webEnabled assignment for the full rationale.
 */
function detectWebIntent(message: string): boolean {
    const m = message.toLowerCase();
    // Explicit web asks (EN + JA).
    if (/\b(search|google|look up|browse|online|internet|web)\b/.test(m)) return true;
    if (/検索|調べ|ネット|オンライン|ウェブ|web/i.test(message)) return true;
    // Current/live/external-world signals the on-prem brain cannot hold.
    if (/\b(latest|current|today|todays|right now|live|breaking|news|stock|stocks|price|prices|weather|exchange rate|forecast|score|release|released|version|recent)\b/.test(m)) return true;
    if (/最新|現在|今日|ニュース|株価|為替|天気|相場|レート/.test(message)) return true;
    return false;
}

// function shouldPreGroundInBrain(chatId: string, message: string): boolean {
//     if (/^dock-(files|brain)(?:-|$)/.test(chatId)) return true;

//     const normalized = message.trim().toLowerCase();
//     if (!normalized) return false;
//     if (
//         /\b(reply|respond|answer)\s+with\s+exactly\b/.test(normalized) ||
//         /\b(exactly|only|nothing else)\b/.test(normalized)
//     ) {
//         return false;
//     }

//     const knowledgeIntent =
//         /\b(summarize|summary|explain|search|find|cite|citation|source|sources|document|file|pdf|contract|knowledge|brain|evidence|grounded|reference)\b/i;
//     const japaneseKnowledgeIntent =
//         /要約|説明|検索|探し|根拠|出典|引用|文書|資料|ファイル|契約|知識|ナレッジ|ブレイン/;
//     return knowledgeIntent.test(message) || japaneseKnowledgeIntent.test(message);
// }
function shouldPreGroundInBrain(chatId: string, message: string): boolean {
    if (/^dock-(files|brain)(?:-|$)/.test(chatId)) {
        return true;
    }

    const normalized = message.trim().toLowerCase();

    if (!normalized) {
        return false;
    }

    if (/^(hi|hello|hey|thanks|thank you|ok|okay)$/i.test(normalized)) {
        return false;
    }

    if (
        /\b(reply|respond|answer)\s+with\s+exactly\b/.test(normalized) ||
        /\b(exactly|only|nothing else)\b/.test(normalized)
    ) {
        return false;
    }

    return true;
}

/** Dock chats (`dock-{page}` / `dock-{page}-{id}`) run the cockpit persona, not assistant. */
function personaKeyForChat(chatId: string): string {
    const m = /^dock-([a-z]+)/.exec(chatId);
    if (!m) return "assistant";
    const page = m[1];
    const byPage: Record<string, string> = {
        email: "inbox",
        calendar: "calendar",
        grading: "grading",
        exams: "exams",
    };
    return byPage[page] ?? "assistant";
}

export function chatsRouter(): Router {
    const router = Router();

    /** Chat transcript store: local catalog.db when SHINRAI_LOCAL_FIRST=1, else Core ns DB.
     *  Runs/journal always stay on Core via openNs (separate B1 sub-slice). */
    function handleFor(req: Request, res: Response): LocalChatStore | ReturnType<typeof openNs> | null {
        const product = productOf(req, res);
        if (product === null) return null;
        res.setHeader("Cache-Control", "no-store");
        const tenant = tenantOf(res);
        if (isLocalFirst()) {
            try {
                return openLocalChatStore(tenant, product);
            } catch (err) {
                if (err instanceof LocalFirstConfigError) {
                    res.status(503).json({ error: err.code, message: err.message });
                    return null;
                }
                throw err;
            }
        }
        return openNs(tenant, product);
    }

    /** Runs journal handle — catalog.db when local-first, else Core shinrai.db. */
    function coreHandleFor(req: Request, res: Response) {
        const product = productOf(req, res);
        if (product === null) return null;
        res.setHeader("Cache-Control", "no-store");
        const tenant = tenantOf(res);
        if (isLocalFirst()) {
            try {
                return openLocalChatStore(tenant, product);
            } catch (err) {
                if (err instanceof LocalFirstConfigError) {
                    res.status(503).json({ error: err.code, message: err.message });
                    return null;
                }
                throw err;
            }
        }
        return openNs(tenant, product);
    }

    // GET /agent/chats — list all chats in this ns (newest first).
    router.get("/", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        res.json({ chats: h.listChats() });
    });

    // GET /agent/chats/:chat_id — one chat, or 404 (cross-ns id == missing id).
    router.get("/:chat_id", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getChat(req.params.chat_id);
        if (row === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ chat: row });
    });

    // POST /agent/chats — upsert a chat in this ns.
    router.post("/", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const body = (req.body ?? {}) as Record<string, unknown>;
        const chatId = body.chat_id;
        const title = body.title;
        if (typeof chatId !== "string" || chatId.length === 0) {
            res.status(400).json({ error: "bad_request", message: "chat_id required" });
            return;
        }
        const row = h.upsertChat({
            chat_id: chatId,
            title: typeof title === "string" ? title : "",
            last_turn_preview:
                typeof body.last_turn_preview === "string" ? body.last_turn_preview : undefined,
        });
        res.status(201).json({ chat: row });
    });

    // PATCH /agent/chats/:chat_id — rename; 404 if the id is not in this ns.
    router.patch("/:chat_id", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const title = (req.body ?? {})["title"];
        if (typeof title !== "string") {
            res.status(400).json({ error: "bad_request", message: "title required" });
            return;
        }
        const row = h.renameChat(req.params.chat_id, title);
        if (row === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ chat: row });
    });

    // GET /agent/chats/:chat_id/turns — the persisted transcript (ns-gated;
    // 404-as-separation when the chat is not in this ns).
    router.get("/:chat_id/turns", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        if (h.getChat(req.params.chat_id) === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        // Parse the stored TRUST chain here so the FE never sees raw JSON; a
        // corrupt value degrades to "no chips", never a broken page.
        const parseJsonArray = (raw: string): unknown[] => {
            if (!raw) return [];
            try {
                const v: unknown = JSON.parse(raw);
                return Array.isArray(v) ? v : [];
            } catch {
                return [];
            }
        };
        res.json({
            turns: h.listTurns(req.params.chat_id).map((t) => ({
                ...t,
                citations: parseJsonArray(t.citations),
                verifications: parseJsonArray(t.verifications),
            })),
        });
    });

    // DELETE /agent/chats/:chat_id — delete; 404 if not in this ns (0 rows).
    router.delete("/:chat_id", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const removed = h.deleteChat(req.params.chat_id);
        if (removed === 0) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.status(204).end();
    });

    // POST /agent/chats/:chat_id/turns — run ONE agent turn; response = the
    // ShinraiEvent SSE stream (run_started → text_delta*/thinking_delta*/tool_*
    // → message → run_finished | run_error). The chat must exist in THIS ns
    // (404-as-separation) BEFORE any runtime traffic. Runtime resolution is
    // fail-closed: an unconfigured product → 503, never a shared default.
    router.post("/:chat_id/turns", requireAuth, async (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const chatId = req.params.chat_id;
        const chat = h.getChat(chatId);
        if (chat === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const body = (req.body ?? {}) as Record<string, unknown>;
        const message = body.message;
        if (typeof message !== "string" || message.trim().length === 0) {
            res.status(400).json({ error: "bad_request", message: "message required" });
            return;
        }
        // Web access (founder directive 2026-07-02): the FE now defaults the globe
        // ON, and the BE additionally AUTO-enables when the query clearly needs
        // current/external info — so the assistant never dead-ends asking the user
        // to toggle the globe and resend. Only the query is ever sent to the web;
        // fetched content stays UNTRUSTED and tenant data never leaves the box.
        //
        // CONDUCTOR (Fugu-style): the E4B Worker plans the turn (web + grounding +
        // complexity) in one cheap call, upgrading the brittle keyword regexes to a
        // real classifier. Fail-soft — on any error it returns the regex heuristics.
        // WEB IS STRICTLY OPERATOR-CONTROLLED (founder directive, supersedes the
        // 2026-07-02 "web is always/auto" decision recorded in AGENTS.md).
        //
        // This used to be `body.web_enabled === true || plan.web`, so the conductor
        // could turn outbound web ON for a turn the operator had left the globe OFF
        // for. Outbound network access is the one capability a user should never get
        // by inference: on an on-prem appliance "the box reached the internet" must
        // be a decision someone made, not a classifier's guess about intent.
        // Now: the globe is the ONLY thing that enables web. Default off.
        //
        // The conductor still runs — it plans GROUNDING (plan.ground), which is
        // purely local GBrain retrieval and carries no egress. plan.web is retained
        // in the log only, so a divergence between what the planner would have done
        // and what the operator actually asked for stays observable.
        const heuristicWeb = detectWebIntent(message);
        const heuristicGround = shouldPreGroundInBrain(chatId, message);
        const plan = await planTurn(message, { web: heuristicWeb, ground: heuristicGround });
        const webEnabled = body.web_enabled === true;
        // eslint-disable-next-line no-console
        console.log(
            `[conductor] plan source=${plan.source} web_suggested=${plan.web} ground=${plan.ground} complexity=${plan.complexity} — web_enabled=${webEnabled} (globe is the sole authority)`,
        );
        // FE chrome locale (EN/JA toggle) — drives all assistant answer language
        // (see localeGate + persona LANGUAGE POLICY).
        const turnLocale = parseTurnLocale(body.locale);
        const product = productOf(req, res);
        if (product === null) return;
        const personaKey = personaKeyForChat(chatId);

        // E0.4 — the cockpit's PINNED document (Grading's selected answer sheet,
        // Exams' selected source). Scopes grounding to that one document instead
        // of letting it compete with the whole namespace. Validated against the
        // run's own ns: an id this namespace does not own is DROPPED (grounding
        // silently widens) rather than forwarded — the body never widens reach,
        // exactly like `product` never comes from a body.
        const pinnedRaw = body.document_id;
        let pinnedDocumentId: string | undefined;
        if (typeof pinnedRaw === "string" && pinnedRaw.trim().length > 0) {
            const candidate = pinnedRaw.trim().slice(0, 128);
            try {
                // Use the ALREADY-BRANCHED handle, not openNs: under
                // SHINRAI_LOCAL_FIRST the file row lives in the workspace
                // catalog.db and Core's shinrai.db holds none, so validating
                // against openNs would find nothing and silently drop every pin
                // on the desktop plane — the feature dead with no log line.
                if (h.getFile(candidate) !== null) {
                    pinnedDocumentId = candidate;
                }
            } catch {
                pinnedDocumentId = undefined; // never break a turn over a hint
            }
        }


        // P5-M4 / P5-C7: one turn → one orchestrator (OAD-P5-3 Ruled A).
        const recipeId = selectRecipeForChatTurn({
            message,
            ground: plan.ground,
            toolHeavy: detectToolHeavyIntent(message),
            searchIntent: detectSearchIntent(message),
        });
        const owner = ownerForRecipe(recipeId);
        const arm = armTurn(owner);
        // eslint-disable-next-line no-console
        console.log(
            `[sil-strangler] recipe=${recipeId} owner=${owner} flag=${silOrchestratorEnabled()}`,
        );

        // Pre-flight BEFORE the stream opens, so config failures stay plain
        // HTTP (fail-closed 503) and the FE can tell them from mid-run errors.
        if (owner === "hermes") {
            try {
                await ensureHermesRuntime(product);
                runtimeFor(product, { tenant: tenantOf(res) });
                loadPersona(personaKey);
            } catch (err) {
                const unavailable =
                    err instanceof AgentRuntimeUnavailable || err instanceof HermesSkuWarmError;
                res.status(unavailable ? 503 : 500).json({
                    error: unavailable ? "agent_runtime_unavailable" : "internal_error",
                });
                return;
            }
        } else if (!silConfigured()) {
            res.status(503).json({
                error: "sil_unavailable",
                message: "SIL_ORCHESTRATOR=1 but SIL_BASE_URL / SIL_INTEL_TOKEN unset",
            });
            return;
        }

        // P4·7 groundInBrain + M-A semantic recall + M2 workspace memory —
        // BEFORE the SSE stream opens because all three shape instructions.
        // They share no mutable state and are fail-soft, so run them together
        // to keep pre-stream latency bounded.
        // A1/A2: connector facts join the SAME pre-stream block fetch. It is
        // cached per-ns (60s) so a turn costs no upstream call, and the registry
        // isolates every connector — a dead Gmail token cannot break a turn.
        const [grounding, semantic, workspace, briefing] = await Promise.all([
            plan.ground
                ? groundInBrain(tenantOf(res), product, message, {
                      ...(pinnedDocumentId ? { documentId: pinnedDocumentId } : {}),
                  })
                : Promise.resolve(null),
            recallSemantic(tenantOf(res), product, message),
            workspaceBlock(tenantOf(res), product),
            getBriefingCached({ tenant: tenantOf(res), product }).catch(() => null),
        ]);
        const connectorCtx = briefing ? briefingBlock(briefing.items) : null;

        // A3 — the Action layer's grounding. READ-ONLY from the store: extraction
        // is never triggered by a chat turn (that would put connector latency on
        // the user's critical path). Same fenced/UNTRUSTED path as every other
        // context source below — one pipeline, one turn, one model.
        let actionCtx: ReturnType<typeof actionsBlock> = null;
        try {
            actionCtx = actionsBlock(listOpenActions(tenantOf(res), product, { limit: 200 }));
        } catch {
            actionCtx = null; // grounding is additive; never break the turn
        }

        // §5.1 rubric learning — the teacher's own past corrections (E-005,
        // recorded ns-gated in edu_rubric_adjustments) calibrate the grading
        // persona: "correct the weighting in session 1; session 2 starts
        // already knowing" (P9·6.2). Tenant-scoped BY CONSTRUCTION — the table
        // carries (tenant, product) in its PK, so one school's learned rubric
        // can never surface in another's turn (the P9·6.4 wall, kept out of
        // process-global hermes memory entirely). Grading persona only.
        let rubricGuidance: ReturnType<typeof rubricGuidanceBlock> = null;
        if (product === "education" && personaKey === "grading") {
            try {
                rubricGuidance = rubricGuidanceBlock(tenantOf(res), product);
            } catch {
                rubricGuidance = null; // calibration is additive; never break the turn
            }
        }

        let pageImages: Awaited<ReturnType<typeof loadOcrPageImages>> = [];
        if (grounding?.retrievalHits?.length) {
            try {
                // Only the retrieved pages of the top-ranked scans: every page of every scan among the hits buried
                // the text that answered (ocrPageVision.ts). Education keeps whole files — its grading turns read
                // full answer sheets, and that behaviour is measured (§3.2).
                pageImages = await loadOcrPageImages(
                    tenantOf(res),
                    product,
                    grounding.retrievalHits,
                    { scope: product === "education" ? "full" : "retrieved" },
                );
            } catch (err) {
                // eslint-disable-next-line no-console
                console.warn("[chats] OCR page vision skipped (text grounding still ships):", err);
            }
        }

        // E2.4 — a PHOTOGRAPHED answer sheet OCR could not read produces no
        // chunks, so no retrieval hits, so the block above loads nothing and
        // the agent is blind to a page the genius can actually see. That is the
        // JA-school case the whole feature exists for. When the teacher has
        // PINNED a document and no image for it arrived, load its pages
        // directly — the pin is an explicit human instruction to look at THIS
        // document, which does not depend on retrieval having found it.
        // TRUST is unchanged: the model reads the pixels, ingest still owns
        // every citation rectangle.
        if (
            pinnedDocumentId &&
            !pageImages.some((img) => img.document_id === pinnedDocumentId)
        ) {
            try {
                // A pin is an explicit "look at THIS file" — do not require the
                // row to already carry OCR source_kind (fresh .jpg/.pdf ingest
                // often has none until enrichment finishes). Force the image
                // lane so Education photographed sheets actually reach the VLM
                // (E-004 / E2.4).
                const pinned = await loadOcrPageImages(tenantOf(res), product, [
                    {
                        document_id: pinnedDocumentId,
                        page_start: 1,
                        source_kind: "image",
                        ocr_used: true,
                    },
                ]);
                if (pinned.length) pageImages = [...pageImages, ...pinned];
            } catch (err) {
                // eslint-disable-next-line no-console
                console.warn("[chats] pinned-document page vision skipped:", err);
            }
        }

        // §3.2 — INDEPENDENT handwriting reader. The genius reads the pixels
        // itself (supports_vision) and scored 90% / MAE 1.70 on E-004; the
        // shared Spark VLM alias reads handwriting better. It TRANSCRIBES; the
        // genius still grades (augment, never replace — the Qwopus doc→HTML
        // decision). Education only, default OFF until the §3.2 cohort gate
        // passes (>=95% item accuracy, MAE <=1.0). Advisory reading aid: not
        // evidence, not a citation source, no bboxes — gradeEvidence still
        // verifies against STORED document text (invariant 2).
        let visionRead: ReturnType<typeof visionTranscriptBlock> = null;
        if (product === "education" && pageImages.length) {
            try {
                visionRead = visionTranscriptBlock(await transcribeSheetPages(pageImages));
            } catch (err) {
                // eslint-disable-next-line no-console
                console.warn("[chats] education vision read skipped (turn unchanged):", err);
                visionRead = null;
            }
        }

        // P8·8 episodic + P9 team (handovers + workspace facts M2 foundation).
        // All UNTRUSTED. The god-mode assistant benefits most from the cross-page workspace view.
        let episodic: ReturnType<typeof episodicBlock> = null;
        let handovers: ReturnType<typeof handoverBlock> = null;
        try {
            episodic = episodicBlock(tenantOf(res), product, chatId);
            handovers = handoverBlock(tenantOf(res), product, personaKey);
        } catch {
            episodic = null;
            handovers = null;
        }

        // Transcript persistence (P8·7 slice 1): the user message lands before
        // the run; the assistant message lands in onAssistantFinal.
        // Local-first (B1): fail closed if the user turn cannot persist — durable-before-network.
        // Core path: store failure is isolated so a DB blip never blocks the turn.
        let chatTitle = chat.title;
        try {
            h.appendTurn(chatId, { role: "user", content: message });
            if (!chatTitle.trim()) {
                chatTitle = message.trim().slice(0, 120);
                h.upsertChat({ chat_id: chatId, title: chatTitle });
            }
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[chats] appendTurn(user) failed:", err);
            if (isLocalFirst()) {
                res.status(500).json({
                    error: "local_chat_persist_failed",
                    message: err instanceof Error ? err.message : "appendTurn failed",
                });
                return;
            }
        }

        // B4 wedge: local-first supplies prior transcript explicitly so Hermes
        // recall does not depend on SessionDB (history wins over SessionDB hydrate).
        let conversationHistory:
            | ReadonlyArray<{ role: "user" | "assistant"; content: string }>
            | undefined;
        if (isLocalFirst()) {
            try {
                const all = h.listTurns(chatId);
                conversationHistory = buildConversationHistory(priorTurnsForHistory(all));
            } catch (err) {
                // eslint-disable-next-line no-console
                console.error("[chats] local history build failed:", err);
                res.status(500).json({ error: "local_chat_history_failed" });
                return;
            }
        }

        const emitter = sse(res);
        // Capture the reasoning stream for storage (labelled, never shown raw).
        // A first-class emitter tap (was a monkey-patch of emit) — accumulate thinking_delta.
        let thinkingAcc = "";
        emitter.onEmit((ev) => {
            if (
                ev &&
                (ev as { type?: string }).type === "thinking_delta" &&
                typeof (ev as { delta?: unknown }).delta === "string" &&
                thinkingAcc.length < 256_000
            ) {
                thinkingAcc += (ev as { delta: string }).delta;
            }
        });
        try {
            // The run drives + journals in the background (its lifecycle is now
            // decoupled from this socket — DURABLE-RUN-PLAN §2). We don't retain the
            // handle: disconnect no longer aborts, and explicit Stop hits the run by id.
            if (owner === "sil") {
                arm.startSil();
                void runSilChatTurn({
                    tenantId: tenantOf(res),
                    product,
                    userId: tenantOf(res),
                    chatId,
                    message,
                    locale: turnLocale,
                    emitter,
                    onAssistantFinal: (content) => {
                        try {
                            h.appendTurn(chatId, {
                                role: "assistant",
                                content,
                                persona: personaKey,
                                thinking: thinkingAcc,
                            });
                        } catch (err) {
                            // eslint-disable-next-line no-console
                            console.error("[chats] appendTurn(assistant/sil) failed:", err);
                        }
                        h.upsertChat({
                            chat_id: chatId,
                            title: chatTitle,
                            last_turn_preview: content.slice(0, 200),
                        });
                        maybeSummarize(tenantOf(res), product, chatId);
                    },
                }).catch((err) => {
                    // eslint-disable-next-line no-console
                    console.error("[chats] SIL turn failed:", err);
                });
            } else {
                arm.startHermes();
                runChatTurn({
                    product,
                    tenant: tenantOf(res),
                    chatId,
                    message,
                    personaKey,
                    emitter,
                    grounding,
                    // webGate + localeGate near the end (recency). Formatting /
                    // viz affordances stay in the persona (early). runChatTurn
                    // appends GROUNDED TASK after this when sources were retrieved,
                    // so the last tokens are the task, not chart titles.
                    extraInstructions: [semantic?.block, episodic?.block, handovers?.block, workspace?.block, rubricGuidance?.block, connectorCtx?.block, actionCtx?.block, visionRead?.block, webGate(webEnabled), localeGate(turnLocale)].filter(Boolean).join("\n\n") || null,
                    // The IRONCLAD half of the gate: ride web_enabled into the run body
                    // so the runtime overlay refuses web tools fail-closed when off
                    // (the instruction gate above is probabilistic; this is the wall).
                    webEnabled,
                    conversationHistory,
                    pageImages: pageImages.length ? pageImages : undefined,
                    onAssistantFinal: (content, trust) => {
                        try {
                            h.appendTurn(chatId, {
                                role: "assistant",
                                content,
                                persona: personaKey,
                                thinking: thinkingAcc,
                                // The TRUST chain rides WITH the turn. Without it a
                                // reloaded chat rebuilds citations: [], so every [n]
                                // chip is disabled and clicking one does nothing.
                                citations: trust?.citations.length
                                    ? JSON.stringify(trust.citations)
                                    : "",
                                verifications: trust?.verifications.length
                                    ? JSON.stringify(trust.verifications)
                                    : "",
                            });
                        } catch (err) {
                            // eslint-disable-next-line no-console
                            console.error("[chats] appendTurn(assistant) failed:", err);
                        }
                        h.upsertChat({
                            chat_id: chatId,
                            title: chatTitle,
                            last_turn_preview: content.slice(0, 200),
                        });
                        maybeSummarize(tenantOf(res), product, chatId);
                    },
                });
            }
        } catch (err) {
            // Late failure after headers — terminal frame on the open stream.
            const dual = err instanceof DualOrchestratorError;
            const silDown = err instanceof SilUnavailable;
            emitter.emit({
                type: "run_error",
                code: dual ? "dual_orchestrator" : silDown ? "sil_unavailable" : "internal",
                message: err instanceof Error ? err.message : "internal error",
            });
            emitter.close();
            return;
        }
        const memItems: Array<{ kind: string; preview: string }> = [];
        if (semantic) memItems.push({ kind: "semantic", preview: semantic.preview });
        if (episodic) memItems.push({ kind: "episodic", preview: episodic.preview });
        if (handovers) memItems.push({ kind: "handover", preview: handovers.preview });
        if (workspace) memItems.push({ kind: "workspace", preview: workspace.preview });
        if (rubricGuidance) memItems.push({ kind: "rubric", preview: rubricGuidance.preview });
        if (memItems.length) {
            emitter.emit({
                type: "memories_used",
                count: memItems.length,
                items: memItems,
            });
        }
        // DURABLE-RUN-PLAN §2: a premature socket close (the user navigated away
        // or reloaded) NO LONGER aborts the run. The run keeps executing in hermes
        // and the BE keeps consuming + journaling it into run_events; the emitter
        // self-no-ops on socket close (see SseEmitter). A reconnecting client
        // replays from the journal via GET …/runs/:run_id/events?after_seq=N. The
        // run is still bounded by TURN_TIMEOUT_MS, and an explicit Stop hits
        // POST …/runs/:run_id/stop. (Tab-close must NOT cancel — that is the point.)
    });


    // POST /agent/chats/:chat_id/suggest — 3 short follow-up suggestions
    // conditioned on the recent transcript (dynamic suggestions UX, founder
    // directive 2026-06-11). Best-effort: any failure → empty list, never 5xx.
    router.post("/:chat_id/suggest", requireAuth, async (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const chatId = req.params.chat_id;
        if (h.getChat(chatId) === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const body = (req.body ?? {}) as Record<string, unknown>;
        const uiLocale = parseTurnLocale(body.locale);
        const turns = h.listTurns(chatId).slice(-6);
        if (turns.length === 0) {
            res.json({ suggestions: [] });
            return;
        }
        const prod = productOf(req, res);
        if (prod === null) return;
        let memoryCtx = "";
        try {
            const ep = episodicBlock(tenantOf(res), prod, chatId);
            if (ep) memoryCtx = `${ep.block}\n\n`;
        } catch {
            memoryCtx = "";
        }
        const transcript =
            memoryCtx +
            turns.map((t) => `${t.role}: ${t.content.slice(0, 700)}`).join("\n");
        const productHint =
            prod === "education"
                ? "Product: Education (grading, exams, knowledge)."
                : "Product: Corporate (email, calendar, meetings, files, knowledge).";
        try {
            // FAST LANE: follow-up suggestions are low-stakes + user-visible after every
            // turn — Qwopus (~100 tok/s) so chips appear in ~1-2s, not ~10s on the 26B.
            const uiLang =
                uiLocale === "ja"
                    ? "Japanese (日本語) — the UI chrome locale"
                    : "English — the UI chrome locale";
            const content = await llmComplete(
                [
                    {
                        role: "user",
                        content:
                            `${productHint}\nGiven this assistant conversation, propose 3 SHORT follow-up ` +
                            "suggestions the user would plausibly tap next. Write EVERY label and prompt in " +
                            `${uiLang}, regardless of the transcript language — these are UI chips, not chat replies. ` +
                            "Each item: label (≤9 words, chip text) and prompt (1–2 actionable sentences " +
                            "the user would send — include tool/moat hints when a write is implied). " +
                            'Respond ONLY {"suggestions":[{"label":"…","prompt":"…"},…]}.\n\n' +
                            transcript,
                    },
                ],
                { fast: true, json: true, maxTokens: 2048, temperature: 0.4, timeoutMs: 25_000 },
            );
            const m = /\{[\s\S]*\}/.exec(content);
            const parsed = m ? (JSON.parse(m[0]) as { suggestions?: unknown }) : null;
            const raw = parsed?.suggestions;
            const suggestions: { label: string; prompt: string }[] = [];
            if (Array.isArray(raw)) {
                for (const item of raw) {
                    if (typeof item === "string" && item.trim()) {
                        const t = item.trim();
                        suggestions.push({ label: t, prompt: t });
                    } else if (
                        item &&
                        typeof item === "object" &&
                        typeof (item as { label?: unknown }).label === "string"
                    ) {
                        const label = (item as { label: string }).label.trim();
                        const prompt =
                            typeof (item as { prompt?: unknown }).prompt === "string"
                                ? (item as { prompt: string }).prompt.trim()
                                : label;
                        if (label) suggestions.push({ label, prompt: prompt || label });
                    }
                    if (suggestions.length >= 3) break;
                }
            }
            res.json({ suggestions });
        } catch {
            res.json({ suggestions: [] });
        }
    });

    // ── durable runs (DURABLE-RUN-PLAN §4): survive a page change ──────────────
    // The newest active run for a chat — the FE asks on mount to decide whether to
    // resume. Local-first → catalog.db; else Core shinrai.db (ns-gated).
    router.get("/:chat_id/active-run", requireAuth, (req, res) => {
        const h = coreHandleFor(req, res);
        if (!h) return;
        const run = h.getActiveRunForChat(req.params.chat_id);
        res.json({
            run: run
                ? { run_id: run.run_id, status: run.status, started_at: run.started_at, persona: run.persona }
                : null,
        });
    });

    // Resumable event stream: replay run_events since after_seq (the FE passes 0 to
    // fully rebuild the turn — the reducer is additive), then poll-tail the journal
    // until the run reaches a terminal status. The journal is the single source of
    // truth, so this NEVER touches hermes and is safe to open from any page. Each
    // replayed frame is re-stamped with its RUN-LEVEL seq (the durable cursor, not
    // the per-connection emitter seq). ns-gated: unknown/foreign run_id → 404.
    router.get("/:chat_id/runs/:run_id/events", requireAuth, async (req, res) => {
        const h = coreHandleFor(req, res);
        if (!h) return;
        const runId = req.params.run_id;
        const run = h.getRun(runId);
        if (run === null || run.chat_id !== req.params.chat_id) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const afterRaw = Number(req.query.after_seq);
        let after = Number.isFinite(afterRaw) && afterRaw >= 0 ? Math.floor(afterRaw) : 0;
        sse(res); // SSE headers (no-store, keep-alive); we write frames directly below
        let alive = true;
        res.on("close", () => {
            alive = false;
        });
        const TERMINAL = new Set(["run_finished", "run_error"]);
        const POLL_MS = 500;
        const deadline = Date.now() + 15 * 60 * 1000; // never tail forever (fail-closed)
        const writeRows = (rows: Array<{ seq: number; payload_json: string; created_at: string }>): boolean => {
            let sawTerminal = false;
            for (const r of rows) {
                if (!alive) break;
                let frame: Record<string, unknown>;
                try {
                    frame = JSON.parse(r.payload_json) as Record<string, unknown>;
                } catch {
                    after = r.seq;
                    continue;
                }
                frame.seq = r.seq; // the durable run-level cursor
                frame.ts = r.created_at;
                res.write(`data: ${JSON.stringify(frame)}\n\n`);
                after = r.seq;
                if (typeof frame.type === "string" && TERMINAL.has(frame.type)) sawTerminal = true;
            }
            return sawTerminal;
        };
        try {
            let done = writeRows(h.getRunEventsSince(runId, after));
            if (!done) {
                const cur = h.getRun(runId);
                done = cur === null || cur.status !== "active";
            }
            while (alive && !done && Date.now() < deadline) {
                await new Promise((r) => setTimeout(r, POLL_MS));
                if (!alive) break;
                if (writeRows(h.getRunEventsSince(runId, after))) {
                    done = true;
                    break;
                }
                const cur = h.getRun(runId);
                if (cur === null || cur.status !== "active") done = true;
            }
            // Reader deadline hit while the run is still 'active' → self-heal so the
            // next reconnect doesn't re-arm a dead poll (the boot reaper is primary).
            if (alive && !done && h.getRun(runId)?.status === "active") {
                try {
                    h.updateRunTerminal(runId, "error", "deadline", "resume reader deadline reached");
                } catch {
                    /* best-effort */
                }
            }
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[chats] resume stream failed:", err);
        } finally {
            res.end();
        }
    });

    // Explicit Stop: cancel the run in hermes (the BE's still-running consume loop
    // then sees run.cancelled, journals it + flips runs.status). Tab-close does NOT
    // reach here — only a deliberate Stop cancels. ns-gated: foreign run_id → 404.
    router.post("/:chat_id/runs/:run_id/stop", requireAuth, async (req, res) => {
        const h = coreHandleFor(req, res);
        if (!h) return;
        const run = h.getRun(req.params.run_id);
        if (run === null || run.chat_id !== req.params.chat_id) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const product = productOf(req, res);
        if (product === null) return;
        try {
            // Tenant-homed when configured — the stop must reach the SAME
            // runtime the run started on (P9·6.4 per-tenant homes).
            const target = runtimeFor(product, { tenant: tenantOf(res) });
            await fetch(`${target.baseUrl}/v1/runs/${run.hermes_run_id || run.run_id}/stop`, {
                method: "POST",
                headers: { Authorization: `Bearer ${target.key}` },
                signal: AbortSignal.timeout(10_000),
            });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[chats] stop run failed (best-effort):", err);
        }
        res.json({ ok: true });
    });

    return router;
}
