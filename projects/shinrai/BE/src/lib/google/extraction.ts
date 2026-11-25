/**
 * extraction.ts — email→calendar extraction as SUGGESTION (P9·4 task 7).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The plan's explicit REFUSE: extraction NEVER auto-applies. When triage spots
 * an event candidate in a new email, this module mints ONE calendar_create_event
 * draft from that candidate — so the ONLY write path remains the moat: pending
 * approval → the human decides → the executor lands it. A draft is never re-signed.
 *
 * Deterministic, on purpose. This runs from the sync poller with nobody present,
 * on mail anyone can send. It used to start a full-toolset agent turn whose
 * message carried the sender, the subject and the candidate in the USER's voice,
 * outside the untrusted fence: whoever wrote the email steered a model holding
 * every tool. Now no model reads the mail here. The draft is built from the
 * fields validCandidate() already judged, with NO attendees (approving it
 * invites nobody) and notes naming the source thread; Core signs it the way the
 * grade-correction remint does (actionIntent.ts). Off unless
 * SHINRAI_EXTRACTION_ENABLED=1 (triage.ts).
 */
import { createHash, randomBytes } from "node:crypto";
import { openNs } from "../nsDb.ts";
import { mintActionIntent, type SignedDraft } from "../actionIntent.ts";
import { isLocalFirst, openLocalChatStore } from "../localFirst/index.ts";
import type { Product } from "../product.ts";

/** The same lifetime as a draft the agent mints (agents/shinrai/tools/_mint.py). */
const EXPIRY_MINUTES = 15;
const PROVENANCE_CHAT_ID = "dock-calendar";

export interface EventCandidate {
    title: string;
    starts_at: string;
    ends_at: string;
    location?: string;
}

/** Strict candidate validation — the model proposes, deterministic code judges. */
export function validCandidate(v: unknown, now = new Date()): EventCandidate | null {
    if (typeof v !== "object" || v === null) return null;
    const o = v as Record<string, unknown>;
    if (typeof o.title !== "string" || o.title.trim().length === 0) return null;
    if (typeof o.starts_at !== "string" || typeof o.ends_at !== "string") return null;
    const starts = Date.parse(o.starts_at);
    const ends = Date.parse(o.ends_at);
    if (Number.isNaN(starts) || Number.isNaN(ends)) return null;
    const durationMs = ends - starts;
    if (durationMs <= 0 || durationMs > 8 * 3600_000) return null;
    // plausible window: not deep past, not beyond ~a year out
    if (starts < now.getTime() - 86400_000 || starts > now.getTime() + 370 * 86400_000) return null;
    return {
        title: o.title.trim().slice(0, 200),
        starts_at: o.starts_at,
        ends_at: o.ends_at,
        ...(typeof o.location === "string" && o.location ? { location: o.location.slice(0, 200) } : {}),
    };
}

/** Stable work id for one suggestion (it named the Hermes session of the agent turn this module no longer starts). */
export function calendarSuggestionWorkId(
    email: { subject: string; from_addr: string },
    candidate: EventCandidate,
    sourceId?: string,
): string {
    const explicit = sourceId?.trim();
    if (explicit) return explicit.slice(0, 80);
    return createHash("sha256")
        .update(`${email.from_addr}\0${email.subject}\0${candidate.starts_at}\0${candidate.ends_at}`)
        .digest("hex")
        .slice(0, 24);
}

/** Where a suggestion came from. `sender` is the bare address (triage.ts bareAddress); all three are the mail's own words. */
export interface SuggestionSource {
    thread_id: string;
    subject: string;
    sender: string;
}

// A sender shown in fixed text must be an address and nothing more: whoever wrote the email chose it.
const PLAIN_ADDRESS = /^[^\s@<>"'`()[\]]+@[^\s@<>"'`()[\]]+$/;

function shownSender(sender: string): string | null {
    const s = sender.trim();
    return s.length <= 200 && PLAIN_ADDRESS.test(s) ? s : null;
}

/** validCandidate() has already checked that both times parse. */
function isoInstant(s: string): string {
    return new Date(Date.parse(s)).toISOString();
}

/**
 * The calendar_create_event fields: the same set the agent tool writes (agents/shinrai/tools/calendar_create_event.py),
 * keys in sorted order as its json.dumps(sort_keys=True) writes them. Title, times and place come from the validated
 * candidate and nothing else; nobody is invited, no video room is attached, and the notes say where it came from. Pure.
 */
export function calendarSuggestionFields(source: SuggestionSource, candidate: EventCandidate): Record<string, string> {
    const from = shownSender(source.sender);
    const thread = source.thread_id.replace(/\s+/g, " ").slice(0, 200);
    const subject = source.subject.replace(/\s+/g, " ").trim().slice(0, 200);
    return {
        attach_meet: "false",
        attendees: "",
        ends_at: isoInstant(candidate.ends_at),
        location: candidate.location ?? "",
        notes:
            `Suggested by SHINRAI from an email from ${from ?? "an unknown sender"} (thread ${thread}` +
            `${subject ? `, subject "${subject}"` : ""}). Check it against the email before approving.\n` +
            `SHINRAI が ${from ?? "不明な送信者"} からのメール（スレッド ${thread}${subject ? `、件名「${subject}」` : ""}）` +
            `から提案した予定です。承認する前にメールとご確認ください。`,
        starts_at: isoInstant(candidate.starts_at),
        title: candidate.title,
    };
}

/** The note left in the calendar chat: fixed text in both languages, in the assistant's voice — never in the user's. */
export function calendarSuggestionNote(sender: string): string {
    const from = shownSender(sender);
    return (
        `✦ ${from ? `An email from ${from}` : "An email"} proposed an event. A draft is waiting in Approvals; ` +
        `nothing is added to your calendar until you approve it.\n` +
        `✦ ${from ? `${from} からのメール` : "メール"}に予定の提案がありました。承認待ちの下書きがあります。` +
        `承認するまでカレンダーには追加されません。`
    );
}

/**
 * Mint the suggestion as a pending calendar_create_event draft and leave a note in the dock-calendar chat (provenance,
 * never silent). Null, with nothing stored, when Core cannot sign (no moat secret, or the desktop owns the signer and
 * none is registered). The draft lands only through POST /agent/approve, like any other.
 *
 * Corporate only: it is the one product whose agent may draft a calendar event at all (agents/runtime/mk-home.sh gives
 * only the Corporate home the shinrai_calendar toolset), and this must not hand the others a write their agent lacks.
 */
export function mintCalendarSuggestion(
    tenantId: string,
    product: Product,
    source: SuggestionSource,
    candidate: EventCandidate,
): SignedDraft | null {
    if (product !== "corporate") return null;
    const fields = calendarSuggestionFields(source, candidate);
    const from = shownSender(source.sender);
    let signed: SignedDraft | null;
    try {
        signed = mintActionIntent(
            {
                __shinrai_action_intent__: true,
                draft_id: "draft_" + randomBytes(16).toString("hex"),
                action_kind: "calendar_create_event",
                tenant_id: tenantId,
                product,
                nonce: randomBytes(16).toString("hex"),
                expires_at: new Date(Date.now() + EXPIRY_MINUTES * 60_000).toISOString(),
                // The agent tool's title and summary, plus where the event came from.
                title: `New event: ${fields.title}`,
                summary:
                    `${fields.title} — ${fields.starts_at} → ${fields.ends_at}` +
                    ` · suggested from an email${from ? ` from ${from}` : ""} / メールからの提案`,
                body: JSON.stringify(fields),
            },
            tenantId,
            product,
        );
    } catch (err) {
        // A moat secret that is set but too short throws: the email is still triaged, only the suggestion is lost.
        // eslint-disable-next-line no-console
        console.warn("[extraction] calendar suggestion could not be signed:", err);
        return null;
    }
    if (signed === null) return null;
    const draftStore = isLocalFirst() ? openLocalChatStore(tenantId, product) : openNs(tenantId, product);
    draftStore.insertDraft({
        draft_id: signed.draft_id,
        action_kind: signed.action_kind,
        token: signed.token,
        title: signed.title,
        summary: signed.summary,
        expires_at: signed.expires_at,
    });
    try {
        const h = openNs(tenantId, product);
        h.upsertChat({ chat_id: PROVENANCE_CHAT_ID, title: "✦ calendar" });
        h.appendTurn(PROVENANCE_CHAT_ID, {
            role: "assistant",
            content: calendarSuggestionNote(source.sender),
            persona: "calendar",
        });
    } catch {
        /* the note is provenance only; the draft is already stored */
    }
    return signed;
}
