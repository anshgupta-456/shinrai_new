import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
import jwt from "jsonwebtoken";

import { devOpsClaims } from "../../src/lib/devAuth.ts";

const frontendRoot = fileURLToPath(new URL("../..", import.meta.url));
const secret = "frontend-dev-login-test-secret-0123456789abcdef";

test("dev login mints only the exact product-scoped sub-only ops shape", async () => {
    const claims = devOpsClaims("tenant-corp-0001", "corporate");
    assert.ok(claims);
    const token = jwt.sign(claims, secret, { algorithm: "HS256" });
    const payload = jwt.verify(token, secret, { algorithms: ["HS256"] }) as jwt.JwtPayload;
    assert.equal(payload.sub, "tenant-corp-0001");
    assert.equal(payload.scope, "shinrai:ops:corporate");
    for (const claim of ["tid", "prd", "email", "role", "auth_version"]) {
        assert.equal(Object.prototype.hasOwnProperty.call(payload, claim), false, `${claim} must not be minted`);
    }
});

test("dev login cannot cross-bind a Corporate tenant to Education", async () => {
    assert.equal(devOpsClaims("tenant-corp-0001", "education"), null);
});

test("EN/JA login page remains login-only with no signup or static credential", () => {
    const source = readFileSync(`${frontendRoot}/src/app/login/page.tsx`, "utf8");
    assert.match(source, /\(\["en", "ja"\] as const\)/);
    assert.match(source, /authEmail/);
    assert.match(source, /authPassword/);
    assert.match(source, /messages\.signIn/);
    assert.doesNotMatch(source, /\/auth\/signup|create account|password123|user@shinrai\.shristyverse\.com/i);
});
