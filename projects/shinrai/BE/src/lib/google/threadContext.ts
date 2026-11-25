/**
 * threadContext.ts — Related Context for one thread (A5).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * This is where the connectors finally pay off visibly: opening an email shows
 * the calendar event it belongs to, the PR it is about, who is involved, and the
 * measured history with that person.
 *
 * DETERMINISTIC MATCHING, NO MODEL, NO EXTRA API CALLS.
 * Everything is joined out of already-synced stores:
 *   • events   ← calendar_events, matched by ATTENDEE OVERLAP with the thread's
 *                participants, or by a distinctive shared subject token.
 *   • items    ← the Action store (GitHub work already extracted), matched by
 *                token overlap. Deliberately NOT a live GitHub query: opening an
 *                email must not spend an API call per render.
 *   • people   ← the thread's own messages.
 *   • history  ← counted and measured per counterpart.
 *
 * EVERY MATCH SAYS WHY. `matched_by` names the rule that fired, so a surprising
 * "related" item can be judged rather than trusted. A relationship stat with no
 * evidence returns null instead of 0 — an invented "0h reply time" would read as
 * a compliment the data never earned.
 */
import { openNs } from "../nsDb.ts";
import type { Product } from "../product.ts";
import type { CalendarEventRow, InboxMessageRow } from "../../types/shinraiDb.d.ts";
import { bareAddress, sameAddress } from "./triage.ts";
import { medianReplyHours, subjectTokens } from "./inboxHealth.ts";
import { mailboxAddress } from "./mailbox.ts";
import { recipientsOf } from "./mailSignals.ts";

/** How far either side of now a calendar event can be and still be "related". */
const EVENT_WINDOW_MS = 14 * 86_400_000;
/** Thread scan depth for relationship counting. */
const HISTORY_SCAN = 200;

export interface ContextPerson {
    address: string;
    /** Display name from the header when present ("Rahul K <r@x>" → "Rahul K"). */
    name: string;
    messages: number;
    is_me: boolean;
}

export interface RelatedEvent {
    event_id: string;
    title: string;
    starts_at: string;
    ends_at: string;
    location: string;
    /** Which deterministic rule matched this event. */
    matched_by: "attendee" | "subject";
    /** The attendees (or the token) that caused the match — the evidence. */
    matched_on: string[];
}

export interface RelatedItem {
    connector: string;
    kind: string;
    id: string;
    title: string;
    url?: string;
    matched_by: "subject";
    matched_on: string[];
}

export interface Relationship {
    counterpart: string;
    name: string;
    /** Threads this person appears in. */
    emails: number;
    /** Calendar events they are an attendee of, in the window. */
    meetings: number;
    /** Median hours for ME to reply to THIS person. null = not enough data. */
    median_reply_hours: number | null;
    /** ISO of their most recent message to me, or null. */
    last_contact: string | null;
}

export interface ThreadContext {
    thread_id: string;
    people: ContextPerson[];
    related_events: RelatedEvent[];
    related_items: RelatedItem[];
    relationship: Relationship | null;
    grounded_on: { source: "synced_stores"; threads_scanned: number; events_scanned: number };
}

function displayName(raw: string): string {
    const m = raw.match(/^\s*"?([^"<]+?)"?\s*</);
    const name = (m ? m[1] : "").trim();
    if (name) return name;
    const local = bareAddress(raw).split("@")[0] ?? "";
    return local ? local.charAt(0).toUpperCase() + local.slice(1) : bareAddress(raw);
}

function parseJson<T>(raw: string | null | undefined, fallback: T): T {
    try {
        const v = JSON.parse(raw || "");
        return (v ?? fallback) as T;
    } catch {
        return fallback;
    }
}

function eventAttendees(e: CalendarEventRow): string[] {
    const meta = parseJson<{ attendees?: unknown }>(e.meta, {});
    return Array.isArray(meta.attendees)
        ? meta.attendees.filter((a): a is string => typeof a === "string").map(bareAddress)
        : [];
}

/**
 * Tokens distinctive enough to justify a cross-source match. A shared "meeting"
 * proves nothing; a shared "shinrai" or "hackathon" is a real signal. Requiring
 * length ≥ 5 keeps the join conservative — a wrong "related" item is worse than
 * a missing one, because it teaches the user to distrust the panel.
 */
function distinctiveTokens(subject: string): Set<string> {
    return new Set(subjectTokens(subject).filter((t) => t.length >= 5));
}

export function buildThreadContext(
    tenantId: string,
    product: Product,
    threadId: string,
    opts: { nowIso?: string } = {},
): ThreadContext | null {
    const h = openNs(tenantId, product);
    const thread = h.getInboxThread(threadId);
    if (thread === null) return null;

    const nowIso = opts.nowIso ?? new Date().toISOString();
    const now = Date.parse(nowIso);
    const myAddress = mailboxAddress(h);
    const messages = h.listThreadMessages(threadId);

    /* ── people in the thread ───────────────────────────────────────────── */
    const peopleMap = new Map<string, ContextPerson>();
    for (const m of messages) {
        const addr = bareAddress(m.from_addr);
        if (!addr) continue;
        const existing = peopleMap.get(addr);
        if (existing) existing.messages += 1;
        else
            peopleMap.set(addr, {
                address: addr,
                name: displayName(m.from_addr),
                messages: 1,
                is_me: myAddress !== "" && sameAddress(addr, myAddress),
            });
    }
    // Recipients count as participants even when they never wrote.
    for (const m of messages) {
        for (const to of recipientsOf(m.to_addrs)) {
            const addr = bareAddress(to);
            if (!addr || peopleMap.has(addr)) continue;
            peopleMap.set(addr, {
                address: addr,
                name: displayName(to),
                messages: 0,
                is_me: myAddress !== "" && sameAddress(addr, myAddress),
            });
        }
    }
    const people = [...peopleMap.values()].sort((a, b) => b.messages - a.messages);
    const participantSet = new Set(people.filter((p) => !p.is_me).map((p) => p.address));

    /* ── related calendar events ────────────────────────────────────────── */
    const tokens = distinctiveTokens(thread.subject);
    const events = Number.isFinite(now)
        ? h.listCalendarEvents(
              new Date(now - EVENT_WINDOW_MS).toISOString(),
              new Date(now + EVENT_WINDOW_MS).toISOString(),
          )
        : [];

    const relatedEvents: RelatedEvent[] = [];
    for (const e of events) {
        const attendees = eventAttendees(e);
        const shared = attendees.filter((a) => participantSet.has(a));
        if (shared.length > 0) {
            relatedEvents.push({
                event_id: e.event_id,
                title: e.title,
                starts_at: e.starts_at,
                ends_at: e.ends_at,
                location: e.location,
                matched_by: "attendee",
                matched_on: shared,
            });
            continue;
        }
        const titleTokens = distinctiveTokens(e.title);
        const overlap = [...tokens].filter((t) => titleTokens.has(t));
        if (overlap.length > 0) {
            relatedEvents.push({
                event_id: e.event_id,
                title: e.title,
                starts_at: e.starts_at,
                ends_at: e.ends_at,
                location: e.location,
                matched_by: "subject",
                matched_on: overlap,
            });
        }
    }
    relatedEvents.sort((a, b) => (a.starts_at < b.starts_at ? -1 : 1));

    /* ── related items (GitHub etc.) from the ACTION store ──────────────── */
    // Reusing already-extracted Actions instead of querying GitHub keeps opening
    // an email free: no API call, no rate limit, no credential in this path.
    const relatedItems: RelatedItem[] = [];
    if (tokens.size > 0) {
        for (const row of h.listActions(300)) {
            if (row.source_connector === "gmail") continue; // same-source, not "related"
            const itemTokens = distinctiveTokens(row.title);
            const overlap = [...tokens].filter((t) => itemTokens.has(t));
            if (overlap.length === 0) continue;
            const ref = parseJson<{ kind?: string; id?: string; url?: string }>(
                row.source_reference,
                {},
            );
            relatedItems.push({
                connector: row.source_connector,
                kind: ref.kind ?? "item",
                id: ref.id ?? row.id,
                title: row.title,
                ...(ref.url ? { url: ref.url } : {}),
                matched_by: "subject",
                matched_on: overlap,
            });
        }
    }

    /* ── relationship history with the main counterpart ─────────────────── */
    // Prefer someone who actually wrote; otherwise fall back to a RECIPIENT.
    // The fallback is the case that matters most: a thread where I wrote last and
    // am waiting on them. Requiring `messages > 0` would blank the history panel
    // on exactly the threads where knowing the relationship is most useful.
    const counterpart =
        people.find((p) => !p.is_me && p.messages > 0) ??
        people.find((p) => !p.is_me) ??
        null;
    let relationship: Relationship | null = null;
    let threadsScanned = 0;

    if (counterpart) {
        const allThreads = h.listInboxThreads(HISTORY_SCAN);
        threadsScanned = allThreads.length;
        const theirThreads: { messages: InboxMessageRow[] }[] = [];
        let emails = 0;
        let lastContact: string | null = null;

        for (const t of allThreads) {
            const participants = parseJson<string[]>(t.participants, []).map(bareAddress);
            const msgs = h.listThreadMessages(t.thread_id);
            // Involvement must include RECIPIENTS, not just senders. Otherwise a
            // person I only ever write TO scores 0 emails — including on the very
            // thread being viewed, which is a visible contradiction.
            const involved =
                participants.includes(counterpart.address) ||
                msgs.some(
                    (m) =>
                        sameAddress(m.from_addr, counterpart.address) ||
                        recipientsOf(m.to_addrs).some((a) =>
                            sameAddress(a, counterpart.address),
                        ) ||
                        recipientsOf(m.cc_addrs).some((a) =>
                            sameAddress(a, counterpart.address),
                        ),
                );
            if (!involved) continue;
            emails += 1;
            theirThreads.push({ messages: msgs });
            for (const m of msgs) {
                if (!sameAddress(m.from_addr, counterpart.address)) continue;
                if (lastContact === null || m.sent_at > lastContact) lastContact = m.sent_at;
            }
        }

        const meetings = events.filter((e) => eventAttendees(e).includes(counterpart.address)).length;

        relationship = {
            counterpart: counterpart.address,
            name: counterpart.name,
            emails,
            meetings,
            // Latency measured against THIS person only — a per-relationship fact,
            // not the mailbox-wide average dressed up as one.
            median_reply_hours: medianReplyHours(theirThreads, myAddress),
            last_contact: lastContact,
        };
    }

    return {
        thread_id: threadId,
        people,
        related_events: relatedEvents.slice(0, 6),
        related_items: relatedItems.slice(0, 6),
        relationship,
        grounded_on: {
            source: "synced_stores",
            threads_scanned: threadsScanned,
            events_scanned: events.length,
        },
    };
}
