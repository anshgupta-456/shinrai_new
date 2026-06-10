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

export function chatsRouter(): Router {
    const router = Router();

    /** Open a handle for the request's verified (tenant, product), or null if the
     *  product header is bad (response already sent with 400). */
    function handleFor(req: Request, res: Response) {
        const product = productOf(req, res);
        if (product === null) return null;
        res.setHeader("Cache-Control", "no-store");
        return getDb().open(tenantOf(res), product);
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

    return router;
}
