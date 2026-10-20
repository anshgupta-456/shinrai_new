/**
 * inboxHealth.ts — Inbox Health + AI Insights (A4, the Mission Control data).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * BOTH SURFACES ARE FULLY DETERMINISTIC. No model call anywhere in this file.
 *
 * That is not a shortcut — it is the only honest way to build them. "Average
 * reply time: 4.2h" and "2 conversations are blocking other people" are
 * MEASUREMENTS. A model asked to produce them would be guessing at arithmetic we
 * can simply do, and a wrong number in a health dashboard is worse than no
 * dashboard: it is a confident lie about the user's own behaviour.
 *
 * Likewise the Insights card. "Three emails relate to Girls Hack Day" is a
 * grouping fact, derived from subject-token and participant overlap across the
 * synced store. Asking an LLM to "find themes" would invent plausible ones and
 * cost a call per render. Every insight here names the exact threads behind it.
 *
 * Cost: reads the synced store only. Zero Gmail quota, zero inference, safe on
 * every page load.
 */
import { openNs } from "../nsDb.ts";
import type { Product } from "../product.ts";
import type { InboxMessageRow, InboxThreadRow } from "../../types/shinraiDb.d.ts";
import { bareAddress, parseUiLocale, sameAddress, type UiLocale } from "./triage.ts";
import { classifyThread, type SmartClassification } from "./smartInbox.ts";
import { knownCorrespondents } from "./correspondents.ts";
import { aiOpinionsFor } from "./aiOpinion.ts";
import { mailboxAddress } from "./mailbox.ts";

/* ── Inbox Health ────────────────────────────────────────────────────────── */

export interface HealthMetric {
    key:
        | "blocking_others"
        | "overdue_replies"
        | "approvals"
        | "waiting_on_others"
        | "newsletters_hidden"
        | "avg_reply_hours";
    label: { en: string; ja: string };
    value: number;
    /** Threads this metric was counted from — one-click verification. */
    thread_ids: string[];
    /** True when a HIGHER number is worse (drives the score and the tone). */
    negative: boolean;
}

export interface InboxHealth {
    generated_at: string;
    locale: UiLocale;
    scanned: number;
    /** 0..100. Deterministic formula, documented below and in the UI tooltip. */
    score: number;
    metrics: HealthMetric[];
    grounded_on: { source: "synced_mailbox"; threads: number; mailbox: string };
}

/** Days after which an unanswered inbound message counts as an overdue reply. */
const OVERDUE_DAYS = 2;
/** Days after which our own unanswered ask means we are blocking someone. */
const BLOCKING_DAYS = 3;

function hoursBetween(a: string, b: string): number | null {
    const x = Date.parse(a);
    const y = Date.parse(b);
    if (!Number.isFinite(x) || !Number.isFinite(y) || y < x) return null;
    return (y - x) / 3_600_000;
}

/**
 * Median reply latency, in hours, over threads where the user actually replied.
 *
 * MEDIAN, not mean: one holiday thread answered three weeks late would drag a
 * mean into meaninglessness and make the number feel arbitrary. Returns null
 * when there is no evidence — and null is rendered as "not enough data", never
 * as a fabricated 0.
 */
export function medianReplyHours(
    threads: { messages: InboxMessageRow[] }[],
    myAddress: string,
): number | null {
    if (!myAddress) return null;
    const gaps: number[] = [];
    for (const t of threads) {
        const msgs = t.messages;
        for (let i = 1; i < msgs.length; i++) {
            const prev = msgs[i - 1]!;
            const cur = msgs[i]!;
            const prevIsMine = sameAddress(prev.from_addr, myAddress);
            const curIsMine = sameAddress(cur.from_addr, myAddress);
            // An inbound message immediately followed by my reply = one latency.
            if (!prevIsMine && curIsMine) {
                const h = hoursBetween(prev.sent_at, cur.sent_at);
                if (h !== null) gaps.push(h);
            }
        }
    }
    if (gaps.length === 0) return null;
    gaps.sort((a, b) => a - b);
    const mid = Math.floor(gaps.length / 2);
    const median = gaps.length % 2 === 0 ? (gaps[mid - 1]! + gaps[mid]!) / 2 : gaps[mid]!;
    return Math.round(median * 10) / 10;
}

interface ThreadBundle {
    thread: InboxThreadRow;
    messages: InboxMessageRow[];
    smart: SmartClassification;
}

function daysSince(iso: string, nowIso: string): number {
    const h = hoursBetween(iso, nowIso);
    return h === null ? 0 : h / 24;
}

/**
 * Health score. Deliberately simple and explainable — a user must be able to
 * understand why it moved. Each open obligation costs points, weighted by how
 * much it costs OTHER people:
 *   blocking someone else  −8   (the most expensive: it stalls another human)
 *   overdue reply          −5
 *   pending approval       −4
 * Floored at 0, capped at 100. Newsletters and "waiting on others" cost nothing:
 * neither is a failure on the user's part.
 */
export function computeHealthScore(counts: {
    blocking: number;
    overdue: number;
    approvals: number;
}): number {
    const penalty = counts.blocking * 8 + counts.overdue * 5 + counts.approvals * 4;
    return Math.max(0, Math.min(100, 100 - penalty));
}

function bundles(tenantId: string, product: Product, nowIso: string, limit: number) {
    const h = openNs(tenantId, product);
    const myAddress = mailboxAddress(h);
    const threads = h.listInboxThreads(limit);
    const correspondents = knownCorrespondents(h, `${tenantId}:${product}`, myAddress);
    const opinions = aiOpinionsFor(h, threads.map((t) => t.thread_id));
    const out: ThreadBundle[] = threads.map((thread) => {
        const messages = h.listThreadMessages(thread.thread_id);
        return {
            thread,
            messages,
            smart: classifyThread({ thread, messages, myAddress, nowIso, correspondents, aiNeedsReply: opinions.get(thread.thread_id) ?? null }),
        };
    });
    return { myAddress, bundles: out };
}

export function buildInboxHealth(
    tenantId: string,
    product: Product,
    opts: { locale?: unknown; limit?: number; nowIso?: string } = {},
): InboxHealth {
    const locale = parseUiLocale(opts.locale);
    const nowIso = opts.nowIso ?? new Date().toISOString();
    const limit = Math.min(Math.max(Number(opts.limit) || 100, 1), 300);
    const { myAddress, bundles: rows } = bundles(tenantId, product, nowIso, limit);

    const blocking: string[] = [];
    const overdue: string[] = [];
    const approvals: string[] = [];
    const waitingOn: string[] = [];
    const newsletters: string[] = [];

    for (const b of rows) {
        const last = b.messages.at(-1);
        if (b.smart.buckets.includes("newsletters")) {
            newsletters.push(b.thread.thread_id);
            continue;
        }
        if (b.smart.buckets.includes("approvals")) approvals.push(b.thread.thread_id);
        if (b.smart.buckets.includes("waiting_on")) waitingOn.push(b.thread.thread_id);

        // "Blocking other people": THEY asked, and I have not answered for long
        // enough that my silence is now the bottleneck. This is the metric that
        // reframes an inbox from "my mess" to "my effect on others".
        if (b.smart.buckets.includes("needs_reply") && last) {
            const age = daysSince(last.sent_at || b.thread.last_message_at, nowIso);
            if (age >= BLOCKING_DAYS) blocking.push(b.thread.thread_id);
            else if (age >= OVERDUE_DAYS) overdue.push(b.thread.thread_id);
        }
    }

    const medianHours = medianReplyHours(rows, myAddress);

    const metrics: HealthMetric[] = [
        {
            key: "blocking_others",
            label: { en: "Blocking other people", ja: "相手を待たせている" },
            value: blocking.length,
            thread_ids: blocking,
            negative: true,
        },
        {
            key: "overdue_replies",
            label: { en: "Overdue replies", ja: "返信が遅れている" },
            value: overdue.length,
            thread_ids: overdue,
            negative: true,
        },
        {
            key: "approvals",
            label: { en: "Approvals pending", ja: "承認待ち" },
            value: approvals.length,
            thread_ids: approvals,
            negative: true,
        },
        {
            key: "waiting_on_others",
            label: { en: "Waiting on others", ja: "相手の返信待ち" },
            value: waitingOn.length,
            thread_ids: waitingOn,
            negative: false,
        },
        {
            key: "newsletters_hidden",
            label: { en: "Newsletters filtered", ja: "ニュースレターを除外" },
            value: newsletters.length,
            thread_ids: newsletters,
            negative: false,
        },
        {
            key: "avg_reply_hours",
            // -1 is the honest "not enough data" sentinel; the UI renders it as such
            // rather than printing a 0 that would read as "instant replies".
            label: { en: "Median reply time (h)", ja: "返信までの中央値（時間）" },
            value: medianHours ?? -1,
            thread_ids: [],
            negative: false,
        },
    ];

    return {
        generated_at: nowIso,
        locale,
        scanned: rows.length,
        score: computeHealthScore({
            blocking: blocking.length,
            overdue: overdue.length,
            approvals: approvals.length,
        }),
        metrics,
        grounded_on: { source: "synced_mailbox", threads: rows.length, mailbox: myAddress },
    };
}

/* ── AI Insights (deterministic thematic grouping) ───────────────────────── */

export interface Insight {
    kind: "topic" | "person" | "bulk";
    text: { en: string; ja: string };
    thread_ids: string[];
    /** The token or address the grouping is based on — the "why", in one word. */
    anchor: string;
}

/** Words that carry no topical signal. Bilingual, deliberately small. */
const STOPWORDS = new Set([
    "re", "fwd", "fw", "the", "a", "an", "and", "or", "for", "to", "of", "in", "on", "at",
    "your", "you", "our", "we", "is", "are", "was", "be", "with", "from", "by", "this",
    "that", "it", "as", "new", "update", "updates", "reminder", "please", "hi", "hello",
    "email", "mail", "message", "notification", "no", "yes", "not", "can", "will",
    // Domain/URL fragments leak in from subjects like "jobs@acme.com" and are
    // pure noise — "2 conversations relate to com" is worse than no insight.
    "com", "org", "net", "www", "http", "https", "co", "io",
    "について", "のお知らせ", "ご連絡", "です", "ます",
]);

/**
 * A token appearing in more than this share of the inbox is BACKGROUND, not a
 * theme. "Welcome" across a third of your mail describes your mail's genre, not
 * a topic you are working on.
 */
const MAX_DOC_FREQUENCY = 0.34;
/** A single word must span this many threads to count alone; phrases need 2. */
const MIN_THREADS_FOR_SINGLE_TOKEN = 3;

/** Split a subject into meaningful, lowercased tokens. */
export function subjectTokens(subject: string): string[] {
    return (subject || "")
        .replace(/^((re|fwd?|fw)\s*:\s*)+/gi, "")
        .split(/[^\p{L}\p{N}]+/u)
        .map((t) => t.toLowerCase())
        .filter((t) => t.length >= 3 && !STOPWORDS.has(t) && !/^\d+$/.test(t));
}

/**
 * Find themes across the inbox by token and participant overlap.
 *
 * A theme is any token appearing in >= 2 DISTINCT threads. Consecutive tokens
 * that always co-occur are joined so "girls hack day" reads as one phrase rather
 * than three separate insights.
 */
export function buildInsights(
    tenantId: string,
    product: Product,
    opts: { locale?: unknown; limit?: number; nowIso?: string; max?: number } = {},
): { generated_at: string; locale: UiLocale; insights: Insight[]; scanned: number } {
    const locale = parseUiLocale(opts.locale);
    const nowIso = opts.nowIso ?? new Date().toISOString();
    const limit = Math.min(Math.max(Number(opts.limit) || 100, 1), 300);
    const { myAddress, bundles: rows } = bundles(tenantId, product, nowIso, limit);

    const actionable = rows.filter((b) => !b.smart.buckets.includes("newsletters"));

    // ── topics: token → threads ─────────────────────────────────────────────
    const byToken = new Map<string, Set<string>>();
    const displayForm = new Map<string, string>();
    for (const b of actionable) {
        const seen = new Set<string>();
        const raw = (b.thread.subject || "")
            .replace(/^((re|fwd?|fw)\s*:\s*)+/gi, "")
            .split(/[^\p{L}\p{N}]+/u)
            .filter(Boolean);
        for (const word of raw) {
            const tok = word.toLowerCase();
            if (tok.length < 3 || STOPWORDS.has(tok) || /^\d+$/.test(tok)) continue;
            if (seen.has(tok)) continue;
            seen.add(tok);
            if (!byToken.has(tok)) byToken.set(tok, new Set());
            byToken.get(tok)!.add(b.thread.thread_id);
            if (!displayForm.has(tok)) displayForm.set(tok, word);
        }
    }

    // Collapse tokens that cover the SAME thread set — they are one phrase.
    const groups = new Map<string, { tokens: string[]; threads: string[] }>();
    const backgroundCeiling = Math.max(2, Math.floor(actionable.length * MAX_DOC_FREQUENCY));
    for (const [tok, set] of byToken) {
        if (set.size < 2) continue;
        // Too common to be a topic — it describes the mailbox, not a piece of work.
        if (set.size > backgroundCeiling) continue;
        const key = [...set].sort().join("|");
        const g = groups.get(key);
        if (g) g.tokens.push(tok);
        else groups.set(key, { tokens: [tok], threads: [...set] });
    }

    const insights: Insight[] = [];
    const ranked = [...groups.values()]
        // A multi-word phrase ("complete Amazon Assessment") is a far better
        // insight than a lone word ("Welcome"), so specificity ranks first.
        .filter((g) => g.tokens.length > 1 || g.threads.length >= MIN_THREADS_FOR_SINGLE_TOKEN)
        .sort((a, b) => b.tokens.length - a.tokens.length || b.threads.length - a.threads.length);

    for (const g of ranked) {
        const phrase = g.tokens
            .map((t) => displayForm.get(t) ?? t)
            .slice(0, 4)
            .join(" ");
        insights.push({
            kind: "topic",
            anchor: phrase,
            thread_ids: g.threads,
            text: {
                en: `${g.threads.length} conversations relate to ${phrase}`,
                ja: `${phrase} に関する会話が ${g.threads.length} 件`,
            },
        });
    }

    // ── people: a counterpart appearing across several threads ──────────────
    const byPerson = new Map<string, Set<string>>();
    for (const b of actionable) {
        for (const m of b.messages) {
            const addr = bareAddress(m.from_addr);
            if (!addr || (myAddress && sameAddress(addr, myAddress))) continue;
            if (!byPerson.has(addr)) byPerson.set(addr, new Set());
            byPerson.get(addr)!.add(b.thread.thread_id);
        }
    }
    for (const [addr, set] of [...byPerson.entries()].sort((a, b) => b[1].size - a[1].size)) {
        if (set.size < 2) continue;
        insights.push({
            kind: "person",
            anchor: addr,
            thread_ids: [...set],
            text: {
                en: `${set.size} open conversations with ${addr}`,
                ja: `${addr} との会話が ${set.size} 件`,
            },
        });
    }

    // ── bulk: how much noise was filtered out (an honest, useful fact) ──────
    const bulk = rows.filter((b) => b.smart.buckets.includes("newsletters"));
    if (bulk.length > 0) {
        insights.push({
            kind: "bulk",
            anchor: "newsletters",
            thread_ids: bulk.map((b) => b.thread.thread_id),
            text: {
                en: `${bulk.length} newsletters kept out of your queue`,
                ja: `${bulk.length} 件のニュースレターをキューから除外`,
            },
        });
    }

    return {
        generated_at: nowIso,
        locale,
        scanned: rows.length,
        insights: insights.slice(0, Math.min(Math.max(opts.max ?? 6, 1), 20)),
    };
}
