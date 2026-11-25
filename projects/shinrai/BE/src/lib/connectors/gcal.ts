/**
 * connectors/gcal.ts — Google Calendar as a Connector (A2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Adapter over lib/google/calendar.ts + the shared Google token. It reports
 * only events the calendar actually returned, inside TODAY's window — no
 * "looks busy" inference, no derived advice.
 */
import { getGoogleAccessToken } from "../google/client.ts";
import { listEvents } from "../google/calendar.ts";
import { googleConnectorStatus, googleLoginOf } from "./googleLogin.ts";
import { openCredentialStore } from "../localFirst/index.ts";
import {
    disconnectedStatus,
    type Connector,
    type ConnectorContext,
    type ConnectorStatus,
    type NormalizedSignal,
} from "./types.ts";

const ID = "google_calendar" as const;
const NAME = "Google Calendar";
const CAPS = ["read_calendar", "briefing"] as const;

/** Local-day window [now → end of today]. Past meetings are not briefing-worthy. */
export function todayWindow(now: Date): { from: string; to: string } {
    const end = new Date(now);
    end.setHours(23, 59, 59, 999);
    return { from: now.toISOString(), to: end.toISOString() };
}

export const gcalConnector: Connector = {
    id: ID,
    name: NAME,
    capabilities: [...CAPS],

    async status(ctx: ConnectorContext): Promise<ConnectorStatus> {
        // Calendar rides the SAME Google grant as Gmail (one OAuth account row).
        const account = openCredentialStore(ctx.tenant, ctx.product).getGoogleAccount();
        if (!account) return disconnectedStatus(ID, NAME, [...CAPS]);
        // A stored row is not a working login: ask Google (cached), so an expired one says "reconnect", not "connected".
        return googleConnectorStatus({ id: ID, name: NAME, capabilities: [...CAPS] }, account, await googleLoginOf(ctx.tenant, ctx.product));
    },

    async signals(ctx: ConnectorContext): Promise<NormalizedSignal[]> {
        const account = openCredentialStore(ctx.tenant, ctx.product).getGoogleAccount();
        if (!account) return [];
        const tok = await getGoogleAccessToken(ctx.tenant, ctx.product);
        const { from, to } = todayWindow(new Date());
        const events = await listEvents(tok.accessToken, from, to);
        return events
            .filter((e) => e.status !== "cancelled")
            .slice(0, Math.min(ctx.limit ?? 20, 20))
            .map((e) => ({
                source: ID,
                kind: "meeting_today" as const,
                id: e.event_id,
                title: e.title || "(untitled event)",
                detail: e.location || (e.attendees.length ? `${e.attendees.length} attendees` : undefined),
                at: e.starts_at,
            }));
    },
};
