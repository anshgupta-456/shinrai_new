/**
 * routes/inbox.ts — read-only Gmail thread list/detail (ns-gated).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router, type Request, type Response } from "express";
import { getDb } from "../db/shinraiDb.ts";
import { openNs } from "../lib/nsDb.ts";
import { openCredentialStore, openMirrorStore, type MirrorStore } from "../lib/localFirst/index.ts";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getGoogleAccessToken, GoogleNotConnectedError } from "../lib/google/client.ts";
import * as gmail from "../lib/google/gmail.ts";
import { forgetInboxThread, upsertThreadDetail } from "../lib/google/sync.ts";
import {
    overviewFromCache,
    overviewMatchesLocale,
    parseUiLocale,
    summarizeThreadForReader,
    triageBucket,
    type ThreadOverview,
    type TriageBucket,
} from "../lib/google/triage.ts";
import { classifyThread } from "../lib/google/smartInbox.ts";
import { knownCorrespondents } from "../lib/google/correspondents.ts";
import { aiOpinionsFor } from "../lib/google/aiOpinion.ts";
import { classifyInboxAsync, WHOLE_INBOX } from "../lib/google/smartCache.ts";
import { createFailureMemo, needsLiveFetch, storedAttachments } from "../lib/google/threadLive.ts";
import { buildBriefing } from "../lib/google/briefing.ts";
import { summarizeConversation } from "../lib/google/conversation.ts";
import { buildInboxHealth, buildInsights } from "../lib/google/inboxHealth.ts";
import { buildThreadContext } from "../lib/google/threadContext.ts";
import { mailboxAddress } from "../lib/google/mailbox.ts";
import { DraftRefused, draftReplyForThread, getStoredReplyDraft } from "../lib/google/replyDraft.ts";
import type { ShinraiHandle } from "../types/shinraiDb.d.ts";

/** Defensive JSON-array parse of a persisted TEXT column. A malformed value must
 *  NEVER throw inside an async handler — an unhandled rejection kills the BE
 *  process (the documented calendar-twin crash). Returns [] on any failure. */
function jsonArr(s: string | null | undefined): unknown[] {
    try {
        const v = JSON.parse(s || "[]");
        return Array.isArray(v) ? v : [];
    } catch {
        return [];
    }
}

export function inboxRouter(): Router {
    const router = Router();

    async function access(req: Request, res: Response) {
        const product = productOf(req, res);
        if (product === null) return null;
        res.setHeader("Cache-Control", "no-store");
        try {
            return await getGoogleAccessToken(tenantOf(res), product);
        } catch (err) {
            if (err instanceof GoogleNotConnectedError) {
                res.status(502).json({ error: "google_not_connected" });
                return null;
            }
            // Stale/corrupt encrypted refresh (MOAT rotation, bad blob) — NEVER
            // rethrow; an unhandled rejection kills core-be (live 2026-06-17).
            // eslint-disable-next-line no-console
            console.error("[inbox] google token access failed:", err);
            res.status(502).json({ error: "google_credential_invalid" });
            return null;
        }
    }

    // An upstream Gmail failure must NEVER escape the async handler — an
    // unhandled rejection kills the whole BE process (the calendar twin
    // crashed live 2026-06-11). Fail closed with a 502 body instead.
    function upstream502(res: Response, where: string, err: unknown) {
        // eslint-disable-next-line no-console
        console.error(`[inbox] Google upstream failed (${where}):`, err);
        const msg = err instanceof Error ? err.message : "";
        // Gmail quota/rate responses (403 rateLimitExceeded / 429) → honest 429
        // so the FE can say "rate limited" instead of a blank inbox.
        if (/\b(429|rateLimitExceeded|quota)\b/i.test(msg)) {
            res.status(429).json({ error: "gmail_rate_limited" });
            return;
        }
        res.status(502).json({
            error: "google_upstream_failed",
            detail: msg || "unknown",
        });
    }

    // P9·4 task 2 switchover: the synced store is the FIRST read source for inbox
    // only — sent/drafts/trash always proxy Gmail live (sync poller is INBOX-only).
    async function storeThreads(
        req: Request,
        res: Response,
        max: number,
        folder: gmail.GmailFolder,
        offset = 0,
    ): Promise<boolean> {
        if (folder !== "inbox") return false;
        const product = productOf(req, res);
        if (product === null) return true; // response already sent
        const h = openMirrorStore(tenantOf(res), product);
        const rows = h.listInboxThreads(max, offset);
        // An offset past the end is an empty page of a real inbox, not "nothing synced": the caller must not fall
        // through to a live Gmail list then.
        if (rows.length === 0 && offset === 0) return false;
        const total = h.countInboxThreads();
        const uiLocale = parseUiLocale(req.query.locale ?? req.query.lang);
        // Smart buckets are DETERMINISTIC — no model call, no Gmail quota — so the
        // list can carry them on every render instead of a second round trip. The same function (and cache) classifies for the
        // header counts and the briefing, so the three always agree and an unchanged thread costs nothing to answer.
        const myAddress = mailboxAddress(h);
        const view = await classifyInboxAsync(h, { ns: `${tenantOf(res)}:${product}`, threads: rows, myAddress, nowIso: new Date().toISOString() });
        const latestByThread = view.latestByThread;
        const caches = view.aiCaches;
        res.setHeader("Cache-Control", "no-store");
        res.json({
            total,
            offset,
            threads: rows.map((t) => {
                const messageId = latestByThread.get(t.thread_id);
                const cache = messageId ? caches.get(messageId) : undefined;
                const summaryMatches = cache ? overviewMatchesLocale(cache, uiLocale) : false;
                const smart = view.byThread.get(t.thread_id)!;
                let suggestedActions: string[] = [];
                if (cache?.model_meta) {
                    try {
                        const meta = JSON.parse(cache.model_meta) as Record<string, unknown>;
                        if (Array.isArray(meta.suggested_actions)) {
                            suggestedActions = (meta.suggested_actions as unknown[])
                                .filter((a): a is string => typeof a === "string" && a.trim().length > 0)
                                .map((a) => a.trim().slice(0, 60))
                                .slice(0, 3);
                        }
                    } catch { /* ignore malformed meta */ }
                }
                return {
                    thread_id: t.thread_id,
                    subject: t.subject,
                    from: (jsonArr(t.participants)[0] as string) ?? "",
                    snippet: t.snippet,
                    date: t.last_message_at,
                    unread: t.unread > 0,
                    label_ids: jsonArr(t.labels),
                    smart: {
                        buckets: smart.buckets,
                        primary: smart.primary,
                        reasons: smart.reasons,
                        ...(smart.follow_up ? { follow_up: smart.follow_up } : {}),
                    },
                    ...(cache
                        ? {
                              triage: {
                                  ...(summaryMatches ? { summary: cache.summary } : {}),
                                  urgency: cache.urgency,
                                  is_spam: cache.is_spam === 1,
                                  suggested_reply: cache.suggested_reply,
                                  ...(suggestedActions.length > 0 ? { suggested_actions: suggestedActions } : {}),
                              },
                          }
                        : {}),
                };
            }),
        });
        return true;
    }

    function threadOverview(h: MirrorStore, threadId: string, locale?: string) {
        const last = h.listThreadMessages(threadId).at(-1);
        if (!last) return undefined;
        const cache = h.getEmailAiCache(last.message_id);
        if (!cache) return undefined;
        const uiLocale = parseUiLocale(locale);
        const overview = overviewFromCache(cache, { locale: uiLocale });
        return overview ?? undefined;
    }

    function buildStoreThread(
        req: Request,
        res: Response,
        threadId: string,
    ): (gmail.InboxThreadDetail & { overview?: ThreadOverview }) | null {
        const product = productOf(req, res);
        if (product === null) return null;
        const h = openMirrorStore(tenantOf(res), product);
        const t = h.getInboxThread(threadId);
        if (t === null) return null;
        const msgs = h.listThreadMessages(threadId);
        if (msgs.length === 0) return null;
        const overview = threadOverview(h, threadId, req.query.locale as string | undefined);
        return {
            thread_id: t.thread_id,
            subject: t.subject,
            unread: t.unread > 0,
            label_ids: jsonArr(t.labels) as string[],
            messages: msgs.map((m) => ({
                message_id: m.message_id,
                from: m.from_addr,
                to: (jsonArr(m.to_addrs)[0] as string) ?? "",
                subject: t.subject,
                date: m.sent_at,
                body_text: m.body_text,
                body_html: m.body_html || undefined,
                ...(storedAttachments(m.attachments) ? { attachments: storedAttachments(m.attachments) } : {}),
            })),
            ...(overview ? { overview } : {}),
        };
    }

    /** A thread Gmail refused to give us live: not asked again (or logged again) for a few minutes. */
    const liveFetchFailures = createFailureMemo();

    /** Most threads one list/triage request may return from the synced store (a backfilled 90 days is hundreds). */
    const INBOX_LIST_MAX = 1000;
    /** Threads the header counts look at: the whole synced inbox, newest first, up to this many (a backfill is hundreds). */
    const INBOX_TRIAGE_MAX = Number(process.env.SHINRAI_INBOX_TRIAGE_MAX) || WHOLE_INBOX;

    router.get("/inbox/threads", requireAuth, async (req, res) => {
        const max = Math.min(Number(req.query.limit) || 50, INBOX_LIST_MAX);
        const folder = gmail.parseGmailFolder(req.query.folder);
        // E2: optional user-label filter. Rejected unless it matches Gmail's id
        // shape — never interpolate caller input into the upstream query raw.
        const rawLabel = req.query.label;
        const label = gmail.isValidLabelId(rawLabel) ? rawLabel : undefined;
        if (rawLabel !== undefined && !label) {
            res.status(400).json({ error: "invalid_label" });
            return;
        }
        // The local-store lane has no label index — labels are a Gmail-lane feature.
        const offset = Math.max(0, Math.floor(Number(req.query.offset)) || 0);
        if (!label && (await storeThreads(req, res, max, folder, offset))) return;
        const tok = await access(req, res);
        if (!tok) return;
        try {
            const threads = await gmail.listThreads(tok.accessToken, max, folder, label);
            res.json({ threads, folder, ...(label ? { label } : {}) });
        } catch (err) {
            upstream502(res, "listThreads", err);
        }
    });

    /**
     * E1 — inbox triage: per-thread bucket + the header counts.
     * DETERMINISTIC (direction + read state) → no model call, no extra Gmail
     * quota beyond the thread list itself. Only computable buckets are returned
     * (needs_reply / waiting_on / fyi); the mock's "Auto-archived" is omitted
     * because nothing in this lane archives mail.
     */
    router.get("/inbox/triage", requireAuth, async (req, res) => {
        const max = Math.min(Number(req.query.limit) || 50, INBOX_LIST_MAX);
        const folder = gmail.parseGmailFolder(req.query.folder);
        const product = productOf(req, res);
        if (!product) return; // productOf already answered (invalid product)
        const creds = openCredentialStore(tenantOf(res), product);
        // An IMAP mailbox has no Gmail list to ask: bucket the synced store instead (the inbox lane, read-only, the
        // same deterministic rule). Answering 502 google_not_connected left the header counts empty for every
        // IMAP user.
        // A Gmail mailbox whose inbox is already synced is bucketed from the store too: the header counts then cover
        // every synced thread (the live Gmail list holds 25 at most), cost no Gmail quota, and agree with the list.
        const storeHasInbox = folder === "inbox" && openMirrorStore(tenantOf(res), product).listInboxThreads(1).length > 0;
        if ((creds.getGoogleAccount() === null && creds.getImapAccount() !== null) || storeHasInbox) {
            if (folder !== "inbox") {
                res.set("Cache-Control", "no-store");
                res.json({ counts: { needs_reply: 0, waiting_on: 0, fyi: 0 }, threads: {}, folder });
                return;
            }
            const h = openMirrorStore(tenantOf(res), product);
            const me = mailboxAddress(creds);
            const nowIso = new Date().toISOString();
            const counts: Record<TriageBucket, number> = { needs_reply: 0, waiting_on: 0, fyi: 0 };
            const buckets: Record<string, TriageBucket> = {};
            // Every synced thread, not one page's worth: the header counts are about the whole inbox.
            const allThreads = h.listInboxThreads(INBOX_TRIAGE_MAX);
            const view = await classifyInboxAsync(h, { ns: `${tenantOf(res)}:${product}`, threads: allThreads, myAddress: me, nowIso });
            for (const t of allThreads) {
                // The store holds the bodies, so use the classifier the rail uses — a Japanese request that is
                // already read is still Needs Reply in both places.
                const smart = view.byThread.get(t.thread_id)!;
                const bucket: TriageBucket = smart.buckets.includes("needs_reply")
                    ? "needs_reply"
                    : smart.buckets.includes("waiting_on")
                      ? "waiting_on"
                      : "fyi";
                buckets[t.thread_id] = bucket;
                counts[bucket] += 1;
            }
            res.set("Cache-Control", "no-store");
            res.json({ counts, threads: buckets, folder });
            return;
        }
        const tok = await access(req, res);
        if (!tok) return;
        try {
            const me = mailboxAddress(creds);
            const threads = await gmail.listThreads(tok.accessToken, max, folder);
            const counts: Record<TriageBucket, number> = { needs_reply: 0, waiting_on: 0, fyi: 0 };
            const buckets: Record<string, TriageBucket> = {};
            // Use the same classifier the rail and the briefing use whenever the synced store holds the thread: the
            // crude "unread = needs reply" rule counted every Google notice and newsletter (18 chips vs 5 in the rail).
            // A thread not synced yet keeps the crude rule.
            const h = openMirrorStore(tenantOf(res), product);
            const nowIso = new Date().toISOString();
            for (const t of threads) {
                let bucket: TriageBucket = triageBucket({ from: t.from, unread: t.unread, myAddress: me });
                if (folder === "inbox") {
                    const messages = h.listThreadMessages(t.thread_id);
                    const stored = messages.length > 0 ? h.getInboxThread(t.thread_id) : null;
                    if (stored) {
                        const smart = classifyThread({
                            thread: stored,
                            messages,
                            myAddress: me,
                            nowIso,
                            correspondents: knownCorrespondents(h, `${tenantOf(res)}:${product}`, me),
                            aiNeedsReply: aiOpinionsFor(h, [t.thread_id]).get(t.thread_id) ?? null,
                        });
                        bucket = smart.buckets.includes("needs_reply")
                            ? "needs_reply"
                            : smart.buckets.includes("waiting_on")
                              ? "waiting_on"
                              : "fyi";
                    }
                }
                buckets[t.thread_id] = bucket;
                counts[bucket] += 1;
            }
            res.set("Cache-Control", "no-store");
            res.json({ counts, threads: buckets, folder });
        } catch (err) {
            upstream502(res, "triage", err);
        }
    });

    /**
     * E2 — the mailbox's own labels (Finance/Product/Ops/…), for the Email rail
     * and the per-thread tag chip. User labels only; deterministic (no AI).
     * ns-gated by requireAuth + the per-(tenant,product) Google token.
     */
    router.get("/inbox/labels", requireAuth, async (req, res) => {
        // Labels are a Gmail concept. A namespace whose mail is IMAP/SMTP (or nothing yet) has none — an empty list, not a 502:
        // the 502 reached the browser as an uncaught `google_not_connected` on every Email page load.
        const product = productOf(req, res);
        if (product === null) return;
        try {
            await getGoogleAccessToken(tenantOf(res), product);
        } catch (err) {
            if (err instanceof GoogleNotConnectedError) {
                res.set("Cache-Control", "no-store");
                res.json({ labels: [] });
                return;
            }
        }
        const tok = await access(req, res);
        if (!tok) return;
        try {
            res.set("Cache-Control", "no-store");
            res.json({ labels: await gmail.listLabels(tok.accessToken) });
        } catch (err) {
            upstream502(res, "listLabels", err);
        }
    });

    /**
     * E3 — batch AI classify: given an array of thread stubs, return urgency +
     * suggested_actions for each. Uses the local cache-first strategy:
     * - Already cached threads return immediately (zero model calls).
     * - Uncached threads trigger on-demand summarizeThreadForReader (fast-lane E4B).
     *   Capped at 10 uncached classifications per call to bound latency.
     *
     * Body: { threads: Array<{ thread_id: string }> }
     * Response: { results: Array<{ thread_id, urgency, suggested_actions, from_cache }> }
     *
     * ADVISORY only — display data. Nothing executes here; replies still require
     * mint → approve moat flow.
     */
    router.post("/inbox/threads/batch-classify", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const tenant = tenantOf(res);
        const locale = parseUiLocale(req.query.locale ?? req.query.lang);

        const body = req.body as { threads?: unknown };
        if (!Array.isArray(body?.threads) || body.threads.length === 0) {
            res.status(400).json({ error: "threads array required" });
            return;
        }

        type ThreadStub = { thread_id: string };
        const stubs: ThreadStub[] = (body.threads as unknown[])
            .filter((t): t is ThreadStub => typeof t === "object" && t !== null && typeof (t as ThreadStub).thread_id === "string")
            .slice(0, 20);

        if (stubs.length === 0) {
            res.status(400).json({ error: "no valid thread stubs" });
            return;
        }

        const h = openNs(tenant, product);
        const results: Array<{
            thread_id: string;
            urgency: string;
            suggested_actions: string[];
            from_cache: boolean;
        }> = [];

        let classifyCount = 0;
        const MAX_CLASSIFY = 10;

        for (const stub of stubs) {
            const msgs = h.listThreadMessages(stub.thread_id);
            const last = msgs.at(-1);
            if (!last) continue;

            const existing = h.getEmailAiCache(last.message_id);
            if (existing) {
                // Cache hit — read suggested_actions from model_meta
                let suggestedActions: string[] = [];
                try {
                    const meta = JSON.parse(existing.model_meta || "{}") as Record<string, unknown>;
                    if (Array.isArray(meta.suggested_actions)) {
                        suggestedActions = (meta.suggested_actions as unknown[])
                            .filter((a): a is string => typeof a === "string" && a.trim().length > 0)
                            .map((a) => a.trim().slice(0, 60))
                            .slice(0, 3);
                    }
                } catch { /* ignore */ }
                results.push({
                    thread_id: stub.thread_id,
                    urgency: existing.urgency ?? "normal",
                    suggested_actions: suggestedActions,
                    from_cache: true,
                });
                continue;
            }

            // Cache miss — classify on-demand (bounded)
            if (classifyCount >= MAX_CLASSIFY) continue;
            classifyCount++;

            try {
                const overview = await summarizeThreadForReader(tenant, product, stub.thread_id, { locale });
                if (overview) {
                    results.push({
                        thread_id: stub.thread_id,
                        urgency: overview.urgency,
                        suggested_actions: overview.suggested_actions ?? [],
                        from_cache: false,
                    });
                }
            } catch {
                // Fail-soft: skip this thread, don't break the batch
            }
        }

        res.set("Cache-Control", "no-store");
        res.json({ results });
    });

    /**
     * E4 — the morning briefing. FULLY DETERMINISTIC: counted off the synced
     * store, zero model calls, zero Gmail quota, so it is safe to call on every
     * page load. Every line carries the thread_ids it was counted from, which is
     * what makes it verifiable rather than merely plausible.
     *
     * Reads the SYNCED store only — it deliberately does NOT reach Gmail. A
     * briefing is about what we have already ingested and classified; going live
     * would make the cheapest surface in the product the slowest.
     */
    router.get("/inbox/briefing", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const briefing = await buildBriefing(tenantOf(res), product, {
                locale: req.query.locale ?? req.query.lang,
                limit: Number(req.query.limit) || INBOX_TRIAGE_MAX,
                ...(req.query.follow_up_days !== undefined
                    ? { followUpAfterDays: Number(req.query.follow_up_days) }
                    : {}),
            });
            res.set("Cache-Control", "no-store");
            res.json(briefing);
        } catch (err) {
            // Never let a briefing failure take down the Email page.
            // eslint-disable-next-line no-console
            console.error("[inbox] briefing failed:", err);
            res.status(500).json({ error: "briefing_failed" });
        }
    });

    /**
     * A4 — Inbox Health. FULLY DETERMINISTIC: every number is measured off the
     * synced store, so it is safe on every render and structurally cannot lie.
     * "Median reply time" is a measurement; a model asked for it would guess.
     */
    router.get("/inbox/health", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            res.set("Cache-Control", "no-store");
            res.json(
                buildInboxHealth(tenantOf(res), product, {
                    locale: req.query.locale ?? req.query.lang,
                    limit: Number(req.query.limit) || 100,
                }),
            );
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[inbox] health failed:", err);
            res.status(500).json({ error: "inbox_health_failed" });
        }
    });

    /**
     * A4 — AI Insights. Themes derived DETERMINISTICALLY from subject-token and
     * participant overlap across the synced store. No model call: asking an LLM
     * to "find themes" would invent plausible ones and cost a call per render.
     * Every insight names the exact threads behind it.
     */
    router.get("/inbox/insights", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            res.set("Cache-Control", "no-store");
            res.json(
                buildInsights(tenantOf(res), product, {
                    locale: req.query.locale ?? req.query.lang,
                    limit: Number(req.query.limit) || 100,
                }),
            );
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[inbox] insights failed:", err);
            res.status(500).json({ error: "inbox_insights_failed" });
        }
    });

    /**
     * A5 — Related Context for one thread: the calendar event it belongs to, the
     * PR it is about, who is involved, and the measured history with them.
     * DETERMINISTIC joins over already-synced stores — no model, and crucially no
     * live GitHub/Calendar call, so opening an email costs nothing.
     */
    router.get("/inbox/threads/:id/context", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const threadId = String(req.params.id || "");
        if (!threadId) {
            res.status(400).json({ error: "thread_id required" });
            return;
        }
        try {
            const ctx = buildThreadContext(tenantOf(res), product, threadId);
            if (ctx === null) {
                res.status(404).json({ error: "thread_not_found" });
                return;
            }
            res.set("Cache-Control", "no-store");
            res.json(ctx);
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[inbox] thread context failed:", err);
            res.status(500).json({ error: "thread_context_failed" });
        }
    });

    /**
     * E5 — whole-thread conversation summary (timeline · decisions · open
     * questions · next action · people). The timeline and people list are read
     * off the rows; the judgement fields come from the fast lane and are
     * CITATION-VERIFIED — any claim citing a message that does not exist is
     * dropped before it reaches the client (`grounded_on.dropped_uncited`).
     *
     * POST because it can trigger a model call (not a cacheable GET).
     */
    router.post("/inbox/threads/:id/conversation-summary", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const threadId = String(req.params.id || "");
        if (!threadId) {
            res.status(400).json({ error: "thread_id required" });
            return;
        }
        try {
            const summary = await summarizeConversation(tenantOf(res), product, threadId, {
                locale: req.query.locale ?? req.query.lang,
            });
            if (summary === null) {
                res.status(404).json({ error: "thread_not_found" });
                return;
            }
            res.set("Cache-Control", "no-store");
            res.json(summary);
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[inbox] conversation summary failed:", err);
            res.status(500).json({ error: "conversation_summary_failed" });
        }
    });

    async function googleTokenSilent(tenant: string, product: NonNullable<ReturnType<typeof productOf>>): Promise<string | null> {
        try {
            const tok = await getGoogleAccessToken(tenant, product);
            return tok.accessToken;
        } catch {
            return null;
        }
    }

    router.get("/inbox/threads/:id", requireAuth, async (req, res) => {
        const threadId = req.params.id;
        const product = productOf(req, res);
        if (product === null) return;
        const tenant = tenantOf(res);
        const h = openMirrorStore(tenant, product);
        const hasStore =
            h.getInboxThread(threadId) !== null && h.listThreadMessages(threadId).length > 0;

        // A thread needs Gmail only if some message was never fetched in FULL (its HTML and attachments are not in the store yet).
        // One live fetch stores everything; every later open is answered from the store. Best-effort: a failure serves the store.
        if (hasStore) {
            const failKey = `${tenant}:${product}:${threadId}`;
            if (needsLiveFetch(h.listThreadMessages(threadId)) && !liveFetchFailures.recent(failKey)) {
                const accessToken = await googleTokenSilent(tenant, product);
                if (accessToken) {
                    try {
                        const live = await gmail.getThread(accessToken, threadId);
                        upsertThreadDetail(h, live, { tenantId: tenant, product });
                    } catch (err) {
                        liveFetchFailures.note(failKey);
                        // eslint-disable-next-line no-console
                        console.error("[inbox] live thread fetch failed:", (err as Error).message?.slice(0, 160));
                    }
                }
            }
        }

        const built = buildStoreThread(req, res, threadId);
        if (built) {
            res.setHeader("Cache-Control", "no-store");
            res.json({ thread: built });
            return;
        }

        const tok = await access(req, res);
        if (!tok) return;
        try {
            const detail = await gmail.getThread(tok.accessToken, threadId);
            upsertThreadDetail(h, detail, { tenantId: tenant, product });
            res.setHeader("Cache-Control", "no-store");
            // An inbox thread is in the store now: shown from there, as every later open is — without what Gmail put in Spam or
            // Trash. A thread the inbox does not hold (opened from Sent or Trash) is shown as Gmail gave it.
            res.json({ thread: buildStoreThread(req, res, threadId) ?? detail });
        } catch (err) {
            upstream502(res, "getThread", err);
        }
    });

    /** An IMAP/SMTP thread (`imap-subj:…` / `imap-uid:…`): its state lives in the local mirror, there is no Gmail to ask. */
    const isImapThread = (id: string): boolean => id.startsWith("imap-");

    async function mutateThread(
        req: Request,
        res: Response,
        threadId: string,
        mutate: (tok: string) => Promise<void>,
        storePatch?: (h: MirrorStore, ns: { tenantId: string; product: NonNullable<ReturnType<typeof productOf>> }) => void,
    ): Promise<void> {
        const product = productOf(req, res);
        if (product === null) return;
        const tenant = tenantOf(res);
        if (isImapThread(threadId)) {
            // read / unread / archive / trash used to demand a Gmail token and answered 502 google_not_connected for every IMAP
            // thread. The local mirror is the source of truth for the inbox view; apply the change there.
            try {
                if (storePatch) storePatch(openMirrorStore(tenant, product), { tenantId: tenant, product });
                res.setHeader("Cache-Control", "no-store");
                res.json({ ok: true });
            } catch (err) {
                // eslint-disable-next-line no-console
                console.error("[inbox] local thread update failed:", err);
                res.status(500).json({ error: "thread_update_failed" });
            }
            return;
        }
        const tok = await access(req, res);
        if (!tok) return;
        try {
            await mutate(tok.accessToken);
            const h = openMirrorStore(tenant, product);
            if (storePatch) storePatch(h, { tenantId: tenant, product });
            res.setHeader("Cache-Control", "no-store");
            res.json({ ok: true });
        } catch (err) {
            upstream502(res, "mutateThread", err);
        }
    }

    // Archived or trashed: out of the inbox AND out of the Brain, as the sync does when Gmail reports the same change.
    router.post("/inbox/threads/:id/archive", requireAuth, async (req, res) => {
        const threadId = req.params.id;
        await mutateThread(req, res, threadId, (tok) => gmail.archiveThread(tok, threadId), (h, ns) => {
            forgetInboxThread(h, threadId, ns);
        });
    });

    router.post("/inbox/threads/:id/trash", requireAuth, async (req, res) => {
        const threadId = req.params.id;
        await mutateThread(req, res, threadId, (tok) => gmail.trashThread(tok, threadId), (h, ns) => {
            forgetInboxThread(h, threadId, ns);
        });
    });

    router.post("/inbox/threads/:id/read", requireAuth, async (req, res) => {
        const threadId = req.params.id;
        await mutateThread(req, res, threadId, (tok) => gmail.markThreadRead(tok, threadId), (h) => {
            h.setInboxThreadUnread(threadId, 0);
        });
    });

    router.post("/inbox/threads/:id/unread", requireAuth, async (req, res) => {
        const threadId = req.params.id;
        await mutateThread(req, res, threadId, (tok) => gmail.markThreadUnread(tok, threadId), (h) => {
            h.setInboxThreadUnread(threadId, 1);
        });
    });

    /**
     * AI reply draft, grounded in the thread AND the Brain — the same ns-gated knowledge the Assistant cites: files,
     * email and attachments, meeting transcripts (lib/google/replyDraft.ts). GET returns the draft already prepared
     * for the thread's newest message (the poller drafts one for a thread that needs a reply), or 404 `no_draft`.
     * POST writes one; `?force=1` writes a fresh one. ADVISORY: nothing is sent from here — the compose form mints
     * email_send_reply_draft and the human approves it.
     */
    router.get("/inbox/threads/:id/draft-reply", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        try {
            const draft = getStoredReplyDraft(tenantOf(res), product, req.params.id);
            // A background draft to a stranger was written from the thread alone (`withheld`): it is not the draft the user
            // asks for. "None stored" makes the reader POST, which writes one grounded in the Brain.
            if (draft === null || draft.grounded_on?.brain === "withheld") {
                res.status(404).json({ error: "no_draft" });
                return;
            }
            res.json({ draft });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[inbox] stored reply draft read failed:", err);
            res.status(500).json({ error: "draft_read_failed" });
        }
    });

    router.post("/inbox/threads/:id/draft-reply", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        const tenant = tenantOf(res);
        const threadId = req.params.id;
        res.setHeader("Cache-Control", "no-store");
        try {
            if (openMirrorStore(tenant, product).getInboxThread(threadId) === null) {
                res.status(404).json({ error: "thread_not_found" });
                return;
            }
            const force = req.query.force === "1" || req.query.force === "true";
            const draft = await draftReplyForThread(tenant, product, threadId, { force });
            if (draft === null) {
                res.status(503).json({ error: "draft_unavailable" });
                return;
            }
            res.json({ draft });
        } catch (err) {
            if (err instanceof DraftRefused) {
                // An automated mailbox cannot receive a reply: say so, rather than draft one nobody can read.
                res.status(422).json({ error: err.code });
                return;
            }
            // eslint-disable-next-line no-console
            console.error("[inbox] reply draft failed:", err);
            res.status(503).json({ error: "draft_failed" });
        }
    });

    router.post("/inbox/threads/:id/summarize", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        const tenant = tenantOf(res);
        const threadId = req.params.id;
        const force = req.query.force === "1" || req.query.force === "true";
        const locale = parseUiLocale(req.query.locale ?? req.query.lang);
        try {
            const overview = await summarizeThreadForReader(tenant, product, threadId, {
                force,
                locale,
            });
            if (!overview) {
                res.status(503).json({ error: "summarize_unavailable" });
                return;
            }
            res.setHeader("Cache-Control", "no-store");
            res.json({ overview });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[inbox] summarize failed:", err);
            res.status(503).json({ error: "summarize_failed" });
        }
    });

    return router;
}
