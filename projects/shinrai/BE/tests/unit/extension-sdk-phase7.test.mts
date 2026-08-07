/**
 * Phase 7 — Extension SDK / API Freeze unit tests.
 * Specs only — asserts no plugin execution surface.
 */
import { test, after } from "node:test";
import assert from "node:assert/strict";

const prev = { ...process.env };
process.env.SHINRAI_EXTENSION_SDK = "1";
delete process.env.SHINRAI_PLUGIN_RUNTIME;
delete process.env.SHINRAI_MARKETPLACE;

const {
    isExtensionSdkEnabled,
    buildSdkManifest,
    listCapabilities,
    listPublicApis,
    listInternalApis,
    assertNoInternalLeak,
    assertNoExtensionExecution,
    classifyEventType,
    PUBLIC_RECIPE_CATALOGUES,
    SDK_CONTRACT_VERSION,
    FORBIDDEN_SURFACES,
} = await import("../../src/lib/extensionSdk/index.ts");

after(() => {
    for (const [k, v] of Object.entries(prev)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
});

test("flag exact match", () => {
    assert.equal(isExtensionSdkEnabled({ SHINRAI_EXTENSION_SDK: "1" }), true);
    assert.equal(isExtensionSdkEnabled({ SHINRAI_EXTENSION_SDK: "true" }), false);
    assert.equal(isExtensionSdkEnabled({}), false);
});

test("manifest freezes plugin runtime off", () => {
    const m = buildSdkManifest();
    assert.equal(m.phase, "7");
    assert.equal(m.contract_version, SDK_CONTRACT_VERSION);
    assert.equal(m.plugin_runtime, false);
    assert.equal(m.marketplace, false);
    assert.equal(m.extension_execution, false);
    assert.equal(m.integrity.no_internal_leak, true);
    assert.equal(m.integrity.no_extension_execution, true);
});

test("no public API leaks /internal or secrets", () => {
    const leak = assertNoInternalLeak();
    assert.equal(leak.ok, true, leak.leaks.join(","));
    for (const a of listPublicApis()) {
        assert.notEqual(a.visibility, "internal");
        assert.ok(!a.path_or_prefix.startsWith("/internal"));
        assert.ok(!/SECRET|TOKEN|ENC_KEY/.test(a.path_or_prefix));
    }
});

test("internal inventory is non-empty and marked internal", () => {
    const internal = listInternalApis();
    assert.ok(internal.length >= 5);
    for (const a of internal) {
        assert.equal(a.visibility, "internal");
    }
});

test("capabilities are definition-only (not executable by extension)", () => {
    const caps = listCapabilities();
    assert.ok(caps.length >= 10);
    for (const c of caps) {
        assert.equal(c.executable_by_extension, false);
        assert.equal(c.version, "1");
    }
    assert.ok(caps.some((c) => c.capability_id === "filesystem.read"));
    assert.ok(caps.some((c) => c.capability_id === "brain.search"));
    assert.ok(caps.some((c) => c.capability_id === "terminal.exec"));
});

test("permission matrix forbids extension execution in phase 7", () => {
    const r = assertNoExtensionExecution();
    assert.equal(r.ok, true, r.violations.join(","));
});

test("event classification covers public chat frames", () => {
    assert.equal(classifyEventType("text_delta"), "public");
    assert.equal(classifyEventType("approval_draft"), "public");
    assert.equal(classifyEventType("workspace_created"), "wr_experimental");
    assert.equal(classifyEventType("pipeline_step"), "wr_experimental");
});

test("recipe catalogues include SoR IDs", () => {
    assert.ok(PUBLIC_RECIPE_CATALOGUES.workspace_runtime.includes("rag.hybrid_v1"));
    assert.ok(PUBLIC_RECIPE_CATALOGUES.developer.includes("code.terminal_exec_v1"));
    assert.ok(PUBLIC_RECIPE_CATALOGUES.meeting_intelligence.includes("meeting.followup_v1"));
    assert.ok(PUBLIC_RECIPE_CATALOGUES.factory_intelligence.includes("factory.qa_v1"));
    assert.ok(PUBLIC_RECIPE_CATALOGUES.brain_intelligence.includes("brain.search_v1"));
});

test("forbidden surfaces named", () => {
    assert.ok(FORBIDDEN_SURFACES.some((s) => /Plugin Runtime/i.test(s)));
    assert.ok(FORBIDDEN_SURFACES.some((s) => /Marketplace/i.test(s)));
});
