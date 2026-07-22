/**
 * tenancy.ts — per-principal namespace derivation (dependency-free, pure).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * SECURITY (founder directive 2026-06-14): every signed-up principal must get
 * its OWN (tenant, product) namespace so a connected Google mailbox/calendar is
 * private to that login and never "accessible by all accounts." The previous
 * signup path granted EVERY user the shared demo tenant — so any two logins that
 * connected Google read the SAME mailbox. perUserTenant() replaces that with a
 * deterministic per-(email, product) tenant id.
 *
 * Kept in its own zero-dependency module so it is unit-testable on the thin Mac
 * terminal (no express/db imports) and reusable by any provisioning path.
 */

import { createHash } from "node:crypto";
import type { Product } from "./product.ts";

/**
 * Derive a stable, private tenant id for a principal in a given product.
 *
 * Deterministic (sha256 over "<product> <email>") so re-signup is idempotent
 * (addUserMembership is INSERT OR IGNORE). Product is part of the hash so the
 * SAME email signing up for corporate vs education lands in DISTINCT tenants
 * (Edu⟂Corp, sacred invariant #3). Never collides with the shared demo tenants
 * (tenant-corp-0001 / tenant-edu-0001) — the "-u-" segment guarantees it.
 */
export function perUserTenant(email: string, product: Product): string {
    const prefix = product === "education" ? "edu" : product === "factory" ? "fac" : "corp";
    const digest = createHash("sha256").update(`${product} ${email}`).digest("hex").slice(0, 16);
    return `tenant-${prefix}-u-${digest}`;
}
