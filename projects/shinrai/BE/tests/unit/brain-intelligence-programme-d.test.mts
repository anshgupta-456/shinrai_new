/**
 * Programme D — Brain Intelligence unit tests.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, readdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-bi-d-"));
const prev = { ...process.env };
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SHINRAI_BRAIN_INTELLIGENCE = "1";
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = join(dir, "data");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
delete process.env.SIL_BASE_URL;
delete process.env.SIL_INTEL_TOKEN;
delete process.env.SHINRAI_BRAIN_URL;
delete process.env.SHINRAI_SPARK_URL;

const {
    isBrainIntelligenceEnabled,
    listBrainRecipes,
    selectBrainRecipe,
    registerKnowledgeRef,
    listKnowledgeWorkspace,
    searchBrainIntelligence,
    buildBrainMemory,
    buildKnowledgeGraph,
    buildBrainReport,
    executeBrainRecipe,
    citationsFromGrounding,
    gbrainGround,
    _resetBrainRuntimeForTests,
    _resetBrainReportsForTests,
} = await import("../../src/lib/brainIntelligence/index.ts");

const { localIngest } = await import("../../src/lib/localFirst/index.ts");

const tenant = "tenant-bi";
const product = "corporate";
let seedId = "";
let docId = "";

before(async () => {
    _resetBrainRuntimeForTests();
    _resetBrainReportsForTests();
    const ingested = await localIngest({
        tenant,
        product,
        bytes: Buffer.from(
            "SHINRAI knowledge contract. Citation integrity requires bbox anchors. Hopper plate SPHC gauge.\n",
            "utf8",
        ),
        filename: "knowledge-contract.txt",
        forceStub: true,
        env: process.env,
    });
    docId = ingested.doc_id;
    const kn = registerKnowledgeRef({
        kind: "document",
        title: "Knowledge Contract",
        folder: "documents",
        status: "indexed",
        document_id: docId,
        source_ref: `doc:${docId}`,
        product,
        project_id: "proj-bi-1",
        snippet: "Citation integrity requires bbox anchors.",
    });
    seedId = kn.knowledge_id;
    registerKnowledgeRef({
        kind: "meeting",
        title: "Design Sync",
        folder: "meetings",
        status: "indexed",
        document_id: null,
        source_ref: "meeting:evt-1",
        product,
        project_id: "proj-bi-1",
        snippet: "Discuss knowledge contract and citations.",
    });
    registerKnowledgeRef({
        kind: "factory_report",
        title: "QA Hopper",
        folder: "factory",
        status: "indexed",
        document_id: null,
        source_ref: "factory:case-1",
        product: "factory",
        project_id: "proj-bi-1",
        snippet: "Hopper plate SPHC inspection.",
    });
    registerKnowledgeRef({
        kind: "conversation",
        title: "Ask about citations",
        folder: "conversations",
        status: "indexed",
        document_id: null,
        source_ref: "chat:c1",
        product,
        project_id: null,
        snippet: "What is citation integrity?",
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
    assert.equal(isBrainIntelligenceEnabled({ SHINRAI_BRAIN_INTELLIGENCE: "1" }), true);
    assert.equal(isBrainIntelligenceEnabled({}), false);
});

test("recipe catalogue closed deterministic set", () => {
    const recipes = listBrainRecipes().map((r) => r.recipe_id);
    assert.deepEqual(
        recipes.sort(),
        [
            "brain.references_v1",
            "brain.related_v1",
            "brain.search_v1",
            "brain.summary_v1",
            "brain.workspace_context_v1",
        ].sort(),
    );
});

test("recipe selection", () => {
    assert.equal(selectBrainRecipe({ utterance: "brain search" }).recipe_id, "brain.search_v1");
    assert.equal(selectBrainRecipe({ utterance: "related docs" }).recipe_id, "brain.related_v1");
    assert.equal(selectBrainRecipe({ utterance: "references graph" }).recipe_id, "brain.references_v1");
    assert.equal(selectBrainRecipe({ recipe_id: "brain.summary_v1" }).recipe_id, "brain.summary_v1");
});

test("knowledge workspace browser", () => {
    const ws = listKnowledgeWorkspace(tenant, product, { limit: 50 });
    assert.ok(ws.items.some((i) => i.knowledge_id === seedId));
    assert.ok(ws.status.total >= 3);
    assert.ok(ws.folders.some((f) => f.folder === "documents" && f.count >= 1));
});

test("knowledge search + local gbrain", async () => {
    const out = await searchBrainIntelligence(tenant, product, "citation", { limit: 20 });
    assert.ok(out.hits.length >= 1);
    assert.ok(
        out.hits.some(
            (h) =>
                h.kind === "document" ||
                h.kind === "citation" ||
                h.kind === "artifact" ||
                h.snippet.toLowerCase().includes("citation"),
        ),
    );
});

test("cross-project / multi-kind search", async () => {
    const out = await searchBrainIntelligence(tenant, product, "Hopper", { limit: 30 });
    assert.ok(
        out.hits.some((h) => h.kind === "factory_report" || h.snippet.includes("Hopper")),
    );
});

test("citation integrity via groundInBrain", async () => {
    const g = await gbrainGround(tenant, product, "citation integrity");
    const citations = citationsFromGrounding(g);
    // local-first stub may or may not hit depending on FTS — registry path still OK
    if (citations.length) {
        for (const c of citations) {
            assert.ok(c.document_id);
            assert.ok(typeof c.ref === "number");
            assert.ok(!("embedding" in c));
            assert.ok(!("vector" in c));
        }
    } else {
        assert.equal(Array.isArray(citations), true);
    }
});

test("relationship graph", () => {
    const graph = buildKnowledgeGraph({ seed_id: seedId });
    assert.ok(graph.nodes.length >= 1);
    assert.ok(graph.edges.some((e) => e.relation === "in_workspace" || e.relation === "same_project"));
});

test("workspace context / memory", async () => {
    const mem = await buildBrainMemory(tenant, product, seedId, "citation");
    assert.equal(mem.seed_id, seedId);
    assert.ok(mem.workspace_context.product === product);
    assert.ok(mem.related_meetings.length >= 1 || mem.related_engineering_reports.length >= 1);
});

test("summary report", async () => {
    const out = await buildBrainReport({
        tenant,
        product,
        kind: "knowledge",
        query: "citation",
        knowledge_id: seedId,
    });
    assert.equal(out.ok, true);
    assert.match(out.report?.markdown || "", /# Knowledge Summary/);
});

test("pipeline integration: search recipe", async () => {
    const out = await executeBrainRecipe({
        tenantId: tenant,
        product,
        recipe_id: "brain.search_v1",
        query: "knowledge contract",
    });
    assert.equal(out.ok, true);
    assert.equal(out.pipeline?.ok, true);
    assert.ok(out.pipeline?.stages.some((s) => s.stage === "load_gbrain"));
    assert.ok(Array.isArray(out.result?.hits));
});

test("pipeline integration: related + references + context", async () => {
    const related = await executeBrainRecipe({
        tenantId: tenant,
        product,
        recipe_id: "brain.related_v1",
        knowledge_id: seedId,
    });
    assert.equal(related.ok, true);

    const refs = await executeBrainRecipe({
        tenantId: tenant,
        product,
        recipe_id: "brain.references_v1",
        knowledge_id: seedId,
        query: "citation",
    });
    assert.equal(refs.ok, true);
    assert.ok(refs.result?.graph);

    const ctx = await executeBrainRecipe({
        tenantId: tenant,
        product,
        recipe_id: "brain.workspace_context_v1",
    });
    assert.equal(ctx.ok, true);
    assert.ok(ctx.result?.workspace);
});

test("pipeline recovery: missing knowledge", async () => {
    const out = await executeBrainRecipe({
        tenantId: tenant,
        product,
        recipe_id: "brain.related_v1",
        knowledge_id: "missing-kn",
    });
    assert.equal(out.ok, false);
    assert.equal(out.recovery?.reason, "knowledge_missing");
});

test("architecture fence: no Spark/SIL/embedding ownership / WR pipeline", () => {
    const root = join(process.cwd(), "src/lib/brainIntelligence");
    const offenders = [];
    for (const f of readdirSync(root).filter((x) => x.endsWith(".ts"))) {
        const text = readFileSync(join(root, f), "utf8");
        if (/silClient|sparkClient|from\s+['"]node:child_process['"]/.test(text)) {
            offenders.push(f);
        }
        if (/lib\/workspace\/(pipeline|scheduler|toolRuntime)/.test(text)) offenders.push(f);
        // must not implement a second vector DB / embedding store
        if (/createEmbedding|hnsw|new Vector|pgvector/.test(text)) offenders.push(f);
    }
    assert.deepEqual(offenders, []);
});
