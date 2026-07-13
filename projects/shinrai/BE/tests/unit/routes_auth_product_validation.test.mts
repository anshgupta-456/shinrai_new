import assert from "node:assert/strict";
import { once } from "node:events";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import type { AddressInfo } from "node:net";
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
    disableSignup: process.env.SHINRAI_DISABLE_SIGNUP,
    demoOnly: process.env.SHINRAI_DEMO_ONLY_AUTH,
};

process.env.SHINRAI_DB_PATH = dbPath;
process.env.SUPABASE_JWT_SECRET = TEST_SECRET;
process.env.SHINRAI_DISABLE_SIGNUP = "0";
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

function accountState(email: string): { users: number; memberships: number } {
    const raw = new Database(dbPath, { readonly: true });
    try {
        const row = raw
            .prepare(
                `SELECT
                   (SELECT COUNT(*) FROM users WHERE email = ?) AS users,
                   (SELECT COUNT(*) FROM user_tenants WHERE user_id = (SELECT user_id FROM users WHERE email = ?)) AS memberships`,
            )
            .get(email, email) as { users: number; memberships: number };
        return row;
    } finally {
        raw.close();
    }
}

async function postAuth(path: string, body: Record<string, string>, requestNumber: number, token?: string) {
    const response = await fetch(`${origin}${path}`, {
        method: "POST",
        headers: {
            "content-type": "application/json",
            "x-forwarded-for": `198.51.100.${requestNumber}`,
            ...(token ? { authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify(body),
    });
    return {
        status: response.status,
        body: (await response.json()) as Record<string, unknown>,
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
    if (originalEnv.disableSignup === undefined) delete process.env.SHINRAI_DISABLE_SIGNUP;
    else process.env.SHINRAI_DISABLE_SIGNUP = originalEnv.disableSignup;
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
    }

    assert.deepEqual(memberships(), before);
});

test("signup rejects retired and arbitrary products without creating a user or membership", async () => {
    for (const [index, product] of ["factory", "rogue"].entries()) {
        const email = `blocked-${product}@example.test`;
        const before = accountState(email);
        const response = await postAuth(
            "/auth/signup",
            { email, password: "password123", product },
            index + 11,
        );
        assert.equal(response.status, 400);
        assert.equal(response.body.error, "invalid_product");
        assert.equal("token" in response.body, false);
        assert.deepEqual(accountState(email), before);
    }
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
