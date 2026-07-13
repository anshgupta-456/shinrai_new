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

const DEMO_EMAIL = "user@shinrai.shristyverse.com";
const DEMO_USER_ID = "demo-user-0001";
const TEST_SECRET = "auth-product-validation-test-secret-0123456789";
const tempDir = mkdtempSync(join(tmpdir(), "shinrai-auth-product-"));
const dbPath = join(tempDir, "shinrai.db");
const originalEnv = {
    dbPath: process.env.SHINRAI_DB_PATH,
    jwtSecret: process.env.SUPABASE_JWT_SECRET,
    demoOnly: process.env.SHINRAI_DEMO_ONLY_AUTH,
};

process.env.SHINRAI_DB_PATH = dbPath;
process.env.SUPABASE_JWT_SECRET = TEST_SECRET;
process.env.SHINRAI_DEMO_ONLY_AUTH = "0";

let server: ReturnType<typeof express.application.listen>;
let origin = "";

function memberships(): Array<{ tenant_id: string; product: string; role: string }> {
    const raw = new Database(dbPath, { readonly: true });
    try {
        return raw
            .prepare(
                `SELECT tenant_id, product, role
                 FROM user_tenants
                 WHERE user_id = ?
                 ORDER BY tenant_id, product`,
            )
            .all(DEMO_USER_ID) as Array<{ tenant_id: string; product: string; role: string }>;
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
    const raw = new Database(dbPath);
    try {
        raw.prepare(
            `INSERT INTO user_tenants (user_id, tenant_id, product, role, created_at)
             VALUES (?, ?, ?, ?, ?)`,
        ).run(DEMO_USER_ID, "tenant-factory-stale", "factory", "member", new Date().toISOString());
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
    if (originalEnv.demoOnly === undefined) delete process.env.SHINRAI_DEMO_ONLY_AUTH;
    else process.env.SHINRAI_DEMO_ONLY_AUTH = originalEnv.demoOnly;
});

test("login rejects retired and arbitrary products before stale memberships can mint a JWT", async () => {
    const before = memberships();
    assert.equal(before.some((membership) => membership.product === "factory"), true);

    for (const [index, product] of ["factory", "rogue"].entries()) {
        const response = await postAuth(
            "/auth/login",
            { email: DEMO_EMAIL, password: "password123", product },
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
        { email: DEMO_EMAIL, password: "wrong-password", product: "corporate" },
        { email: DEMO_EMAIL, password: "password123", product: "corporate" },
        { email: DEMO_EMAIL, password: "wrong-password", product: "education" },
        { email: DEMO_EMAIL, password: "password123", product: "education" },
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
        { sub: DEMO_USER_ID, tid: "tenant-corp-0001", email: DEMO_EMAIL },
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
        { email: DEMO_EMAIL, password: "password123", product: "education" },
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
            body: { email: DEMO_EMAIL, password: "wrong-password", product: "corporate" },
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

test("demo-only login rejection is no-store", async () => {
    const previous = process.env.SHINRAI_DEMO_ONLY_AUTH;
    process.env.SHINRAI_DEMO_ONLY_AUTH = "1";
    const app = express();
    app.use(express.json());
    app.use("/auth", authRouter());
    const restrictedServer = app.listen(0, "127.0.0.1");
    await once(restrictedServer, "listening");
    const address = restrictedServer.address() as AddressInfo;

    try {
        const response = await fetch(`http://127.0.0.1:${address.port}/auth/login`, {
            method: "POST",
            headers: {
                "content-type": "application/json",
                "x-forwarded-for": "198.51.100.251",
            },
            body: JSON.stringify({
                email: "not-the-demo@example.test",
                password: "password123",
                product: "corporate",
            }),
        });
        assert.equal(response.status, 401);
        assert.deepEqual(await response.json(), { error: "invalid_credentials" });
        assert.equal(response.headers.get("cache-control"), "no-store");
    } finally {
        await new Promise<void>((resolve, reject) => {
            restrictedServer.close((error) => (error ? reject(error) : resolve()));
        });
        if (previous === undefined) delete process.env.SHINRAI_DEMO_ONLY_AUTH;
        else process.env.SHINRAI_DEMO_ONLY_AUTH = previous;
    }
});

test("switch-product rejects every invalid originating prd claim and preserves legacy missing-prd tokens", async () => {
    const before = memberships();
    for (const [index, prd] of ["factory", "rogue", ["corporate"], null, { product: "corporate" }].entries()) {
        const token = jwt.sign(
            { sub: DEMO_USER_ID, tid: "tenant-corp-0001", email: DEMO_EMAIL, prd },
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
        { sub: DEMO_USER_ID, tid: "tenant-corp-0001", email: DEMO_EMAIL },
        TEST_SECRET,
        { algorithm: "HS256" },
    );
    const legacy = await postAuth("/auth/switch-product", { product: "corporate" }, 61, legacyToken);
    assert.equal(legacy.status, 200);
    assert.equal((jwt.verify(String(legacy.body.token), TEST_SECRET) as { prd: string }).prd, "corporate");
    assert.equal(memberships().some((membership) => membership.product === "corporate"), true);
});
