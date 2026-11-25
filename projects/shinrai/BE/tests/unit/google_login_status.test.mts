/**
 * google_login_status.test.mts — a stored Google account is "connected" only while Google still accepts its login.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The Gmail and Calendar connector status used to say connected whenever the account row existed, so the sources panels
 * showed green dots for a login Google had expired days before (mail and calendar had stopped syncing).
 *
 * Run:
 *   cd projects/shinrai/BE
 *   node --experimental-strip-types --test tests/unit/google_login_status.test.mts
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-glogin-"));
process.env.SHINRAI_DB_PATH = join(dir, "g.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
delete process.env.SHINRAI_CRED_ENC_KEY;
process.env.SHINRAI_MOAT_SECRET = "google-login-status-test-secret-".padEnd(48, "x");
process.env.GOOGLE_OAUTH_CLIENT_ID = "test-client";
process.env.GOOGLE_OAUTH_CLIENT_SECRET = "test-secret";
process.env.GOOGLE_OAUTH_REDIRECT_URI = "http://127.0.0.1:3001/agent/oauth/google/callback";

/** What Google's token endpoint answers, per refresh token. */
const answers = new Map<string, () => Response>();
let tokenCalls = 0;
const realFetch = globalThis.fetch;
globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input instanceof Request ? input.url : input);
    if (url === "https://oauth2.googleapis.com/token") {
        tokenCalls++;
        const refresh = new URLSearchParams(String(init?.body ?? "")).get("refresh_token") ?? "";
        const answer = answers.get(refresh);
        if (!answer) throw new TypeError("fetch failed (no network in this test)");
        return answer();
    }
    return realFetch(input, init);
}) as typeof fetch;

const { getDb } = await import("../../src/db/shinraiDb.ts");
const { encryptSecret } = await import("../../src/lib/google/tokenStore.ts");
const { GoogleReauthRequiredError } = await import("../../src/lib/google/client.ts");
const { gmailConnector } = await import("../../src/lib/connectors/gmail.ts");
const { gcalConnector } = await import("../../src/lib/connectors/gcal.ts");
const { googleLoginOf } = await import("../../src/lib/connectors/googleLogin.ts");

const json = (status: number, body: unknown) =>
    new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function connect(tenant: string, refresh: string) {
    getDb().open(tenant, "corporate").upsertGoogleAccount({
        email: "owner@acme.example",
        encrypted_refresh: encryptSecret(refresh),
        scopes: "https://www.googleapis.com/auth/gmail.modify https://www.googleapis.com/auth/calendar.events",
    });
}

test("googleLoginOf: accepted is ok, refused is expired, unreachable is unknown", async () => {
    assert.equal(await googleLoginOf("t", "corporate", async () => ({ accessToken: "a" })), "ok");
    assert.equal(
        await googleLoginOf("t", "corporate", async () => {
            throw new GoogleReauthRequiredError();
        }),
        "expired",
    );
    assert.equal(
        await googleLoginOf("t", "corporate", async () => {
            throw new TypeError("fetch failed");
        }),
        "unknown",
        "a network failure is not a revoked login",
    );
});

test("a login Google refuses: Gmail and Calendar say reconnect, not connected-and-idle", async () => {
    connect("gl-expired", "refresh-revoked");
    answers.set("refresh-revoked", () => json(400, { error: "invalid_grant", error_description: "Token has been expired or revoked." }));
    for (const c of [gmailConnector, gcalConnector]) {
        const s = await c.status({ tenant: "gl-expired", product: "corporate" });
        assert.equal(s.connected, true, `${c.id}: the account is still stored`);
        assert.equal(s.needs_reconnect, true, `${c.id}: but it must be connected again`);
        assert.equal(s.sync.state, "error");
        assert.match(s.sync.detail ?? "", /reconnect Google/);
        assert.equal(s.account, "owner@acme.example");
    }
});

test("a login Google accepts: connected and idle, with no pretend last-sync time", async () => {
    connect("gl-ok", "refresh-good");
    answers.set("refresh-good", () => json(200, { access_token: "ya29.test", expires_in: 3600, token_type: "Bearer" }));
    const before = tokenCalls;
    for (const c of [gmailConnector, gcalConnector]) {
        const s = await c.status({ tenant: "gl-ok", product: "corporate" });
        assert.equal(s.connected, true);
        assert.equal(s.needs_reconnect, undefined);
        assert.equal(s.sync.state, "idle");
        assert.equal(s.sync.last_sync, null, "the date the account was connected is not a sync time");
    }
    assert.equal(tokenCalls - before, 1, "the token is cached: both connectors ask Google once between them");
});

test("Google unreachable: not called expired (no reconnect demanded), but not shown as fine either", async () => {
    connect("gl-offline", "refresh-unanswered");
    const s = await gmailConnector.status({ tenant: "gl-offline", product: "corporate" });
    assert.equal(s.connected, true);
    assert.equal(s.needs_reconnect, undefined);
    assert.equal(s.sync.state, "error");
});

test("no stored account: not connected, as before", async () => {
    const s = await gmailConnector.status({ tenant: "gl-none", product: "corporate" });
    assert.equal(s.connected, false);
    assert.equal(s.sync.state, "never");
});

test.after(() => {
    globalThis.fetch = realFetch;
    getDb().close();
    rmSync(dir, { recursive: true, force: true });
});
