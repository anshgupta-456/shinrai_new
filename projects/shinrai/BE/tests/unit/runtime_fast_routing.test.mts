/**
 * runtime_fast_routing.test.mts — unit tests for runtimeFor() fast-lane routing.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Option B (founder 2026-06-15): web-research turns are orchestrated on the qwopus
 * fast-lane runtime, non-web turns on the 26B genius. runtimeFor(product, {fast})
 * must:
 *   - return the genius runtime by default (no fast opt)
 *   - return the FAST runtime when {fast:true} and the FAST env is configured
 *   - GRACEFULLY fall back to the genius runtime when {fast:true} but FAST is unset
 *     (the fast lane is additive — never required for web turns to work)
 */
import { test } from "node:test";
import assert from "node:assert/strict";

// Configure runtime env BEFORE importing the module (env is read at call time, but
// set it up front to be safe across import ordering).
process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = "http://genius-corp:8801";
process.env.SHINRAI_AGENT_RUNTIME_KEY_CORPORATE = "genius-corp-key";
process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION = "http://genius-edu:8802";
process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION = "genius-edu-key";

const { runtimeFor } = await import("../../src/lib/agentRuntime.ts");

test("default (no fast) → genius runtime", () => {
    const t = runtimeFor("corporate" as never);
    assert.equal(t.baseUrl, "http://genius-corp:8801");
    assert.equal(t.key, "genius-corp-key");
});

test("fast:true with FAST configured → fast runtime", () => {
    process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE_FAST = "http://qwopus-corp:8803";
    process.env.SHINRAI_AGENT_RUNTIME_KEY_CORPORATE_FAST = "fast-corp-key";
    const t = runtimeFor("corporate" as never, { fast: true });
    assert.equal(t.baseUrl, "http://qwopus-corp:8803");
    assert.equal(t.key, "fast-corp-key");
});

test("fast:true but FAST unset → graceful fallback to genius", () => {
    delete process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION_FAST;
    delete process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION_FAST;
    const t = runtimeFor("education" as never, { fast: true });
    assert.equal(t.baseUrl, "http://genius-edu:8802", "must fall back to the genius runtime");
    assert.equal(t.key, "genius-edu-key");
});

test("fast:true with only a FAST url but no key → fallback (both required)", () => {
    process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION_FAST = "http://qwopus-edu:8804";
    delete process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION_FAST;
    const t = runtimeFor("education" as never, { fast: true });
    assert.equal(t.baseUrl, "http://genius-edu:8802", "partial fast config must not be used");
});
