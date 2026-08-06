/**
 * routes/inbox.ts — read-only Gmail thread list/detail (ns-gated).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router, type Request, type Response } from "express";
import { getDb } from "../db/shinraiDb.ts";
import { openCredentialStore, openMirrorStore, type MirrorStore } from "../lib/localFirst/index.ts";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getGoogleAccessToken, GoogleNotConnectedError } from "../lib/google/client.ts";
import * as gmail from "../lib/google/gmail.ts";
import { upsertThreadDetail } from "../lib/google/sync.ts";
import {
    overviewFromCache,
    overviewMatchesLocale,
    parseUiLocale,
    summarizeThreadForReader,
    triageBucket,
    type ThreadOverview,
    type TriageBucket,
} from "../lib/google/triage.ts";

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
    function storeThreads(
        req: Request,
        res: Response,
        max: number,
        folder: gmail.GmailFolder,
    ): boolean {
        if (folder !== "inbox") return false;
        const product = productOf(req, res);
        if (product === null) return true; // response already sent
        const h = openMirrorStore(tenantOf(res), product);
        const rows = h.listInboxThreads(max);
        if (rows.length === 0) return false;
        const uiLocale = parseUiLocale(req.query.locale ?? req.query.lang);
        const latestByThread = h.mapLatestMessageIdsForThreads(rows.map((t) => t.thread_id));
        const caches = h.getEmailAiCaches([...new Set(latestByThread.values())]);
        res.setHeader("Cache-Control", "no-store");
        res.json({
            threads: rows.map((t) => {
                const messageId = latestByThread.get(t.thread_id);
                const cache = messageId ? caches.get(messageId) : undefined;
                const summaryMatches = cache ? overviewMatchesLocale(cache, uiLocale) : false;
                return {
                    thread_id: t.thread_id,
                    subject: t.subject,
                    from: (jsonArr(t.participants)[0] as string) ?? "",
                    snippet: t.snippet,
                    date: t.last_message_at,
                    unread: t.unread > 0,
                    label_ids: jsonArr(t.labels),
                    ...(cache
                        ? {
                              triage: {
                                  ...(summaryMatches ? { summary: cache.summary } : {}),
                                  urgency: cache.urgency,
                                  is_spam: cache.is_spam === 1,
                                  suggested_reply: cache.suggested_reply,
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
            })),
            ...(overview ? { overview } : {}),
        };
    }

    function mergeLiveAttachments(
        target: gmail.InboxThreadDetail & { overview?: ThreadOverview },
        live: gmail.InboxThreadDetail,
    ): void {
        const byId = new Map(live.messages.map((m) => [m.message_id, m]));
        for (const m of target.messages) {
            const liveMsg = byId.get(m.message_id);
            if (liveMsg?.attachments?.length) {
                m.attachments = liveMsg.attachments;
            }
        }
    }

    function threadNeedsAttachmentBackfill(
        detail: gmail.InboxThreadDetail & { overview?: ThreadOverview },
    ): boolean {
        return detail.messages.some((m) => !m.attachments?.length);
    }

    router.get("/inbox/threads", requireAuth, async (req, res) => {
        const max = Math.min(Number(req.query.limit) || 50, 100);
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
        if (!label && storeThreads(req, res, max, folder)) return;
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
        const max = Math.min(Number(req.query.limit) || 50, 100);
        const folder = gmail.parseGmailFolder(req.query.folder);
        const product = productOf(req, res);
        if (!product) return; // productOf already answered (invalid product)
        const tok = await access(req, res);
        if (!tok) return;
        try {
            const me = openCredentialStore(tenantOf(res), product).getGoogleAccount()?.email ?? "";
            const threads = await gmail.listThreads(tok.accessToken, max, folder);
            const counts: Record<TriageBucket, number> = { needs_reply: 0, waiting_on: 0, fyi: 0 };
            const buckets: Record<string, TriageBucket> = {};
            for (const t of threads) {
                const bucket = triageBucket({ from: t.from, unread: t.unread, myAddress: me });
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
        const tok = await access(req, res);
        if (!tok) return;
        try {
            res.set("Cache-Control", "no-store");
            res.json({ labels: await gmail.listLabels(tok.accessToken) });
        } catch (err) {
            upstream502(res, "listLabels", err);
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

    function threadNeedsHtmlBackfill(threadId: string, tenant: string, product: NonNullable<ReturnType<typeof productOf>>): boolean {
        const h = openMirrorStore(tenant, product);
        const msgs = h.listThreadMessages(threadId);
        return msgs.length > 0 && msgs.some((m) => !m.body_html?.trim());
    }

    router.get("/inbox/threads/:id", requireAuth, async (req, res) => {
        const threadId = req.params.id;
        const product = productOf(req, res);
        if (product === null) return;
        const tenant = tenantOf(res);
        const h = openMirrorStore(tenant, product);
        const hasStore =
            h.getInboxThread(threadId) !== null && h.listThreadMessages(threadId).length > 0;

        let liveDetail: gmail.InboxThreadDetail | null = null;

        // Best-effort HTML + attachment backfill (never blocks serving text-only store on failure).
        if (hasStore) {
            const needsHtml = threadNeedsHtmlBackfill(threadId, tenant, product);
            const builtPreview = buildStoreThread(req, res, threadId);
            const needsAttachments = builtPreview ? threadNeedsAttachmentBackfill(builtPreview) : false;
            if (needsHtml || needsAttachments) {
                const accessToken = await googleTokenSilent(tenant, product);
                if (accessToken) {
                    try {
                        liveDetail = await gmail.getThread(accessToken, threadId);
                        if (needsHtml) {
                            upsertThreadDetail(h, liveDetail, { tenantId: tenant, product });
                        }
                    } catch (err) {
                        // eslint-disable-next-line no-console
                        console.error("[inbox] live backfill failed:", err);
                    }
                }
            }
        }

        const built = buildStoreThread(req, res, threadId);
        if (built) {
            if (liveDetail) mergeLiveAttachments(built, liveDetail);
            else if (threadNeedsAttachmentBackfill(built)) {
                const accessToken = await googleTokenSilent(tenant, product);
                if (accessToken) {
                    try {
                        liveDetail = await gmail.getThread(accessToken, threadId);
                        mergeLiveAttachments(built, liveDetail);
                    } catch (err) {
                        // eslint-disable-next-line no-console
                        console.error("[inbox] attachment backfill failed:", err);
                    }
                }
            }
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
            res.json({ thread: detail });
        } catch (err) {
            upstream502(res, "getThread", err);
        }
    });

    async function mutateThread(
        req: Request,
        res: Response,
        threadId: string,
        mutate: (tok: string) => Promise<void>,
        storePatch?: (h: MirrorStore) => void,
    ): Promise<void> {
        const product = productOf(req, res);
        if (product === null) return;
        const tenant = tenantOf(res);
        const tok = await access(req, res);
        if (!tok) return;
        try {
            await mutate(tok.accessToken);
            const h = openMirrorStore(tenant, product);
            if (storePatch) storePatch(h);
            res.setHeader("Cache-Control", "no-store");
            res.json({ ok: true });
        } catch (err) {
            upstream502(res, "mutateThread", err);
        }
    }

    router.post("/inbox/threads/:id/archive", requireAuth, async (req, res) => {
        const threadId = req.params.id;
        await mutateThread(req, res, threadId, (tok) => gmail.archiveThread(tok, threadId), (h) => {
            h.deleteInboxThread(threadId);
        });
    });

    router.post("/inbox/threads/:id/trash", requireAuth, async (req, res) => {
        const threadId = req.params.id;
        await mutateThread(req, res, threadId, (tok) => gmail.trashThread(tok, threadId), (h) => {
            h.deleteInboxThread(threadId);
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
