/**
 * Developer Intent Events — local audit trail (not a new WR event bus).
 * WR remains frozen; these events are returned on resolve and optionally ring-buffered.
 */

import type { DeveloperIntentEvent, IntentId } from "./types.ts";

const BUFFER_CAP = 256;
/** workspaceKey → events */
const buffers = new Map<string, DeveloperIntentEvent[]>();

function keyOf(tenantId: string, workspaceId: string): string {
    return `${tenantId}\0${workspaceId || "_"}`;
}

export function emitIntentEvent(
    tenantId: string,
    workspaceId: string | null | undefined,
    type: DeveloperIntentEvent["type"],
    opts: { intent_id?: IntentId | null; recipe_id?: string | null; payload?: Record<string, unknown> } = {},
): DeveloperIntentEvent {
    const ev: DeveloperIntentEvent = {
        type,
        at: new Date().toISOString(),
        intent_id: opts.intent_id ?? null,
        recipe_id: opts.recipe_id ?? null,
        payload: opts.payload,
    };
    const k = keyOf(tenantId, workspaceId || "_");
    const buf = buffers.get(k) || [];
    buf.unshift(ev);
    if (buf.length > BUFFER_CAP) buf.length = BUFFER_CAP;
    buffers.set(k, buf);
    return ev;
}

export function listIntentEvents(
    tenantId: string,
    workspaceId: string | null | undefined,
    limit = 50,
): DeveloperIntentEvent[] {
    const buf = buffers.get(keyOf(tenantId, workspaceId || "_")) || [];
    return buf.slice(0, limit);
}

/** Test helper */
export function _resetIntentEventsForTests(): void {
    buffers.clear();
}
