import assert from "node:assert/strict";
import { test } from "node:test";

import {
    parseProductAuthResponse,
    parseStoredPreferences,
    parseStoredSession,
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
