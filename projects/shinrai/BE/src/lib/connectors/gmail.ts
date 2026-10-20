/**
 * connectors/gmail.ts — Gmail as a Connector (A2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A thin ADAPTER over what already exists — it adds no Gmail logic of its own:
 *   - the synced inbox + its classification → lib/google/smartCache.ts (the SAME classification the Email page, its header
 *     counts and the inbox briefing use, cached: milliseconds)
 *   - only while nothing has synced yet: live Gmail (lib/google/gmail.ts) and `triageBucket`, the old crude rule
 * so "needs reply / waiting on" means the SAME thing in the Email page and in the Briefing. No second classifier, no model call.
 *
 * It used to ALWAYS call live Gmail for 25 threads, one metadata fetch each (~10 s on the Home page's briefing card) and bucket
 * them by "unread = needs reply", so the card disagreed with the inbox and was the slowest thing on the dashboard.
 */
import { getGoogleAccessToken } from "../google/client.ts";
import { listThreads } from "../google/gmail.ts";
import { mailboxAddress } from "../google/mailbox.ts";
import { classifyInbox } from "../google/smartCache.ts";
import { triageBucket } from "../google/triage.ts";
import { openCredentialStore, openMirrorStore } from "../localFirst/index.ts";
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

        // The synced inbox, classified once and cached — the same answer the Email page gives. Newest first.
        const mirror = openMirrorStore(ctx.tenant, ctx.product);
        if (mirror.listInboxThreads(1).length > 0) {
            const threads = mirror.listInboxThreads(5000);
            const view = classifyInbox(mirror, {
                ns: `${ctx.tenant}:${ctx.product}`,
                threads,
                myAddress: mailboxAddress(h) || account.email,
                nowIso: new Date().toISOString(),
            });
            // `ctx.limit` bounds EXTERNAL reads (quota); this reads the local store, which costs nothing. Capping the count by it made
            // the briefing card say "22 need a reply" while the inbox said 25 (the 25-signal cap, shared with the waiting-on ones).
            const wanted = 500;
            const stored: NormalizedSignal[] = [];
            for (const t of threads) {
                if (stored.length >= wanted) break;
                const smart = view.byThread.get(t.thread_id);
                const needsReply = smart?.buckets.includes("needs_reply") ?? false;
                const waitingOn = smart?.buckets.includes("waiting_on") ?? false;
                if (!needsReply && !waitingOn) continue;
                let first = "";
                try {
                    const p = JSON.parse(t.participants || "[]");
                    first = Array.isArray(p) && typeof p[0] === "string" ? p[0] : "";
                } catch {
                    /* no participant: the detail is empty */
                }
                stored.push({
                    source: ID,
                    kind: needsReply ? "email_needs_reply" : "email_waiting_on",
                    id: t.thread_id,
                    title: t.subject || "(no subject)",
                    detail: first,
                    at: t.last_message_at,
                });
            }
            return stored;
        }

        // Nothing synced yet (a mailbox connected a moment ago): ask Gmail directly, as before.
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
