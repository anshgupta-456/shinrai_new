/**
 * silStrangler.test.mts — P5-M4 / P5-C7 one-orchestrator fence.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Hermetic: no network. Mutation-proves dual-start fail-closed.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
    SIL_CUTOVER_MATRIX,
    armTurn,
    detectToolHeavyIntent,
    DualOrchestratorError,
    ownerForRecipe,
    selectRecipeForChatTurn,
    silOrchestratorEnabled,
} from "../../src/lib/silStrangler.ts";

test("flag off → always hermes", () => {
    const env = { SIL_ORCHESTRATOR: "0" };
    assert.equal(silOrchestratorEnabled(env), false);
    assert.equal(ownerForRecipe("chat.simple", env), "hermes");
    assert.equal(ownerForRecipe("rag.hybrid_v1", env), "hermes");
});

test("flag on → cutover matrix", () => {
    const env = { SIL_ORCHESTRATOR: "1" };
    assert.equal(silOrchestratorEnabled(env), true);
    assert.equal(ownerForRecipe("chat.simple", env), "sil");
    assert.equal(ownerForRecipe("rag.hybrid_v1", env), "sil");
    assert.equal(ownerForRecipe("ocr.extract_v1", env), "sil");
    assert.equal(ownerForRecipe("search.federated_v1", env), "sil");
    assert.equal(ownerForRecipe("agent.tool_loop_v1", env), "hermes");
    assert.equal(ownerForRecipe("unknown.recipe", env), "hermes");
});

test("matrix table is complete for known recipes", () => {
    assert.equal(SIL_CUTOVER_MATRIX["chat.simple"], "sil");
    assert.equal(SIL_CUTOVER_MATRIX["agent.tool_loop_v1"], "hermes");
});

test("selectRecipe maps ground / tool-heavy", () => {
    assert.equal(selectRecipeForChatTurn({ message: "hi" }), "chat.simple");
    assert.equal(
        selectRecipeForChatTurn({ message: "cite the contract", ground: true }),
        "rag.hybrid_v1",
    );
    assert.equal(
        selectRecipeForChatTurn({ message: "send an email to bob", toolHeavy: true }),
        "agent.tool_loop_v1",
    );
});

test("detectToolHeavyIntent catches mint surfaces", () => {
    assert.equal(detectToolHeavyIntent("please send email to a@b.c"), true);
    assert.equal(detectToolHeavyIntent("what is the weather"), false);
    assert.equal(detectToolHeavyIntent("メールを送って"), true);
});

test("armTurn: sil then hermes fails closed (mutation)", () => {
    const arm = armTurn("sil");
    arm.startSil();
    assert.throws(() => arm.startHermes(), DualOrchestratorError);
});

test("armTurn: hermes then sil fails closed (mutation)", () => {
    const arm = armTurn("hermes");
    arm.startHermes();
    assert.throws(() => arm.startSil(), DualOrchestratorError);
});

test("armTurn: wrong arm for owner fails closed", () => {
    const arm = armTurn("sil");
    assert.throws(() => arm.startHermes(), DualOrchestratorError);
    assert.equal(arm.started(), null);
});

test("armTurn: double start same arm fails closed", () => {
    const arm = armTurn("hermes");
    arm.startHermes();
    assert.throws(() => arm.startHermes(), DualOrchestratorError);
});
