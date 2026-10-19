import assert from "node:assert/strict";
import { test } from "node:test";
import { createTokenProvider, GoogleNotConnectedError, GoogleReauthRequiredError, REAUTH_BACKOFF_MS } from "../../src/lib/google/client.ts";
import { GoogleTokenRefreshError } from "../../src/lib/google/oauth.ts";

function harness(opts: { refresh?: () => Promise<{ access_token: string; expires_in: number; token_type: string }>; account?: boolean } = {}) {
    let now = 1_000_000;
    let calls = 0;
    const logs: string[] = [];
    const provider = createTokenProvider({
        loadAccount: () => (opts.account === false ? null : { encrypted_refresh: "blob", email: "me@example.com" }),
        decrypt: (b) => `plain-${b}`,
        refresh: async () => {
            calls += 1;
            return opts.refresh ? opts.refresh() : { access_token: `tok${calls}`, expires_in: 3600, token_type: "Bearer" };
        },
        now: () => now,
        log: (m) => logs.push(m),
    });
    return { provider, advance: (ms: number) => (now += ms), calls: () => calls, logs };
}

test("a token is reused until shortly before it expires, then refreshed once", async () => {
    const h = harness();
    const a = await h.provider.getGoogleAccessToken("t", "corporate");
    const b = await h.provider.getGoogleAccessToken("t", "corporate");
    assert.equal(a.accessToken, "tok1");
    assert.equal(b.accessToken, "tok1");
    assert.equal(h.calls(), 1);
    h.advance(3600_000 - 60_000); // inside the safety margin
    assert.equal((await h.provider.getGoogleAccessToken("t", "corporate")).accessToken, "tok2");
    assert.equal(h.calls(), 2);
});

test("callers at the same moment share one refresh", async () => {
    const h = harness();
    const out = await Promise.all([1, 2, 3, 4].map(() => h.provider.getGoogleAccessToken("t", "corporate")));
    assert.equal(h.calls(), 1);
    assert.ok(out.every((o) => o.accessToken === "tok1"));
});

test("two namespaces never share a token", async () => {
    const h = harness();
    await h.provider.getGoogleAccessToken("a", "corporate");
    await h.provider.getGoogleAccessToken("a", "education");
    await h.provider.getGoogleAccessToken("b", "corporate");
    assert.equal(h.calls(), 3);
});

test("an account that is not connected is GoogleNotConnectedError", async () => {
    const h = harness({ account: false });
    await assert.rejects(h.provider.getGoogleAccessToken("t", "corporate"), GoogleNotConnectedError);
});

test("an expired or revoked login is reported once, not retried for 30 minutes, and cleared by a reconnect", async () => {
    const h = harness({ refresh: async () => { throw new GoogleTokenRefreshError(400, "invalid_grant", '{"error":"invalid_grant"}'); } });
    await assert.rejects(h.provider.getGoogleAccessToken("t", "corporate"), GoogleReauthRequiredError);
    assert.equal(h.calls(), 1);
    assert.equal(h.logs.length, 1);
    // the sync loop asks again every few minutes: it must not call Google, and must not log again
    h.advance(3 * 60_000);
    await assert.rejects(h.provider.getGoogleAccessToken("t", "corporate"), GoogleReauthRequiredError);
    assert.equal(h.calls(), 1);
    assert.equal(h.logs.length, 1);
    assert.deepEqual(h.provider.reauthRequired(), ["t/corporate"]);
    // a reconnect clears the verdict at once
    h.provider.forgetGoogleLogin("t", "corporate");
    assert.deepEqual(h.provider.reauthRequired(), []);
    await assert.rejects(h.provider.getGoogleAccessToken("t", "corporate"), GoogleReauthRequiredError);
    assert.equal(h.calls(), 2, "after a reconnect Google is asked again");
    // and without a reconnect it is asked again after the back-off
    h.advance(REAUTH_BACKOFF_MS + 1);
    await assert.rejects(h.provider.getGoogleAccessToken("t", "corporate"), GoogleReauthRequiredError);
    assert.equal(h.calls(), 3);
});

test("a network error or a 5xx is transient: not remembered, the next call tries again", async () => {
    let fail = true;
    const h = harness({ refresh: async () => { if (fail) throw new GoogleTokenRefreshError(503, "", "unavailable"); return { access_token: "ok", expires_in: 3600, token_type: "Bearer" }; } });
    await assert.rejects(h.provider.getGoogleAccessToken("t", "corporate"), GoogleTokenRefreshError);
    fail = false;
    assert.equal((await h.provider.getGoogleAccessToken("t", "corporate")).accessToken, "ok");
    assert.equal(h.logs.length, 0);
});
