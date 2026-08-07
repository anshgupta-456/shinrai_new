/**
 * Cross-product references — link IDs across modules (no data copy).
 */

import { randomUUID } from "node:crypto";
import type { CrossProductRef, ProductModuleId } from "./types.ts";

const refs = new Map<string, CrossProductRef[]>();

function key(tenant: string, product: string): string {
    return `${tenant}::${product}`;
}

export function linkCrossProductRef(input: {
    tenant_id: string;
    product: string;
    from_module: ProductModuleId;
    to_module: ProductModuleId;
    from_id: string;
    to_id: string;
    label?: string;
}): CrossProductRef {
    const r: CrossProductRef = {
        ref_id: `xref_${randomUUID().slice(0, 10)}`,
        from_module: input.from_module,
        to_module: input.to_module,
        from_id: String(input.from_id).slice(0, 200),
        to_id: String(input.to_id).slice(0, 200),
        label: String(input.label || `${input.from_module}→${input.to_module}`).slice(0, 200),
        created_at: new Date().toISOString(),
    };
    const k = key(input.tenant_id, input.product);
    const list = refs.get(k) || [];
    list.unshift(r);
    refs.set(k, list.slice(0, 500));
    return r;
}

export function listCrossProductRefs(
    tenant: string,
    product: string,
    opts: { limit?: number } = {},
): CrossProductRef[] {
    return [...(refs.get(key(tenant, product)) || [])].slice(0, opts.limit ?? 100);
}

export function _resetRefsForTests(): void {
    refs.clear();
}
