/** Route namespace access for the shared Corporate and Education data plane. */
import type { Product } from "./product.ts";
import type { ShinraiHandle } from "../types/shinraiDb.d.ts";
import { getDb } from "../db/shinraiDb.ts";

export { coreDbPath } from "./dbPaths.ts";

export function openNs(tenantId: string, product: Product): ShinraiHandle {
    return getDb().open(tenantId, product);
}

export function listAllGoogleAccountNamespaces(): { tenant_id: string; product: Product }[] {
    const rows = getDb().listGoogleAccountNamespaces();
    rows.sort((a, b) => a.tenant_id.localeCompare(b.tenant_id) || a.product.localeCompare(b.product));
    return rows;
}

export function listAllImapAccountNamespaces(): { tenant_id: string; product: Product }[] {
    const rows = getDb().listImapAccountNamespaces();
    rows.sort((a, b) => a.tenant_id.localeCompare(b.tenant_id) || a.product.localeCompare(b.product));
    return rows;
}

export function listAllMemoryObservationNamespaces(): { tenant_id: string; product: Product }[] {
    const rows = getDb().listMemoryObservationNamespaces();
    rows.sort((a, b) => a.tenant_id.localeCompare(b.tenant_id) || a.product.localeCompare(b.product));
    return rows;
}
