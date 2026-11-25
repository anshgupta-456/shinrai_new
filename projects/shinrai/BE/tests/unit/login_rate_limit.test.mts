/**
 * login_rate_limit.test.mts — the login limit cannot be dodged by faking forwarding headers (found in the 2026-10-30 audit).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The 10-a-minute limit keyed on `cf-connecting-ip` / `x-forwarded-for`, which a caller who reaches the server directly can set to
 * a new value on every attempt — so password guessing was unlimited. The TCP peer address cannot be faked: it now has its own limit.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-loginrl-"));
process.env.SHINRAI_DB_PATH = join(dir, "l.db");
process.env.SUPABASE_JWT_SECRET = "l".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "login-rl-moat-secret-0123456789abcdef";
process.env.SHINRAI_LOCAL_FIRST = "0";
delete process.env.SHINRAI_LOGIN_SOCKET_LIMIT;

const { buildApp } = await import("../../src/app.ts");
const { getDb } = await import("../../src/db/shinraiDb.ts");
const { loginSocketLimit, resetLoginRateLimits } = await import("../../src/routes/auth.ts");
const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${(server.address() as { port: number }).port}`;

const attempt = (headers: Record<string, string>) =>
    fetch(`${BE}/auth/login`, {
        method: "POST",
        headers: { "content-type": "application/json", "x-shinrai-product": "corporate", ...headers },
        body: JSON.stringify({ email: "nobody@example.test", password: "wrong-password", product: "corporate" }),
    });

test("the per-connection ceiling defaults to 60 and is a setting read when used", () => {
    assert.equal(loginSocketLimit({}), 60);
    assert.equal(loginSocketLimit({ SHINRAI_LOGIN_SOCKET_LIMIT: "5" }), 5);
    assert.equal(loginSocketLimit({ SHINRAI_LOGIN_SOCKET_LIMIT: "nonsense" }), 60);
    assert.equal(loginSocketLimit({ SHINRAI_LOGIN_SOCKET_LIMIT: "-3" }), 60);
});

test("a fresh fake address on every attempt no longer dodges the limit: the 61st attempt from one connection is refused", async () => {
    resetLoginRateLimits();
    let firstRefused = 0;
    for (let i = 1; i <= 70; i++) {
        const r = await attempt({ "x-forwarded-for": `203.0.113.${i}`, "cf-connecting-ip": `198.51.100.${i}` });
        if (r.status === 429 && firstRefused === 0) firstRefused = i;
    }
    assert.ok(firstRefused > 0 && firstRefused <= 61, `refused from attempt ${firstRefused}`);
});

test("the original per-client limit still applies: 11 attempts from one claimed client are refused", async () => {
    resetLoginRateLimits();
    let last = 0;
    for (let i = 0; i < 11; i++) last = (await attempt({ "x-forwarded-for": "192.0.2.77" })).status;
    assert.equal(last, 429);
});

test("an honest client is not limited: a few attempts all get an ordinary answer", async () => {
    resetLoginRateLimits();
    for (let i = 0; i < 5; i++) assert.notEqual((await attempt({ "x-forwarded-for": "192.0.2.10" })).status, 429);
});

test.after(() => {
    server.close();
    getDb().close();
    try {
        rmSync(dir, { recursive: true, force: true });
    } catch {
        /* a Windows lock; the temp folder is cleaned later */
    }
});
