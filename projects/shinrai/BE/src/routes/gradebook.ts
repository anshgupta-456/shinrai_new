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
import { isLocalFirst } from "../lib/localFirst/config.ts";
import { openLocalChatStore } from "../lib/localFirst/chats.ts";
import { getDb } from "../db/shinraiDb.ts";
import { hasEducationStore } from "../lib/educationDomain.ts";
import { computeEducationHitlReport } from "../lib/educationHitlReport.ts";
import {
    buildGradebook,
    gradebookCsv,
    gradebookRecordSource,
    type GradeRecordRow,
} from "../lib/gradebook.ts";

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
        // D-001 needs "one release of live dual-write proven on a deployed SKU"
        // before the file-row fallback can be dropped — but until now the two
        // lanes were indistinguishable from outside, so the proof had nothing
        // to read. Report which lane served this view. Additive and
        // observational: it changes no row, and the fallback still works.
        // `rows` is listFiles() on the fallback path — count the GRADE rows, not
        // every file, or a namespace holding only submissions would report
        // "file_rows" while serving an empty class.
        const servedGrades = rows.filter((r) => r.kind === "grade").length;
        const record_source = gradebookRecordSource(fromDomain.length, servedGrades);
        return { gb: buildGradebook(rows), record_source };
    }

    router.get("/gradebook", requireAuth, (req, res) => {
        const view = viewFor(req, res);
        if (view === null) return;
        res.json({ ...view.gb, record_source: view.record_source });
    });

    // §5.3 HITL benchmark — teacher-minutes per sheet, measured + modeled.
    // Deterministic read over this namespace's drafts + grades + corrections;
    // the number a school budgets against. Reporting only, gates nothing.
    router.get("/gradebook/hitl", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        // ONE handle carries drafts AND the edu tables on both planes (the
        // Core ns handle and the local-first catalog store both bind them).
        const store = isLocalFirst()
            ? openLocalChatStore(tenantOf(res), product)
            : getDb().open(tenantOf(res), product);
        // Read before narrowing: `hasEducationStore` is a RUNTIME shape check, and once
        // every declared union member satisfies it the else branch types as `never` even
        // though it is still reachable if a store fails to match its own type. Both
        // branches want the same drafts, so hoisting costs nothing and keeps the fallback
        // honest instead of reading a property off `never`.
        const drafts = store.listDrafts();
        if (!hasEducationStore(store)) {
            res.json(
                computeEducationHitlReport({
                    drafts,
                    grades: [],
                    adjustments: [],
                    adjustmentsWindow: 0,
                }),
            );
            return;
        }
        const ADJUSTMENTS_WINDOW = 100;
        res.json(
            computeEducationHitlReport({
                drafts,
                grades: store.listGrades().map((g) => ({
                    grade_id: g.grade_id,
                    submission_id: g.submission_id,
                    items: store.listGradeItems(g.grade_id).length,
                })),
                adjustments: store.listRecentRubricAdjustments(ADJUSTMENTS_WINDOW),
                adjustmentsWindow: ADJUSTMENTS_WINDOW,
            }),
        );
    });

    router.get("/gradebook.csv", requireAuth, (req, res) => {
        const view = viewFor(req, res);
        if (view === null) return;
        res.setHeader("Content-Type", "text/csv; charset=utf-8");
        res.setHeader("Content-Disposition", 'attachment; filename="gradebook.csv"');
        // The CSV is a teacher's spreadsheet — the lane that served it is an
        // ops fact, so it rides a header and never a phantom column. Not in
        // Access-Control-Expose-Headers on purpose: no browser consumer needs
        // it, and the D-001 harness reads `record_source` off the JSON route.
        res.setHeader("X-Shinrai-Record-Source", view.record_source);
        res.send(gradebookCsv(view.gb));
    });

    return router;
}
