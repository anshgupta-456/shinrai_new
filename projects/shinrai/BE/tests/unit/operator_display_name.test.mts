import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-opname-"));
const pwFile = join(dir, "operator-password");
writeFileSync(pwFile, "operator-secret-for-name-tests-32-chars", { mode: 0o600 });
process.env.SUPABASE_JWT_SECRET = "n".repeat(48);

const { openDbAt } = await import("../../src/db/shinraiDb.ts");
const { mintAuthToken } = await import("../../src/middleware/auth.ts");
const { realDisplayName } = await import("../../src/routes/auth.ts");

const EMAIL = "operator@example.test";
const withEnv = (env: Record<string, string | undefined>, fn: () => void) => {
    const saved = { e: process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL, p: process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE, n: process.env.SHINRAI_OPERATOR_DISPLAY_NAME };
    process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL = EMAIL;
    process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE = pwFile;
    if (env.name === undefined) delete process.env.SHINRAI_OPERATOR_DISPLAY_NAME;
    else process.env.SHINRAI_OPERATOR_DISPLAY_NAME = env.name;
    try {
        fn();
    } finally {
        for (const [k, v] of [["SHINRAI_OPERATOR_BOOTSTRAP_EMAIL", saved.e], ["SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE", saved.p], ["SHINRAI_OPERATOR_DISPLAY_NAME", saved.n]] as const) {
            if (v === undefined) delete process.env[k];
            else process.env[k] = v;
        }
    }
};

test("without a display name set, the operator account is called 'Operator' (unchanged)", () => {
    withEnv({}, () => {
        const db = openDbAt(":memory:");
        db.provisionOperatorBootstrap();
        assert.equal(db.getUserByEmail(EMAIL)?.display_name, "Operator");
    });
});

test("SHINRAI_OPERATOR_DISPLAY_NAME names the account at creation, trimmed and bounded", () => {
    withEnv({ name: "  Ansh  " }, () => {
        const db = openDbAt(":memory:");
        db.provisionOperatorBootstrap();
        assert.equal(db.getUserByEmail(EMAIL)?.display_name, "Ansh");
    });
    withEnv({ name: "x".repeat(200) }, () => {
        const db = openDbAt(":memory:");
        db.provisionOperatorBootstrap();
        assert.equal(db.getUserByEmail(EMAIL)?.display_name.length, 80);
    });
});

test("changing the name later renames the account without touching the password or signing anyone out", () => {
    const db = openDbAt(":memory:");
    withEnv({}, () => db.provisionOperatorBootstrap());
    const before = db.getUserByEmail(EMAIL)!;
    withEnv({ name: "Ansh" }, () => db.provisionOperatorBootstrap());
    const after = db.getUserByEmail(EMAIL)!;
    assert.equal(after.display_name, "Ansh");
    assert.equal(after.auth_version, before.auth_version, "a rename is not a credential change: existing sessions stay valid");
    assert.equal(after.password_hash, before.password_hash);
    // setting nothing leaves the name alone
    withEnv({}, () => db.provisionOperatorBootstrap());
    assert.equal(db.getUserByEmail(EMAIL)!.display_name, "Ansh");
});

test("realDisplayName: a name worth greeting by, not the email, not empty, not absurd", () => {
    assert.equal(realDisplayName("Ansh", "a@b.example"), "Ansh");
    assert.equal(realDisplayName("  Ansh Gupta ", "a@b.example"), "Ansh Gupta");
    assert.equal(realDisplayName("", "a@b.example"), "");
    assert.equal(realDisplayName(undefined, "a@b.example"), "");
    assert.equal(realDisplayName("A@B.example", "a@b.example"), "", "the email is not a name");
    assert.equal(realDisplayName("x".repeat(81), "a@b.example"), "");
});

test("the login token carries the name as a display claim; it never changes what the token authorises", () => {
    const claims = { sub: "u1", tid: "tenant-corp-0001", prd: "corporate" as const, role: "authenticated" as const, email: EMAIL, auth_version: 1 };
    const withName = jwt.decode(mintAuthToken({ ...claims, name: "Ansh" })) as Record<string, unknown>;
    assert.equal(withName.name, "Ansh");
    assert.equal(withName.tid, "tenant-corp-0001");
    assert.equal(withName.auth_version, 1);
    const without = jwt.decode(mintAuthToken(claims)) as Record<string, unknown>;
    assert.equal("name" in without, false);
});

test.after(() => rmSync(dir, { recursive: true, force: true }));
