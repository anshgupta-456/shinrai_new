/**
 * routes_auth_signup.test.mts — per-user tenant derivation on signup.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * SECURITY (founder directive 2026-06-14): the signup path must give every
 * principal its OWN (tenant, product) namespace so a connected Google mailbox
 * is private to that login and never "accessible by all accounts." The previous
 * code granted every signup the SHARED demo tenant — these tests pin the fix:
 *   - distinct emails  → distinct tenant ids (cross-account isolation)
 *   - same email+product → STABLE id (re-signup idempotent; INSERT OR IGNORE)
 *   - same email, corp vs edu → DISTINCT ids (Edu⟂Corp, sacred invariant #3)
 *   - the derived id never collides with the shared demo tenants
 *
 * Pure/deterministic: perUserTenant is a sha256 of "<product> <email>". No I/O.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { perUserTenant } from "../../src/lib/tenancy.ts";

test("perUserTenant: two different emails yield two DISTINCT tenant ids (cross-account isolation)", () => {
    const a = perUserTenant("alice@example.com", "corporate");
    const b = perUserTenant("bob@example.com", "corporate");
    assert.notEqual(a, b);
});

test("perUserTenant: same email + product is STABLE across calls (re-signup idempotent)", () => {
    const a1 = perUserTenant("alice@example.com", "corporate");
    const a2 = perUserTenant("alice@example.com", "corporate");
    assert.equal(a1, a2);
});

test("perUserTenant: same email, corporate vs education → DISTINCT tenants (Edu⟂Corp invariant #3)", () => {
    const corp = perUserTenant("alice@example.com", "corporate");
    const edu = perUserTenant("alice@example.com", "education");
    assert.notEqual(corp, edu);
    assert.ok(corp.startsWith("tenant-corp-u-"));
    assert.ok(edu.startsWith("tenant-edu-u-"));
});

test("perUserTenant: the derived id NEVER collides with a shared demo tenant", () => {
    for (const email of ["a@x.com", "b@y.com", "user@shinrai.shristyverse.com"]) {
        for (const product of ["corporate", "education"] as const) {
            const id = perUserTenant(email, product);
            assert.notEqual(id, "tenant-corp-0001");
            assert.notEqual(id, "tenant-edu-0001");
        }
    }
});

test("perUserTenant: id shape is tenant-<prefix>-u-<16 hex> (stable, ns-safe)", () => {
    const id = perUserTenant("alice@example.com", "corporate");
    assert.match(id, /^tenant-corp-u-[0-9a-f]{16}$/);
});

test("perUserTenant: a JA email derives a valid, stable, distinct id (bilingual)", () => {
    const ja1 = perUserTenant("田中@example.co.jp", "corporate");
    const ja2 = perUserTenant("田中@example.co.jp", "corporate");
    assert.equal(ja1, ja2);
    assert.match(ja1, /^tenant-corp-u-[0-9a-f]{16}$/);
    assert.notEqual(ja1, perUserTenant("佐藤@example.co.jp", "corporate"));
});
