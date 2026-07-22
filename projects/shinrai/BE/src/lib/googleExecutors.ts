/**
 * googleExecutors.ts — real Gmail/Calendar executors (post-moat landing).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type { VerifiedApprovalPayload } from "./actionExecutors.ts";
import type { Product } from "./product.ts";
import { assertOutboundAllowed } from "./google/config.ts";
import { getGoogleAccessToken, GoogleNotConnectedError } from "./google/client.ts";
import * as gmail from "./google/gmail.ts";
import * as calendar from "./google/calendar.ts";
import { syncCalendarOnce } from "./google/sync.ts";

export function parseBody(payload: VerifiedApprovalPayload): Record<string, string> {
    const raw = payload.body;
    if (typeof raw !== "string" || raw.length === 0) {
        throw new Error("executor payload missing body");
    }
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(parsed)) {
        if (v !== undefined && v !== null) out[k] = String(v);
    }
    return out;
}

export function ctx(payload: VerifiedApprovalPayload): {
    tenantId: string;
    product: Product;
    nonce: string;
} {
    const tenantId = payload.tenant_id;
    const product = payload.product;
    const nonce = payload.nonce;
    if (typeof tenantId !== "string" || typeof product !== "string") {
        throw new Error("executor payload missing tenant/product");
    }
    if (product !== "corporate" && product !== "education" && product !== "factory") {
        throw new Error("invalid product in payload");
    }
    return {
        tenantId,
        product,
        nonce: typeof nonce === "string" ? nonce : "",
    };
}

async function withGoogle(
    payload: VerifiedApprovalPayload,
    fn: (accessToken: string, body: Record<string, string>, nonce: string) => Promise<void>,
): Promise<void> {
    const { tenantId, product, nonce } = ctx(payload);
    assertOutboundAllowed(tenantId, product);
    const body = parseBody(payload);
    let accessToken: string;
    try {
        ({ accessToken } = await getGoogleAccessToken(tenantId, product));
    } catch (err) {
        if (err instanceof GoogleNotConnectedError) {
            throw new Error("Google account not connected — connect in Settings");
        }
        throw err;
    }
    await fn(accessToken, body, nonce);
}

export async function executeEmailSendNew(payload: VerifiedApprovalPayload): Promise<void> {
    await withGoogle(payload, async (accessToken, body, nonce) => {
        await gmail.sendNew(accessToken, {
            to: body.to ?? "",
            cc: body.cc,
            subject: body.subject ?? "",
            body_text: body.body_text ?? "",
            nonce,
        });
    });
}

export async function executeEmailSendReply(payload: VerifiedApprovalPayload): Promise<void> {
    await withGoogle(payload, async (accessToken, body, nonce) => {
        await gmail.sendReply(accessToken, {
            thread_id: body.thread_id ?? "",
            to: body.to ?? "",
            cc: body.cc,
            subject: body.subject ?? "",
            body_text: body.body_text ?? "",
            nonce,
        });
    });
}

export async function executeCalendarCreate(payload: VerifiedApprovalPayload): Promise<void> {
    const { tenantId, product } = ctx(payload);
    await withGoogle(payload, async (accessToken, body, nonce) => {
        await calendar.createEvent(accessToken, {
            title: body.title ?? "",
            starts_at: body.starts_at ?? "",
            ends_at: body.ends_at ?? "",
            location: body.location,
            attendees: body.attendees,
            notes: body.notes,
            nonce,
        });
    });
    try {
        await syncCalendarOnce(tenantId, product);
    } catch {
        /* fail-soft — background sync will catch up */
    }
}

export async function executeCalendarUpdate(payload: VerifiedApprovalPayload): Promise<void> {
    const { tenantId, product } = ctx(payload);
    await withGoogle(payload, async (accessToken, body, nonce) => {
        await calendar.updateEvent(accessToken, {
            event_id: body.event_id ?? "",
            title: body.title,
            starts_at: body.starts_at,
            ends_at: body.ends_at,
            location: body.location,
            notes: body.notes,
            nonce,
        });
    });
    try {
        await syncCalendarOnce(tenantId, product);
    } catch {
        /* fail-soft */
    }
}
