import assert from "node:assert/strict";
import { once } from "node:events";
import { chmodSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import type { AddressInfo } from "node:net";
import bcrypt from "bcryptjs";
import Database from "better-sqlite3";
import express from "express";
import jwt from "jsonwebtoken";

import { getDb } from "../../src/db/shinraiDb.ts";
import { principalOf, requireAuth, tenantOf } from "../../src/middleware/auth.ts";
import { authRouter } from "../../src/routes/auth.ts";

const OPERATOR_EMAIL = "operator@example.test";
const OPERATOR_PASSWORD = "operator-secret-for-auth-tests-32-chars";
const PREBOUNDARY_EMAIL = "retired-before-boundary@example.test";
const PREBOUNDARY_PASSWORD = "retired-before-boundary-password";
const TEST_SECRET = "auth-product-validation-test-secret-0123456789";
const tempDir = mkdtempSync(join(tmpdir(), "shinrai-auth-product-"));
const dbPath = join(tempDir, "shinrai.db");
const bootstrapPasswordPath = join(tempDir, "operator-password");
const originalEnv = {
    dbPath: process.env.SHINRAI_DB_PATH,
    jwtSecret: process.env.SUPABASE_JWT_SECRET,
    bootstrapEmail: process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL,
    bootstrapPasswordFile: process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE,
};

process.env.SHINRAI_DB_PATH = dbPath;
// This file models many separate clients by rotating x-forwarded-for from ONE connection; the per-connection ceiling is not what it tests.
process.env.SHINRAI_LOGIN_SOCKET_LIMIT = "100000";
process.env.SUPABASE_JWT_SECRET = TEST_SECRET;
process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL = OPERATOR_EMAIL;
writeFileSync(bootstrapPasswordPath, OPERATOR_PASSWORD, { mode: 0o600 });
chmodSync(bootstrapPasswordPath, 0o600);
process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE = bootstrapPasswordPath;

let server: ReturnType<typeof express.application.listen>;
let origin = "";

function memberships(): Array<{ tenant_id: string; product: string; role: string }> {
    const raw = new Database(dbPath, { readonly: true });
    try {
        const user = raw.prepare(`SELECT user_id FROM users WHERE email = ?`).get(OPERATOR_EMAIL) as
            | { user_id: string }
            | undefined;
        if (!user) return [];
        return raw
            .prepare(
                `SELECT tenant_id, product, role
                 FROM user_tenants
                 WHERE user_id = ?
                 ORDER BY tenant_id, product`,
            )
            .all(user.user_id) as Array<{ tenant_id: string; product: string; role: string }>;
    } finally {
        raw.close();
    }
}

function databaseState(): { users: number; memberships: number; tenantIds: number } {
    const raw = new Database(dbPath, { readonly: true });
    try {
        return raw
            .prepare(
                `SELECT
                   (SELECT COUNT(*) FROM users) AS users,
                   (SELECT COUNT(*) FROM user_tenants) AS memberships,
                   (SELECT COUNT(DISTINCT tenant_id) FROM user_tenants) AS tenantIds`,
            )
            .get() as { users: number; memberships: number; tenantIds: number };
    } finally {
        raw.close();
    }
}

function operatorSessionToken(
    product: "corporate" | "education" = "corporate",
    overrides: Record<string, unknown> = {},
): string {
    const user = getDb().getUserByEmail(OPERATOR_EMAIL);
    assert.ok(user, "operator bootstrap principal must exist");
    const tenantId = product === "corporate" ? "tenant-corp-0001" : "tenant-edu-0001";
    return jwt.sign(
        {
            sub: user.user_id,
            tid: tenantId,
            prd: product,
            role: "authenticated",
            email: user.email,
            auth_version: user.auth_version,
            ...overrides,
        },
        TEST_SECRET,
        { algorithm: "HS256" },
    );
}

async function postAuth(
    path: string,
    body: Record<string, string>,
    requestNumber: number,
    token?: string,
    productHeader?: string,
) {
    const response = await fetch(`${origin}${path}`, {
        method: "POST",
        headers: {
            "content-type": "application/json",
            "x-forwarded-for": `198.51.100.${requestNumber}`,
            ...(token ? { authorization: `Bearer ${token}` } : {}),
            ...(productHeader === undefined ? {} : { "x-shinrai-product": productHeader }),
        },
        body: JSON.stringify(body),
    });
    return {
        status: response.status,
        body: (await response.json()) as Record<string, unknown>,
        cacheControl: response.headers.get("cache-control"),
    };
}

async function getProtected(token: string, product: "corporate" | "education") {
    const response = await fetch(`${origin}/protected`, {
        headers: {
            authorization: `Bearer ${token}`,
            "x-shinrai-product": product,
        },
    });
    return {
        status: response.status,
        body: (await response.json()) as Record<string, unknown>,
    };
}

async function getAuthSession(token: string, product: "corporate" | "education") {
    const response = await fetch(`${origin}/auth/session`, {
        headers: {
            authorization: `Bearer ${token}`,
            "x-shinrai-product": product,
        },
    });
    return {
        status: response.status,
        body: (await response.json()) as Record<string, unknown>,
        cacheControl: response.headers.get("cache-control"),
    };
}

async function getFactorySession(token?: string) {
    const response = await fetch(`${origin}/auth/factory/session`, {
        headers: token ? { authorization: `Bearer ${token}` } : {},
    });
    return {
        status: response.status,
        body: (await response.json()) as Record<string, unknown>,
        cacheControl: response.headers.get("cache-control"),
    };
}

before(async () => {
    const preBoundary = new Database(dbPath);
    try {
        preBoundary.exec(`
            CREATE TABLE users (
                user_id TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                display_name TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
        `);
        preBoundary.prepare(
            `INSERT INTO users (user_id, email, password_hash, display_name, created_at)
             VALUES (?, ?, ?, ?, ?)`,
        ).run(
            "retired-preboundary-auth-test",
            PREBOUNDARY_EMAIL,
            bcrypt.hashSync(PREBOUNDARY_PASSWORD, 10),
            "Retired",
            new Date().toISOString(),
        );
    } finally {
        preBoundary.close();
    }
    getDb();
    const operator = getDb().getUserByEmail(OPERATOR_EMAIL);
    assert.ok(operator, "operator bootstrap principal must exist");
    const raw = new Database(dbPath);
    try {
        // A stale membership to a product outside the union, injected below the
        // TypeScript boundary as an older deployment could have written it. It
        // must never be enumerable and must never mint a JWT. (`factory` is NOT
        // used here — it is a shipped SKU on this branch, covered positively.)
        raw.prepare(
            `INSERT INTO user_tenants (user_id, tenant_id, product, role, created_at)
             VALUES (?, ?, ?, ?, ?)`,
        ).run(operator.user_id, "tenant-rogue-stale", "rogue", "member", new Date().toISOString());
    } finally {
        raw.close();
    }

    const app = express();
    app.use(express.json());
    app.use("/auth", authRouter());
    app.get("/protected", requireAuth, (_req, res) => {
        res.json({ userId: principalOf(res), tenantId: tenantOf(res) });
    });
    server = app.listen(0, "127.0.0.1");
    await once(server, "listening");
    const address = server.address() as AddressInfo;
    origin = `http://127.0.0.1:${address.port}`;
});

test("password-boundary migration blocks every old account while explicit operator login remains valid", async () => {
    const retired = await postAuth(
        "/auth/login",
        { email: PREBOUNDARY_EMAIL, password: PREBOUNDARY_PASSWORD, product: "corporate" },
        5,
    );
    assert.equal(retired.status, 401);
    assert.equal(retired.body.error, "invalid_credentials");
    const migrated = getDb().getUserByEmail(PREBOUNDARY_EMAIL);
    assert.equal(migrated?.password_disabled, 1);
    assert.equal(migrated?.auth_version, 2);

    const operator = await postAuth(
        "/auth/login",
        { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product: "corporate" },
        6,
    );
    assert.equal(operator.status, 200);
    assert.equal(operator.body.product, "corporate");
});

test("auth session returns only the server-verified tenant/product binding", async () => {
    const token = operatorSessionToken("corporate");
    const accepted = await getAuthSession(token, "corporate");
    assert.equal(accepted.status, 200);
    assert.deepEqual(accepted.body, {
        ok: true,
        principalId: getDb().getUserByEmail(OPERATOR_EMAIL)?.user_id,
        operatorEmail: OPERATOR_EMAIL,
        tenantId: "tenant-corp-0001",
        product: "corporate",
    });
    assert.equal(accepted.cacheControl, "no-store");

    const wrongProduct = await getAuthSession(token, "education");
    assert.equal(wrongProduct.status, 403);
    assert.equal(wrongProduct.body.error, "product_mismatch");

    const forged = jwt.sign(
        {
            sub: "forged-session",
            tid: "fake-tenant",
            prd: "corporate",
            role: "authenticated",
            email: "forged@example.test",
            auth_version: 1,
        },
        TEST_SECRET,
        { algorithm: "HS256" },
    );
    assert.equal((await getAuthSession(forged, "corporate")).status, 401);

    const activeOperatorId = getDb().getActiveOperator()?.user_id;
    assert.ok(activeOperatorId);
    const scopedOps = jwt.sign(
        { sub: activeOperatorId, scope: "shinrai:ops:corporate" },
        TEST_SECRET,
        { algorithm: "HS256" },
    );
    const opsResponse = await getAuthSession(scopedOps, "corporate");
    assert.equal(opsResponse.status, 403);
    assert.equal(opsResponse.body.error, "operator_session_required");

    const nonOperatorId = "non-operator-session-test";
    const nonOperatorEmail = "non-operator-session@example.test";
    const raw = new Database(dbPath);
    try {
        raw.prepare(
            `INSERT INTO users (user_id, email, password_hash, display_name, created_at)
             VALUES (?, ?, ?, ?, ?)`,
        ).run(nonOperatorId, nonOperatorEmail, bcrypt.hashSync("non-operator-password", 10), "Other", new Date().toISOString());
        raw.prepare(
            `INSERT INTO user_tenants (user_id, tenant_id, product, role, created_at)
             VALUES (?, ?, ?, ?, ?)`,
        ).run(nonOperatorId, "tenant-non-operator", "corporate", "member", new Date().toISOString());
    } finally {
        raw.close();
    }
    try {
        const nonOperatorToken = jwt.sign(
            {
                sub: nonOperatorId,
                tid: "tenant-non-operator",
                prd: "corporate",
                role: "authenticated",
                email: nonOperatorEmail,
                auth_version: 1,
            },
            TEST_SECRET,
            { algorithm: "HS256" },
        );
        const nonOperator = await getAuthSession(nonOperatorToken, "corporate");
        assert.equal(nonOperator.status, 403);
        assert.equal(nonOperator.body.error, "operator_session_required");
    } finally {
        const cleanup = new Database(dbPath);
        cleanup.prepare(`DELETE FROM user_tenants WHERE user_id = ?`).run(nonOperatorId);
        cleanup.prepare(`DELETE FROM users WHERE user_id = ?`).run(nonOperatorId);
        cleanup.close();
    }
});

after(async () => {
    await new Promise<void>((resolve, reject) => {
        server.close((error) => (error ? reject(error) : resolve()));
    });
    getDb().close();
    rmSync(tempDir, { recursive: true, force: true });

    if (originalEnv.dbPath === undefined) delete process.env.SHINRAI_DB_PATH;
    else process.env.SHINRAI_DB_PATH = originalEnv.dbPath;
    if (originalEnv.jwtSecret === undefined) delete process.env.SUPABASE_JWT_SECRET;
    else process.env.SUPABASE_JWT_SECRET = originalEnv.jwtSecret;
    if (originalEnv.bootstrapEmail === undefined) delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
    else process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL = originalEnv.bootstrapEmail;
    if (originalEnv.bootstrapPasswordFile === undefined) delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;
    else process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE = originalEnv.bootstrapPasswordFile;
});

test("login rejects arbitrary products before stale memberships can mint a JWT", async () => {
    const before = memberships();
    // memberships() is a RAW on-disk read: the stale row is still physically
    // present (enumeration filters, it never repairs)…
    assert.equal(before.some((membership) => membership.product === "rogue"), true);
    // …but the enumeration boundary must never hand it back.
    const operator = getDb().getUserByEmail(OPERATOR_EMAIL);
    assert.ok(operator);
    assert.equal(
        getDb().listUserMemberships(operator.user_id).some((membership) => membership.product as string === "rogue"),
        false,
    );

    for (const [index, product] of ["rogue", "", "CORPORATE"].entries()) {
        const response = await postAuth(
            "/auth/login",
            { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product },
            index + 1,
        );
        assert.equal(response.status, 400);
        assert.equal(response.body.error, "invalid_product");
        assert.equal("token" in response.body, false);
        assert.equal(response.cacheControl, "no-store");
    }

    const factory = await postAuth(
        "/auth/login",
        { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product: "factory" },
        2,
    );
    assert.equal(factory.status, 200);
    assert.equal(factory.body.product, "factory");
    // The canonical tenant, not the stale row — membership lookup is ordered, so this is a
    // property of the data rather than of SQLite's row order.
    assert.equal(factory.body.tenantId, "tenant-factory-0001");

    assert.deepEqual(memberships(), before, "login must not mint or mutate a membership");
});

test("login to an unlicensed SKU is 403 even with valid credentials", async () => {
    const prev = process.env.SHINRAI_ALLOWED_PRODUCTS;
    process.env.SHINRAI_ALLOWED_PRODUCTS = "corporate";
    try {
        const bodyOnly = await postAuth(
            "/auth/login",
            { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product: "education" },
            80,
        );
        assert.equal(bodyOnly.status, 403);
        assert.equal(bodyOnly.body.error, "unlicensed_product");
        assert.equal("token" in bodyOnly.body, false);

        const withHeader = await postAuth(
            "/auth/login",
            { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product: "education" },
            81,
            undefined,
            "education",
        );
        assert.equal(withHeader.status, 403);
        assert.equal(withHeader.body.error, "unlicensed_product");

        const licensed = await postAuth(
            "/auth/login",
            { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product: "corporate" },
            82,
        );
        assert.equal(licensed.status, 200);
        assert.equal(licensed.body.product, "corporate");
    } finally {
        if (prev === undefined) delete process.env.SHINRAI_ALLOWED_PRODUCTS;
        else process.env.SHINRAI_ALLOWED_PRODUCTS = prev;
    }
});

test("the operator holds exactly one membership per shipped SKU and can log in to each", async () => {
    // Factory is a Core-identity product on this branch: its data plane is
    // separate, but the principal and membership live in the Core DB. Bootstrap
    // must grant it, because switch-product is membership-bound and no longer
    // auto-provisions — without this row the Factory cockpit is unreachable.
    const rows = memberships();
    const operator = getDb().getUserByEmail(OPERATOR_EMAIL);
    assert.ok(operator);
    assert.deepEqual(
        getDb()
            .listUserMemberships(operator.user_id)
            .map((row) => [row.product as string, row.tenant_id])
            .sort(),
        [
            ["corporate", "tenant-corp-0001"],
            ["education", "tenant-edu-0001"],
            ["factory", "tenant-factory-0001"],
        ].sort(),
    );

    for (const [index, [product, tenantId]] of (
        [
            ["corporate", "tenant-corp-0001"],
            ["education", "tenant-edu-0001"],
            ["factory", "tenant-factory-0001"],
        ] as const
    ).entries()) {
        const response = await postAuth(
            "/auth/login",
            { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product },
            index + 61,
        );
        assert.equal(response.status, 200);
        assert.equal(response.body.tenantId, tenantId);
        assert.equal(response.body.product, product);
        assert.equal(response.cacheControl, "no-store");

        // The minted session is version-bound and survives requireAuth.
        const decoded = jwt.verify(response.body.token as string, TEST_SECRET) as Record<string, unknown>;
        assert.equal(decoded.prd, product);
        assert.equal(decoded.tid, tenantId);
        assert.equal(typeof decoded.auth_version, "number");
    }

    assert.deepEqual(memberships(), rows);
});

test("switch-product reaches every shipped SKU without provisioning anything new", async () => {
    const before = memberships();
    const token = operatorSessionToken("corporate");
    for (const [index, [product, tenantId]] of (
        [
            ["education", "tenant-edu-0001"],
            ["factory", "tenant-factory-0001"],
        ] as const
    ).entries()) {
        const response = await postAuth("/auth/switch-product", { product }, index + 71, token);
        assert.equal(response.status, 200);
        assert.equal(response.body.product, product);
        assert.equal(response.body.tenantId, tenantId);
    }
    assert.deepEqual(memberships(), before);
});

test("retired signup is response-equivalent and mutation-free for unknown/existing credentials and both products", async () => {
    const before = databaseState();
    const attempts = [
        { email: "unknown-corporate@example.test", password: "new-password", product: "corporate" },
        { email: "unknown-education@example.test", password: "new-password", product: "education" },
        { email: OPERATOR_EMAIL, password: "wrong-password", product: "corporate" },
        { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product: "corporate" },
        { email: OPERATOR_EMAIL, password: "wrong-password", product: "education" },
        { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product: "education" },
    ];
    const responses: Array<Awaited<ReturnType<typeof postAuth>>> = [];

    for (const [index, attempt] of attempts.entries()) {
        responses.push(await postAuth("/auth/signup", attempt, index + 11));
    }

    for (const response of responses) {
        assert.deepEqual(response, {
            status: 410,
            body: {
                error: "signup_unavailable",
                message: "public account creation is unavailable",
            },
            cacheControl: "no-store",
        });
    }
    assert.deepEqual(databaseState(), before);
});

test("product switching rejects arbitrary products without minting or mutating memberships", async () => {
    const token = operatorSessionToken();
    const before = memberships();

    for (const [index, product] of ["rogue", "", "CORPORATE"].entries()) {
        const response = await postAuth("/auth/switch-product", { product }, index + 21, token);
        assert.equal(response.status, 400);
        assert.equal(response.body.error, "invalid_product");
        assert.equal("token" in response.body, false);
    }

    assert.deepEqual(memberships(), before);
});

test("product switching is membership-bound and returns generic no-access without mutation", async () => {
    const restrictedEmail = "corporate-only@example.test";
    const restrictedUserId = "corporate-only-auth-test";
    const before = databaseState();
    const raw = new Database(dbPath);
    try {
        raw.prepare(
            `INSERT INTO users (user_id, email, password_hash, display_name, created_at)
             VALUES (?, ?, ?, ?, ?)`,
        ).run(
            restrictedUserId,
            restrictedEmail,
            bcrypt.hashSync("restricted-test-password", 10),
            "Corporate only",
            new Date().toISOString(),
        );
        raw.prepare(
            `INSERT INTO user_tenants (user_id, tenant_id, product, role, created_at)
             VALUES (?, ?, ?, ?, ?)`,
        ).run(restrictedUserId, "tenant-corp-restricted", "corporate", "member", new Date().toISOString());
    } finally {
        raw.close();
    }

    const tokens = [
        jwt.sign(
            {
                sub: restrictedUserId,
                tid: "tenant-corp-restricted",
                prd: "corporate",
                role: "authenticated",
                email: restrictedEmail,
                auth_version: 1,
            },
            TEST_SECRET,
            { algorithm: "HS256" },
        ),
        jwt.sign(
            {
                sub: "missing-switch-user",
                tid: "tenant-corp-restricted",
                prd: "corporate",
                role: "authenticated",
                email: "missing-switch@example.test",
                auth_version: 1,
            },
            TEST_SECRET,
            { algorithm: "HS256" },
        ),
    ];
    const responses: Array<Awaited<ReturnType<typeof postAuth>>> = [];
    try {
        for (const [index, token] of tokens.entries()) {
            responses.push(await postAuth("/auth/switch-product", { product: "education" }, 26 + index, token));
        }
    } finally {
        const cleanup = new Database(dbPath);
        try {
            cleanup.prepare("DELETE FROM user_tenants WHERE user_id = ?").run(restrictedUserId);
            cleanup.prepare("DELETE FROM users WHERE user_id = ?").run(restrictedUserId);
        } finally {
            cleanup.close();
        }
    }

    assert.deepEqual(responses, [
        { status: 403, body: { error: "no_access" }, cacheControl: "no-store" },
        { status: 401, body: { error: "unauthorized" }, cacheControl: "no-store" },
    ]);
    assert.deepEqual(databaseState(), before);
});

test("login requires a valid matching body and X-Shinrai-Product before credentials or writes", async () => {
    const loginCases = [
        ["mismatch", "education"],
        ["invalid", "rogue"],
        ["duplicate", "corporate, education"],
    ] as const;
    for (const [index, [, header]] of loginCases.entries()) {
        const response = await postAuth(
            "/auth/login",
            { email: "not-a-user@example.test", password: "wrong", product: "corporate" },
            31 + index,
            undefined,
            header,
        );
        assert.equal(response.status, 400);
        assert.equal(response.body.error, "invalid_product");
        assert.equal(response.cacheControl, "no-store");
    }

    const beforeExisting = memberships();
    const accepted = await postAuth(
        "/auth/login",
            { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product: "education" },
        42,
        undefined,
        "education",
    );
    assert.equal(accepted.status, 200);
    assert.equal(accepted.body.product, "education");
    assert.equal(accepted.cacheControl, "no-store");
    const decoded = jwt.verify(String(accepted.body.token), TEST_SECRET) as {
        sub: string;
        tid: string;
        prd: string;
        auth_version: number;
    };
    assert.equal(decoded.auth_version, getDb().getUserByEmail(OPERATOR_EMAIL)?.auth_version);
    assert.equal(decoded.tid, "tenant-edu-0001");
    assert.equal(decoded.prd, "education");
    assert.deepEqual(memberships(), beforeExisting);
});

test("same-secret bootstrap replay preserves auth_version and keeps the token valid", async () => {
    const login = await postAuth(
        "/auth/login",
        { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product: "corporate" },
        43,
    );
    assert.equal(login.status, 200);
    const before = getDb().getUserByEmail(OPERATOR_EMAIL)?.auth_version;
    assert.equal((await getProtected(String(login.body.token), "corporate")).status, 200);
    getDb().provisionOperatorBootstrap();
    assert.equal(getDb().getUserByEmail(OPERATOR_EMAIL)?.auth_version, before);
    assert.equal((await getProtected(String(login.body.token), "corporate")).status, 200);

    const switched = await postAuth(
        "/auth/switch-product",
        { product: "education" },
        44,
        String(login.body.token),
    );
    assert.equal(switched.status, 200);
    const decoded = jwt.verify(String(switched.body.token), TEST_SECRET) as { auth_version: number; prd: string };
    assert.equal(decoded.auth_version, before);
    assert.equal(decoded.prd, "education");
});

test("Factory session accepts either active Core product session and rejects every weaker identity", async () => {
    const operator = getDb().getUserByEmail(OPERATOR_EMAIL);
    assert.ok(operator);

    for (const product of ["corporate", "education"] as const) {
        const result = await getFactorySession(operatorSessionToken(product));
        assert.equal(result.status, 200);
        assert.equal(result.body.ok, true);
        assert.equal(result.body.principalId, operator.user_id);
        assert.equal(result.body.operatorEmail, OPERATOR_EMAIL);
        assert.equal(result.cacheControl, "no-store");
    }

    const scopedOps = jwt.sign(
        { sub: "tenant-corp-0001", scope: "shinrai:ops:corporate" },
        TEST_SECRET,
        { algorithm: "HS256" },
    );
    const stale = operatorSessionToken("corporate", { auth_version: operator.auth_version + 1 });
    for (const token of [undefined, scopedOps, stale]) {
        const result = await getFactorySession(token);
        assert.equal(result.status, 401);
        assert.equal(result.body.error, "factory_operator_session_required");
        assert.equal(result.cacheControl, "no-store");
    }
});

test("every login failure path is no-store", async () => {
    const failures = [
        {
            body: { email: "", password: "", product: "corporate" },
            status: 400,
            error: "bad_request",
        },
        {
            body: { email: "unknown-login@example.test", password: "wrong", product: "corporate" },
            status: 401,
            error: "invalid_credentials",
        },
        {
            body: { email: OPERATOR_EMAIL, password: "wrong-password", product: "corporate" },
            status: 401,
            error: "invalid_credentials",
        },
    ];
    for (const [index, failure] of failures.entries()) {
        const response = await postAuth("/auth/login", failure.body, 70 + index);
        assert.equal(response.status, failure.status);
        assert.equal(response.body.error, failure.error);
        assert.equal(response.cacheControl, "no-store");
    }

    const noMembershipEmail = "login-no-membership@example.test";
    const raw = new Database(dbPath);
    try {
        raw.prepare(
            `INSERT INTO users (user_id, email, password_hash, display_name, created_at)
             VALUES (?, ?, ?, ?, ?)`,
        ).run(
            "login-no-membership-test",
            noMembershipEmail,
            bcrypt.hashSync("password123", 10),
            "No membership",
            new Date().toISOString(),
        );
    } finally {
        raw.close();
    }

    try {
        const response = await postAuth(
            "/auth/login",
            { email: noMembershipEmail, password: "password123", product: "education" },
            73,
        );
        assert.equal(response.status, 403);
        assert.equal(response.body.error, "no_membership");
        assert.equal(response.cacheControl, "no-store");
    } finally {
        const cleanup = new Database(dbPath);
        try {
            cleanup.prepare("DELETE FROM users WHERE user_id = ?").run("login-no-membership-test");
        } finally {
            cleanup.close();
        }
    }

    let rateLimited: Awaited<ReturnType<typeof postAuth>> | undefined;
    for (let index = 0; index < 11; index += 1) {
        rateLimited = await postAuth(
            "/auth/login",
            { email: "rate-limit@example.test", password: "wrong", product: "rogue" },
            250,
        );
    }
    assert.equal(rateLimited?.status, 429);
    assert.equal(rateLimited?.body.error, "rate_limited");
    assert.equal(rateLimited?.cacheControl, "no-store");
});

test("switch-product rejects invalid, unversioned, stale, and forged originating sessions", async () => {
    const before = memberships();
    for (const [index, prd] of ["rogue", "", ["corporate"], null, { product: "corporate" }].entries()) {
        const token = operatorSessionToken("corporate", { prd });
        const response = await postAuth("/auth/switch-product", { product: "corporate" }, 51 + index, token);
        assert.equal(response.status, 401);
        assert.equal(response.body.error, "unauthorized");
        assert.equal("token" in response.body, false);
    }
    assert.deepEqual(memberships(), before);

    const user = getDb().getUserByEmail(OPERATOR_EMAIL);
    assert.ok(user);
    const unversioned = jwt.sign(
        {
            sub: user.user_id,
            tid: "tenant-corp-0001",
            prd: "corporate",
            role: "authenticated",
            email: user.email,
        },
        TEST_SECRET,
        { algorithm: "HS256" },
    );
    const stale = operatorSessionToken("corporate", { auth_version: user.auth_version - 1 });
    const forged = operatorSessionToken("corporate", { auth_version: user.auth_version + 1000 });
    const oldPublic = jwt.sign(
        {
            sub: "preboundary-forged-user",
            tid: "tenant-corp-0001",
            prd: "corporate",
            role: "authenticated",
            email: "preboundary-forged@example.test",
        },
        TEST_SECRET,
        { algorithm: "HS256" },
    );
    for (const [index, token] of [unversioned, stale, forged, oldPublic].entries()) {
        const response = await postAuth("/auth/switch-product", { product: "corporate" }, 61 + index, token);
        assert.equal(response.status, 401);
        assert.equal(response.body.error, "unauthorized");
        assert.equal("token" in response.body, false);
    }
    assert.deepEqual(memberships(), before);
});

test("actual operator password rotation increments auth_version and revokes the old JWT", async () => {
    const login = await postAuth(
        "/auth/login",
        { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product: "corporate" },
        91,
    );
    assert.equal(login.status, 200);
    const oldToken = String(login.body.token);
    const before = getDb().getUserByEmail(OPERATOR_EMAIL)?.auth_version;
    const rotatedPassword = "rotated-operator-secret-for-auth-tests-32-chars";
    writeFileSync(bootstrapPasswordPath, rotatedPassword, { mode: 0o600 });
    chmodSync(bootstrapPasswordPath, 0o600);
    getDb().provisionOperatorBootstrap();
    assert.equal(getDb().getUserByEmail(OPERATOR_EMAIL)?.auth_version, Number(before) + 1);

    const staleSwitch = await postAuth("/auth/switch-product", { product: "education" }, 92, oldToken);
    assert.equal(staleSwitch.status, 401);
    assert.equal(staleSwitch.body.error, "unauthorized");
    assert.equal((await getProtected(oldToken, "corporate")).status, 401);

    const oldPassword = await postAuth(
        "/auth/login",
        { email: OPERATOR_EMAIL, password: OPERATOR_PASSWORD, product: "corporate" },
        93,
    );
    assert.equal(oldPassword.status, 401);
    const newPassword = await postAuth(
        "/auth/login",
        { email: OPERATOR_EMAIL, password: rotatedPassword, product: "corporate" },
        94,
    );
    assert.equal(newPassword.status, 200);
    const decoded = jwt.verify(String(newPassword.body.token), TEST_SECRET) as { auth_version: number };
    assert.equal(decoded.auth_version, Number(before) + 1);
});
