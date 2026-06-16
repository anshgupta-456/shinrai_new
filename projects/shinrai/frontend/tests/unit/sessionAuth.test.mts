import assert from "node:assert/strict";
import { test } from "node:test";
import { decodeJwtPayload, isJwtExpired } from "../../src/lib/sessionAuth.ts";

function b64url(obj: Record<string, unknown>): string {
    const json = JSON.stringify(obj);
    const b64 = Buffer.from(json).toString("base64");
    return b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function fakeJwt(payload: Record<string, unknown>): string {
    return `${b64url({ alg: "HS256", typ: "JWT" })}.${b64url(payload)}.sig`;
}

test("isJwtExpired returns false for a future exp", () => {
    const exp = Math.floor(Date.now() / 1000) + 3600;
    assert.equal(isJwtExpired(fakeJwt({ exp })), false);
});

test("isJwtExpired returns true for a past exp", () => {
    const exp = Math.floor(Date.now() / 1000) - 60;
    assert.equal(isJwtExpired(fakeJwt({ exp })), true);
});

test("decodeJwtPayload returns null for garbage", () => {
    assert.equal(decodeJwtPayload("not-a-jwt"), null);
});
