/**
 * routes/omnisearch.ts — federated Spotlight search (ns-gated, read-only).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getDb } from "../db/shinraiDb.ts";
import type { Product } from "../lib/product.ts";

const MAX_QUERY_CHARS = 200;
const DEFAULT_LIMIT = 5;
const BRAIN_TIMEOUT_MS = 8000;

function handleFor(req: Request, res: Response) {
    const product = productOf(req, res);
    if (product === null) return null;
    res.setHeader("Cache-Control", "no-store");
    return getDb().open(tenantOf(res), product);
}

async function searchBrain(
    tenant: string,
    product: Product,
    query: string,
    limit: number,
): Promise<Record<string, unknown>[]> {
    const base = process.env.SHINRAI_BRAIN_URL;
    if (!base) return [];
    try {
        const r = await fetch(`${base.replace(/\/+$/, "")}/search`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(BRAIN_TIMEOUT_MS),
            body: JSON.stringify({ tenant_id: tenant, product, query, top_k: limit }),
        });
        if (!r.ok) return [];
        const body = (await r.json()) as { results?: Record<string, unknown>[] };
        return Array.isArray(body.results) ? body.results.slice(0, limit) : [];
    } catch {
        return [];
    }
}

export function omnisearchRouter(): Router {
    const router = Router();

    router.get("/search", requireAuth, async (req, res) => {
        const h = handleFor(req, res);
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

        const chats = h.searchChats(raw, limit);
        const files = h.searchFiles(raw, limit);
        const calendar = h.searchCalendarEventsByTitle(raw, limit);
        const email =
            product === "corporate"
                ? h.searchInboxMessages(raw, limit).map((m) => ({
                      message_id: m.message_id,
                      thread_id: m.thread_id,
                      from_addr: m.from_addr,
                      snippet: m.snippet || m.body_text.slice(0, 160),
                      sent_at: m.sent_at,
                  }))
                : [];

        const knowledge = await searchBrain(tenantOf(res), product, raw, limit);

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
        });
    });

    return router;
}
