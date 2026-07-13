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

function membershipProducts(email: string): string[] {
    const raw = new Database(dbPath, { readonly: true });
    try {
        return (
            raw
                .prepare(
                    `SELECT ut.product
                     FROM user_tenants AS ut
                     JOIN users AS u ON u.user_id = ut.user_id
                     WHERE u.email = ?
                     ORDER BY ut.product`,
                )
                .all(email) as Array<{ product: string }>
        ).map((row) => row.product);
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
        assert.equal(response.cacheControl, "no-store");
        assert.deepEqual(accountState(email), before);
    }
});

test("signup creates a new account with only the requested valid Core product", async () => {
    const email = "new-core-account@example.test";
    const response = await postAuth(
        "/auth/signup",
        { email, password: "new-account-password", product: "corporate" },
        15,
    );

    assert.equal(response.status, 200);
    assert.equal(response.body.ok, true);
    assert.equal(response.body.created, true);
    assert.equal(response.body.product, "corporate");
    assert.equal(typeof response.body.token, "string");
    assert.equal(response.cacheControl, "no-store");
    assert.deepEqual(accountState(email), { users: 1, memberships: 1 });
    assert.deepEqual(membershipProducts(email), ["corporate"]);
    assert.equal(
        (jwt.verify(String(response.body.token), TEST_SECRET) as { prd: string }).prd,
        "corporate",
    );
});

test("signup rejects an existing email for both wrong and correct passwords without a token or membership change", async () => {
    const email = "existing-signup-account@example.test";
    const created = await postAuth(
        "/auth/signup",
        { email, password: "existing-account-password", product: "corporate" },
        16,
    );
    assert.equal(created.status, 200);

    const beforeAccount = accountState(email);
    const beforeProducts = membershipProducts(email);
    for (const [index, password] of ["wrong-password", "existing-account-password"].entries()) {
        const response = await postAuth(
            "/auth/signup",
            { email, password, product: "education" },
            17 + index,
        );
        assert.equal(response.status, 409);
        assert.deepEqual(response.body, {
            error: "account_exists",
            message: "account already exists; use login",
        });
        assert.equal("token" in response.body, false);
        assert.equal(response.cacheControl, "no-store");
        assert.deepEqual(accountState(email), beforeAccount);
        assert.deepEqual(membershipProducts(email), beforeProducts);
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

test("login and signup require a valid matching body and X-Shinrai-Product before credentials or writes", async () => {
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
    }

    const email = "product-header-guard@example.test";
    const before = accountState(email);
    const signup = await postAuth(
        "/auth/signup",
        { email, password: "short", product: "corporate" },
        41,
        undefined,
        "education",
    );
    assert.equal(signup.status, 400);
    assert.equal(signup.body.error, "invalid_product");
    assert.equal(signup.cacheControl, "no-store");
    assert.deepEqual(accountState(email), before);

    const beforeExisting = memberships();
    const invalid = await postAuth(
        "/auth/signup",
        { email: DEMO_EMAIL, password: "wrong-password", product: "rogue" },
        43,
    );
    assert.equal(invalid.status, 400);
    assert.equal(invalid.body.error, "invalid_product");
    assert.equal(invalid.cacheControl, "no-store");

    const mismatched = await postAuth(
        "/auth/signup",
        { email: DEMO_EMAIL, password: "wrong-password", product: "corporate" },
        44,
        undefined,
        "education",
    );
    assert.equal(mismatched.status, 400);
    assert.equal(mismatched.body.error, "invalid_product");
    assert.equal(mismatched.cacheControl, "no-store");
    assert.deepEqual(memberships(), beforeExisting);

    const accepted = await postAuth(
        "/auth/login",
        { email: DEMO_EMAIL, password: "password123", product: "education" },
        42,
        undefined,
        "education",
    );
    assert.equal(accepted.status, 200);
    assert.equal(accepted.body.product, "education");
});

test("disabled signup remains fail closed with a stable no-store response", async () => {
    const previous = process.env.SHINRAI_DISABLE_SIGNUP;
    process.env.SHINRAI_DISABLE_SIGNUP = "1";
    const app = express();
    app.use(express.json());
    app.use("/auth", authRouter());
    const disabledServer = app.listen(0, "127.0.0.1");
    await once(disabledServer, "listening");
    const address = disabledServer.address() as AddressInfo;
    const disabledOrigin = `http://127.0.0.1:${address.port}`;
    const email = "disabled-signup@example.test";
    const before = accountState(email);

    try {
        const response = await fetch(`${disabledOrigin}/auth/signup`, {
            method: "POST",
            headers: {
                "content-type": "application/json",
                "x-forwarded-for": "198.51.100.80",
            },
            body: JSON.stringify({ email, password: "password123", product: "corporate" }),
        });
        assert.equal(response.status, 403);
        assert.deepEqual(await response.json(), {
            error: "signup_disabled",
            message: "signup is disabled for this deployment",
        });
        assert.equal(response.headers.get("cache-control"), "no-store");
    } finally {
        await new Promise<void>((resolve, reject) => {
            disabledServer.close((error) => (error ? reject(error) : resolve()));
        });
        if (previous === undefined) delete process.env.SHINRAI_DISABLE_SIGNUP;
        else process.env.SHINRAI_DISABLE_SIGNUP = previous;
    }

    assert.deepEqual(accountState(email), before);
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
