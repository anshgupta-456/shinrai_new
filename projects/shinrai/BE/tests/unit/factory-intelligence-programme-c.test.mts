/**
 * Programme C — Factory Intelligence unit tests.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, readdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-fi-c-"));
const prev = { ...process.env };
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SHINRAI_FACTORY_INTELLIGENCE = "1";
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = join(dir, "data");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
delete process.env.SIL_BASE_URL;
delete process.env.SIL_INTEL_TOKEN;

const {
    isFactoryIntelligenceEnabled,
    listFactoryRecipes,
    selectFactoryRecipe,
    listFactoryWorkspace,
    upsertJobSnapshot,
    buildDrawingView,
    annotateDrawing,
    bookmarkDrawing,
    highlightDrawing,
    trackRevision,
    cadWorkflowStatus,
    runFactoryQa,
    buildFactoryReport,
    compareRevisions,
    searchFactoryIntelligence,
    buildFactoryMemory,
    executeFactoryRecipe,
    _resetFactoryRuntimeBridgeForTests,
    _resetFactoryReportsForTests,
} = await import("../../src/lib/factoryIntelligence/index.ts");

const { createFactoryCase, patchFactoryCase } = await import("../../src/lib/factoryCases.ts");

const tenant = "tenant-fi";
const product = "factory";
const jobId = "job_fi_1";
let caseId = "";

before(() => {
    _resetFactoryRuntimeBridgeForTests();
    _resetFactoryReportsForTests();
    const created = createFactoryCase(tenant, product, {
        customer_en: "Acme Plate",
        customer_ja: "アクメ",
        title_en: "Hopper plate SPHC",
        title_ja: "ホッパー板",
        tier: "standard",
        priority: "normal",
    });
    caseId = created.case_id;
    patchFactoryCase(tenant, product, caseId, { job_id: jobId, stage: "sketch" });
    upsertJobSnapshot({
        job_id: jobId,
        status: "ready",
        readiness: "review_required",
        quote_ready: false,
        verify_report: {
            ok: false,
            problems: [{ category: "tolerance", severity: "warn", message: "Hole Ø tolerance missing" }],
            notes: ["Check SPHC gauge"],
        },
        clarify: [{ id: "c1", message: "Confirm bend angle" }],
        errors: [],
        ir_summary: {
            entity_count: 3,
            feature_count: 5,
            hole_count: 4,
            revision: "A",
            title: "Hopper plate SPHC",
        },
        artifact_state: { scad: true },
        pipeline_history: [{ stage: "extracting", at: "2026-08-01T10:00:00Z" }],
        revisions: [{ revision: "A", at: "2026-08-01T10:00:00Z", note: "initial" }],
        annotations: [],
        updated_at: new Date().toISOString(),
    });
});

after(() => {
    for (const [k, v] of Object.entries(prev)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
    try {
        rmSync(dir, { recursive: true, force: true });
    } catch {
        /* */
    }
});

test("flag exact match", () => {
    assert.equal(isFactoryIntelligenceEnabled({ SHINRAI_FACTORY_INTELLIGENCE: "1" }), true);
    assert.equal(isFactoryIntelligenceEnabled({}), false);
});

test("recipe catalogue closed deterministic set", () => {
    const recipes = listFactoryRecipes().map((r) => r.recipe_id);
    assert.deepEqual(
        recipes.sort(),
        [
            "factory.compare_revision_v1",
            "factory.qa_v1",
            "factory.report_v1",
            "factory.review_v1",
            "factory.search_v1",
        ].sort(),
    );
});

test("recipe selection", () => {
    assert.equal(selectFactoryRecipe({ utterance: "run QA tolerance" }).recipe_id, "factory.qa_v1");
    assert.equal(selectFactoryRecipe({ utterance: "drawing review" }).recipe_id, "factory.review_v1");
    assert.equal(
        selectFactoryRecipe({ utterance: "compare revision" }).recipe_id,
        "factory.compare_revision_v1",
    );
    assert.equal(selectFactoryRecipe({ recipe_id: "factory.search_v1" }).recipe_id, "factory.search_v1");
});

test("workspace lists seeded case", () => {
    const list = listFactoryWorkspace(tenant, product, { limit: 20 });
    assert.ok(list.some((c) => c.case_id === caseId && c.job_id === jobId));
    assert.ok(list.some((c) => c.review_status === "review_required"));
});

test("drawing view + annotations + bookmarks + highlights", () => {
    const view = buildDrawingView(jobId);
    assert.equal(view.ok, true);
    assert.equal(view.drawing?.revision, "A");
    annotateDrawing(jobId, { kind: "note", text: "Check fillet" });
    bookmarkDrawing(jobId, "hole pattern");
    highlightDrawing(jobId, "SPHC 3.2t");
    const again = buildDrawingView(jobId);
    assert.ok(again.annotations.length >= 3);
});

test("revision tracking", () => {
    trackRevision(jobId, "B", "operator edit");
    const cmp = compareRevisions(jobId);
    assert.equal(cmp.ok, true);
    assert.equal(cmp.current, "B");
    assert.ok(cmp.revisions.some((r) => r.revision === "A"));
    assert.ok(cmp.revisions.some((r) => r.revision === "B"));
    assert.equal(cmp.delta?.from, "A");
    assert.equal(cmp.delta?.to, "B");
});

test("QA findings from verify_report", () => {
    const qa = runFactoryQa(jobId);
    assert.equal(qa.ok, true);
    assert.ok(qa.findings.some((f) => f.category === "tolerance"));
    assert.ok(qa.findings.some((f) => f.category === "clarify"));
    assert.ok(qa.findings.some((f) => f.category === "readiness"));
});

test("CAD workflow status", () => {
    const wf = cadWorkflowStatus(jobId);
    assert.equal(wf.ok, true);
    assert.equal(wf.processing_status, "ready");
    assert.equal(wf.export_status, "available");
});

test("reports markdown", () => {
    const out = buildFactoryReport({ kind: "qa", job_id: jobId, case_id: caseId });
    assert.equal(out.ok, true);
    assert.match(out.report?.markdown || "", /# QA Report/);
    assert.match(out.report?.markdown || "", /Hole/);
});

test("search drawings projects qa", () => {
    const hits = searchFactoryIntelligence(tenant, product, "Hopper", { case_id: caseId });
    assert.ok(hits.some((h) => h.kind === "project" || h.kind === "drawing"));
    const qaHits = searchFactoryIntelligence(tenant, product, "tolerance", { job_id: jobId });
    assert.ok(qaHits.some((h) => h.kind === "qa"));
});

test("memory related context", () => {
    const mem = buildFactoryMemory(tenant, product, caseId);
    assert.equal(mem.case_id, caseId);
    assert.ok(mem.previous_inspections.length >= 1);
    assert.ok(mem.engineering_references.some((r) => r.startsWith("revision:")));
});

test("pipeline integration: qa recipe", async () => {
    const out = await executeFactoryRecipe({
        tenantId: tenant,
        product,
        recipe_id: "factory.qa_v1",
        job_id: jobId,
        case_id: caseId,
    });
    assert.equal(out.ok, true);
    assert.equal(out.pipeline?.ok, true);
    assert.ok(out.pipeline?.stages.some((s) => s.stage === "load_factory_runtime"));
    assert.ok(Array.isArray(out.result?.findings));
});

test("pipeline integration: review + report + compare", async () => {
    const review = await executeFactoryRecipe({
        tenantId: tenant,
        product,
        recipe_id: "factory.review_v1",
        job_id: jobId,
        case_id: caseId,
    });
    assert.equal(review.ok, true);
    assert.ok(review.result?.drawing);

    const report = await executeFactoryRecipe({
        tenantId: tenant,
        product,
        recipe_id: "factory.report_v1",
        job_id: jobId,
        case_id: caseId,
        report_kind: "engineering",
    });
    assert.equal(report.ok, true);
    assert.ok(report.result?.report);

    const cmp = await executeFactoryRecipe({
        tenantId: tenant,
        product,
        recipe_id: "factory.compare_revision_v1",
        job_id: jobId,
    });
    assert.equal(cmp.ok, true);
    assert.ok(cmp.result?.delta);
});

test("pipeline recovery: missing job", async () => {
    const out = await executeFactoryRecipe({
        tenantId: tenant,
        product,
        recipe_id: "factory.qa_v1",
        job_id: "missing-job",
    });
    assert.equal(out.ok, false);
    assert.equal(out.recovery?.reason, "job_missing");
});

test("architecture fence: no Spark/SIL/CAD kernel/WR pipeline imports", () => {
    const root = join(process.cwd(), "src/lib/factoryIntelligence");
    const offenders = [];
    for (const f of readdirSync(root).filter((x) => x.endsWith(".ts"))) {
        const text = readFileSync(join(root, f), "utf8");
        if (/silClient|sparkClient|from\s+['"]node:child_process['"]/.test(text)) {
            offenders.push(f);
        }
        if (/lib\/workspace\/(pipeline|scheduler|toolRuntime)/.test(text)) offenders.push(f);
        if (/projects\/shinrai\/factory|engineering_parser|constraint_graph/.test(text)) {
            offenders.push(f);
        }
    }
    assert.deepEqual(offenders, []);
});
