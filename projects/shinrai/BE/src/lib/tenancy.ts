/**
 * tenancy.ts — per-principal namespace derivation (dependency-free, pure).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Public signup is retired. This derivation remains reserved for a future
 * operator-controlled invite or verified-email provisioning path, where every
 * principal must receive a private (tenant, product) namespace.
 *
 * Kept in its own zero-dependency module so it is unit-testable on the thin Mac
 * terminal (no express/db imports) and reusable by any provisioning path.
 */

import { createHash } from "node:crypto";
import type { Product } from "./product.ts";

/**
 * Derive a stable, private tenant id for a principal in a given product.
 *
 * Deterministic (sha256 over "<product> <email>") so repeated provisioning is
 * idempotent. Product is part of the hash so the same invited email in
 * Corporate versus Education lands in distinct tenants
 * (Edu⟂Corp, sacred invariant #3). Never collides with the shared demo tenants
 * (tenant-corp-0001 / tenant-edu-0001) — the "-u-" segment guarantees it.
 */
export function perUserTenant(email: string, product: Product): string {
    const prefix = product === "education" ? "edu" : "corp";
    const digest = createHash("sha256").update(`${product} ${email}`).digest("hex").slice(0, 16);
    return `tenant-${prefix}-u-${digest}`;
}
