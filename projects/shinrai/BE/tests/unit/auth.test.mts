/**
 * auth.test.mts — unit tests for src/middleware/auth.ts
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The verified-principal gate. Tests every exported function/branch:
 *   - tenantOf(res)            ns tenant id (tid || userId), throws when unset
 *   - principalOf(res)         human principal (userId), throws when unset
 *   - productOf(req,res)       header product or 400 (default-DENY)
 *   - requireAuth(req,res,nxt) HS256 JWT verify → locals, else 401 (fail-closed)
 *   - mintAuthToken(claims)    HS256 12h session token
 *
 * Sacred invariants exercised here:
 *   #3 tenant from the verified principal, NEVER from a request body/query.
 *   #5 fail-closed — every failure path (missing/malformed/bad-sig/expired/none-alg
 *      /alg-confusion/missing-sub/missing-secret/weak-secret) → 401/400, never proceeds.
 *   bilingual: the ns tenant carries through regardless of payload language.
 *
 * Hermetic / deterministic: no real network/subprocess. JWTs are minted in-test with
 * jsonwebtoken (the same primitive the source uses) against a synthetic secret; Express
 * req/res are lightweight fakes. process.env.SUPABASE_JWT_SECRET is saved and restored per
 * test so order can never leak. No reliance on wall-clock Date for assertions (expiry is
 * forged by minting an already-expired token, not by sleeping).
 *
 * `requireAuth` DOES read the principal store, and that is deliberate: `auth_version` is
 * re-checked against the row on every request, which is what lets a password rotation
 * revoke every outstanding token without a deny-list. So this file points
 * `SHINRAI_DB_PATH` at an empty temp database rather than claiming a purity it no longer
 * has — and an empty store is exactly the right fixture here, because these tests are
 * about claim plumbing for subjects that name no principal. The revocation behaviour
 * itself is covered where the principals live, in
 * `routes_auth_product_validation.test.mts`.
 */

import { test, beforeEach, afterEach, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import jwt from "jsonwebtoken";

const authTestDbDir = mkdtempSync(join(tmpdir(), "shinrai-mw-auth-"));
process.env.SHINRAI_DB_PATH = join(authTestDbDir, "auth.db");
delete process.env.SHINRAI_SEED_DEMO_USER;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;

import {
    tenantOf,
    principalOf,
    productOf,
    requireAuth,
    mintAuthToken,
    type AuthedLocals,
} from "../../src/middleware/auth.ts";
import { PRODUCT_HEADER, ALLOWED_PRODUCTS_ENV } from "../../src/lib/product.ts";

// ---------------------------------------------------------------------------
// Fakes & helpers
// ---------------------------------------------------------------------------

const SECRET = "x".repeat(48); // a valid (>=32) secret for the happy paths
const ALGO = "HS256" as const;

function opsClaims(sub: string, product: "corporate" | "education" = "corporate") {
    return {
        sub,
        scope: (product === "corporate" ? "shinrai:ops:corporate" : "shinrai:ops:education") as
            | "shinrai:ops:corporate"
            | "shinrai:ops:education",
    };
}

function opsToken(
    sub: string,
    product: "corporate" | "education" = "corporate",
    secret = SECRET,
    options: jwt.SignOptions = {},
): string {
    return jwt.sign(opsClaims(sub, product), secret, { algorithm: ALGO, ...options });
}

/** A minimal Express-like Response capturing status/json and exposing locals. */
interface FakeRes {
    /** Deliberately unshaped: several tests seed hostile values here (a numeric
     *  `userId`, an object `tenantId`) to prove the guard refuses them, so this bag
     *  must stay able to hold anything at all. `localsOf` reads it back. */
    locals: Record<string, unknown>;
    statusCode: number | null;
    body: unknown;
    status(code: number): FakeRes;
    json(payload: unknown): FakeRes;
}

/** Read back the two fields `requireAuth` writes.
 *
 * This was an inline `as AuthedLocals` at twenty call sites — one missing type wearing
 * twenty casts, and a cast at every assertion is a cast that can outlive the field it
 * names. `Partial` because most of these tests are asserting the opposite: that the
 * guard refused and wrote nothing at all. */
function localsOf(res: FakeRes): Partial<AuthedLocals> {
    return res.locals as Partial<AuthedLocals>;
}

function fakeRes(locals: Record<string, unknown> = {}): FakeRes {
    const res: FakeRes = {
        locals,
        statusCode: null,
        body: undefined,
        status(code: number) {
            this.statusCode = code;
            return this;
        },
        json(payload: unknown) {
            this.body = payload;
            return this;
        },
    };
    return res;
}

/** A minimal Express-like Request carrying just a headers bag. */
function fakeReq(headers: Record<string, string | string[] | undefined> = {}) {
    return { headers } as unknown as import("express").Request;
}

/** A next() spy. `calls` is a live mutable counter (NOT a frozen getter). */
type NextSpy = import("express").NextFunction & { calls: number };
function nextSpy(): NextSpy {
    const fn = ((..._args: unknown[]) => {
        fn.calls += 1;
    }) as NextSpy;
    fn.calls = 0;
    return fn;
}

/** Cast a FakeRes to the express Response type the source expects. */
function asRes(r: FakeRes) {
    return r as unknown as import("express").Response;
}

// Save/restore the env secret around every test for full isolation.
let savedSecret: string | undefined;
beforeEach(() => {
    savedSecret = process.env.SUPABASE_JWT_SECRET;
    process.env.SUPABASE_JWT_SECRET = SECRET;
});
afterEach(() => {
    if (savedSecret === undefined) delete process.env.SUPABASE_JWT_SECRET;
    else process.env.SUPABASE_JWT_SECRET = savedSecret;
});

// ===========================================================================
// tenantOf
// ===========================================================================

test("tenantOf returns tenantId when present", () => {
    const res = fakeRes({ tenantId: "tenant-corp-0001", userId: "demo-user-0001" });
    assert.equal(tenantOf(asRes(res)), "tenant-corp-0001");
});

test("tenantOf falls back to userId when tenantId is absent (scoped ops token)", () => {
    const res = fakeRes({ userId: "tenant-edu-0001" });
    assert.equal(tenantOf(asRes(res)), "tenant-edu-0001");
});

test("tenantOf prefers tenantId over userId (ns precedence)", () => {
    const res = fakeRes({ tenantId: "tenant-A", userId: "person-B" });
    assert.equal(tenantOf(asRes(res)), "tenant-A");
});

test("tenantOf throws when neither tenantId nor userId is set (fail-closed)", () => {
    const res = fakeRes({});
    assert.throws(() => tenantOf(asRes(res)), /tenantOf called without requireAuth/);
});

test("tenantOf throws when tenantId is empty AND userId is empty", () => {
    const res = fakeRes({ tenantId: "", userId: "" });
    assert.throws(() => tenantOf(asRes(res)), /tenantOf called without requireAuth/);
});

test("tenantOf falls back to userId when tenantId is the empty string", () => {
    const res = fakeRes({ tenantId: "", userId: "fallback-tenant" });
    assert.equal(tenantOf(asRes(res)), "fallback-tenant");
});

test("tenantOf throws when tenantId is a non-string (number) and no userId", () => {
    const res = fakeRes({ tenantId: 12345 });
    assert.throws(() => tenantOf(asRes(res)), /tenantOf called without requireAuth/);
});

test("tenantOf throws when locals carries non-string truthy garbage", () => {
    // tenantId is an object → falsy-coerce? No: `loc.tenantId || loc.userId` returns the object,
    // then the typeof check rejects it. Fail-closed.
    const res = fakeRes({ tenantId: { evil: true } });
    assert.throws(() => tenantOf(asRes(res)), /tenantOf called without requireAuth/);
});

test("tenantOf accepts a JA tenant id (bilingual ns)", () => {
    const res = fakeRes({ tenantId: "テナント-教育-0001" });
    assert.equal(tenantOf(asRes(res)), "テナント-教育-0001");
});

// ===========================================================================
// principalOf
// ===========================================================================

test("principalOf returns userId when present", () => {
    const res = fakeRes({ userId: "demo-user-0001" });
    assert.equal(principalOf(asRes(res)), "demo-user-0001");
});

test("principalOf throws when userId is unset (fail-closed)", () => {
    const res = fakeRes({});
    assert.throws(() => principalOf(asRes(res)), /principalOf called without requireAuth/);
});

test("principalOf throws when userId is the empty string", () => {
    const res = fakeRes({ userId: "" });
    assert.throws(() => principalOf(asRes(res)), /principalOf called without requireAuth/);
});

test("principalOf throws when userId is a non-string", () => {
    const res = fakeRes({ userId: 42 });
    assert.throws(() => principalOf(asRes(res)), /principalOf called without requireAuth/);
});

test("principalOf does NOT fall back to tenantId (identity is distinct from ns)", () => {
    const res = fakeRes({ tenantId: "tenant-X" }); // no userId
    assert.throws(() => principalOf(asRes(res)), /principalOf called without requireAuth/);
});

test("principalOf returns the email-style principal (password auth shape)", () => {
    const res = fakeRes({ userId: "kunio.goto@ideabox-it.com" });
    assert.equal(principalOf(asRes(res)), "kunio.goto@ideabox-it.com");
});

// ===========================================================================
// productOf
// ===========================================================================

test("productOf returns 'corporate' for a valid corporate header", () => {
    const req = fakeReq({ [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    assert.equal(productOf(req, asRes(res)), "corporate");
    assert.equal(res.statusCode, null); // no error written
});

test("productOf returns 'education' for a valid education header", () => {
    const req = fakeReq({ [PRODUCT_HEADER]: "education" });
    const res = fakeRes();
    assert.equal(productOf(req, asRes(res)), "education");
    assert.equal(res.statusCode, null);
});

test("productOf returns null and writes 400 on a missing header (default-DENY)", () => {
    const req = fakeReq({});
    const res = fakeRes();
    assert.equal(productOf(req, asRes(res)), null);
    assert.equal(res.statusCode, 400);
    assert.deepEqual((res.body as { error: string }).error, "invalid_product");
});

test("productOf returns null and writes 400 on an unknown product value", () => {
    const req = fakeReq({ [PRODUCT_HEADER]: "marketing" });
    const res = fakeRes();
    assert.equal(productOf(req, asRes(res)), null);
    assert.equal(res.statusCode, 400);
});

test("productOf returns null and writes 400 on a duplicated (array) header (ambiguous → deny)", () => {
    const req = fakeReq({ [PRODUCT_HEADER]: ["corporate", "education"] });
    const res = fakeRes();
    assert.equal(productOf(req, asRes(res)), null);
    assert.equal(res.statusCode, 400);
});

test("productOf 400 body carries a message string", () => {
    const req = fakeReq({ [PRODUCT_HEADER]: "" });
    const res = fakeRes();
    productOf(req, asRes(res));
    assert.equal((res.body as { error: string }).error, "invalid_product");
    assert.equal(typeof (res.body as { message: string }).message, "string");
});

test("productOf re-throws non-InvalidProductError errors (does not swallow)", () => {
    // Force currentProduct to throw a different error by passing a req whose headers
    // getter throws — exercising the `throw err` branch.
    const evilReq = {
        get headers() {
            throw new TypeError("boom-not-an-InvalidProductError");
        },
    } as unknown as import("express").Request;
    const res = fakeRes();
    assert.throws(() => productOf(evilReq, asRes(res)), /boom-not-an-InvalidProductError/);
    // It must NOT have written a 400 for a non-product error.
    assert.equal(res.statusCode, null);
});

test("productOf returns null and writes 403 on a real SKU this site is not licensed for", () => {
    const prev = process.env[ALLOWED_PRODUCTS_ENV];
    process.env[ALLOWED_PRODUCTS_ENV] = "corporate";
    try {
        const req = fakeReq({ [PRODUCT_HEADER]: "education" });
        const res = fakeRes();
        assert.equal(productOf(req, asRes(res)), null);
        assert.equal(res.statusCode, 403);
        assert.equal((res.body as { error: string }).error, "unlicensed_product");
        const licensed = fakeRes();
        assert.equal(productOf(fakeReq({ [PRODUCT_HEADER]: "corporate" }), asRes(licensed)), "corporate");
        assert.equal(licensed.statusCode, null);
    } finally {
        if (prev === undefined) delete process.env[ALLOWED_PRODUCTS_ENV];
        else process.env[ALLOWED_PRODUCTS_ENV] = prev;
    }
});

test("productOf writes 500 when SHINRAI_ALLOWED_PRODUCTS is a typo (fail-closed, not fail-open)", () => {
    const prev = process.env[ALLOWED_PRODUCTS_ENV];
    process.env[ALLOWED_PRODUCTS_ENV] = "corporatee";
    try {
        const req = fakeReq({ [PRODUCT_HEADER]: "corporate" });
        const res = fakeRes();
        assert.equal(productOf(req, asRes(res)), null);
        assert.equal(res.statusCode, 500);
        assert.equal((res.body as { error: string }).error, "license_misconfigured");
    } finally {
        if (prev === undefined) delete process.env[ALLOWED_PRODUCTS_ENV];
        else process.env[ALLOWED_PRODUCTS_ENV] = prev;
    }
});

// ===========================================================================
// requireAuth — happy paths
// ===========================================================================

test("requireAuth: exact product-scoped ops token sets userId and tenantId from sub", () => {
    const token = opsToken("tenant-corp-0001");
    const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 1);
    assert.equal(res.statusCode, null);
    assert.equal(localsOf(res).userId, "tenant-corp-0001");
    assert.equal(localsOf(res).tenantId, "tenant-corp-0001");
});

test("requireAuth: every present invalid prd claim is rejected before next", () => {
    // Values OUTSIDE the Product union. `factory` is a shipped SKU here, so it
    // is NOT an invalid claim — a factory token instead fails the durable
    // session check below, which is a different (and correct) rejection.
    for (const prd of ["rogue", "", ["corporate"], null, { product: "corporate" }]) {
        const token = jwt.sign({ sub: "u", tid: "t", prd }, SECRET, { algorithm: ALGO });
        const res = fakeRes();
        const next = nextSpy();
        requireAuth(fakeReq({ authorization: `Bearer ${token}` }), asRes(res), next);
        assert.equal(next.calls, 0);
        assert.equal(res.statusCode, 401);
        assert.match((res.body as { message: string }).message, /invalid product claim/);
    }
});

test("requireAuth: a well-formed factory claim still needs a durable versioned session", () => {
    const token = jwt.sign({ sub: "u", tid: "t", prd: "factory" }, SECRET, { algorithm: ALGO });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(fakeReq({ authorization: `Bearer ${token}` }), asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /stale or invalid/);
});

test("requireAuth: existing rich token without auth_version is rejected", () => {
    const token = jwt.sign({ sub: "legacy-user", tid: "legacy-tenant" }, SECRET, { algorithm: ALGO });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(fakeReq({ authorization: `Bearer ${token}` }), asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /stale or invalid/);
});

test("requireAuth: unscoped sub-only token is rejected", () => {
    const token = jwt.sign({ sub: "tenant-edu-0001" }, SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("requireAuth: empty tid cannot downgrade a rich token into ops compatibility", () => {
    const token = jwt.sign({ sub: "tenant-corp-0001", tid: "" }, SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("requireAuth: non-string tid is rejected instead of falling back to sub", () => {
    const token = jwt.sign({ sub: "tenant-corp-0001", tid: 9999 as unknown as string }, SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("requireAuth: bearer scheme is case-insensitive ('bearer ' lowercase accepted)", () => {
    const token = opsToken("u");
    const req = fakeReq({ authorization: `bearer ${token}`, [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 1);
    assert.equal(localsOf(res).userId, "u");
});

test("requireAuth: single-trailing-space token is trimmed then accepted", () => {
    // bearer() does header.split(" ") → [scheme, token]; the second segment is the token,
    // then .trim() strips surrounding whitespace. A SINGLE separating space + trailing space
    // on the token still resolves to the real token → accepted.
    const token = opsToken("u");
    const req = fakeReq({ authorization: `Bearer ${token} `, [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    // NOTE on boundary: split(" ") on a single trailing space yields [scheme, token, ""];
    // destructuring takes [scheme, token] so the trailing "" is dropped → token survives → trimmed.
    assert.equal(next.calls, 1);
    assert.equal(localsOf(res).userId, "u");
});

test("requireAuth: MULTIPLE spaces between scheme and token → 401 (empty 2nd segment, boundary)", () => {
    // split(" ") on "Bearer<space><space>TOKEN" yields ["Bearer","",TOKEN] → token destructure = ""
    // → falsy → null → 401. Documents the exact (non-RFC-lenient) parsing contract.
    const token = opsToken("u");
    const req = fakeReq({ authorization: `Bearer  ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("requireAuth: JA ops namespace carries through (bilingual)", () => {
    const token = opsToken("テナント-法人-001");
    const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 1);
    assert.equal(localsOf(res).userId, "テナント-法人-001");
    assert.equal(localsOf(res).tenantId, "テナント-法人-001");
});

// ===========================================================================
// requireAuth — invariant #3: tenant NEVER from body/query
// ===========================================================================

test("requireAuth: a body/query tenant is ignored — only the scoped token sets ns", () => {
    const token = opsToken("real-tenant");
    const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "corporate" }) as unknown as import("express").Request & {
        body: unknown;
        query: unknown;
    };
    // Attacker tries to inject a different tenant via body/query.
    (req as { body: unknown }).body = { tid: "attacker-tenant", sub: "attacker" };
    (req as { query: unknown }).query = { tid: "attacker-tenant" };
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 1);
    assert.equal(localsOf(res).tenantId, "real-tenant");
    assert.equal(localsOf(res).userId, "real-tenant");
});

// ===========================================================================
// requireAuth — fail-closed paths (#5)
// ===========================================================================

test("requireAuth: missing Authorization header → 401, no next", () => {
    const req = fakeReq({});
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.equal((res.body as { error: string }).error, "unauthorized");
    assert.match((res.body as { message: string }).message, /missing bearer token/);
});

test("requireAuth: non-string (array) Authorization header → 401", () => {
    const req = fakeReq({ authorization: ["Bearer a", "Bearer b"] });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("requireAuth: wrong scheme (Basic) → 401", () => {
    const req = fakeReq({ authorization: "Basic abc123" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /missing bearer token/);
});

test("requireAuth: 'Bearer' with no token → 401", () => {
    const req = fakeReq({ authorization: "Bearer" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("requireAuth: 'Bearer ' (empty token) → 401", () => {
    const req = fakeReq({ authorization: "Bearer " });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("requireAuth: malformed token (not a JWT) → 401 invalid/expired", () => {
    const req = fakeReq({ authorization: "Bearer not.a.jwt" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /invalid or expired token/);
});

test("requireAuth: token signed with the WRONG secret → 401 (bad signature)", () => {
    const token = jwt.sign({ sub: "u", tid: "t" }, "w".repeat(48), { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /invalid or expired token/);
});

test("requireAuth: EXPIRED token → 401 (no real sleep — forged exp in the past)", () => {
    // expiresIn negative → exp already in the past, deterministic.
    const token = jwt.sign({ sub: "u", tid: "t" }, SECRET, { algorithm: ALGO, expiresIn: "-1h" });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /invalid or expired token/);
});

test("requireAuth: alg-confusion — 'none' algorithm token → 401 (pinned HS256)", () => {
    // Craft an unsigned 'none' token; jwt.verify with algorithms:[HS256] must reject it.
    const header = Buffer.from(JSON.stringify({ alg: "none", typ: "JWT" })).toString("base64url");
    const body = Buffer.from(JSON.stringify({ sub: "attacker", tid: "attacker-tenant" })).toString("base64url");
    const noneToken = `${header}.${body}.`;
    const req = fakeReq({ authorization: `Bearer ${noneToken}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("requireAuth: a token signed HS512 (wrong alg) → 401 (algorithm pin)", () => {
    const token = jwt.sign({ sub: "u", tid: "t" }, SECRET, { algorithm: "HS512" });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("requireAuth: valid signature but MISSING sub → 401 token missing subject", () => {
    const token = jwt.sign({ tid: "t", foo: "bar" }, SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /token missing subject/);
});

test("requireAuth: valid signature but EMPTY sub → 401 token missing subject", () => {
    const token = jwt.sign({ sub: "", tid: "t" }, SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /token missing subject/);
});

test("requireAuth: non-string sub (number) → 401 token missing subject", () => {
    const token = jwt.sign({ sub: 12345 }, SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /token missing subject/);
});

test("requireAuth: missing SUPABASE_JWT_SECRET → 401 (fail-closed, secret read lazily)", () => {
    delete process.env.SUPABASE_JWT_SECRET;
    const token = jwt.sign({ sub: "u", tid: "t" }, SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    // jwtSecret() throws inside the try → caught → 401.
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /invalid or expired token/);
});

test("requireAuth: empty SUPABASE_JWT_SECRET → 401 (fail-closed)", () => {
    process.env.SUPABASE_JWT_SECRET = "";
    const token = jwt.sign({ sub: "u", tid: "t" }, SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("requireAuth: too-short SUPABASE_JWT_SECRET (<32) → 401 (fail-closed)", () => {
    process.env.SUPABASE_JWT_SECRET = "short";
    const token = jwt.sign({ sub: "u", tid: "t" }, "short", { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("requireAuth: SUPABASE_JWT_SECRET of exactly 32 chars is accepted (boundary)", () => {
    const boundary = "z".repeat(32);
    process.env.SUPABASE_JWT_SECRET = boundary;
    const token = opsToken("u", "corporate", boundary);
    const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 1);
    assert.equal(localsOf(res).userId, "u");
});

test("requireAuth: a string-payload token (jwt.verify returns a string) → 401", () => {
    // Signing a raw string yields a token whose decoded payload is a string, not an object.
    // The source guards `typeof decoded !== "object"` → throws → caught → 401.
    const token = jwt.sign("just-a-string", SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("requireAuth: does not write a 401 body twice / sets locals only on success", () => {
    const req = fakeReq({ authorization: "Bearer garbage" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(res.statusCode, 401);
    // locals must remain untouched on failure (no userId/tenantId leaked).
    assert.equal((res.locals as Partial<AuthedLocals>).userId, undefined);
    assert.equal((res.locals as Partial<AuthedLocals>).tenantId, undefined);
});

// ===========================================================================
// mintAuthToken
// ===========================================================================

test("mintAuthToken produces a token that requireAuth accepts round-trip", () => {
    const token = mintAuthToken(opsClaims("tenant-corp-0001"));
    const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 1);
    assert.equal(localsOf(res).userId, "tenant-corp-0001");
    assert.equal(localsOf(res).tenantId, "tenant-corp-0001");
});

test("mintAuthToken signs HS256 with a 12h expiry (decoded exp ~ iat+12h)", () => {
    const token = mintAuthToken(opsClaims("u"));
    const decoded = jwt.decode(token, { complete: true }) as {
        header: { alg: string };
        payload: { iat: number; exp: number };
    };
    assert.equal(decoded.header.alg, "HS256");
    // 12h = 43200s. Allow a small jitter for clock granularity.
    const delta = decoded.payload.exp - decoded.payload.iat;
    assert.equal(delta, 12 * 60 * 60);
});

test("mintAuthToken product-scoped ops token verifies with tenantId=sub", () => {
    const token = mintAuthToken(opsClaims("tenant-edu-0001", "education"));
    const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "education" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 1);
    assert.equal(localsOf(res).tenantId, "tenant-edu-0001");
});

test("mintAuthToken throws when SUPABASE_JWT_SECRET is missing (fail-closed at mint time)", () => {
    delete process.env.SUPABASE_JWT_SECRET;
    assert.throws(() => mintAuthToken(opsClaims("u")), /SUPABASE_JWT_SECRET is not set/);
});

test("mintAuthToken throws when SUPABASE_JWT_SECRET is too short (fail-closed at mint time)", () => {
    process.env.SUPABASE_JWT_SECRET = "tooshort";
    assert.throws(() => mintAuthToken(opsClaims("u")), /at least 32 characters/);
});

test("mintAuthToken: a token minted under secret A is rejected when verified under secret B", () => {
    const secretA = "a".repeat(40);
    const secretB = "b".repeat(40);
    process.env.SUPABASE_JWT_SECRET = secretA;
    const token = mintAuthToken(opsClaims("u"));
    // Now rotate the secret — the old token must fail-closed.
    process.env.SUPABASE_JWT_SECRET = secretB;
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

// ===========================================================================
// Cross-cutting: Edu⟂Corp separation — distinct tokens yield distinct ns
// ===========================================================================

test("separation: corporate vs education tokens resolve to distinct tenantIds", () => {
    const corp = mintAuthToken(opsClaims("tenant-corp-0001", "corporate"));
    const edu = mintAuthToken(opsClaims("tenant-edu-0001", "education"));

    const rc = fakeRes();
    requireAuth(fakeReq({ authorization: `Bearer ${corp}`, [PRODUCT_HEADER]: "corporate" }), asRes(rc), nextSpy());
    const re = fakeRes();
    requireAuth(fakeReq({ authorization: `Bearer ${edu}`, [PRODUCT_HEADER]: "education" }), asRes(re), nextSpy());

    assert.equal(tenantOf(asRes(rc)), "tenant-corp-0001");
    assert.equal(tenantOf(asRes(re)), "tenant-edu-0001");
    assert.notEqual(tenantOf(asRes(rc)), tenantOf(asRes(re)));
});

// ===========================================================================
// GAP COVERAGE (adversarial critic pass) — branches/edges the first pass missed
// ===========================================================================

// --- tenantOf: garbage tid must SHADOW a valid userId (short-circuit fail-closed) ---
test("GAP tenantOf: truthy non-string tenantId shadows a VALID userId → throws (||-short-circuit, fail-closed)", () => {
    // `loc.tenantId || loc.userId` returns the truthy object → typeof check rejects it.
    // The valid userId is never reached: a poisoned tenantId must NOT silently fall through
    // to a different (lower-trust) value. Fail-closed is the correct, safe behavior.
    const res = fakeRes({ tenantId: { evil: true }, userId: "real-tenant-0001" });
    assert.throws(() => tenantOf(asRes(res)), /tenantOf called without requireAuth/);
});

test("GAP tenantOf: boolean true tenantId (truthy non-string) → throws", () => {
    const res = fakeRes({ tenantId: true });
    assert.throws(() => tenantOf(asRes(res)), /tenantOf called without requireAuth/);
});

test("GAP tenantOf: array tenantId (truthy non-string) → throws", () => {
    const res = fakeRes({ tenantId: ["tenant-x"] });
    assert.throws(() => tenantOf(asRes(res)), /tenantOf called without requireAuth/);
});

// --- principalOf: more non-string shapes ---
test("GAP principalOf: boolean userId → throws (fail-closed)", () => {
    const res = fakeRes({ userId: true });
    assert.throws(() => principalOf(asRes(res)), /principalOf called without requireAuth/);
});

test("GAP principalOf: object userId → throws (fail-closed)", () => {
    const res = fakeRes({ userId: { id: "x" } });
    assert.throws(() => principalOf(asRes(res)), /principalOf called without requireAuth/);
});

test("GAP principalOf: null userId → throws (fail-closed)", () => {
    const res = fakeRes({ userId: null });
    assert.throws(() => principalOf(asRes(res)), /principalOf called without requireAuth/);
});

// --- productOf: isProduct passthrough is exact; null req.headers value ---
test("GAP productOf: a null product header value → 400 (default-DENY)", () => {
    const req = fakeReq({ [PRODUCT_HEADER]: undefined });
    const res = fakeRes();
    assert.equal(productOf(req, asRes(res)), null);
    assert.equal(res.statusCode, 400);
    assert.equal((res.body as { error: string }).error, "invalid_product");
});

test("GAP productOf: case-sensitive — 'Corporate' (capitalized) is NOT a valid product → 400", () => {
    const req = fakeReq({ [PRODUCT_HEADER]: "Corporate" });
    const res = fakeRes();
    assert.equal(productOf(req, asRes(res)), null);
    assert.equal(res.statusCode, 400);
});

test("GAP productOf: an array with a single valid value is STILL ambiguous → 400 (dup header deny)", () => {
    const req = fakeReq({ [PRODUCT_HEADER]: ["corporate"] });
    const res = fakeRes();
    assert.equal(productOf(req, asRes(res)), null);
    assert.equal(res.statusCode, 400);
});

// --- bearer(): header parsing edge branches not yet covered ---
test("GAP requireAuth: empty-string Authorization header → 401 (scheme is empty, not 'bearer')", () => {
    const req = fakeReq({ authorization: "" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /missing bearer token/);
});

test("GAP requireAuth: LEADING space before scheme (' Bearer <tok>') → 401 (first segment empty)", () => {
    // " Bearer x".split(" ") → ["", "Bearer", "x"]; scheme = "" ≠ bearer → null → 401.
    const token = jwt.sign({ sub: "u", tid: "t" }, SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: ` Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

test("GAP requireAuth: UPPERCASE 'BEARER' scheme is accepted (case-insensitive)", () => {
    const token = opsToken("u");
    const req = fakeReq({ authorization: `BEARER ${token}`, [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 1);
    assert.equal(localsOf(res).userId, "u");
});

test("GAP requireAuth: MixedCase 'BeArEr' scheme is accepted (toLowerCase normalize)", () => {
    const token = opsToken("u");
    const req = fakeReq({ authorization: `BeArEr ${token}`, [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 1);
});

// --- requireAuth: sub type-guard — boolean/null payloads ---
test("GAP requireAuth: boolean sub (true) → 401 token missing subject", () => {
    const token = jwt.sign({ sub: true as unknown as string, tid: "t" }, SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /token missing subject/);
});

test("GAP requireAuth: null sub → 401 token missing subject", () => {
    // jwt.sign drops a null `sub` from the payload, so this is effectively a missing-sub token.
    const token = jwt.sign({ sub: null as unknown as string, tid: "t" }, SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /token missing subject/);
});

test("GAP requireAuth: object sub → 401 token missing subject", () => {
    const token = jwt.sign({ sub: { id: "x" } as unknown as string, tid: "t" }, SECRET, { algorithm: ALGO });
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
    assert.match((res.body as { message: string }).message, /token missing subject/);
});

test("requireAuth: whitespace-only ops sub is rejected", () => {
    const token = opsToken("   ");
    const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

// --- INVARIANT #3 reinforced: the JWT `prd` claim must NOT bleed product into locals ---
test("GAP invariant#3: ops scope does not set product on locals", () => {
    const token = mintAuthToken(opsClaims("tenant-edu", "education"));
    const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "education" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 1);
    // requireAuth must only set userId + tenantId; product is NEVER derived from the token.
    const loc = res.locals as Record<string, unknown>;
    assert.equal(loc.userId, "tenant-edu");
    assert.equal(loc.tenantId, "tenant-edu");
    assert.equal("product" in loc, false);
    assert.equal("prd" in loc, false);
});

test("requireAuth: ops token product scope must match X-Shinrai-Product", () => {
    const token = mintAuthToken(opsClaims("tenant-corp-0001", "corporate"));
    const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "education" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 403);
    assert.deepEqual(res.body, {
        error: "product_mismatch",
        message: "token product does not match request product",
    });
});

test("requireAuth: scoped ops token requires a valid X-Shinrai-Product header", () => {
    const token = mintAuthToken(opsClaims("tenant-corp-0001", "corporate"));
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(fakeReq({ authorization: `Bearer ${token}` }), asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 400);
    assert.equal((res.body as { error: string }).error, "invalid_product");
});

test("requireAuth: a matching education token is still 403 when education is unlicensed", () => {
    const prev = process.env[ALLOWED_PRODUCTS_ENV];
    process.env[ALLOWED_PRODUCTS_ENV] = "corporate";
    try {
        const token = mintAuthToken(opsClaims("tenant-edu", "education"));
        const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "education" });
        const res = fakeRes();
        const next = nextSpy();
        requireAuth(req, asRes(res), next);
        assert.equal(next.calls, 0);
        assert.equal(res.statusCode, 403);
        assert.equal((res.body as { error: string }).error, "unlicensed_product");
    } finally {
        if (prev === undefined) delete process.env[ALLOWED_PRODUCTS_ENV];
        else process.env[ALLOWED_PRODUCTS_ENV] = prev;
    }
});

// --- requireAuth: next() must be called argument-LESS (an arg would route to Express error handler) ---
test("GAP requireAuth: next() is invoked with NO arguments on success (not next(err))", () => {
    const token = opsToken("u");
    const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    let lastArgs: unknown[] = ["sentinel"];
    const next = ((...args: unknown[]) => {
        lastArgs = args;
    }) as unknown as import("express").NextFunction;
    requireAuth(req, asRes(res), next);
    assert.deepEqual(lastArgs, []); // argument-less → continue the chain (no error routing)
});

// --- mintAuthToken: empty secret at MINT time (only missing+short were tested at mint) ---
test("GAP mintAuthToken: empty SUPABASE_JWT_SECRET throws at mint time (fail-closed)", () => {
    process.env.SUPABASE_JWT_SECRET = "";
    assert.throws(() => mintAuthToken(opsClaims("u")), /SUPABASE_JWT_SECRET is not set/);
});

test("GAP mintAuthToken: exactly-31-char secret throws at mint time (below the 32 boundary)", () => {
    process.env.SUPABASE_JWT_SECRET = "y".repeat(31);
    assert.throws(() => mintAuthToken(opsClaims("u")), /at least 32 characters/);
});

test("GAP mintAuthToken: exactly-32-char secret mints AND round-trips (boundary, mint side)", () => {
    const boundary = "q".repeat(32);
    process.env.SUPABASE_JWT_SECRET = boundary;
    const token = mintAuthToken(opsClaims("tenant-b"));
    const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 1);
    assert.equal(localsOf(res).tenantId, "tenant-b");
});

// --- mintAuthToken: JA claims round-trip (bilingual at mint, not just at verify) ---
test("GAP mintAuthToken: JA ops sub claims mint and round-trip (bilingual mint)", () => {
    const token = mintAuthToken(opsClaims("テナント-法人-0001"));
    const req = fakeReq({ authorization: `Bearer ${token}`, [PRODUCT_HEADER]: "corporate" });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 1);
    assert.equal(localsOf(res).userId, "テナント-法人-0001");
    assert.equal(localsOf(res).tenantId, "テナント-法人-0001");
});

// --- HMAC moat doctrine: the verified token is NEVER mutated/re-signed by requireAuth ---
test("GAP moat: requireAuth never re-signs — the same token verifies identically twice (idempotent, read-only)", () => {
    const token = mintAuthToken(opsClaims("t"));
    const auth = `Bearer ${token}`;

    const r1 = fakeRes();
    requireAuth(fakeReq({ authorization: auth, [PRODUCT_HEADER]: "corporate" }), asRes(r1), nextSpy());
    const r2 = fakeRes();
    requireAuth(fakeReq({ authorization: auth, [PRODUCT_HEADER]: "corporate" }), asRes(r2), nextSpy());

    // Same input token → same verified ns both times; the token string is untouched.
    assert.equal(localsOf(r1).tenantId, localsOf(r2).tenantId);
    assert.equal(localsOf(r1).userId, localsOf(r2).userId);
    assert.equal(auth, `Bearer ${token}`);
});

// --- requireAuth: secret rotation MID-FLIGHT (lazy read) — token minted, secret changed, then verified ---
test("GAP requireAuth: secret read is LAZY — minting then deleting the secret makes verify 401 (no cached secret)", () => {
    const token = opsToken("u");
    delete process.env.SUPABASE_JWT_SECRET; // secret gone at verify time
    const req = fakeReq({ authorization: `Bearer ${token}` });
    const res = fakeRes();
    const next = nextSpy();
    requireAuth(req, asRes(res), next);
    assert.equal(next.calls, 0);
    assert.equal(res.statusCode, 401);
});

// The middleware opens the principal store to check `auth_version`; release it before the
// temp directory goes, or Windows refuses the unlink with EBUSY on an open SQLite handle.
after(async () => {
    const { getDb } = await import("../../src/db/shinraiDb.ts");
    try {
        getDb().close();
    } catch {
        /* never opened */
    }
    rmSync(authTestDbDir, { recursive: true, force: true });
});
