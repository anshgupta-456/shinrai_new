/**
 * connectors/gmail.ts — Gmail as a Connector (A2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A thin ADAPTER over what already exists — it adds no Gmail logic of its own:
 *   - auth/token   → lib/google/client.ts (encrypted refresh at rest)
 *   - listing      → lib/google/gmail.ts (metadata-only quota doctrine)
 *   - bucketing    → lib/google/triage.ts `triageBucket` (E1, deterministic)
 * so "needs reply / waiting on" means the SAME thing in the Email page and in
 * the Briefing. No second classifier, no model call.
 */
import { getGoogleAccessToken } from "../google/client.ts";
import { listThreads } from "../google/gmail.ts";
import { triageBucket } from "../google/triage.ts";
import { openCredentialStore } from "../localFirst/index.ts";
import {
    disconnectedStatus,
    type Connector,
    type ConnectorContext,
    type ConnectorStatus,
    type NormalizedSignal,
} from "./types.ts";

const ID = "gmail" as const;
const NAME = "Gmail";
const CAPS = ["read_email", "triage", "briefing"] as const;

export const gmailConnector: Connector = {
    id: ID,
    name: NAME,
    capabilities: [...CAPS],

    async status(ctx: ConnectorContext): Promise<ConnectorStatus> {
        const account = openCredentialStore(ctx.tenant, ctx.product).getGoogleAccount();
        if (!account) return disconnectedStatus(ID, NAME, [...CAPS]);
        return {
            id: ID,
            name: NAME,
            connected: true,
            // Label only — the refresh token stays encrypted and never surfaces.
            account: account.email,
            permissions: account.scopes.split(" ").filter(Boolean),
            capabilities: [...CAPS],
            sync: { state: "idle", last_sync: account.connected_at },
        };
    },

    async signals(ctx: ConnectorContext): Promise<NormalizedSignal[]> {
        const h = openCredentialStore(ctx.tenant, ctx.product);
        const account = h.getGoogleAccount();
        if (!account) return [];
        const tok = await getGoogleAccessToken(ctx.tenant, ctx.product);
        const threads = await listThreads(tok.accessToken, Math.min(ctx.limit ?? 25, 25), "inbox");

        const out: NormalizedSignal[] = [];
        for (const t of threads) {
            // SAME bucket rule as the Email page (E1) — one source of truth.
            const bucket = triageBucket({
                from: t.from,
                unread: t.unread,
                myAddress: account.email,
            });
            // Only the two actionable buckets are briefing-worthy; `fyi` is noise.
            if (bucket !== "needs_reply" && bucket !== "waiting_on") continue;
            out.push({
                source: ID,
                kind: bucket === "needs_reply" ? "email_needs_reply" : "email_waiting_on",
                id: t.thread_id,
                title: t.subject || "(no subject)",
                detail: t.from,
                at: t.date,
            });
        }
        return out;
    },
};
