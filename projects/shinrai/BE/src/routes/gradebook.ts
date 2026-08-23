/**
 * routes/gradebook.ts — the class view, and a spreadsheet a teacher can open.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 *   GET /agent/gradebook      → the class view as JSON
 *   GET /agent/gradebook.csv  → the same, as a download
 *
 * Education-only by construction, not by a check: nothing but Education mints
 * `grading_commit`, so a corporate namespace simply holds no `kind: "grade"`
 * rows and gets an empty gradebook. The 6-pt route pattern still applies —
 * requireAuth, product from the header, a handle locked to (tenant, product),
 * no-store — so this can never read across the wall regardless.
 *
 * READ-ONLY. It computes from records the teacher already sealed and writes
 * nothing; a gradebook is a view of decisions, never a place to make them.
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { openMirrorStore } from "../lib/localFirst/index.ts";
import { buildGradebook, gradebookCsv } from "../lib/gradebook.ts";

export function gradebookRouter(): Router {
    const router = Router();

    function viewFor(req: Request, res: Response) {
        const product = productOf(req, res);
        if (product === null) return null;
        // Tenant-private: a 304 would serve one teacher another's class.
        res.setHeader("Cache-Control", "no-store");
        // Branched store — under local-first the grade rows live in the
        // workspace catalog, and openNs would return an empty class (D-006).
        const rows = openMirrorStore(tenantOf(res), product).listFiles();
        return buildGradebook(rows);
    }

    router.get("/gradebook", requireAuth, (req, res) => {
        const gb = viewFor(req, res);
        if (gb === null) return;
        res.json(gb);
    });

    router.get("/gradebook.csv", requireAuth, (req, res) => {
        const gb = viewFor(req, res);
        if (gb === null) return;
        res.setHeader("Content-Type", "text/csv; charset=utf-8");
        res.setHeader("Content-Disposition", 'attachment; filename="gradebook.csv"');
        res.send(gradebookCsv(gb));
    });

    return router;
}
