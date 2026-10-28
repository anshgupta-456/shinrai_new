/**
 * google_config.test.mts — unit tests for src/lib/google/config.ts
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * config.ts is Google OAuth env configuration. It is PURE w.r.t. external I/O —
 * the only "I/O" it touches is `process.env`, which we mock hermetically by
 * saving/restoring the relevant keys around every test. No network/db/fs/
 * subprocess/Date — fully deterministic.
 *
 * Coverage goals: every export, every branch (incl. the fail-closed throw paths,
 * sacred invariant #5), boundary inputs (empty string vs unset vs trailing slash),
 * the dedupe set, the client-id-prefix splitting branches, and the outbound
 * tenant allow-list (Edu⟂Corp demo gating — fail-closed on unknown tenant).
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

// IMPORTANT: assertOutboundAllowed() reads the getDb() process-wide singleton,
// which resolves SHINRAI_DB_PATH at first construction. Point it at a private
// temp DB BEFORE any import that could touch getDb(). node:test runs each test
// file in its own process, so this is hermetic to this file.
process.env.SHINRAI_DB_PATH = join(
    mkdtempSync(join(tmpdir(), "shinrai-gconfig-")),
    "shinrai.db",
);

import {
    GOOGLE_SCOPES,
    GOOGLE_REDIRECT_URI_API,
    GOOGLE_REDIRECT_URI_FE,
    googleOAuthConfig,
    feOrigin,
    recommendedRedirectUris,
    googleOAuthSetupHint,
    assertOutboundAllowed,
} from "../../src/lib/google/config.ts";
import { getDb } from "../../src/db/shinraiDb.ts";

/** Connect a fake Google account into the (tenant, product) namespace. */
function connectGoogle(tenantId: string, product: "corporate" | "education"): void {
    getDb().open(tenantId, product).upsertGoogleAccount({
        email: `${tenantId}@example.com`,
        encrypted_refresh: "enc::fake-refresh-token",
        scopes: GOOGLE_SCOPES,
    });
}

// ---------------------------------------------------------------------------
// Hermetic env management
// ---------------------------------------------------------------------------

const ENV_KEYS = [
    "GOOGLE_OAUTH_CLIENT_ID",
    "GOOGLE_OAUTH_CLIENT_SECRET",
    "GOOGLE_OAUTH_REDIRECT_URI",
    "CORS_ORIGIN",
    "SHINRAI_API_PUBLIC_ORIGIN",
] as const;

type EnvKey = (typeof ENV_KEYS)[number];

/** Snapshot the keys we touch, clear them all, then restore via the returned fn. */
function withEnv(
    overrides: Partial<Record<EnvKey, string | undefined>>,
    body: () => void,
): void {
    const saved: Record<string, string | undefined> = {};
    for (const k of ENV_KEYS) {
        saved[k] = process.env[k];
        delete process.env[k];
    }
    try {
        for (const [k, v] of Object.entries(overrides)) {
            if (v === undefined) delete process.env[k];
            else process.env[k] = v;
        }
        body();
    } finally {
        for (const k of ENV_KEYS) {
            if (saved[k] === undefined) delete process.env[k];
            else process.env[k] = saved[k]!;
        }
    }
}

const API_CB = "https://shinrai-api.shristyverse.com/agent/oauth/google/callback";
const FE_CB = "https://shinrai.shristyverse.com/agent/oauth/google/callback";

// ===========================================================================
// GOOGLE_SCOPES
// ===========================================================================

test("GOOGLE_SCOPES is a space-joined string with exactly the 5 canonical scopes", () => {
    assert.equal(typeof GOOGLE_SCOPES, "string");
    assert.equal(
        GOOGLE_SCOPES,
        "https://www.googleapis.com/auth/gmail.modify https://www.googleapis.com/auth/calendar.events " +
            "https://www.googleapis.com/auth/meetings.space.readonly openid email",
    );
    const parts = GOOGLE_SCOPES.split(" ");
    assert.equal(parts.length, 5);
    assert.ok(parts.includes("openid"));
    assert.ok(parts.includes("email"));
    assert.ok(parts.includes("https://www.googleapis.com/auth/gmail.modify"));
    assert.ok(parts.includes("https://www.googleapis.com/auth/calendar.events"));
    // read-only: the transcripts Google Meet already made (lib/google/meetTranscripts.ts) — never a write scope
    assert.ok(parts.includes("https://www.googleapis.com/auth/meetings.space.readonly"));
    assert.ok(!parts.some((p) => /meetings\.space\.(created|settings)$/.test(p)));
});

test("GOOGLE_SCOPES has no leading/trailing/double whitespace", () => {
    assert.equal(GOOGLE_SCOPES, GOOGLE_SCOPES.trim());
    assert.ok(!GOOGLE_SCOPES.includes("  "));
});

// ===========================================================================
// Canonical redirect URI constants
// ===========================================================================

test("GOOGLE_REDIRECT_URI_API is the API-direct callback (https + canonical host)", () => {
    assert.equal(GOOGLE_REDIRECT_URI_API, API_CB);
    assert.ok(GOOGLE_REDIRECT_URI_API.startsWith("https://"));
});

test("GOOGLE_REDIRECT_URI_FE is the FE-proxy callback (https + canonical host)", () => {
    assert.equal(GOOGLE_REDIRECT_URI_FE, FE_CB);
    assert.ok(GOOGLE_REDIRECT_URI_FE.startsWith("https://"));
});

test("the two canonical redirect URIs are distinct", () => {
    assert.notEqual(GOOGLE_REDIRECT_URI_API, GOOGLE_REDIRECT_URI_FE);
});

// ===========================================================================
// googleOAuthConfig — fail-closed (sacred invariant #5)
// ===========================================================================

test("googleOAuthConfig returns all three values when fully configured", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "cid-123",
            GOOGLE_OAUTH_CLIENT_SECRET: "secret-xyz",
            GOOGLE_OAUTH_REDIRECT_URI: API_CB,
        },
        () => {
            const cfg = googleOAuthConfig();
            assert.deepEqual(cfg, {
                clientId: "cid-123",
                clientSecret: "secret-xyz",
                redirectUri: API_CB,
            });
        },
    );
});

test("googleOAuthConfig throws when clientId is unset (fail-closed)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_SECRET: "secret-xyz",
            GOOGLE_OAUTH_REDIRECT_URI: API_CB,
        },
        () => {
            assert.throws(() => googleOAuthConfig(), /Google OAuth not configured/);
        },
    );
});

test("googleOAuthConfig throws when clientSecret is unset (fail-closed)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "cid-123",
            GOOGLE_OAUTH_REDIRECT_URI: API_CB,
        },
        () => {
            assert.throws(() => googleOAuthConfig(), /Google OAuth not configured/);
        },
    );
});

test("googleOAuthConfig throws when redirectUri is unset (fail-closed)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "cid-123",
            GOOGLE_OAUTH_CLIENT_SECRET: "secret-xyz",
        },
        () => {
            assert.throws(() => googleOAuthConfig(), /Google OAuth not configured/);
        },
    );
});

test("googleOAuthConfig throws when ALL env vars are unset (fail-closed)", () => {
    withEnv({}, () => {
        assert.throws(() => googleOAuthConfig(), /GOOGLE_OAUTH_\* env vars/);
    });
});

test("googleOAuthConfig treats empty-string clientId as unconfigured (falsy → throws)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "",
            GOOGLE_OAUTH_CLIENT_SECRET: "secret-xyz",
            GOOGLE_OAUTH_REDIRECT_URI: API_CB,
        },
        () => {
            assert.throws(() => googleOAuthConfig(), /not configured/);
        },
    );
});

test("googleOAuthConfig treats empty-string secret as unconfigured (falsy → throws)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "cid-123",
            GOOGLE_OAUTH_CLIENT_SECRET: "",
            GOOGLE_OAUTH_REDIRECT_URI: API_CB,
        },
        () => {
            assert.throws(() => googleOAuthConfig(), /not configured/);
        },
    );
});

test("googleOAuthConfig treats empty-string redirectUri as unconfigured (falsy → throws)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "cid-123",
            GOOGLE_OAUTH_CLIENT_SECRET: "secret-xyz",
            GOOGLE_OAUTH_REDIRECT_URI: "",
        },
        () => {
            assert.throws(() => googleOAuthConfig(), /not configured/);
        },
    );
});

test("googleOAuthConfig does NOT leak the secret in its thrown error message", () => {
    withEnv({ GOOGLE_OAUTH_CLIENT_SECRET: "top-secret-value-do-not-leak" }, () => {
        try {
            googleOAuthConfig();
            assert.fail("expected throw");
        } catch (e) {
            assert.ok(e instanceof Error);
            assert.ok(!e.message.includes("top-secret-value-do-not-leak"));
        }
    });
});

// ===========================================================================
// feOrigin
// ===========================================================================

test("feOrigin returns CORS_ORIGIN when set", () => {
    withEnv({ CORS_ORIGIN: "https://shinrai.shristyverse.com" }, () => {
        assert.equal(feOrigin(), "https://shinrai.shristyverse.com");
    });
});

test("feOrigin falls back to localhost default when CORS_ORIGIN unset", () => {
    withEnv({}, () => {
        assert.equal(feOrigin(), "http://127.0.0.1:3137");
    });
});

test("feOrigin falls back to default when CORS_ORIGIN is empty string (falsy)", () => {
    withEnv({ CORS_ORIGIN: "" }, () => {
        assert.equal(feOrigin(), "http://127.0.0.1:3137");
    });
});

// ===========================================================================
// recommendedRedirectUris
// ===========================================================================

test("recommendedRedirectUris includes both canonical URIs even with no env set", () => {
    withEnv({}, () => {
        const uris = recommendedRedirectUris();
        assert.ok(uris.includes(GOOGLE_REDIRECT_URI_API));
        assert.ok(uris.includes(GOOGLE_REDIRECT_URI_FE));
    });
});

test("recommendedRedirectUris with no env: active is dropped (undefined filtered), FE-derived == FE canonical", () => {
    withEnv({}, () => {
        const uris = recommendedRedirectUris();
        // active (GOOGLE_OAUTH_REDIRECT_URI) is undefined → filtered out.
        // api default + GOOGLE_REDIRECT_URI_API are identical → deduped.
        // fe default origin 127.0.0.1 → "http://127.0.0.1:3137/agent/oauth/google/callback"
        assert.deepEqual(uris, [
            GOOGLE_REDIRECT_URI_API,
            GOOGLE_REDIRECT_URI_FE,
            "http://127.0.0.1:3137/agent/oauth/google/callback",
        ]);
    });
});

test("recommendedRedirectUris puts the active redirect URI first when set", () => {
    withEnv({ GOOGLE_OAUTH_REDIRECT_URI: "https://custom.example/cb" }, () => {
        const uris = recommendedRedirectUris();
        assert.equal(uris[0], "https://custom.example/cb");
    });
});

test("recommendedRedirectUris dedupes when active equals a canonical URI", () => {
    withEnv({ GOOGLE_OAUTH_REDIRECT_URI: GOOGLE_REDIRECT_URI_API }, () => {
        const uris = recommendedRedirectUris();
        // exactly one occurrence of the API URI
        assert.equal(uris.filter((u) => u === GOOGLE_REDIRECT_URI_API).length, 1);
        // and it is first
        assert.equal(uris[0], GOOGLE_REDIRECT_URI_API);
    });
});

test("recommendedRedirectUris strips a trailing slash from CORS_ORIGIN-derived FE URI", () => {
    withEnv({ CORS_ORIGIN: "https://fe.example.com/" }, () => {
        const uris = recommendedRedirectUris();
        assert.ok(uris.includes("https://fe.example.com/agent/oauth/google/callback"));
        // no double slash before the path
        assert.ok(!uris.some((u) => u.includes("com//agent")));
    });
});

test("recommendedRedirectUris uses SHINRAI_API_PUBLIC_ORIGIN (slash-stripped) for the api candidate", () => {
    withEnv({ SHINRAI_API_PUBLIC_ORIGIN: "https://api.example.com/" }, () => {
        const uris = recommendedRedirectUris();
        assert.ok(uris.includes("https://api.example.com/agent/oauth/google/callback"));
        assert.ok(!uris.some((u) => u.includes("com//agent")));
    });
});

test("recommendedRedirectUris falls back to the canonical API origin when SHINRAI_API_PUBLIC_ORIGIN unset", () => {
    withEnv({}, () => {
        const uris = recommendedRedirectUris();
        // the api-derived candidate equals GOOGLE_REDIRECT_URI_API and dedupes away
        assert.equal(uris.filter((u) => u === GOOGLE_REDIRECT_URI_API).length, 1);
    });
});

test("recommendedRedirectUris returns a deduplicated array (Set semantics)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_REDIRECT_URI: GOOGLE_REDIRECT_URI_FE,
            CORS_ORIGIN: "https://shinrai.shristyverse.com",
            SHINRAI_API_PUBLIC_ORIGIN: "https://shinrai-api.shristyverse.com",
        },
        () => {
            const uris = recommendedRedirectUris();
            assert.equal(uris.length, new Set(uris).size, "no duplicates");
        },
    );
});

test("recommendedRedirectUris never contains empty strings", () => {
    withEnv({ GOOGLE_OAUTH_REDIRECT_URI: "", CORS_ORIGIN: "" }, () => {
        const uris = recommendedRedirectUris();
        assert.ok(uris.every((u) => typeof u === "string" && u.length > 0));
    });
});

test("recommendedRedirectUris returns an array of strings", () => {
    withEnv({}, () => {
        const uris = recommendedRedirectUris();
        assert.ok(Array.isArray(uris));
        assert.ok(uris.every((u) => typeof u === "string"));
    });
});

// ===========================================================================
// googleOAuthSetupHint
// ===========================================================================

test("googleOAuthSetupHint reports configured=true when all three vars set", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "112233-abcdef.apps.googleusercontent.com",
            GOOGLE_OAUTH_CLIENT_SECRET: "shh",
            GOOGLE_OAUTH_REDIRECT_URI: API_CB,
        },
        () => {
            const hint = googleOAuthSetupHint();
            assert.equal(hint.configured, true);
            assert.equal(hint.redirect_uri, API_CB);
        },
    );
});

test("googleOAuthSetupHint reports configured=false when any var missing (fail-closed)", () => {
    withEnv(
        { GOOGLE_OAUTH_CLIENT_ID: "cid", GOOGLE_OAUTH_REDIRECT_URI: API_CB },
        () => {
            const hint = googleOAuthSetupHint();
            assert.equal(hint.configured, false);
        },
    );
});

test("googleOAuthSetupHint redirect_uri is null when unset (not undefined)", () => {
    withEnv({}, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.redirect_uri, null);
    });
});

test("googleOAuthSetupHint NEVER returns the client secret (only a non-secret prefix)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "cid-12345",
            GOOGLE_OAUTH_CLIENT_SECRET: "very-secret-do-not-expose",
            GOOGLE_OAUTH_REDIRECT_URI: API_CB,
        },
        () => {
            const hint = googleOAuthSetupHint();
            const serialized = JSON.stringify(hint);
            assert.ok(!serialized.includes("very-secret-do-not-expose"));
            // no key named like a secret
            assert.ok(!("client_secret" in hint));
        },
    );
});

test("googleOAuthSetupHint alternate flips API↔FE: when active is API, alternate is FE", () => {
    withEnv({ GOOGLE_OAUTH_REDIRECT_URI: GOOGLE_REDIRECT_URI_API }, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.redirect_uri_alternate, GOOGLE_REDIRECT_URI_FE);
    });
});

test("googleOAuthSetupHint alternate flips API↔FE: when active is FE, alternate is API", () => {
    withEnv({ GOOGLE_OAUTH_REDIRECT_URI: GOOGLE_REDIRECT_URI_FE }, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.redirect_uri_alternate, GOOGLE_REDIRECT_URI_API);
    });
});

test("googleOAuthSetupHint alternate defaults to API when active is some other/unset value", () => {
    withEnv({ GOOGLE_OAUTH_REDIRECT_URI: "https://other.example/cb" }, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.redirect_uri_alternate, GOOGLE_REDIRECT_URI_API);
    });
    withEnv({}, () => {
        const hint = googleOAuthSetupHint();
        // unset → redirectUri null !== API → alternate is API
        assert.equal(hint.redirect_uri_alternate, GOOGLE_REDIRECT_URI_API);
    });
});

test("googleOAuthSetupHint client_id_prefix is null when clientId unset", () => {
    withEnv({}, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.client_id_prefix, null);
    });
});

test("googleOAuthSetupHint client_id_prefix splits on first dash when present", () => {
    withEnv({ GOOGLE_OAUTH_CLIENT_ID: "112233-abcdef.apps.googleusercontent.com" }, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.client_id_prefix, "112233");
    });
});

test("googleOAuthSetupHint client_id_prefix slices first 12 chars when no dash", () => {
    withEnv({ GOOGLE_OAUTH_CLIENT_ID: "abcdefghijklmnopqrstuvwxyz" }, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.client_id_prefix, "abcdefghijkl");
        assert.equal(hint.client_id_prefix!.length, 12);
    });
});

test("googleOAuthSetupHint client_id_prefix on a short no-dash id returns the whole string", () => {
    withEnv({ GOOGLE_OAUTH_CLIENT_ID: "short" }, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.client_id_prefix, "short");
    });
});

test("googleOAuthSetupHint client_id_prefix on id starting with dash → empty prefix", () => {
    withEnv({ GOOGLE_OAUTH_CLIENT_ID: "-leading" }, () => {
        const hint = googleOAuthSetupHint();
        // includes "-" → split("-")[0] === ""
        assert.equal(hint.client_id_prefix, "");
    });
});

test("googleOAuthSetupHint javascript_origin is the slash-stripped FE origin", () => {
    withEnv({ CORS_ORIGIN: "https://fe.example.com/" }, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.javascript_origin, "https://fe.example.com");
    });
});

test("googleOAuthSetupHint javascript_origin uses localhost default when CORS_ORIGIN unset", () => {
    withEnv({}, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.javascript_origin, "http://127.0.0.1:3137");
    });
});

test("googleOAuthSetupHint includes the recommended URIs list", () => {
    withEnv({ GOOGLE_OAUTH_REDIRECT_URI: API_CB }, () => {
        const hint = googleOAuthSetupHint();
        assert.ok(Array.isArray(hint.redirect_uris_recommended));
        assert.deepEqual(hint.redirect_uris_recommended, recommendedRedirectUris());
    });
});

test("googleOAuthSetupHint returns all expected keys with correct shape", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "cid-xyz",
            GOOGLE_OAUTH_CLIENT_SECRET: "s",
            GOOGLE_OAUTH_REDIRECT_URI: FE_CB,
        },
        () => {
            const hint = googleOAuthSetupHint();
            assert.deepEqual(Object.keys(hint).sort(), [
                "client_id_prefix",
                "configured",
                "javascript_origin",
                "redirect_uri",
                "redirect_uri_alternate",
                "redirect_uris_recommended",
            ]);
        },
    );
});

// ===========================================================================
// assertOutboundAllowed — NAMESPACE-CORRECT per-account gating
// (founder directive 2026-06-14: outbound permitted iff THIS (tenant,product)
//  has its own connected Google account — NOT a hardcoded demo allow-list).
// ===========================================================================

test("assertOutboundAllowed throws for empty-string tenant (fail-closed)", () => {
    assert.throws(() => assertOutboundAllowed("", "corporate"), /empty tenant/);
});

test("assertOutboundAllowed throws when the namespace has NO connected account (fail-closed)", () => {
    assert.throws(
        () => assertOutboundAllowed("tenant-corp-no-account", "corporate"),
        /no connected Google account for tenant-corp-no-account\/corporate/,
    );
});

test("assertOutboundAllowed permits a namespace that connected an account (no throw)", () => {
    connectGoogle("tenant-corp-has-account", "corporate");
    assert.doesNotThrow(() => assertOutboundAllowed("tenant-corp-has-account", "corporate"));
});

test("assertOutboundAllowed returns undefined (void) on success", () => {
    connectGoogle("tenant-corp-void", "corporate");
    assert.equal(assertOutboundAllowed("tenant-corp-void", "corporate"), undefined);
});

test("assertOutboundAllowed is product-scoped: a corp-connected account does NOT allow education outbound (Edu⟂Corp)", () => {
    connectGoogle("tenant-shared-id", "corporate");
    assert.doesNotThrow(() => assertOutboundAllowed("tenant-shared-id", "corporate"));
    // SAME tenant id, OTHER product = a DIFFERENT namespace with no account → denied.
    assert.throws(
        () => assertOutboundAllowed("tenant-shared-id", "education"),
        /no connected Google account/,
    );
});

test("assertOutboundAllowed cross-account isolation: A's account never enables B's outbound", () => {
    connectGoogle("tenant-corp-u-aaaa", "corporate");
    // B has no account of its own → denied even though A (a different per-user
    // tenant) is connected. This is the founder's "accessible by all" fix.
    assert.throws(
        () => assertOutboundAllowed("tenant-corp-u-bbbb", "corporate"),
        /no connected Google account/,
    );
});

test("assertOutboundAllowed denies a per-user tenant until IT connects (then permits only IT)", () => {
    assert.throws(
        () => assertOutboundAllowed("tenant-corp-u-cccc", "corporate"),
        /no connected Google account/,
    );
    connectGoogle("tenant-corp-u-cccc", "corporate");
    assert.doesNotThrow(() => assertOutboundAllowed("tenant-corp-u-cccc", "corporate"));
});

// ===========================================================================
// ADVERSARIAL COVERAGE GAP FILL — added by the coverage critic.
// Targets: untested branches (active-URI NOT slash-stripped; empty-string
// clientId vs unset for the prefix; SHINRAI_API_PUBLIC_ORIGIN empty-falsy;
// 12-char boundary; single-dash id), weak/absent invariant assertions
// (no extra keys leak from googleOAuthConfig; full hint value shape;
// canonical hosts are on-prem domains; ordering of ALL five candidates),
// and bilingual JA fail-closed gating.
// ===========================================================================

// --- googleOAuthConfig: object shape / no extra leakage --------------------

test("googleOAuthConfig returns EXACTLY three keys (no extra env leaks into the object)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "cid-123",
            GOOGLE_OAUTH_CLIENT_SECRET: "secret-xyz",
            GOOGLE_OAUTH_REDIRECT_URI: API_CB,
        },
        () => {
            const cfg = googleOAuthConfig();
            assert.deepEqual(Object.keys(cfg).sort(), [
                "clientId",
                "clientSecret",
                "redirectUri",
            ]);
        },
    );
});

test("googleOAuthConfig preserves the secret value byte-for-byte (no transform/truncation)", () => {
    const secret = "GOCSPX-aB3_d.E~f/g+h=i 0123456789";
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "cid-123",
            GOOGLE_OAUTH_CLIENT_SECRET: secret,
            GOOGLE_OAUTH_REDIRECT_URI: API_CB,
        },
        () => {
            assert.equal(googleOAuthConfig().clientSecret, secret);
        },
    );
});

test("googleOAuthConfig fail-closed when ONLY redirectUri is set (other two unset)", () => {
    withEnv({ GOOGLE_OAUTH_REDIRECT_URI: API_CB }, () => {
        assert.throws(() => googleOAuthConfig(), /not configured/);
    });
});

test("googleOAuthConfig fail-closed when ONLY clientId is set (other two unset)", () => {
    withEnv({ GOOGLE_OAUTH_CLIENT_ID: "cid-123" }, () => {
        assert.throws(() => googleOAuthConfig(), /not configured/);
    });
});

// --- canonical constants: on-prem domain invariant ------------------------

test("canonical redirect URIs both point at the shristyverse.com on-prem domain (not a cloud host)", () => {
    for (const uri of [GOOGLE_REDIRECT_URI_API, GOOGLE_REDIRECT_URI_FE]) {
        assert.ok(uri.includes(".shristyverse.com/"), uri);
        assert.ok(uri.endsWith("/agent/oauth/google/callback"), uri);
        // never a hyperscaler callback host
        assert.ok(!/amazonaws|googleusercontent|azure|herokuapp/.test(uri), uri);
    }
});

test("GOOGLE_SCOPES requests gmail.modify + calendar.events (the two write scopes the moat gates)", () => {
    assert.ok(GOOGLE_SCOPES.includes("gmail.modify"));
    assert.ok(GOOGLE_SCOPES.includes("calendar.events"));
    // no over-broad scope crept in
    assert.ok(!GOOGLE_SCOPES.includes("https://mail.google.com/"));
    assert.ok(!GOOGLE_SCOPES.includes("gmail.send"));
});

// --- feOrigin: it does NOT itself strip a trailing slash -------------------

test("feOrigin returns CORS_ORIGIN VERBATIM including a trailing slash (stripping is the caller's job)", () => {
    withEnv({ CORS_ORIGIN: "https://fe.example.com/" }, () => {
        assert.equal(feOrigin(), "https://fe.example.com/");
    });
});

// --- recommendedRedirectUris: active is pushed RAW (not slash-stripped) ----

test("recommendedRedirectUris does NOT strip a trailing slash from the ACTIVE redirect URI (only FE/api derived are stripped)", () => {
    withEnv({ GOOGLE_OAUTH_REDIRECT_URI: "https://active.example/cb/" }, () => {
        const uris = recommendedRedirectUris();
        assert.equal(uris[0], "https://active.example/cb/");
    });
});

test("recommendedRedirectUris full ordering: active, API, FE, api-derived, fe-derived (all distinct)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_REDIRECT_URI: "https://active.example/cb",
            CORS_ORIGIN: "https://fe.example.com",
            SHINRAI_API_PUBLIC_ORIGIN: "https://api.example.com",
        },
        () => {
            const uris = recommendedRedirectUris();
            assert.deepEqual(uris, [
                "https://active.example/cb",
                GOOGLE_REDIRECT_URI_API,
                GOOGLE_REDIRECT_URI_FE,
                "https://api.example.com/agent/oauth/google/callback",
                "https://fe.example.com/agent/oauth/google/callback",
            ]);
        },
    );
});

test("recommendedRedirectUris treats empty-string SHINRAI_API_PUBLIC_ORIGIN as falsy → canonical API origin (deduped)", () => {
    withEnv({ SHINRAI_API_PUBLIC_ORIGIN: "" }, () => {
        const uris = recommendedRedirectUris();
        // empty → "".replace yields "" but ?? short-circuits on undefined only;
        // empty string is falsy via ||, so the canonical API origin is used.
        assert.equal(
            uris.filter((u) => u === GOOGLE_REDIRECT_URI_API).length,
            1,
        );
        assert.ok(uris.every((u) => u.length > 0 && !u.includes("//agent")));
    });
});

test("recommendedRedirectUris: a bare-host CORS_ORIGIN (no trailing slash) yields exactly one slash before the path", () => {
    withEnv({ CORS_ORIGIN: "https://fe.example.com" }, () => {
        const uris = recommendedRedirectUris();
        assert.ok(
            uris.includes("https://fe.example.com/agent/oauth/google/callback"),
        );
        assert.ok(!uris.some((u) => u.includes("com//agent")));
    });
});

// --- googleOAuthSetupHint: empty-string clientId vs unset for the prefix ---

test("googleOAuthSetupHint client_id_prefix is null when clientId is EMPTY STRING (falsy, distinct from unset)", () => {
    withEnv({ GOOGLE_OAUTH_CLIENT_ID: "" }, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.client_id_prefix, null);
    });
});

test("googleOAuthSetupHint configured=false when clientId is empty string even with secret+redirect set", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "",
            GOOGLE_OAUTH_CLIENT_SECRET: "s",
            GOOGLE_OAUTH_REDIRECT_URI: API_CB,
        },
        () => {
            assert.equal(googleOAuthSetupHint().configured, false);
        },
    );
});

test("googleOAuthSetupHint configured=false when secret is empty string (fail-closed on falsy secret)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "cid",
            GOOGLE_OAUTH_CLIENT_SECRET: "",
            GOOGLE_OAUTH_REDIRECT_URI: API_CB,
        },
        () => {
            assert.equal(googleOAuthSetupHint().configured, false);
        },
    );
});

test("googleOAuthSetupHint client_id_prefix on a no-dash id of EXACTLY 12 chars returns the whole 12-char string (boundary)", () => {
    withEnv({ GOOGLE_OAUTH_CLIENT_ID: "abcdefghijkl" }, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.client_id_prefix, "abcdefghijkl");
        assert.equal(hint.client_id_prefix!.length, 12);
    });
});

test("googleOAuthSetupHint client_id_prefix on a no-dash id of 13 chars slices to 12 (boundary+1)", () => {
    withEnv({ GOOGLE_OAUTH_CLIENT_ID: "abcdefghijklm" }, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.client_id_prefix, "abcdefghijkl");
        assert.equal(hint.client_id_prefix!.length, 12);
    });
});

test("googleOAuthSetupHint client_id_prefix on a single-dash id '-' returns empty string", () => {
    withEnv({ GOOGLE_OAUTH_CLIENT_ID: "-" }, () => {
        const hint = googleOAuthSetupHint();
        assert.equal(hint.client_id_prefix, "");
    });
});

test("googleOAuthSetupHint client_id_prefix on a typical googleusercontent id takes the numeric project id", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID:
                "823456789012-abc123def456.apps.googleusercontent.com",
        },
        () => {
            const hint = googleOAuthSetupHint();
            assert.equal(hint.client_id_prefix, "823456789012");
            // the prefix must NEVER include the random secret-ish suffix segment
            assert.ok(!hint.client_id_prefix!.includes("abc123def456"));
        },
    );
});

test("googleOAuthSetupHint full value shape when fully configured (deep equality, secret absent)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_ID: "777-zzz",
            GOOGLE_OAUTH_CLIENT_SECRET: "never-serialize-me",
            GOOGLE_OAUTH_REDIRECT_URI: API_CB,
            CORS_ORIGIN: "https://fe.example.com/",
            SHINRAI_API_PUBLIC_ORIGIN: "https://api.example.com",
        },
        () => {
            const hint = googleOAuthSetupHint();
            assert.deepEqual(hint, {
                redirect_uri: API_CB,
                redirect_uri_alternate: GOOGLE_REDIRECT_URI_FE,
                redirect_uris_recommended: [
                    API_CB,
                    GOOGLE_REDIRECT_URI_FE,
                    "https://api.example.com/agent/oauth/google/callback",
                    "https://fe.example.com/agent/oauth/google/callback",
                ],
                javascript_origin: "https://fe.example.com",
                client_id_prefix: "777",
                configured: true,
            });
            assert.ok(!JSON.stringify(hint).includes("never-serialize-me"));
        },
    );
});

test("googleOAuthSetupHint never serializes the secret even when configured=false (partial config)", () => {
    withEnv(
        {
            GOOGLE_OAUTH_CLIENT_SECRET: "leak-me-not-when-unconfigured",
        },
        () => {
            const hint = googleOAuthSetupHint();
            assert.equal(hint.configured, false);
            assert.ok(
                !JSON.stringify(hint).includes("leak-me-not-when-unconfigured"),
            );
        },
    );
});

// --- assertOutboundAllowed: bilingual / unicode fail-closed ----------------

test("assertOutboundAllowed denies a JA-named tenant with no connected account (bilingual fail-closed)", () => {
    assert.throws(
        () => assertOutboundAllowed("テナント-corp-0001", "corporate"),
        /no connected Google account/,
    );
});

test("assertOutboundAllowed error message echoes the rejected namespace (for audit) but is fail-closed", () => {
    assert.throws(
        () => assertOutboundAllowed("evil-tenant-xyz", "education"),
        /no connected Google account for evil-tenant-xyz\/education/,
    );
});
