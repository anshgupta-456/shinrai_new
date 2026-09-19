/**
 * sync.ts — Gmail/Calendar → ns-gated read plane (P9·4 task 2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Replaces the per-request live proxy as the AGENT's data source: a jittered
 * poller pulls deltas into inbox_threads/inbox_messages/calendar_events, and
 * the read tools serve from the store. Quota doctrine (the 2026-06-11 429):
 * - steady state = history.list (2 units) + getProfile (1 unit) per cycle;
 * - thread bodies (format=full) fetched ONLY for changed threads, capped;
 * - bootstrap = metadata listing + bodies for the newest few threads only.
 * Fail-soft per namespace: one tenant's quota burn never stops another's sync.
 */
import { listAllGoogleAccountNamespaces, listAllImapAccountNamespaces } from "../nsDb.ts";
import { openCredentialStore, openMirrorStore } from "../localFirst/index.ts";
import type { Product } from "../product.ts";
import { agentParallelism, runBounded } from "../agentParallelism.ts";
import { getGoogleAccessToken, GoogleNotConnectedError } from "./client.ts";
import * as gmail from "./gmail.ts";
import * as gcal from "./calendar.ts";
import { triageInboxOnce } from "./triage.ts";
import { syncImapInboxOnce } from "../imap/imapClient.ts";
import { mergeDrawingLabel, scanThreadForDrawings } from "../drawingEmailHook.ts";
import type { ShinraiHandle } from "../../types/shinraiDb.d.ts";

/** Subset used by Gmail thread persist (Core Handle or local-first catalog). */
export type InboxWriteHandle = Pick<ShinraiHandle, "upsertInboxThread" | "upsertInboxMessage">;

const ACCOUNT_ID = "google-primary";
const CAL_ID = "google-primary";
const BOOTSTRAP_FULL_THREADS = 5;
const DELTA_FULL_THREADS = 10;

function log(msg: string): void {
    // eslint-disable-next-line no-console
    console.log(`[sync] ${msg}`);
}

function toJson(v: unknown): string {
    return JSON.stringify(v ?? []);
}

/** Persist a full Gmail thread (text + HTML bodies) into the ns store. */
export function upsertThreadDetail(
    h: InboxWriteHandle,
    detail: gmail.InboxThreadDetail,
    ctx?: { tenantId: string; product: Product },
): void {
    const msgs = detail.messages;
    const last = msgs.at(-1);
    const drawingHint = ctx?.product === "factory" ? scanThreadForDrawings(detail) : null;
    const labels =
        ctx?.product === "factory"
            ? mergeDrawingLabel(detail.label_ids, drawingHint !== null)
            : detail.label_ids;
    h.upsertInboxThread({
        thread_id: detail.thread_id,
        account_id: ACCOUNT_ID,
        subject: detail.subject || msgs[0]?.subject || "(no subject)",
        snippet: (last?.body_text ?? "").slice(0, 200),
        participants: toJson([...new Set(msgs.map((m) => m.from).filter(Boolean))]),
        labels: toJson(labels),
        unread: detail.unread ? 1 : 0,
        message_count: msgs.length,
        last_message_at: last?.date ?? new Date(0).toISOString(),
    });
    if (drawingHint) {
        log(
            `factory drawing intake: ${detail.thread_id} partner=${drawingHint.partner_folder} files=${drawingHint.attachments.length}`,
        );
    }
    for (const m of msgs) {
        h.upsertInboxMessage({
            message_id: m.message_id,
            thread_id: detail.thread_id,
            from_addr: m.from,
            to_addrs: toJson(m.to ? [m.to] : []),
            sent_at: m.date,
            snippet: m.body_text.slice(0, 200),
            body_text: m.body_text,
            body_html: m.body_html ?? "",
        });
    }
}

/** One inbox sync cycle for one namespace. Returns what happened (for logs/tests). */
export async function syncInboxOnce(
    tenantId: string,
    product: Product,
    opts?: { token?: string },
): Promise<{ mode: "bootstrap" | "delta"; threads_synced: number; history_id: string }> {
    const token = opts?.token ?? (await getGoogleAccessToken(tenantId, product)).accessToken;
    const h = openMirrorStore(tenantId, product);
    const account = h.getEmailAccount(ACCOUNT_ID);
    const state = (() => {
        try {
            return JSON.parse(account?.sync_state || "{}") as { history_id?: string };
        } catch {
            return {};
        }
    })();

    let mode: "bootstrap" | "delta" = "bootstrap";
    let threadIds: string[] = [];

    if (state.history_id) {
        try {
            const delta = await gmail.listHistory(token, state.history_id);
            mode = "delta";
            threadIds = delta.changed_thread_ids.slice(0, DELTA_FULL_THREADS);
        } catch (err) {
            if ((err as { code?: string }).code !== "HISTORY_EXPIRED") throw err;
            log(`${tenantId}/${product}: history cursor expired → full resync`);
        }
    }

    if (mode === "bootstrap") {
        const summaries = await gmail.listThreads(token, 25);
        for (const s of summaries) {
            // metadata-level upsert for every listed thread (cheap)
            h.upsertInboxThread({
                thread_id: s.thread_id,
                account_id: ACCOUNT_ID,
                subject: s.subject,
                snippet: s.snippet,
                participants: toJson(s.from ? [s.from] : []),
                labels: toJson(s.label_ids),
                unread: s.unread ? 1 : 0,
                last_message_at: s.date,
            });
        }
        threadIds = summaries.slice(0, BOOTSTRAP_FULL_THREADS).map((s) => s.thread_id);
    }

    for (const tid of threadIds) {
        upsertThreadDetail(h, await gmail.getThread(token, tid), { tenantId, product });
    }

    const profile = await gmail.getProfile(token);
    h.upsertEmailAccount({
        account_id: ACCOUNT_ID,
        address: openCredentialStore(tenantId, product).getGoogleAccount()?.email ?? "",
        provider: "google",
        sync_state: JSON.stringify({ history_id: profile.history_id, synced_at: new Date().toISOString() }),
    });
    return { mode, threads_synced: threadIds.length, history_id: profile.history_id };
}

/** One calendar sync cycle (windowed snapshot — Google is the source of truth). */
export async function syncCalendarOnce(
    tenantId: string,
    product: Product,
    opts?: { token?: string },
): Promise<number> {
    const token = opts?.token ?? (await getGoogleAccessToken(tenantId, product)).accessToken;
    const h = openMirrorStore(tenantId, product);
    h.upsertCalendarCal({ cal_id: CAL_ID, title: "Google primary", source: "google" });
    const now = Date.now();
    const from = new Date(now - 7 * 86400e3).toISOString();
    const to = new Date(now + 60 * 86400e3).toISOString();
    const events = await gcal.listEvents(token, from, to);
    for (const ev of events) {
        if (!ev.starts_at || !ev.ends_at) continue;
        h.upsertCalendarEvent({
            event_id: ev.event_id,
            cal_id: CAL_ID,
            uid: ev.event_id,
            title: ev.title,
            starts_at: ev.starts_at,
            ends_at: ev.ends_at,
            location: ev.location,
            origin: "google",
            meta: toJson({
                status: ev.status,
                attendees: ev.attendees,
                description: ev.description,
                meet_url: ev.meet_url || undefined,
            }),
        });
    }
    return events.length;
}

let loopStarted = false;

/** Boot-time poller: every connected Google namespace, jittered, fail-soft. */
export function startSyncLoop(): void {
    if (loopStarted) return;
    loopStarted = true;
    if (process.env.SHINRAI_SYNC_ENABLED !== "1") {
        log("disabled (SHINRAI_SYNC_ENABLED != 1)");
        return;
    }
    const baseS = Math.max(60, Number(process.env.SHINRAI_SYNC_INTERVAL_S) || 180);
    const tick = async () => {
        const n = agentParallelism();
        await runBounded(listAllGoogleAccountNamespaces(), n, async (ns) => {
            try {
                const [r, cal] = await Promise.all([
                    syncInboxOnce(ns.tenant_id, ns.product),
                    syncCalendarOnce(ns.tenant_id, ns.product),
                ]);
                let tri = "";
                if (process.env.SHINRAI_TRIAGE_ENABLED !== "0") {
                    const tr = await triageInboxOnce(ns.tenant_id, ns.product);
                    if (tr.triaged > 0) tri = ` · triaged ${tr.triaged}`;
                    if (tr.suggested > 0) tri += ` · suggested ${tr.suggested}`;
                }
                log(`${ns.tenant_id}/${ns.product}: inbox ${r.mode} ${r.threads_synced} threads · calendar ${cal} events${tri}`);
            } catch (err) {
                if (err instanceof GoogleNotConnectedError) return;
                // fail-soft + quota-aware: 429s just wait for the next jittered tick
                log(`${ns.tenant_id}/${ns.product}: sync failed (isolated): ${(err as Error).message?.slice(0, 200)}`);
            }
        });
        // On-prem IMAP namespaces (separate vault); fail-soft + triage like Gmail.
        await runBounded(listAllImapAccountNamespaces(), n, async (ns) => {
            try {
                const r = await syncImapInboxOnce(ns.tenant_id, ns.product);
                let tri = "";
                if (process.env.SHINRAI_TRIAGE_ENABLED !== "0") {
                    const tr = await triageInboxOnce(ns.tenant_id, ns.product);
                    if (tr.triaged > 0) tri = ` · triaged ${tr.triaged}`;
                    if (tr.suggested > 0) tri += ` · suggested ${tr.suggested}`;
                }
                log(`${ns.tenant_id}/${ns.product}: imap ${r.mode} ${r.messages_synced} messages${tri}`);
            } catch (err) {
                log(`${ns.tenant_id}/${ns.product}: imap sync failed (isolated): ${(err as Error).message?.slice(0, 200)}`);
            }
        });
        const jitter = baseS * (0.8 + Math.random() * 0.4);
        timer = setTimeout(() => void tick(), jitter * 1000);
        timer.unref?.();
    };
    let timer = setTimeout(() => void tick(), 5_000);
    timer.unref?.();
    log(`enabled — interval ~${baseS}s (jittered)`);
}
