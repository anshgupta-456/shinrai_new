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
 * First GET may backfill pre-table file rows into edu_grades (idempotent).
 * After that it is a view of sealed decisions, never a place to make them.
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { openMirrorStore } from "../lib/localFirst/index.ts";
import { hasEducationStore } from "../lib/educationDomain.ts";
import { buildGradebook, gradebookCsv, type GradeRecordRow } from "../lib/gradebook.ts";

function domainGradeRows(store: ReturnType<typeof openMirrorStore>): GradeRecordRow[] {
    if (!hasEducationStore(store)) return [];
    return store.listGrades().map((g) => {
        const items = store.listGradeItems(g.grade_id);
        return {
            file_id: g.file_record_id || g.grade_id,
            name: `grade:${g.submission_id}`,
            kind: "grade",
            meta: JSON.stringify({
                submission_id: g.submission_id,
                score: g.score,
                student_id: g.student_id,
                per_question_json: JSON.stringify(
                    items.map((it) => ({
                        question_id: it.question_id,
                        prompt: it.prompt,
                        awarded: Number(it.awarded),
                        max: Number(it.max),
                        evidence_quote: it.evidence_quote,
                        rubric_criterion: it.rubric_criterion,
                        clarify_code: it.clarify_code,
                    })),
                ),
            }),
            created_at: g.created_at,
        };
    });
}

export function gradebookRouter(): Router {
    const router = Router();

    function viewFor(req: Request, res: Response) {
        const product = productOf(req, res);
        if (product === null) return null;
        // Tenant-private: a 304 would serve one teacher another's class.
        res.setHeader("Cache-Control", "no-store");
        // Branched store — under local-first the grade rows live in the
        // workspace catalog, and openNs would return an empty class (D-006).
        // E3: prefer edu_grades when present (dual-write); file-row fallback
        // covers pre-table records still in flight.
        const store = openMirrorStore(tenantOf(res), product);
        if (hasEducationStore(store)) store.backfillEducationRecords();
        const fromDomain = domainGradeRows(store);
        const rows = fromDomain.length > 0 ? fromDomain : store.listFiles();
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
