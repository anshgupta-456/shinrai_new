/**
 * Phase 6 Wave 4 — Developer Intelligence unit tests.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, readdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-p6w4-"));

const prevEnv = {
    SHINRAI_DB_PATH: process.env.SHINRAI_DB_PATH,
    SHINRAI_FACTORY_DB_PATH: process.env.SHINRAI_FACTORY_DB_PATH,
    SHINRAI_WORKSPACE_RUNTIME: process.env.SHINRAI_WORKSPACE_RUNTIME,
    SHINRAI_DEV_RUNTIME: process.env.SHINRAI_DEV_RUNTIME,
    SHINRAI_DEV_INTELLIGENCE: process.env.SHINRAI_DEV_INTELLIGENCE,
    SUPABASE_JWT_SECRET: process.env.SUPABASE_JWT_SECRET,
    SHINRAI_MOAT_SECRET: process.env.SHINRAI_MOAT_SECRET,
    SIL_BASE_URL: process.env.SIL_BASE_URL,
    SIL_INTEL_TOKEN: process.env.SIL_INTEL_TOKEN,
};
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SHINRAI_WORKSPACE_RUNTIME = "1";
process.env.SHINRAI_DEV_RUNTIME = "1";
process.env.SHINRAI_DEV_INTELLIGENCE = "1";
process.env.SUPABASE_JWT_SECRET = process.env.SUPABASE_JWT_SECRET || "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = process.env.SHINRAI_MOAT_SECRET || "b".repeat(48);
delete process.env.SIL_BASE_URL;
delete process.env.SIL_INTEL_TOKEN;

const {
    isDevIntelligenceEnabled,
    listIntents,
    classifyUtterance,
    mapIntentToRecipe,
    discoverCapabilities,
    validateMapping,
    resolveDeveloperIntent,
    suggestFromHistory,
    planRecovery,
    _resetIntentEventsForTests,
} = await import("../../src/lib/devIntelligence/index.ts");

before(() => {
    _resetIntentEventsForTests();
});

after(() => {
    _resetIntentEventsForTests();
    for (const [k, v] of Object.entries(prevEnv)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
    rmSync(dir, { recursive: true, force: true });
});

test("feature flag exact match", () => {
    assert.equal(isDevIntelligenceEnabled({ SHINRAI_DEV_INTELLIGENCE: "1" }), true);
    assert.equal(isDevIntelligenceEnabled({ SHINRAI_DEV_INTELLIGENCE: "true" }), false);
    assert.equal(isDevIntelligenceEnabled({}), false);
});

test("intent registry is closed and maps to local_sandbox recipes", () => {
    const intents = listIntents();
    assert.ok(intents.length >= 15);
    for (const d of intents) {
        assert.ok(d.recipe_id.startsWith("code."));
        assert.ok(d.tool_ref.startsWith("dev."));
        const m = mapIntentToRecipe(d.intent_id);
        assert.ok(m);
        const v = validateMapping(m!);
        assert.equal(v.ok, true, `${d.intent_id}: ${v.errors.join(",")}`);
    }
});

test("classify deterministic: git status / search / build", () => {
    const g = classifyUtterance("git status");
    assert.equal(g.primary?.intent_id, "intent.dev.git_status");
    assert.ok(g.confidence === "high" || g.confidence === "medium");

    const s = classifyUtterance("search TODO markers");
    assert.equal(s.primary?.intent_id, "intent.dev.search");

    const b = classifyUtterance("npm run build");
    assert.equal(b.primary?.intent_id, "intent.dev.build");
});

test("capability discovery lists local tools + intents", () => {
    const cap = discoverCapabilities("corporate");
    assert.equal(cap.wave, "p6-w4");
    assert.ok(cap.intents.length >= 15);
    assert.ok(cap.recipes.includes("code.git_status_v1"));
    assert.ok(cap.tools.includes("dev.git_status"));
});

test("resolve produces execution metadata but does not execute", () => {
    const out = resolveDeveloperIntent({
        utterance: "git status",
        tenantId: "t1",
        product: "corporate",
        context: {
            workspace_id: "ws1",
            project_id: "p1",
            workspace_root: "/repo",
        },
    });
    assert.equal(out.ok, true);
    assert.equal(out.recipe_id, "code.git_status_v1");
    assert.equal(out.execution?.tool_ref, "dev.git_status");
    assert.equal(out.execution?.project_id, "p1");
    assert.equal(out.execution?.metadata.source, "intent_resolver");
    assert.ok(out.events.some((e) => e.type === "developer_intent_resolved"));
});

test("forced intent_id skips classification", () => {
    const out = resolveDeveloperIntent({
        utterance: "whatever",
        tenantId: "t1",
        intent_id: "intent.dev.test",
        context: { project_id: "p1", workspace_root: "/r" },
    });
    assert.equal(out.ok, true);
    assert.equal(out.intent_id, "intent.dev.test");
    assert.equal(out.recipe_id, "code.test_v1");
});

test("ambiguous / unknown triggers recovery without execution", () => {
    const out = resolveDeveloperIntent({
        utterance: "xyzzy completely unknown nonsense",
        tenantId: "t1",
        context: { workspace_id: "ws1" },
    });
    assert.equal(out.ok, false);
    assert.ok(out.recovery);
    assert.ok(out.suggestions && out.suggestions.length > 0);
    assert.equal(out.execution, null);
});

test("history-based suggestions", () => {
    const s = suggestFromHistory({
        recent: [
            { intent_id: "intent.dev.build", label: "build" },
            { recipe_id: "code.test_v1", label: "tests" },
            { label: "git status" },
        ],
    });
    assert.ok(s.some((x) => x.intent_id === "intent.dev.build"));
    assert.ok(s.some((x) => x.reason === "history"));
});

test("recovery plan for low confidence", () => {
    const c = classifyUtterance("status");
    const rec = planRecovery({ classification: c, validationOk: true });
    assert.ok(rec.plan);
    assert.ok(rec.suggestions.length >= 1);
});

test("architecture fence: no Spark/SIL/spawn/execute in devIntelligence", () => {
    const root = join(process.cwd(), "src/lib/devIntelligence");
    const files = readdirSync(root).filter((f) => f.endsWith(".ts"));
    const offenders: string[] = [];
    for (const f of files) {
        const text = readFileSync(join(root, f), "utf8");
        if (/silClient|sparkClient|child_process|runDevViaPipeline|runDevViaToolInvoke/.test(text)) {
            offenders.push(f);
        }
        if (/from\s+['"]node:child_process['"]/.test(text)) offenders.push(f);
    }
    assert.deepEqual(offenders, []);
});
