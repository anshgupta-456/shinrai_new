/**
 * routes/internalRead.ts — the runtime→BE READ channel (P9·4 task 3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The agent read tools (email_list/email_search/email_read/calendar_list)
 * call THESE endpoints — loopback-only by deployment, authenticated by a
 * shared service key the runtime homes carry (the same trust class as
 * MOAT_SECRET: the runtime is bound infrastructure, not a user).
 *
 * FAIL-CLOSED LAW:
 * - SHINRAI_RUNTIME_SERVICE_KEY unset/short → every route 503s.
 * - Wrong key → 401 (timing-safe compare, no oracle).
 * - tenant/product arrive in headers FROM THE RUNTIME's run binding (the
 *   contextvar the mint tools already use) — the ns handle is opened on
 *   exactly that pair, so the SQL wall applies as everywhere else.
 * - Responses are TRUNCATED at the edge (bodies ≤ 4000 chars) — the tool
 *   layer re-fences them as UNTRUSTED before the model sees a byte.
 */
import { timingSafeEqual } from "node:crypto";
import { Router, type NextFunction, type Request, type Response } from "express";
import { calendarRowToSummary } from "../lib/calendarEventApi.ts";
import { openNs } from "../lib/nsDb.ts";
import type { Product } from "../lib/product.ts";
import type { InboxMessageRow } from "../types/shinraiDb.d.ts";

const BODY_CAP = 4000;

function serviceKey(): string | null {
    const k = process.env.SHINRAI_RUNTIME_SERVICE_KEY;
    if (!k || k.length < 32) return null;
    return k;
}

function keysEqual(a: string, b: string): boolean {
    const ba = Buffer.from(a, "utf8");
    const bb = Buffer.from(b, "utf8");
    if (ba.length !== bb.length) return false;
    return timingSafeEqual(ba, bb);
}

function requireServiceNs(req: Request, res: Response, next: NextFunction): void {
    res.setHeader("Cache-Control", "no-store");
    // The public ingress forwards every path here — anything that came through
    // the tunnel carries cloudflared's headers. The runtime calls loopback
    // directly and never has them. Cut the public path BEFORE the key check.
    if (req.header("cf-ray") || req.header("cf-connecting-ip")) {
        res.status(404).json({ error: "not_found" });
        return;
    }
    const key = serviceKey();
    if (key === null) {
        res.status(503).json({ error: "runtime_read_channel_unconfigured" });
        return;
    }
    const presented = req.header("x-shinrai-service-key") ?? "";
    if (!keysEqual(presented, key)) {
        res.status(401).json({ error: "unauthorized" });
        return;
    }
    const tenant = req.header("x-shinrai-tenant") ?? "";
    const product = req.header("x-shinrai-product") ?? "";
    if (!tenant || (product !== "corporate" && product !== "education" && product !== "factory")) {
        res.status(422).json({ error: "tenant/product headers required" });
        return;
    }
    res.locals.ns = { tenant, product: product as Product };
    next();
}

function handleOf(res: Response) {
    const { tenant, product } = res.locals.ns as { tenant: string; product: Product };
    return openNs(tenant, product);
}

function cap(s: string): string {
    return s.length > BODY_CAP ? `${s.slice(0, BODY_CAP)}…[truncated]` : s;
}

export function internalReadRouter(): Router {
    const router = Router();
    router.use(requireServiceNs);

    router.get("/inbox/threads", (req, res) => {
        const limit = Math.min(Math.max(Number(req.query.limit) || 20, 1), 50);
        const rows = handleOf(res).listInboxThreads(limit);
        res.json({ threads: rows });
    });

    router.get("/inbox/threads/:id/messages", (req, res) => {
        const h = handleOf(res);
        const thread = h.getInboxThread(req.params.id);
        if (thread === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const messages = h.listThreadMessages(req.params.id).map((m: InboxMessageRow) => ({
            ...m,
            body_text: cap(m.body_text),
        }));
        res.json({ thread, messages });
    });

    router.get("/inbox/search", (req, res) => {
        const q = String(req.query.q ?? "").trim();
        if (q.length === 0) {
            res.status(422).json({ error: "q required" });
            return;
        }
        const limit = Math.min(Math.max(Number(req.query.limit) || 10, 1), 25);
        const messages = handleOf(res)
            .searchInboxMessages(q, limit)
            .map((m: InboxMessageRow) => ({ ...m, body_text: cap(m.body_text) }));
        res.json({ messages });
    });

    router.get("/calendar/events", (req, res) => {
        const from = String(req.query.from ?? "");
        const to = String(req.query.to ?? "");
        if (!from || !to) {
            res.status(422).json({ error: "from/to required (ISO-8601)" });
            return;
        }
        res.json({
            events: handleOf(res)
                .listCalendarEvents(from, to)
                .map(calendarRowToSummary),
        });
    });

    return router;
}
