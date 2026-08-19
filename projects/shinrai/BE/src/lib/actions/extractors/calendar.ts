/**
 * actions/extractors/calendar.ts — Google Calendar → ActionCandidate (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Reads the SYNCED calendar store — no Calendar API call.
 *
 * Calendar work is almost entirely STRUCTURAL: an event on your calendar with a
 * start time is something you must attend, and that is a fact from the source,
 * not an inference. So these candidates carry `structural` and never spend a
 * model call. The event description is still offered as text so a stated
 * deadline or explicit ask inside it ("please review the deck before we meet")
 * can enrich the Action — enrichment only, never fabrication.
 */
import { openNs } from "../../nsDb.ts";
import type { Product } from "../../product.ts";
import type { ActionCandidate, ActionExtractor, ExtractContext } from "../types.ts";

/** How far ahead an event is still "work you must prepare for". */
const HORIZON_MS = 7 * 86_400_000;
const DESCRIPTION_CAP = 2000;

function parseMeta(raw: string): Record<string, unknown> {
    try {
        const v = JSON.parse(raw || "{}");
        return typeof v === "object" && v !== null ? (v as Record<string, unknown>) : {};
    } catch {
        return {};
    }
}

export const calendarActionExtractor: ActionExtractor = {
    connector: "google_calendar",

    async collect(ctx: ExtractContext): Promise<ActionCandidate[]> {
        const h = openNs(ctx.tenant, ctx.product as Product);
        const account = h.getGoogleAccount();
        if (!account) return [];
        const owner = account.email;

        const now = new Date(ctx.nowIso);
        if (Number.isNaN(now.getTime())) return [];
        const events = h.listCalendarEvents(
            now.toISOString(),
            new Date(now.getTime() + HORIZON_MS).toISOString(),
        );

        const cap = Math.min(ctx.limit ?? 40, 100);
        const out: ActionCandidate[] = [];

        for (const e of events.slice(0, cap)) {
            const meta = parseMeta(e.meta);
            const description =
                typeof meta.description === "string" ? meta.description.slice(0, DESCRIPTION_CAP) : "";

            out.push({
                connector: "google_calendar",
                source: "Google Calendar",
                source_reference: { kind: "calendar_event", id: e.event_id },
                title: e.title || "(untitled event)",
                text: description,
                at: e.starts_at,
                owner,
                evidence: [
                    {
                        kind: "event",
                        ref: e.event_id,
                        // The event's own facts are the proof — no prose needed.
                        quote: `${e.title || "(untitled event)"} — ${e.starts_at}${e.location ? ` @ ${e.location}` : ""}`,
                    },
                ],
                structural: {
                    action_type: "attend",
                    reasoning: "this event is on your calendar within the next week",
                    // The event start IS the deadline — a real field from the
                    // source system, never a parsed guess.
                    deadline: e.starts_at,
                },
            });
        }
        return out;
    },
};
