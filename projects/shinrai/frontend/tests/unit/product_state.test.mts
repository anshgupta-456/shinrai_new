import assert from "node:assert/strict";
import { test } from "node:test";

import {
    loginProductsForPin,
    parseProductAuthResponse,
    parseSkuPin,
    parseStoredPreferences,
    parseStoredSession,
    prefsProductForPin,
    sessionCompatibleWithPin,
    skuPinLocked,
    skuSwitcherVisible,
    effectiveSkuPin,
} from "../../src/lib/productState.ts";

const validSession = {
    token: "header.payload.signature",
    tenantId: "tenant-corp-0001",
    product: "corporate",
    locale: "en",
    theme: "system",
} as const;

test("stored sessions accept Corporate, Education, and Factory state", () => {
    assert.deepEqual(parseStoredSession(validSession), validSession);
    assert.equal(parseStoredSession({ ...validSession, product: "education" })?.product, "education");
    assert.equal(parseStoredSession({ ...validSession, product: "factory" })?.product, "factory");
    assert.equal(parseStoredSession({ ...validSession, product: "arbitrary" }), null);
    assert.equal(parseStoredSession({ ...validSession, token: "" }), null);
    assert.equal(parseStoredSession({ ...validSession, locale: "fr" }), null);
    assert.equal(parseStoredSession({ ...validSession, theme: "auto" }), null);
});

test("stored preferences reject stale and malformed product state without migration", () => {
    assert.deepEqual(parseStoredPreferences(validSession), {
        product: "corporate",
        locale: "en",
        theme: "system",
    });
    assert.equal(parseStoredPreferences({ ...validSession, product: "factory" })?.product, "factory");
    assert.equal(parseStoredPreferences({ ...validSession, product: "unknown" }), null);
    assert.equal(parseStoredPreferences({ product: "education", locale: "ja" }), null);
});

test("authentication and switch responses require a valid Core product and identity", () => {
    const valid = { token: "token", tenantId: "tenant-edu-0001", product: "education" };
    assert.deepEqual(parseProductAuthResponse(valid), valid);
    assert.equal(parseProductAuthResponse({ ...valid, product: "factory" })?.product, "factory");
    assert.equal(parseProductAuthResponse({ ...valid, product: "rogue" }), null);
    assert.equal(parseProductAuthResponse({ ...valid, tenantId: "" }), null);
    assert.equal(parseProductAuthResponse({ ...valid, token: 42 }), null);
    assert.equal(parseProductAuthResponse(null), null);
});

test("SKU pin is a single Core product; unset/empty/garbage stay workstation", () => {
    assert.equal(parseSkuPin(undefined), null);
    assert.equal(parseSkuPin(null), null);
    assert.equal(parseSkuPin(""), null);
    assert.equal(parseSkuPin("   "), null);
    assert.equal(parseSkuPin("hobby"), null);
    assert.equal(parseSkuPin("corporate,education"), null);
    assert.equal(parseSkuPin("corporate"), "corporate");
    assert.equal(parseSkuPin(" education "), "education");
    assert.equal(parseSkuPin("FACTORY"), "factory");
});

test("SKU pin hides the switcher and collapses login to that product only", () => {
    const all = ["corporate", "education", "factory"] as const;
    assert.equal(skuSwitcherVisible(null), true);
    assert.equal(skuSwitcherVisible("education"), false);
    assert.deepEqual(loginProductsForPin(null, all), all);
    assert.deepEqual(loginProductsForPin("education", all), ["education"]);
    assert.deepEqual(loginProductsForPin("factory", all), ["factory"]);
});

test("workstation keeps all three SKUs unless the pin is explicitly locked", () => {
    assert.equal(skuPinLocked(undefined), false);
    assert.equal(skuPinLocked(""), false);
    assert.equal(skuPinLocked("education"), false);
    assert.equal(skuPinLocked("1"), true);
    assert.equal(effectiveSkuPin("education", undefined), null);
    assert.equal(effectiveSkuPin("education", ""), null);
    assert.equal(effectiveSkuPin("education", "1"), "education");
    assert.equal(effectiveSkuPin("corporate", "true"), "corporate");
    assert.equal(effectiveSkuPin("hobby", "1"), null);
    const all = ["corporate", "education", "factory"] as const;
    assert.deepEqual(loginProductsForPin(effectiveSkuPin("education", ""), all), all);
});

test("SKU pin drops a stored session for another product and forces prefs", () => {
    const edu = { ...validSession, product: "education" as const };
    assert.deepEqual(sessionCompatibleWithPin(edu, null), edu);
    assert.equal(sessionCompatibleWithPin(edu, "corporate"), null);
    assert.deepEqual(sessionCompatibleWithPin(edu, "education"), edu);
    assert.equal(sessionCompatibleWithPin(null, "education"), null);
    assert.equal(prefsProductForPin("factory", null), "factory");
    assert.equal(prefsProductForPin("factory", "education"), "education");
});
