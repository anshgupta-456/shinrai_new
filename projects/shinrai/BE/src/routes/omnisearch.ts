/**
 * routes/omnisearch.ts — federated Spotlight search (ns-gated, read-only).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getDb } from "../db/shinraiDb.ts";
import { openNs } from "../lib/nsDb.ts";
import type { Product } from "../lib/product.ts";
import { search } from "../lib/gbrainClient.ts";
import { searchMeetingsFacet } from "../lib/meetingCatalog.ts";
import {
    isLocalFirst,
    LocalFirstConfigError,
    openLocalChatStore,
    openMirrorStore,
} from "../lib/localFirst/index.ts";

const MAX_QUERY_CHARS = 200;
const DEFAULT_LIMIT = 5;
const BRAIN_TIMEOUT_MS = 8000;

function coreHandleFor(req: Request, res: Response) {
    const product = productOf(req, res);
    if (product === null) return null;
    res.setHeader("Cache-Control", "no-store");
    return openNs(tenantOf(res), product);
}

async function searchBrain(
    tenant: string,
    product: Product,
    query: string,
    limit: number,
): Promise<Record<string, unknown>[]> {
    // Spotlight stays SILENT on a brain miss (no warn), uses the 8s proxy
    // timeout, top_k = limit, and slices to limit — byte-for-behavior with the
    // old inline fetch (lenient: no row validation, raw rows passed through).
    const results = await search(tenant, product, query, {
        topK: limit,
        timeoutMs: BRAIN_TIMEOUT_MS,
        validate: "lenient",
        warnTag: null,
    });
    return (results as unknown as Record<string, unknown>[]).slice(0, limit);
}

export function omnisearchRouter(): Router {
    const router = Router();

    router.get("/search", requireAuth, async (req, res) => {
        const h = coreHandleFor(req, res);
        if (!h) return;
        const product = productOf(req, res);
        if (product === null) return;

        const raw = typeof req.query.q === "string" ? req.query.q.trim() : "";
        if (!raw || raw.length > MAX_QUERY_CHARS) {
            res.status(400).json({ error: "bad_request", message: "q required (≤200 chars)" });
            return;
        }
        const limit = Math.min(
            8,
            Math.max(1, Number.parseInt(String(req.query.limit ?? DEFAULT_LIMIT), 10) || DEFAULT_LIMIT),
        );

        let chats: { chat_id: string; title: string; snippet: string; updated_at: string }[];
        let files: ReturnType<ReturnType<typeof openMirrorStore>["searchFiles"]>;
        let calendar: ReturnType<ReturnType<typeof openMirrorStore>["searchCalendarEventsByTitle"]>;
        let email: Array<{
            message_id: string;
            thread_id: string;
            from_addr: string;
            snippet: string;
            sent_at: string;
        }> = [];
        if (isLocalFirst()) {
            try {
                const local = openLocalChatStore(tenantOf(res), product);
                chats = local.searchChats(raw, limit);
                files = local.searchFiles(raw, limit);
                calendar = local.searchCalendarEventsByTitle(raw, limit);
                if (product === "corporate") {
                    email = local.searchInboxMessages(raw, limit).map((m) => ({
                        message_id: m.message_id,
                        thread_id: m.thread_id,
                        from_addr: m.from_addr,
                        snippet: m.snippet || m.body_text.slice(0, 160),
                        sent_at: m.sent_at,
                    }));
                }
            } catch (err) {
                if (err instanceof LocalFirstConfigError) {
                    res.status(503).json({ error: err.code, message: err.message });
                    return;
                }
                throw err;
            }
        } else {
            chats = h.searchChats(raw, limit);
            files = h.searchFiles(raw, limit);
            calendar = h.searchCalendarEventsByTitle(raw, limit);
            if (product === "corporate") {
                email = h.searchInboxMessages(raw, limit).map((m) => ({
                    message_id: m.message_id,
                    thread_id: m.thread_id,
                    from_addr: m.from_addr,
                    snippet: m.snippet || m.body_text.slice(0, 160),
                    sent_at: m.sent_at,
                }));
            }
        }
        const knowledge = await searchBrain(tenantOf(res), product, raw, limit);
        const meetings = searchMeetingsFacet({
            tenant: tenantOf(res),
            product,
            query: raw,
            limit,
            listFiles: () => h.listFiles(),
        });

        res.json({
            query: raw,
            chats: chats.map((c) => ({
                chat_id: c.chat_id,
                title: c.title || "",
                snippet: c.snippet,
                updated_at: c.updated_at,
            })),
            files: files.map((f) => ({
                file_id: f.file_id,
                name: f.name,
                kind: f.kind,
            })),
            knowledge,
            email,
            calendar: calendar.map((e) => ({
                event_id: e.event_id,
                title: e.title,
                starts_at: e.starts_at,
                ends_at: e.ends_at,
            })),
            meetings,
        });
    });

    return router;
}
