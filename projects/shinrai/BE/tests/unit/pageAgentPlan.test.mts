/**
 * pageAgentPlan.test.mts — PageAgent planner coercion (moat fail-closed).
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { coerceUiPlan, parseUiPlanRequest } from "../../src/lib/pageAgentPlan.ts";

test("parseUiPlanRequest rejects empty instruction", () => {
    assert.equal(parseUiPlanRequest({ page: "sketch", elements: [] }), null);
});

test("parseUiPlanRequest caps element count", () => {
    const elements = Array.from({ length: 200 }, (_, i) => ({
        id: `pa-${i}`,
        role: "button",
        label: `B${i}`,
    }));
    const req = parseUiPlanRequest({ instruction: "click", page: "sketch", elements });
    assert.ok(req);
    assert.equal(req!.elements.length, 120);
});

test("coerceUiPlan blocks click on moat element", () => {
    const elements = [{ id: "pa-1", role: "button", label: "Approve", moat: "approve" }];
    const plan = coerceUiPlan(
        JSON.stringify({ action: "click", target_id: "pa-1", reason: "send" }),
        elements,
    );
    assert.equal(plan.action, "moat_handoff");
    assert.equal(plan.moat_kind, "approve");
});

test("coerceUiPlan allows fill on non-moat input", () => {
    const elements = [{ id: "pa-2", role: "textbox", label: "Thickness" }];
    const plan = coerceUiPlan(
        JSON.stringify({ action: "fill", target_id: "pa-2", value: "12", reason: "set" }),
        elements,
    );
    assert.equal(plan.action, "fill");
    assert.equal(plan.value, "12");
});
