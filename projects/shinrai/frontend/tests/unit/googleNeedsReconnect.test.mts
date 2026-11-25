import assert from "node:assert/strict";
import test from "node:test";

import { googleLoginExpired, googleNeedsReconnect, oauthFailureText } from "../../src/lib/googleConnection.ts";

test("a failed Google sign-in says why, in the UI language; an unknown reason is shown as it came", () => {
    assert.match(oauthFailureText("access_denied", "en"), /test users/);
    assert.match(oauthFailureText("access_denied", "ja"), /テストユーザー/);
    assert.match(oauthFailureText("invalid_state", "en"), /expired/);
    assert.match(oauthFailureText("no_refresh_token", "en"), /Third-party connections/);
    assert.equal(oauthFailureText("something_new", "en"), "Google connection failed (something_new)");
    assert.equal(oauthFailureText(null, "ja"), "Google との連携に失敗しました");
});

test("an expired login or a missing permission means Settings offers Connect again", () => {
    assert.equal(googleNeedsReconnect({ connected: true, login_expired: true }), true);
    assert.equal(googleNeedsReconnect({ connected: true, missing_scopes: ["https://www.googleapis.com/auth/meetings.space.readonly"] }), true);
});

test("a working connection, an old server that sends neither field, or no connection at all does not", () => {
    assert.equal(googleNeedsReconnect({ connected: true, login_expired: false, missing_scopes: [] }), false);
    assert.equal(googleNeedsReconnect({ connected: true }), false);
    assert.equal(googleNeedsReconnect({ connected: false, login_expired: true }), false, "not connected is the Connect state already");
    assert.equal(googleNeedsReconnect(null), false);
});

test("the Email, Calendar and Meetings banner shows for an expired login only, not for a missing permission", () => {
    assert.equal(googleLoginExpired({ connected: true, login_expired: true }), true);
    assert.equal(googleLoginExpired({ connected: true, login_expired: false }), false);
    assert.equal(
        googleLoginExpired({ connected: true, missing_scopes: ["https://www.googleapis.com/auth/meetings.space.readonly"] }),
        false,
        "mail still syncs; Settings offers the new permission",
    );
    assert.equal(googleLoginExpired({ connected: false, login_expired: true }), false);
    assert.equal(googleLoginExpired(null), false);
});
