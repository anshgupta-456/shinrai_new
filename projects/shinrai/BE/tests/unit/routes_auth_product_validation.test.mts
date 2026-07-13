import assert from "node:assert/strict";
import { once } from "node:events";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import type { AddressInfo } from "node:net";
import bcrypt from "bcryptjs";
import Database from "better-sqlite3";
import express from "express";
import jwt from "jsonwebtoken";

import { getDb } from "../../src/db/shinraiDb.ts";
import { authRouter } from "../../src/routes/auth.ts";

const OPERATOR_EMAIL = "operator@example.test";
const OPERATOR_PASSWORD = "operator-secret-for-auth-tests-32-chars";
const TEST_SECRET = "auth-product-validation-test-secret-0123456789";
const tempDir = mkdtempSync(join(tmpdir(), "shinrai-auth-product-"));
const dbPath = join(tempDir, "shinrai.db");
const originalEnv = {
    dbPath: process.env.SHINRAI_DB_PATH,
    jwtSecret: process.env.SUPABASE_JWT_SECRET,
    bootstrapEmail: process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL,
    bootstrapPassword: process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD,
};

process.env.SHINRAI_DB_PATH = dbPath;
process.env.SUPABASE_JWT_SECRET = TEST_SECRET;
process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL = OPERATOR_EMAIL;
process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD = OPERATOR_PASSWORD;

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

function operatorUserId(): string {
    const user = getDb().getUserByEmail(OPERATOR_EMAIL);
    assert.ok(user, "operator bootstrap principal must exist");
    return user.user_id;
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

before(async () => {
    getDb();
    const operator = getDb().getUserByEmail(OPERATOR_EMAIL);
    assert.ok(operator, "operator bootstrap principal must exist");
    const raw = new Database(dbPath);
    try {
        raw.prepare(
            `INSERT INTO user_tenants (user_id, tenant_id, product, role, created_at)
             VALUES (?, ?, ?, ?, ?)`,
        ).run(operator.user_id, "tenant-factory-stale", "factory", "member", new Date().toISOString());
    } finally {
        raw.close();
    }

    const app = express();
    app.use(express.json());
    app.use("/auth", authRouter());
    server = app.listen(0, "127.0.0.1");
    await once(server, "listening");
    const address = server.address() as AddressInfo;
    origin = `http://127.0.0.1:${address.port}`;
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
    if (originalEnv.bootstrapPassword === undefined) delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD;
    else process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD = originalEnv.bootstrapPassword;
});

test("login rejects retired and arbitrary products before stale memberships can mint a JWT", async () => {
    const before = memberships();
    assert.equal(before.some((membership) => membership.product === "factory"), true);

    for (const [index, product] of ["factory", "rogue"].entries()) {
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

test("product switching rejects retired and arbitrary products without minting or mutating memberships", async () => {
    const token = jwt.sign(
        { sub: operatorUserId(), tid: "tenant-corp-0001", email: OPERATOR_EMAIL },
        TEST_SECRET,
        { algorithm: "HS256" },
    );
    const before = memberships();

    for (const [index, product] of ["factory", "rogue"].entries()) {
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
            { sub: restrictedUserId, tid: "tenant-corp-restricted", email: restrictedEmail },
            TEST_SECRET,
            { algorithm: "HS256" },
        ),
        jwt.sign(
            { sub: "missing-switch-user", tid: "tenant-corp-restricted", email: "missing-switch@example.test" },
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
        { status: 403, body: { error: "no_access" }, cacheControl: "no-store" },
    ]);
    assert.deepEqual(databaseState(), before);
});

test("login requires a valid matching body and X-Shinrai-Product before credentials or writes", async () => {
    const loginCases = [
        ["mismatch", "education"],
        ["invalid", "factory"],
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
    assert.deepEqual(memberships(), beforeExisting);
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

test("switch-product rejects every invalid originating prd claim and preserves legacy missing-prd tokens", async () => {
    const before = memberships();
    for (const [index, prd] of ["factory", "rogue", ["corporate"], null, { product: "corporate" }].entries()) {
        const token = jwt.sign(
            { sub: operatorUserId(), tid: "tenant-corp-0001", email: OPERATOR_EMAIL, prd },
            TEST_SECRET,
            { algorithm: "HS256" },
        );
        const response = await postAuth("/auth/switch-product", { product: "corporate" }, 51 + index, token);
        assert.equal(response.status, 401);
        assert.equal(response.body.error, "unauthorized");
        assert.equal("token" in response.body, false);
    }
    assert.deepEqual(memberships(), before);

    const legacyToken = jwt.sign(
        { sub: operatorUserId(), tid: "tenant-corp-0001", email: OPERATOR_EMAIL },
        TEST_SECRET,
        { algorithm: "HS256" },
    );
    const legacy = await postAuth("/auth/switch-product", { product: "corporate" }, 61, legacyToken);
    assert.equal(legacy.status, 200);
    assert.equal((jwt.verify(String(legacy.body.token), TEST_SECRET) as { prd: string }).prd, "corporate");
    assert.equal(memberships().some((membership) => membership.product === "corporate"), true);
});
