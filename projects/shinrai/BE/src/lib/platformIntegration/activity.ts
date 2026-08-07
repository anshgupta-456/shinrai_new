/**
 * Unified activity timeline — tenant-scoped event log (references only).
 */

import { randomUUID } from "node:crypto";
import type { ActivityEvent, ProductModuleId } from "./types.ts";

const timeline = new Map<string, ActivityEvent[]>();

function key(tenant: string, product: string): string {
    return `${tenant}::${product}`;
}

export function recordActivity(input: {
    tenant_id: string;
    product: string;
    module: ProductModuleId | "system";
    kind: string;
    summary: string;
    ref?: string | null;
}): ActivityEvent {
    const e: ActivityEvent = {
        event_id: `act_${randomUUID().slice(0, 10)}`,
        tenant_id: input.tenant_id,
        product: input.product,
        module: input.module,
        kind: String(input.kind).slice(0, 64),
        summary: String(input.summary).slice(0, 400),
        at: new Date().toISOString(),
        ref: input.ref || null,
    };
    const k = key(input.tenant_id, input.product);
    const list = timeline.get(k) || [];
    list.unshift(e);
    timeline.set(k, list.slice(0, 500));
    return e;
}

export function listActivity(
    tenant: string,
    product: string,
    opts: { module?: ProductModuleId | "system" | "all"; limit?: number } = {},
): ActivityEvent[] {
    let list = [...(timeline.get(key(tenant, product)) || [])];
    if (opts.module && opts.module !== "all") {
        list = list.filter((e) => e.module === opts.module);
    }
    return list.slice(0, opts.limit ?? 100);
}

export function _resetActivityForTests(): void {
    timeline.clear();
}
