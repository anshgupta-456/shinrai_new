import { test } from "node:test";
import assert from "node:assert/strict";

const {
    authProductForLoginLane,
    initialLoginLane,
    requestedFactoryLauncher,
}: typeof import("../../src/lib/login-flow.ts") = await import("../../src/lib/login-flow.ts");

test("Factory launcher is selected only for the exact Factory destination", () => {
    assert.equal(requestedFactoryLauncher("/factory"), true);
    assert.equal(requestedFactoryLauncher("/factory/"), false);
    assert.equal(requestedFactoryLauncher("/corporate/assistant"), false);
    assert.equal(requestedFactoryLauncher(null), false);
});

test("Factory destination defaults the login UI to the Factory launcher", () => {
    assert.equal(initialLoginLane("/factory", "education"), "factory");
    assert.equal(initialLoginLane(null, "education"), "education");
});

test("Factory launcher authenticates through the existing Core bridge product", () => {
    assert.equal(authProductForLoginLane("factory"), "corporate");
    assert.equal(authProductForLoginLane("corporate"), "corporate");
    assert.equal(authProductForLoginLane("education"), "education");
});
