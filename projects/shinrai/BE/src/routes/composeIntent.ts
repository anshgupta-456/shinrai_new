/**
 * routes/composeIntent.ts — the compose form's own mint (new · forward · reply).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * POST /agent/inbox/compose-intent {mode, thread_id?, to, cc?, subject, body}
 *
 * The compose form used to hand its fields to the email dock agent as the USER's own message ("Mint
 * email_send_new_draft exactly as written … Body (verbatim): …"). A forward seeds that body with the inbound mail's
 * text, so whatever an outsider hid in a text/plain part reached an agent with read tools as an instruction from the
 * user. The form's fields are not a request to a model: Core validates them and mints the draft itself, exactly as
 * typed. No model reads them on the way.
 *
 * Nothing is sent here. The draft is persisted pending, exactly like an agent-minted one, and lands only through
 * POST /agent/approve (one-shot CAS → byte-intact verify → executor) after the human seals it. The body carries
 * the fields the agent's mint tools write (agents/shinrai/tools/email_send_*_draft.py), and a reply also carries the
 * In-Reply-To / References the SMTP executor sends (lib/emailExecutors.ts), read here from the thread the inbox holds
 * (a reply that carries none, as the agent's tool mints it, has them read at send time instead). The Gmail executor
 * threads by the thread id and does not read them.
 *
 *   - requireAuth (tenant = verified principal) + the product header (default-DENY), like every ns route.
 *   - Corporate and FACTORY only: they are the homes whose agents carry the inbox toolset; Education has no mail
 *     surface (404-as-separation, the same answer as an id outside the ns).
 *   - Header-bound fields (to/cc/subject/thread_id) refuse any control character, CR/LF first: a line break would let
 *     a draft smuggle a header the human never saw. Addresses must have the shape the form's type="email" accepts.
 */
import { randomBytes } from "node:crypto";
import { Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { openNs } from "../lib/nsDb.ts";
import { isLocalFirst, LocalFirstConfigError, openLocalChatStore, openMirrorStore } from "../lib/localFirst/index.ts";
import { mintActionIntent, type SignedDraft } from "../lib/actionIntent.ts";
import { verifiedDraftBody } from "../lib/moat.ts";
import type { Product } from "../lib/product.ts";

/** Same window the agent's mint tools give a draft (agents/shinrai/tools/_mint.py EXPIRY_MINUTES). */
const EXPIRY_MINUTES = 15;
/** actionIntent.ts refuses a signed token over this (DRAFT_TOKEN_MAX_BYTES); said up front instead of a bare failure. */
const TOKEN_MAX_BYTES = 8192;
const MAX_RECIPIENTS = 20;
const ADDRESS_LIST_MAX = 2000;
const SUBJECT_MAX = 500;
const THREAD_ID_MAX = 512;
const BODY_MAX = 100_000;
/** What the approvals list shows of a body field (approvals.ts DISPLAY_FIELD_MAX). */
const DISPLAY_FIELD_MAX = 20_000;

/** The address shape the browser's type="email" input accepts (WHATWG HTML "valid e-mail address"). */
const ADDRESS = /^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*$/;
/** Any control character but TAB — CR/LF above all — in a field that becomes a mail header. */
const HEADER_CONTROL = /[\u0000-\u0008\u000a-\u001f\u007f]/;
/**
 * A real RFC 5322 msg-id, "<" dot-atom-text "@" (dot-atom-text / no-fold-literal) ">": what a mail client threads
 * on. The IMAP store's own keys (imap-uid:…, imap-dup:… for a reused id) and Gmail's message ids are not one. A
 * Message-ID is the sender's to write, so nothing else (no space, no line break, no second <…>) reaches a header of
 * the user's reply.
 */
const MESSAGE_ID = /^<[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+@(?:[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+|\[[!-Z^-~]*\])>$/;
const MESSAGE_ID_MAX = 250;
/** References: the thread's chain, newest last; bounded, so long ids or a long thread cannot crowd out the body. */
const REFERENCES_MAX_IDS = 10;
const REFERENCES_MAX = 1000;

export type ComposeMode = "new" | "reply";

export interface ComposeIntent {
    mode: ComposeMode;
    thread_id?: string;
    to: string;
    cc: string;
    subject: string;
    body_text: string;
}

export type ComposeIntentError =
    | "invalid_mode"
    | "invalid_to"
    | "invalid_cc"
    | "invalid_subject"
    | "invalid_body"
    | "invalid_thread_id";

/** The threading headers of a reply, as the SMTP reply executor reads them from the signed body. */
export interface ReplyThreading {
    in_reply_to: string;
    references: string;
}

/**
 * Pure: a reply's threading from the thread's messages, oldest first (the order the store lists them in).
 * In-Reply-To is the newest message with a real Message-ID; References is the thread's chain of them, ending there,
 * keeping the newest that fit. null when no message has one (a Gmail thread, a thread the store does not hold): the
 * reply then carries none.
 */
export function replyThreading(messages: readonly { message_id: string }[]): ReplyThreading | null {
    const ids = messages
        .map((m) => m.message_id)
        .filter((id) => id.length <= MESSAGE_ID_MAX && MESSAGE_ID.test(id) && !HEADER_CONTROL.test(id));
    const inReplyTo = ids.at(-1);
    if (inReplyTo === undefined) return null;
    const chain: string[] = [];
    let length = -1;
    for (let i = ids.length - 1; i >= 0 && chain.length < REFERENCES_MAX_IDS; i--) {
        length += ids[i].length + 1;
        if (length > REFERENCES_MAX) break;
        chain.unshift(ids[i]);
    }
    return { in_reply_to: inReplyTo, references: chain.join(" ") };
}

/**
 * What a reply can carry, best first, when its threading is signed into a token with a size limit: all of it, then
 * References cut to the message replied to, then none. The reply reaches the recipient either way; only how it
 * threads degrades, so a body that fits without threading is never refused for the headers.
 */
export function threadingFallbacks(threading: ReplyThreading | null): (ReplyThreading | null)[] {
    if (threading === null) return [null];
    if (threading.references === threading.in_reply_to) return [threading, null];
    return [threading, { in_reply_to: threading.in_reply_to, references: threading.in_reply_to }, null];
}

/** A comma-separated recipient list, each one a bare address; "" when empty and allowed to be. null = refused. */
function addressList(raw: unknown, required: boolean): string | null {
    if (raw === undefined || raw === null) return required ? null : "";
    if (typeof raw !== "string" || raw.length > ADDRESS_LIST_MAX || HEADER_CONTROL.test(raw)) return null;
    const parts = raw
        .split(",")
        .map((p) => p.trim())
        .filter((p) => p.length > 0);
    if (parts.length === 0) return required ? null : "";
    if (parts.length > MAX_RECIPIENTS || !parts.every((p) => ADDRESS.test(p))) return null;
    return parts.join(", ");
}

/** Validate the form's fields. Never trims or rewrites the body: what the human typed is what gets approved. */
export function parseComposeIntent(raw: unknown): { ok: true; intent: ComposeIntent } | { ok: false; error: ComposeIntentError } {
    const b = raw && typeof raw === "object" && !Array.isArray(raw) ? (raw as Record<string, unknown>) : {};
    const mode = b.mode;
    if (mode !== "new" && mode !== "reply") return { ok: false, error: "invalid_mode" };
    const to = addressList(b.to, true);
    if (to === null) return { ok: false, error: "invalid_to" };
    const cc = addressList(b.cc, false);
    if (cc === null) return { ok: false, error: "invalid_cc" };
    const subject = b.subject;
    if (
        typeof subject !== "string" ||
        subject.trim().length === 0 ||
        subject.length > SUBJECT_MAX ||
        HEADER_CONTROL.test(subject)
    ) {
        return { ok: false, error: "invalid_subject" };
    }
    const body = b.body;
    if (typeof body !== "string" || body.trim().length === 0 || body.length > BODY_MAX) {
        return { ok: false, error: "invalid_body" };
    }
    if (mode === "reply") {
        const threadId = b.thread_id;
        if (
            typeof threadId !== "string" ||
            threadId.trim().length === 0 ||
            threadId.length > THREAD_ID_MAX ||
            HEADER_CONTROL.test(threadId)
        ) {
            return { ok: false, error: "invalid_thread_id" };
        }
        return { ok: true, intent: { mode, thread_id: threadId, to, cc, subject, body_text: body } };
    }
    return { ok: true, intent: { mode, to, cc, subject, body_text: body } };
}

/** The signed body: the agent mint tools' fields, keys sorted, cc always present ("" when none) as they write it; a
 *  reply adds its threading headers when the thread has them. */
function bodyFieldsOf(intent: ComposeIntent, threading: ReplyThreading | null): Record<string, string> {
    const fields: Record<string, string> = {
        to: intent.to,
        cc: intent.cc,
        subject: intent.subject,
        body_text: intent.body_text,
    };
    if (intent.mode === "reply" && intent.thread_id !== undefined) {
        fields.thread_id = intent.thread_id;
        if (threading !== null) {
            fields.in_reply_to = threading.in_reply_to;
            fields.references = threading.references;
        }
    }
    const ordered: Record<string, string> = {};
    for (const k of Object.keys(fields).sort()) ordered[k] = fields[k];
    return ordered;
}

/** The unsigned ActionIntent, titled and summarised the way the agent's tools title theirs. */
export function composeActionIntent(
    intent: ComposeIntent,
    tenant: string,
    product: Product,
    threading: ReplyThreading | null = null,
): Record<string, unknown> {
    const reply = intent.mode === "reply";
    return {
        __shinrai_action_intent__: true,
        draft_id: "draft_" + randomBytes(16).toString("hex"),
        action_kind: reply ? "email_send_reply_draft" : "email_send_new_draft",
        tenant_id: tenant,
        product,
        nonce: randomBytes(16).toString("hex"),
        expires_at: new Date(Date.now() + EXPIRY_MINUTES * 60_000).toISOString(),
        title: (reply ? `Reply: ${intent.subject}` : `New email: ${intent.subject}`).slice(0, 300),
        summary: (reply
            ? `Reply to ${intent.to} on thread ${intent.thread_id ?? ""}`
            : `New email to ${intent.to}`
        ).slice(0, 2000),
        body: JSON.stringify(bodyFieldsOf(intent, threading)),
    };
}

/**
 * A reply's threading, read from the inbox the thread lives in (the mirror the inbox routes read, local-first aware).
 * The store is this request's namespace, so a thread id from anywhere else finds nothing. Best effort: a store that
 * cannot be read costs the reply its threading (it still reaches the recipient), never the draft.
 */
function threadingOf(tenant: string, product: Product, threadId: string): ReplyThreading | null {
    try {
        return replyThreading(openMirrorStore(tenant, product).listThreadMessagesLite(threadId));
    } catch (err) {
        // eslint-disable-next-line no-console
        console.error("[compose-intent] thread read failed; the reply carries no threading headers:", err);
        return null;
    }
}

/** Roughly how long the signed token for this intent will be: base64url of the payload, a dot, a 43-char signature.
 *  Counts the intent marker too, so it errs a few bytes long. */
export function estimatedTokenBytes(raw: Record<string, unknown>): number {
    return Math.ceil((Buffer.byteLength(JSON.stringify(raw), "utf8") * 4) / 3) + 44;
}

export function composeIntentRouter(): Router {
    const router = Router();

    router.post("/inbox/compose-intent", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        if (product === "education") {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const tenant = tenantOf(res);

        const parsed = parseComposeIntent(req.body);
        if (!parsed.ok) {
            res.status(400).json({ error: parsed.error });
            return;
        }
        const intent = parsed.intent;
        // A reply threads on the messages the inbox holds for it (the SMTP executor sends In-Reply-To / References).
        // The headers are signed into the body and count against the token, so a long reply sheds them before its
        // body is called too long (threadingFallbacks).
        const threading = intent.thread_id !== undefined ? threadingOf(tenant, product, intent.thread_id) : null;
        let raw: Record<string, unknown> | null = null;
        for (const carried of threadingFallbacks(threading)) {
            const candidate = composeActionIntent(intent, tenant, product, carried);
            if (estimatedTokenBytes(candidate) <= TOKEN_MAX_BYTES) {
                raw = candidate;
                break;
            }
        }
        if (raw === null) {
            res.status(413).json({ error: "draft_too_large" });
            return;
        }

        let signed: SignedDraft | null;
        try {
            signed = mintActionIntent(raw, tenant, product);
        } catch {
            signed = null;
        }
        if (signed === null) {
            // No signer on this deployment (no moat secret / no desktop handler): nothing is pending, nothing is sent.
            res.status(503).json({ error: "moat_unavailable" });
            return;
        }

        try {
            const store = isLocalFirst() ? openLocalChatStore(tenant, product) : openNs(tenant, product);
            store.insertDraft({
                draft_id: signed.draft_id,
                action_kind: signed.action_kind,
                token: signed.token,
                title: signed.title,
                summary: signed.summary,
                expires_at: signed.expires_at,
            });
        } catch (err) {
            if (err instanceof LocalFirstConfigError) {
                res.status(503).json({ error: err.code, message: err.message });
                return;
            }
            // eslint-disable-next-line no-console
            console.error("[compose-intent] draft persist failed:", err);
            res.status(500).json({ error: "persist_failed" });
            return;
        }

        // The card shows the SIGNED body (what the seal approves), never the token. Display only: unreadable → no body.
        let body: Record<string, string> | null;
        try {
            body = verifiedDraftBody(signed.token, { maxFieldLen: DISPLAY_FIELD_MAX });
        } catch {
            body = null;
        }
        res.status(201).json({
            draft: {
                draft_id: signed.draft_id,
                action_kind: signed.action_kind,
                title: signed.title,
                summary: signed.summary,
                expires_at: signed.expires_at,
                ...(body !== null ? { body } : {}),
            },
        });
    });

    return router;
}
