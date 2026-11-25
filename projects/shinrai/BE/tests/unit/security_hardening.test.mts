import assert from "node:assert/strict";
import { once } from "node:events";
import { chmodSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, beforeEach, test } from "node:test";
import type { AddressInfo } from "node:net";
import express from "express";

const tempDir = mkdtempSync(join(tmpdir(), "shinrai-sec-hardening-"));
process.env.SHINRAI_DB_PATH = join(tempDir, "shinrai.db");
process.env.SUPABASE_JWT_SECRET = "security-hardening-test-secret-0123456789";
process.env.SHINRAI_LOGIN_SOCKET_LIMIT = "100000";
const OWNER = "owner@example.test";
const OWNER_PASSWORD = "owner-secret-for-lockout-test-32-chars";
const pwFile = join(tempDir, "operator-password");
writeFileSync(pwFile, OWNER_PASSWORD, { mode: 0o600 });
chmodSync(pwFile, 0o600);
process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL = OWNER;
process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE = pwFile;

const { apiRateLimiter, resetApiRateLimits, securityHeaders } = await import("../../src/middleware/security.ts");
const { authRouter, resetLoginRateLimits } = await import("../../src/routes/auth.ts");

let server: import("node:http").Server;
let base = "";
let n = 0;

before(async () => {
    const app = express();
    app.use(securityHeaders);
    app.use(apiRateLimiter);
    app.use(express.json());
    app.get("/ping", (_req, res) => void res.json({ ok: true }));
    app.get("/health", (_req, res) => void res.json({ ok: true }));
    app.use("/auth", authRouter());
    server = app.listen(0, "127.0.0.1");
    await once(server, "listening");
    base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});

after(() => {
    server.close();
    delete process.env.SHINRAI_API_RATE_LIMIT;
    delete process.env.SHINRAI_LOGIN_ACCOUNT_FAILURES;
});

beforeEach(() => {
    resetApiRateLimits();
    resetLoginRateLimits();
    delete process.env.SHINRAI_API_RATE_LIMIT;
    delete process.env.SHINRAI_LOGIN_ACCOUNT_FAILURES;
});

const login = (body: unknown, ip?: string) =>
    fetch(`${base}/auth/login`, {
        method: "POST",
        headers: { "content-type": "application/json", "x-forwarded-for": ip ?? `10.0.0.${++n % 250}`, "x-shinrai-product": "corporate" },
        body: JSON.stringify(body),
    });

test("responses carry the hardening headers; HSTS only over https", async () => {
    const plain = await fetch(`${base}/ping`);
    assert.equal(plain.headers.get("x-content-type-options"), "nosniff");
    assert.equal(plain.headers.get("x-frame-options"), "DENY");
    assert.equal(plain.headers.get("referrer-policy"), "no-referrer");
    assert.match(plain.headers.get("content-security-policy") ?? "", /default-src 'none'/);
    assert.equal(plain.headers.get("strict-transport-security"), null);
    const tls = await fetch(`${base}/ping`, { headers: { "x-forwarded-proto": "https" } });
    assert.match(tls.headers.get("strict-transport-security") ?? "", /max-age=\d+/);
});

test("the general limiter answers 429 past the limit, per caller, and spares /health", async () => {
    process.env.SHINRAI_API_RATE_LIMIT = "3";
    for (let i = 0; i < 3; i++) assert.equal((await fetch(`${base}/ping`, { headers: { authorization: "Bearer aaa" } })).status, 200);
    const over = await fetch(`${base}/ping`, { headers: { authorization: "Bearer aaa" } });
    assert.equal(over.status, 429);
    assert.ok(Number(over.headers.get("retry-after")) >= 1);
    // another caller is unaffected
    assert.equal((await fetch(`${base}/ping`, { headers: { authorization: "Bearer bbb" } })).status, 200);
    for (let i = 0; i < 6; i++) assert.equal((await fetch(`${base}/health`, { headers: { authorization: "Bearer aaa" } })).status, 200);
});

test("repeated failures lock the ACCOUNT even when every attempt comes from a new address", async () => {
    process.env.SHINRAI_LOGIN_ACCOUNT_FAILURES = "3";
    for (let i = 0; i < 3; i++) assert.equal((await login({ email: "victim@example.test", password: "wrong" })).status, 401);
    const locked = await login({ email: "victim@example.test", password: "wrong" });
    assert.equal(locked.status, 429);
    assert.ok(Number(locked.headers.get("retry-after")) >= 1);
    // a different account is not affected
    assert.equal((await login({ email: "other@example.test", password: "wrong" })).status, 401);
});

test("login rejects non-string and oversized credentials with 400, not a crash", async () => {
    assert.equal((await login({ email: { $ne: "" }, password: "x" })).status, 400);
    assert.equal((await login({ email: "a@example.test", password: ["x"] })).status, 400);
    assert.equal((await login({ email: "a@example.test", password: "x".repeat(5000) })).status, 400);
    assert.equal((await login({ email: `${"a".repeat(300)}@example.test`, password: "x" })).status, 400);
});

test("a stranger cannot lock the owner out of an address they already sign in from", async () => {
    process.env.SHINRAI_LOGIN_ACCOUNT_FAILURES = "3";
    assert.equal((await login({ email: OWNER, password: OWNER_PASSWORD }, "192.0.2.50")).status, 200);
    for (let i = 0; i < 3; i++) assert.equal((await login({ email: OWNER, password: "wrong" }, `198.51.100.${i + 1}`)).status, 401);
    // the guesser's addresses and any new address are locked ...
    assert.equal((await login({ email: OWNER, password: OWNER_PASSWORD }, "198.51.100.99")).status, 429);
    // ... the owner's usual address is not
    assert.equal((await login({ email: OWNER, password: OWNER_PASSWORD }, "192.0.2.50")).status, 200);
});
