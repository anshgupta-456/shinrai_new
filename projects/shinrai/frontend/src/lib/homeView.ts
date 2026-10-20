/**
 * homeView.ts — what the Home dashboard shows, computed from REAL data only.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The dashboard used to fall back to a demo seed (invented counts, a fake name, tasks like "Reply to Arjun about Q2 proposal")
 * whenever a source was empty or still loading, and its tabs filtered nothing. Everything here comes from the five real sources —
 * calendar, actions, approvals, the inbox and its briefing — and an empty source is an honest zero, never a sample.
 *
 * Pure (no React, no fetching, the clock is an argument) so the definitions are testable:
 *   overdue    = an open action past its deadline + an approval past its expiry
 *   due today  = an event today that has not ended + an open action due today
 *   needs reply= the inbox's own count (the whole inbox, from the briefing), else the replies visible on the page
 *   open loops = approvals waiting on you + threads waiting on someone else
 */
import type { Action, ApprovalRow, CalendarEventSummary, InboxBriefing, InboxThreadSummary } from "./coreClient";

export type HomeTab = "today" | "all" | "overdue" | "reply";
export type HomeTaskKind = "event" | "action" | "approval" | "mail";

export interface HomeTask {
    id: string;
    kind: HomeTaskKind;
    title: string;
    /** When it is (event start, action deadline, approval expiry, mail date); null when the source gave none. */
    at: number | null;
    overdue: boolean;
    /** Belongs on "Today": an event today, an action due today or overdue, an approval waiting. */
    today: boolean;
    /** The event has ended. Only events can be done here; an action done is gone from the open list. */
    done: boolean;
    urgent: boolean;
    /** Where a click goes. */
    target: { to: "calendar" | "approvals" | "email" | "assistant"; thread?: string; prefill?: string };
}

export interface HomeInputs {
    now: number;
    events: CalendarEventSummary[];
    actions: Action[];
    approvals: ApprovalRow[];
    inbox: InboxThreadSummary[];
    briefing: InboxBriefing | null;
}

export interface HomeView {
    stats: { overdue: number; dueToday: number; needsReply: number; openLoops: number };
    tasks: HomeTask[];
    /** Today's schedule: how many events have ended of how many there are. */
    ring: { done: number; total: number };
    /** What to look at next: upcoming events first, else the things waiting on you. */
    focus: HomeTask[];
    counts: Record<HomeTab, number>;
}

const OPEN_ACTION = new Set(["suggested", "accepted", "scheduled"]);
const MAX_MAIL_ROWS = 6;

function dayBounds(now: number): { start: number; end: number } {
    const d = new Date(now);
    const start = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
    return { start, end: start + 86_400_000 };
}

function ms(iso: string | null | undefined): number | null {
    if (!iso) return null;
    const t = new Date(iso).getTime();
    return Number.isFinite(t) ? t : null;
}

export function buildHomeView(i: HomeInputs): HomeView {
    const { start, end } = dayBounds(i.now);
    const tasks: HomeTask[] = [];

    // ── calendar: the events of today ───────────────────────────────────────────────────────────────────────────
    let eventsToday = 0;
    let eventsDone = 0;
    let eventsUpcoming = 0;
    for (const e of i.events) {
        const at = ms(e.starts_at);
        if (at === null || at < start || at >= end) continue;
        const endsAt = ms(e.ends_at) ?? at;
        const done = endsAt < i.now;
        eventsToday += 1;
        if (done) eventsDone += 1;
        else eventsUpcoming += 1;
        tasks.push({
            id: `ev-${e.event_id}`, kind: "event", title: e.title || "(untitled)", at, overdue: false, today: true, done,
            urgent: !done && at - i.now < 3 * 3_600_000, target: { to: "calendar" },
        });
    }

    // ── actions: the open ones ──────────────────────────────────────────────────────────────────────────────────
    let overdueActions = 0;
    let dueTodayActions = 0;
    for (const a of i.actions) {
        if (!OPEN_ACTION.has(a.status)) continue;
        const at = ms(a.deadline);
        const pastDeadline = at !== null && at < i.now;
        const dueToday = at !== null && at >= start && at < end && !pastDeadline;
        if (pastDeadline) overdueActions += 1;
        else if (dueToday) dueTodayActions += 1;
        const thread = a.source_reference?.kind === "email_thread" ? a.source_reference.id : undefined;
        tasks.push({
            id: `ac-${a.id}`, kind: "action", title: a.title, at, overdue: pastDeadline, today: pastDeadline || dueToday, done: false,
            urgent: a.priority === "urgent" || a.priority === "high" || pastDeadline,
            target: thread ? { to: "email", thread } : a.source_reference?.kind === "calendar_event" ? { to: "calendar" } : { to: "assistant", prefill: a.title },
        });
    }

    // ── approvals waiting on the owner ──────────────────────────────────────────────────────────────────────────
    let overdueApprovals = 0;
    for (const p of i.approvals) {
        const at = ms(p.expires_at);
        const overdue = at !== null && at < i.now;
        if (overdue) overdueApprovals += 1;
        tasks.push({
            id: `ap-${p.draft_id}`, kind: "approval", title: p.title || p.summary || "Approval waiting", at, overdue, today: true, done: false,
            urgent: overdue, target: { to: "approvals" },
        });
    }

    // ── mail waiting on the owner (the newest few the page holds) ───────────────────────────────────────────────
    const replies = i.inbox.filter((t) => t.smart?.buckets?.includes("needs_reply")).slice(0, MAX_MAIL_ROWS);
    for (const t of replies) {
        tasks.push({
            id: `ml-${t.thread_id}`, kind: "mail", title: t.subject || "(no subject)", at: ms(t.date), overdue: false, today: false, done: false,
            urgent: t.smart?.buckets?.includes("urgent") ?? false, target: { to: "email", thread: t.thread_id },
        });
    }

    // ── order: overdue first (most overdue first), then what is next in time, then undated, mail last ──────────────
    const rank = (t: HomeTask): number => (t.overdue ? 0 : t.kind === "mail" ? 3 : t.at === null ? 2 : 1);
    tasks.sort((a, b) => {
        const ra = rank(a);
        const rb = rank(b);
        if (ra !== rb) return ra - rb;
        if (ra === 3) return (b.at ?? 0) - (a.at ?? 0); // mail: newest first
        // an event that has ended sinks below what is still ahead
        if (a.done !== b.done) return a.done ? 1 : -1;
        return (a.at ?? Infinity) - (b.at ?? Infinity);
    });

    const needsReply = i.briefing ? i.briefing.counts.needs_reply : replies.length;
    const waitingOn = i.briefing ? i.briefing.counts.waiting_on : 0;
    const counts: Record<HomeTab, number> = {
        today: tasks.filter((t) => t.today).length,
        all: tasks.length,
        overdue: tasks.filter((t) => t.overdue).length,
        reply: needsReply,
    };
    const focus = tasks.filter((t) => t.kind === "event" && !t.done).slice(0, 3);
    return {
        stats: {
            overdue: overdueActions + overdueApprovals,
            dueToday: eventsUpcoming + dueTodayActions,
            needsReply,
            openLoops: i.approvals.length + waitingOn,
        },
        tasks,
        ring: { done: eventsDone, total: eventsToday },
        focus: focus.length > 0 ? focus : tasks.filter((t) => t.kind === "approval" || t.overdue).slice(0, 3),
        counts,
    };
}

/** The rows a tab shows. */
export function tasksFor(view: HomeView, tab: HomeTab): HomeTask[] {
    switch (tab) {
        case "today":
            return view.tasks.filter((t) => t.today);
        case "overdue":
            return view.tasks.filter((t) => t.overdue);
        case "reply":
            return view.tasks.filter((t) => t.kind === "mail");
        default:
            return view.tasks;
    }
}

/** "10:00 AM" for today, a weekday and time for the coming days, how long ago for the past. Locale-aware. */
export function whenLabel(at: number | null, now: number, locale: "en" | "ja"): string {
    if (at === null) return "";
    const bcp = locale === "ja" ? "ja-JP" : "en-US";
    const d = new Date(at);
    const time = d.toLocaleTimeString(bcp, { hour: "numeric", minute: "2-digit" });
    const { start, end } = dayBounds(now);
    if (at >= start && at < end) return time;
    if (at >= end && at < end + 86_400_000) return locale === "ja" ? `明日 ${time}` : `Tomorrow ${time}`;
    if (at > now) return d.toLocaleDateString(bcp, { weekday: "short", month: "short", day: "numeric" });
    const days = Math.floor((now - at) / 86_400_000);
    if (days < 1) {
        const hrs = Math.max(1, Math.round((now - at) / 3_600_000));
        return locale === "ja" ? `${hrs}時間前` : `${hrs}h ago`;
    }
    return locale === "ja" ? `${days}日前` : `${days}d ago`;
}
