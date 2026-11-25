/**
 * briefing.ts — the morning inbox briefing (Phase 1 foundation, item 2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * GROUNDED ONLY, and grounded the strongest way available: there is NO model call
 * in this file. Every number is counted from rows we hold, and every line carries
 * the `thread_ids` it was counted from — so the UI can turn any claim into a list
 * of real threads (one-click verification). A briefing that cannot cite itself is
 * just a plausible paragraph, which is exactly what an enterprise cannot trust.
 *
 * The founder's own mock is all counts ("6 unread · 2 need replies · 1 approval ·
 * 3 meetings referenced · waiting on Rahul since Tuesday"), so prose synthesis
 * would add latency and hallucination risk while adding nothing. If a narrative
 * voice is wanted later it must sit ON TOP of these facts, never replace them.
 *
 * Cost: one thread-list read + one cache read + N message reads. Zero model calls,
 * zero Gmail quota. It can be refreshed on every page load.
 */

import { openNs } from "../nsDb.ts";
import type { Product } from "../product.ts";
import type { EmailAiCacheRow } from "../../types/shinraiDb.d.ts";
import { parseUiLocale, type UiLocale } from "./triage.ts";
import { mailboxAddress } from "./mailbox.ts";
import { classifyInboxAsync, WHOLE_INBOX } from "./smartCache.ts";
import {
    countBuckets,
    type FollowUp,
    type SmartBucket,
    type SmartClassification,
} from "./smartInbox.ts";

export interface BriefingLine {
    kind:
        | "unread"
        | "needs_reply"
        | "urgent"
        | "approvals"
        | "meetings"
        | "waiting_on"
        | "follow_up";
    /** Localized, template-generated. Never model-written. */
    text: string;
    count: number;
    /** Evidence: the exact threads this line was counted from. */
    thread_ids: string[];
}

export interface Briefing {
    generated_at: string;
    locale: UiLocale;
    /** How many threads were examined (the briefing's whole universe). */
    scanned: number;
    unread: number;
    counts: Record<SmartBucket, number>;
    lines: BriefingLine[];
    follow_ups: FollowUp[];
    /** Honest provenance — what this briefing is and is not built from. */
    grounded_on: {
        source: "synced_mailbox";
        threads: number;
        ai_classified: number;
        mailbox: string;
    };
}

function parseMeta(raw: string | null | undefined): Record<string, unknown> {
    try {
        const v = JSON.parse(raw || "{}");
        return typeof v === "object" && v !== null ? (v as Record<string, unknown>) : {};
    } catch {
        return {};
    }
}

/** "Tuesday" / "火曜日" when inside a week, else a plain date. Deterministic. */
export function relativeDayLabel(iso: string, nowIso: string, locale: UiLocale): string {
    const then = Date.parse(iso);
    const now = Date.parse(nowIso);
    if (!Number.isFinite(then)) return iso;
    const tag = locale === "ja" ? "ja-JP" : "en-US";
    const days = Number.isFinite(now) ? Math.floor((now - then) / 86_400_000) : 99;
    if (days < 7) {
        return new Intl.DateTimeFormat(tag, { weekday: "long", timeZone: "UTC" }).format(then);
    }
    return new Intl.DateTimeFormat(tag, {
        month: "short",
        day: "numeric",
        timeZone: "UTC",
    }).format(then);
}

/** Bare display name for a counterpart: the local-part, title-cased. */
function counterpartName(address: string): string {
    const local = address.split("@")[0] ?? address;
    const word = local.split(/[.\-_+]/)[0] ?? local;
    if (!word) return address;
    return word.charAt(0).toUpperCase() + word.slice(1);
}

function line(
    kind: BriefingLine["kind"],
    count: number,
    threadIds: string[],
    en: string,
    ja: string,
    locale: UiLocale,
): BriefingLine {
    return { kind, count, thread_ids: threadIds, text: locale === "ja" ? ja : en };
}

export interface BuildBriefingOpts {
    locale?: unknown;
    /** Threads to examine. Capped at 200 — a briefing over more is not a briefing. */
    limit?: number;
    /** Days of silence before an outbound ask is surfaced. Default 3. */
    followUpAfterDays?: number;
    /** Injected for tests; defaults to now. */
    nowIso?: string;
}

/**
 * Build the briefing for one namespace. Fail-soft by construction: a namespace
 * with no synced mail returns a valid, empty briefing rather than an error, so
 * the FE renders "nothing needs you" instead of a broken card.
 */
export async function buildBriefing(
    tenantId: string,
    product: Product,
    opts: BuildBriefingOpts = {},
): Promise<Briefing> {
    const locale = parseUiLocale(opts.locale);
    const nowIso = opts.nowIso ?? new Date().toISOString();
    // The whole synced inbox by default (the sidebar counts must agree with the list); a caller may ask for fewer.
    const limit = Math.min(Math.max(Number(opts.limit) || WHOLE_INBOX, 1), WHOLE_INBOX);

    const h = openNs(tenantId, product);
    const myAddress = mailboxAddress(h);
    const threads = h.listInboxThreads(limit);
    // The same classification (and cache) as the list and the header counts.
    const view = await classifyInboxAsync(h, {
        ns: `${tenantId}:${product}`,
        threads,
        myAddress,
        nowIso,
        ...(opts.followUpAfterDays !== undefined ? { followUpAfterDays: opts.followUpAfterDays } : {}),
    });
    const latestByThread = view.latestByThread;
    const caches: Map<string, EmailAiCacheRow> = view.aiCaches;

    const classifications: SmartClassification[] = [];
    const meetingThreads: string[] = [];
    let aiClassified = 0;
    let unread = 0;

    for (const t of threads) {
        const messageId = latestByThread.get(t.thread_id);
        const cache = messageId ? caches.get(messageId) : undefined;
        if (cache) aiClassified += 1;
        if (t.unread > 0) unread += 1;

        // "Meetings referenced" is grounded in the event_candidate that triage
        // already extracted — never a fresh guess at briefing time.
        if (cache && parseMeta(cache.model_meta).event_candidate) {
            meetingThreads.push(t.thread_id);
        }

        classifications.push(view.byThread.get(t.thread_id)!);
    }

    const counts = countBuckets(classifications);
    const idsFor = (bucket: SmartBucket) =>
        classifications.filter((c) => c.buckets.includes(bucket)).map((c) => c.thread_id);

    const followUps = classifications
        .map((c) => c.follow_up)
        .filter((f): f is FollowUp => f !== undefined)
        .sort((a, b) => b.days_waiting - a.days_waiting);

    const lines: BriefingLine[] = [];
    const unreadIds = threads.filter((t) => t.unread > 0).map((t) => t.thread_id);

    if (unread > 0) {
        lines.push(line("unread", unread, unreadIds, `${unread} unread`, `未読 ${unread} 件`, locale));
    }
    if (counts.needs_reply > 0) {
        lines.push(
            line(
                "needs_reply",
                counts.needs_reply,
                idsFor("needs_reply"),
                `${counts.needs_reply} need${counts.needs_reply === 1 ? "s" : ""} a reply`,
                `要返信 ${counts.needs_reply} 件`,
                locale,
            ),
        );
    }
    if (counts.urgent > 0) {
        lines.push(
            line(
                "urgent",
                counts.urgent,
                idsFor("urgent"),
                `${counts.urgent} marked urgent`,
                `緊急 ${counts.urgent} 件`,
                locale,
            ),
        );
    }
    if (counts.approvals > 0) {
        lines.push(
            line(
                "approvals",
                counts.approvals,
                idsFor("approvals"),
                `${counts.approvals} approval${counts.approvals === 1 ? "" : "s"} pending`,
                `承認待ち ${counts.approvals} 件`,
                locale,
            ),
        );
    }
    if (meetingThreads.length > 0) {
        lines.push(
            line(
                "meetings",
                meetingThreads.length,
                meetingThreads,
                `${meetingThreads.length} meeting${meetingThreads.length === 1 ? "" : "s"} referenced`,
                `会議の言及 ${meetingThreads.length} 件`,
                locale,
            ),
        );
    }
    if (counts.waiting_on > 0) {
        lines.push(
            line(
                "waiting_on",
                counts.waiting_on,
                idsFor("waiting_on"),
                `${counts.waiting_on} awaiting their reply`,
                `相手の返信待ち ${counts.waiting_on} 件`,
                locale,
            ),
        );
    }

    // Follow-ups get their own named lines — "waiting on Rahul since Tuesday" is
    // the single highest-signal sentence in the whole briefing.
    for (const f of followUps.slice(0, 3)) {
        const who = f.counterpart ? counterpartName(f.counterpart) : "";
        const when = relativeDayLabel(f.since, nowIso, locale);
        lines.push(
            line(
                "follow_up",
                f.days_waiting,
                [f.thread_id],
                who
                    ? `Waiting on ${who} since ${when} (${f.days_waiting}d)`
                    : `No reply since ${when} (${f.days_waiting}d)`,
                who
                    ? `${who} さんの返信待ち（${when}から${f.days_waiting}日）`
                    : `${when}から返信なし（${f.days_waiting}日）`,
                locale,
            ),
        );
    }

    return {
        generated_at: nowIso,
        locale,
        scanned: threads.length,
        unread,
        counts,
        lines,
        follow_ups: followUps,
        grounded_on: {
            source: "synced_mailbox",
            threads: threads.length,
            ai_classified: aiClassified,
            mailbox: myAddress,
        },
    };
}
