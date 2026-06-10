/**
 * routes/files.ts — the ns-gated files store route (6-pt pattern; mirror of
 * chats.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Same guarantees as chats: requireAuth (tenant = verified principal), product
 * from the header only (default-DENY), handle locked to (tenant, product),
 * Cache-Control: no-store, 404-as-separation. The body never carries a tenant or
 * product.
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getDb } from "../db/shinraiDb.ts";

export function filesRouter(): Router {
    const router = Router();

    function handleFor(req: Request, res: Response) {
        const product = productOf(req, res);
        if (product === null) return null;
        res.setHeader("Cache-Control", "no-store");
        return getDb().open(tenantOf(res), product);
    }

    // GET /agent/files — list all files in this ns (newest first).
    router.get("/", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        res.json({ files: h.listFiles() });
    });

    // GET /agent/files/:file_id — one file, or 404 (cross-ns id == missing id).
    router.get("/:file_id", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getFile(req.params.file_id);
        if (row === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ file: row });
    });

    // POST /agent/files — insert a file record in this ns.
    router.post("/", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const body = (req.body ?? {}) as Record<string, unknown>;
        const fileId = body.file_id;
        const name = body.name;
        if (typeof fileId !== "string" || fileId.length === 0) {
            res.status(400).json({ error: "bad_request", message: "file_id required" });
            return;
        }
        if (typeof name !== "string" || name.length === 0) {
            res.status(400).json({ error: "bad_request", message: "name required" });
            return;
        }
        const row = h.insertFile({
            file_id: fileId,
            name,
            kind: typeof body.kind === "string" ? body.kind : "doc",
            folder: typeof body.folder === "string" ? body.folder : undefined,
            size_bytes: typeof body.size_bytes === "number" ? body.size_bytes : 0,
        });
        res.status(201).json({ file: row });
    });

    // DELETE /agent/files/:file_id — delete; 404 if not in this ns (0 rows).
    router.delete("/:file_id", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const removed = h.deleteFile(req.params.file_id);
        if (removed === 0) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.status(204).end();
    });

    return router;
}
