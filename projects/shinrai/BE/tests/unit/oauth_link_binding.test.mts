/**
 * oauth_link_binding.test.mts — a Google sign-in lands only for the person who started it; a mail server's connection error
 * is reported as a reason, never as the error's own text.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Real app, real routes. Two separate workspaces (A and B) are signed in with product-scoped tokens. The attack being
 * pinned: A starts a Google connect and sends the link to B; B's consent must NOT attach B's mailbox to A's workspace.
 */
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

const dir = mkdtempSync(join(tmpdir(), "shinrai-oauth-binding-"));
process.env.SHINRAI_DB_PATH = join(dir, "o.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
process.env.SUPABASE_JWT_SECRET = "o".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "oauth-binding-moat-secret-0123456789abcdef";
process.env.SHINRAI_RESUME_INTERRUPTED = "0";
process.env.SHINRAI_SYNC_ENABLED = "0";
process.env.GOOGLE_OAUTH_CLIENT_ID = "test-client.apps.googleusercontent.com";
process.env.GOOGLE_OAUTH_CLIENT_SECRET = "test-client-secret";
process.env.GOOGLE_OAUTH_REDIRECT_URI = "http://127.0.0.1:3001/agent/oauth/google/callback";
process.env.CORS_ORIGIN = "http://fe.example.test";

const { buildApp } = await import("../../src/app.ts");
const { mintAuthToken } = await import("../../src/middleware/auth.ts");
const { openCredentialStore } = await import("../../src/lib/localFirst/index.ts");
const { signOAuthState, stashPendingGoogleLink, verifyOAuthState } = await import("../../src/lib/google/oauth.ts");
const { classifyMailConnectError } = await import("../../src/lib/imap/connectError.ts");

const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${(server.address() as { port: number }).port}`;

const A = "tenant-oauth-a";
const B = "tenant-oauth-b";
const auth = (sub: string) => ({
    Authorization: `Bearer ${mintAuthToken({ sub, scope: "shinrai:ops:corporate" })}`,
    "x-shinrai-product": "corporate",
    "content-type": "application/json",
});
const complete = (sub: string, code: unknown) =>
    fetch(`${BE}/agent/oauth/google/complete`, { method: "POST", headers: auth(sub), body: JSON.stringify({ code }) });
const held = (tenant: string) =>
    stashPendingGoogleLink({
        tenant_id: tenant,
        product: "corporate",
        principal: tenant,
        email: `${tenant}@gmail.example`,
        encrypted_refresh: "enc:refresh",
        scopes: "openid email",
        return_to: "/corporate/email",
    });

test("Connect records who started it in the signed state", async () => {
    const r = await fetch(`${BE}/agent/oauth/google/start?return_to=/corporate/email`, { headers: auth(A) });
    assert.equal(r.status, 200);
    const url = new URL(((await r.json()) as { url: string }).url);
    const state = verifyOAuthState(url.searchParams.get("state") ?? "");
    assert.equal(state?.principal, A);
});

test("a state that names nobody is refused at the callback, before anything is exchanged", async () => {
    const state = signOAuthState({ tenant_id: A, product: "corporate", nonce: "no-principal-1" });
    const r = await fetch(`${BE}/agent/oauth/google/callback?code=c&state=${encodeURIComponent(state)}`, { redirect: "manual" });
    assert.equal(r.status, 302);
    assert.match(r.headers.get("location") ?? "", /oauth=error&reason=invalid_state/);
});

test("someone else finishing the sign-in is refused, nothing is stored, and the held login is gone", async () => {
    const code = held(A);
    const r = await complete(B, code);
    assert.equal(r.status, 403);
    assert.equal(((await r.json()) as { error: string }).error, "link_not_yours");
    assert.equal(openCredentialStore(A, "corporate").getGoogleAccount(), null);
    assert.equal(openCredentialStore(B, "corporate").getGoogleAccount(), null);
    // discarded: not even the right person can use it afterwards
    assert.equal((await complete(A, code)).status, 410);
});

test("the person who started it finishes it once; the account lands in their workspace", async () => {
    const code = held(A);
    const r = await complete(A, code);
    assert.equal(r.status, 200);
    const body = (await r.json()) as { ok: boolean; return_to: string };
    assert.equal(body.return_to, "/corporate/email");
    assert.equal(openCredentialStore(A, "corporate").getGoogleAccount()?.email, `${A}@gmail.example`);
    assert.equal((await complete(A, code)).status, 410, "single-use");
    assert.equal((await complete(A, "not a code")).status, 410);
    assert.equal((await complete(A, { $ne: 1 })).status, 410);
});

test("a mail server that refuses the connection is reported as a reason, without the address or the raw error", async () => {
    // a port that was just open and is now closed: the connection is refused
    const probe = createServer().listen(0, "127.0.0.1");
    await new Promise((r) => probe.on("listening", r));
    const port = (probe.address() as { port: number }).port;
    await new Promise((r) => probe.close(r));
    process.env.SHINRAI_MAIL_ALLOW_LOOPBACK = "1";
    try {
        const r = await fetch(`${BE}/agent/imap/connect`, {
            method: "POST",
            headers: auth(A),
            body: JSON.stringify({
                address: "owner@corp.example",
                password: "pw",
                imapHost: "localhost",
                imapPort: port,
                imapSecurity: "tls",
                smtpHost: "localhost",
                smtpPort: port,
            }),
        });
        assert.equal(r.status, 400);
        const text = await r.text();
        const body = JSON.parse(text) as { error: string; reason: string };
        assert.equal(body.error, "connect_failed");
        assert.equal(body.reason, "refused");
        assert.doesNotMatch(text, /ECONNREFUSED|127\.0\.0\.1|::1|detail/);
        assert.doesNotMatch(text, new RegExp(String(port)));
    } finally {
        delete process.env.SHINRAI_MAIL_ALLOW_LOOPBACK;
    }
});

test("connection errors are classified into the reasons the UI words", () => {
    assert.equal(classifyMailConnectError(Object.assign(new Error("Invalid credentials"), { authenticationFailed: true })), "auth_failed");
    assert.equal(classifyMailConnectError(Object.assign(new Error("getaddrinfo ENOTFOUND x"), { code: "ENOTFOUND" })), "host_not_found");
    assert.equal(classifyMailConnectError(Object.assign(new Error("timed out"), { code: "CONNECT_TIMEOUT" })), "timeout");
    assert.equal(classifyMailConnectError(Object.assign(new Error("self-signed certificate"), { code: "DEPTH_ZERO_SELF_SIGNED_CERT" })), "tls_failed");
    assert.equal(classifyMailConnectError(Object.assign(new Error("x"), { code: "EHOSTUNREACH" })), "unreachable");
    assert.equal(classifyMailConnectError(new Error("something else")), "failed");
});

test.after(() => {
    server.close();
});
