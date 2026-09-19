/**
 * routes/roster.ts — class 名簿 import, rubric authoring, teacher-confirmed
 * grade binding (E3.2 / E3.3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 *   GET  /agent/roster                         → students in this ns
 *   POST /agent/roster                         → { csv } import
 *   GET  /agent/roster/propose?name=           → candidates, never bound
 *   GET  /agent/roster/propose-from-file?file_id= → OCR name block → candidates, never bound
 *   GET  /agent/grades                         → domain grades (backfills file rows)
 *   POST /agent/grades/autograde               → queue ungraded submissions (draft only)
 *   POST /agent/grades/:gradeId/bind           → { student_id } teacher confirm
 *   POST /agent/grades/:gradeId/bind-rubric    → { rubric_id } teacher confirm
 *   GET  /agent/rubrics                        → rubrics + criteria
 *   POST /agent/rubrics                        → upsert { title, criteria[], rubric_id? }
 *   POST /agent/rubrics/promote                → { file_id } idempotent, no invented criteria
 *
 * Education-only. Corporate gets 404 (the SKU has no roster). Namespace still
 * comes from the verified principal + product header, never the body.
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { filePlainText } from "../lib/gradeEvidence.ts";
import { openMirrorStore } from "../lib/localFirst/index.ts";
import { extractNameBlock, hasEducationStore, parseCriterionInputs } from "../lib/educationDomain.ts";
import { enqueueUngradedSubmissions } from "../lib/educationRoutines.ts";

const INTERNAL_FILE_KINDS = new Set(["grade", "exam", "submission"]);

export function rosterRouter(): Router {
    const router = Router();

    function eduStore(req: Request, res: Response) {
        const product = productOf(req, res);
        if (product === null) return null;
        res.setHeader("Cache-Control", "no-store");
        if (product !== "education") {
            res.status(404).json({ error: "not_found" });
            return null;
        }
        const store = openMirrorStore(tenantOf(res), product);
        if (!hasEducationStore(store)) {
            res.status(501).json({ error: "education_store_unavailable" });
            return null;
        }
        return store;
    }

    router.get("/roster", requireAuth, (req, res) => {
        const store = eduStore(req, res);
        if (store === null) return;
        store.backfillEducationRecords();
        res.json({ students: store.listStudents() });
    });

    router.post("/roster", requireAuth, (req, res) => {
        const store = eduStore(req, res);
        if (store === null) return;
        const csv = typeof req.body?.csv === "string" ? req.body.csv : "";
        if (!csv.trim()) {
            res.status(400).json({ error: "csv_required" });
            return;
        }
        try {
            const result = store.importRosterCsv(csv);
            res.json({
                inserted: result.inserted.length,
                skipped_duplicates: result.skipped_duplicates,
                skipped_empty: result.skipped_empty,
                students: result.inserted,
            });
        } catch (err) {
            res.status(400).json({ error: "invalid_csv", message: err instanceof Error ? err.message : "invalid" });
        }
    });

    router.get("/roster/propose", requireAuth, (req, res) => {
        const store = eduStore(req, res);
        if (store === null) return;
        const name = typeof req.query.name === "string" ? req.query.name : "";
        res.json({ students: store.proposeStudentsForName(name) });
    });

    router.get("/roster/propose-from-file", requireAuth, async (req, res) => {
        const store = eduStore(req, res);
        if (store === null) return;
        const fileId = typeof req.query.file_id === "string" ? req.query.file_id.trim() : "";
        if (!fileId) {
            res.status(400).json({ error: "file_id_required" });
            return;
        }
        const file = store.getFile(fileId);
        if (!file) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const product = productOf(req, res);
        if (product === null) return;
        const text = await filePlainText(tenantOf(res), product, fileId);
        const name_hint = extractNameBlock(text);
        res.json({
            name_hint,
            students: name_hint ? store.proposeStudentsForName(name_hint) : [],
        });
    });

    router.get("/grades", requireAuth, (req, res) => {
        const store = eduStore(req, res);
        if (store === null) return;
        store.backfillEducationRecords();
        res.json({ grades: store.listGrades() });
    });

    router.post("/grades/autograde", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        if (product !== "education") {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const queued = enqueueUngradedSubmissions(tenantOf(res), product);
        res.status(202).json({ queued });
    });

    router.post("/grades/:gradeId/bind", requireAuth, (req, res) => {
        const store = eduStore(req, res);
        if (store === null) return;
        const studentId = typeof req.body?.student_id === "string" ? req.body.student_id : "";
        const bound = store.bindGradeStudent(req.params.gradeId, studentId);
        if (!bound) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json(bound);
    });

    router.post("/grades/:gradeId/bind-rubric", requireAuth, (req, res) => {
        const store = eduStore(req, res);
        if (store === null) return;
        const rubricId = typeof req.body?.rubric_id === "string" ? req.body.rubric_id : "";
        if (!rubricId.trim()) {
            res.status(400).json({ error: "rubric_id_required" });
            return;
        }
        const bound = store.bindGradeRubric(req.params.gradeId, rubricId);
        if (!bound) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json(bound);
    });

    router.get("/rubrics", requireAuth, (req, res) => {
        const store = eduStore(req, res);
        if (store === null) return;
        res.json({
            rubrics: store.listRubrics().map((r) => ({
                ...r,
                criteria: store.listRubricCriteria(r.rubric_id),
            })),
        });
    });

    router.post("/rubrics", requireAuth, (req, res) => {
        const store = eduStore(req, res);
        if (store === null) return;
        const title = typeof req.body?.title === "string" ? req.body.title.trim() : "";
        const rubricId = typeof req.body?.rubric_id === "string" ? req.body.rubric_id.trim() : "";
        const sourceFileId =
            typeof req.body?.source_file_id === "string" ? req.body.source_file_id.trim() : "";
        if (!title && !rubricId) {
            res.status(400).json({ error: "title_required" });
            return;
        }
        if (rubricId && !store.listRubrics().some((r) => r.rubric_id === rubricId)) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        try {
            const row = store.upsertRubric({
                rubric_id: rubricId || undefined,
                title,
                source_file_id: sourceFileId || undefined,
                criteria: Array.isArray(req.body?.criteria)
                    ? parseCriterionInputs(req.body.criteria)
                    : undefined,
            });
            res.json({ ...row, criteria: store.listRubricCriteria(row.rubric_id) });
        } catch (err) {
            res.status(400).json({ error: "invalid_rubric", message: err instanceof Error ? err.message : "invalid" });
        }
    });

    router.post("/rubrics/promote", requireAuth, (req, res) => {
        const store = eduStore(req, res);
        if (store === null) return;
        const fileId = typeof req.body?.file_id === "string" ? req.body.file_id.trim() : "";
        if (!fileId) {
            res.status(400).json({ error: "file_id_required" });
            return;
        }
        const file = store.getFile(fileId);
        if (!file || INTERNAL_FILE_KINDS.has(file.kind)) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const row = store.promoteRubricFromFile(fileId);
        if (!row) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const criteria = parseCriterionInputs(req.body?.criteria);
        if (criteria.length > 0) {
            store.upsertRubric({ rubric_id: row.rubric_id, title: row.title, criteria });
        }
        res.json({ ...row, criteria: store.listRubricCriteria(row.rubric_id) });
    });

    return router;
}
