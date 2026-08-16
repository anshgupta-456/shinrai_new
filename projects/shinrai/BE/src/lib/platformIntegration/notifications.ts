/**
 * Unified notifications — in-process, tenant-scoped reference store.
 * Presentation aggregation only (Desktop Experience may mirror locally).
 */

import { randomUUID } from "node:crypto";
import type { PlatformNotification, ProductModuleId } from "./types.ts";

const store = new Map<string, PlatformNotification[]>();

function key(tenant: string, product: string): string {
    return `${tenant}::${product}`;
}

export function pushNotification(input: {
    tenant_id: string;
    product: string;
    module: ProductModuleId | "system";
    severity?: PlatformNotification["severity"];
    title: string;
    body?: string;
    href?: string | null;
}): PlatformNotification {
    const n: PlatformNotification = {
        notification_id: `ntf_${randomUUID().slice(0, 10)}`,
        tenant_id: input.tenant_id,
        product: input.product,
        module: input.module,
        severity: input.severity || "info",
        title: String(input.title).slice(0, 200),
        body: String(input.body || "").slice(0, 1000),
        href: input.href || null,
        created_at: new Date().toISOString(),
        read: false,
    };
    const k = key(input.tenant_id, input.product);
    const list = store.get(k) || [];
    list.unshift(n);
    store.set(k, list.slice(0, 200));
    return n;
}

export function listNotifications(
    tenant: string,
    product: string,
    opts: { unread_only?: boolean; limit?: number } = {},
): PlatformNotification[] {
    let list = [...(store.get(key(tenant, product)) || [])];
    if (opts.unread_only) list = list.filter((n) => !n.read);
    return list.slice(0, opts.limit ?? 50);
}

export function markNotificationRead(
    tenant: string,
    product: string,
    notificationId: string,
): PlatformNotification | null {
    const list = store.get(key(tenant, product)) || [];
    const n = list.find((x) => x.notification_id === notificationId);
    if (!n) return null;
    n.read = true;
    return n;
}

export function _resetNotificationsForTests(): void {
    store.clear();
}
