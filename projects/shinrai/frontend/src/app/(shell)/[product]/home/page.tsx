"use client";

/**
 * Home — the daily overview cockpit.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Layout + visuals are IDENTICAL to `Homepage Presets/src/routes/index.tsx`
 * (the design source of truth) — same classes, colors, lucide + react-icons
 * glyphs, spacing and grid. The only differences: it renders inside the SHINRAI
 * app shell (so the preset's SidebarProvider + in-content search header are
 * dropped — the shell supplies them), and the widgets are wired to real backend
 * data (inbox + calendar + approvals + files + chats, each fail-soft). The soft
 * self-care tiles (Ritual, Mood, task check-offs) persist in localStorage.
 */
import { useApp } from "@/lib/app-context";
import { BriefingCard, briefingText, useConnectorData } from "@/components/connectors/ConnectorSurfaces";
import { ActionCenter } from "@/components/actions/ActionSurfaces";
import {
    listApprovals, listCalendarEvents, listChats, listFiles, listInboxThreads,
    type ApiOptions, type ApprovalRow, type CalendarEventSummary, type ChatRow,
    type FileRow, type InboxThreadSummary,
} from "@/lib/coreClient";
import { productPath } from "@/lib/product-routes";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
    Sun, Sparkles, Calendar, CheckCircle2, Star, Plus, Flag, Pencil, Wind,
    Coffee, Moon, ArrowUpRight, Quote, MessageSquare, ChevronDown, Stamp, Check,
} from "lucide-react";
import { SiGmail, SiGooglecalendar, SiNotion, SiGoogledrive } from "react-icons/si";
import { BG_JAPAN_URL } from "@/lib/brandAssets";
import { HeroJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { EducationHomePage } from "@/components/education/EducationHomePage";

const BG = BG_JAPAN_URL;

/* ── source icons (monochrome simple-icons, like Home Presets) ──────────── */
type SourceKind = "gmail" | "gcal" | "gdrive" | "notion" | "approval" | "chat";
function SourceGlyph({ kind }: { kind: SourceKind }) {
    switch (kind) {
        case "gmail": return <SiGmail className="h-4 w-4 text-[#EA4335]" />;
        case "gcal": return <SiGooglecalendar className="h-4 w-4 text-[#4285F4]" />;
        case "gdrive": return <SiGoogledrive className="h-4 w-4 text-[#0F9D58]" />;
        case "notion": return <SiNotion className="h-4 w-4 text-slate-800" />;
        case "approval": return <Stamp className="h-4 w-4 text-indigo-500" />;
        case "chat": return <Sparkles className="h-4 w-4 text-indigo-500" />;
    }
}

const RITUAL = [
    { id: "pages", label: "Morning pages", icon: <Coffee className="h-3.5 w-3.5" /> },
    { id: "breathe", label: "2-min breathing", icon: <Wind className="h-3.5 w-3.5" /> },
    { id: "plan", label: "Plan the day", icon: <CheckCircle2 className="h-3.5 w-3.5" /> },
    { id: "shutdown", label: "Evening shutdown", icon: <Moon className="h-3.5 w-3.5" /> },
];

/* Demo fallback (= Home Presets seed) — shown when no backend data is available
 * so the dashboard always reads full/premium; replaced by real data when the
 * agent sources return rows. */
const DEMO_TASKS: TaskItem[] = [
    { id: "d1", title: "Prepare roadmap deck for budget meeting", tag: { label: "Task", color: "bg-indigo-50 text-indigo-600" }, source: "gmail", time: "10:00 AM", dot: "bg-red-500" },
    { id: "d2", title: "Reply to Arjun about Q2 proposal", tag: { label: "Follow-up", color: "bg-orange-50 text-orange-600" }, source: "gmail", time: "11:30 AM", dot: "bg-amber-500" },
    { id: "d3", title: "Design review with team", tag: { label: "Calendar Prep", color: "bg-sky-50 text-sky-600" }, source: "gcal", time: "2:00 PM", dot: "bg-blue-500" },
    { id: "d4", title: "Submit feedback on marketing doc", tag: { label: "Deadline", color: "bg-rose-50 text-rose-600" }, source: "gdrive", time: "Tomorrow" },
    { id: "d5", title: "Weekly metrics summary", tag: { label: "Recurring", color: "bg-violet-50 text-violet-600" }, source: "notion", time: "Fri, 30 May" },
];
const DEMO_RECENT: RecentRow[] = [
    { key: "r1", app: "Gmail", source: "gmail", badge: "2 new", body: "Arjun sent you a proposal", time: "5m ago" },
    { key: "r2", app: "Google Calendar", source: "gcal", badge: "1 new", body: "Design Review at 2 PM", time: "10m ago" },
    { key: "r3", app: "Notion", source: "notion", badge: "3 new", body: "2 tasks in Roadmap", time: "15m ago" },
    { key: "r4", app: "Google Drive", source: "gdrive", badge: "1 new", body: "Review requested on PRD", time: "18m ago" },
];
const DEMO_FOCUS: FocusRow[] = [
    { title: "Prepare roadmap deck", time: "10:00 AM", color: "text-red-500" },
    { title: "Reply to Arjun", time: "11:30 AM", color: "text-amber-500" },
    { title: "Design review", time: "2:00 PM", color: "text-blue-500" },
];

/* ── view models ────────────────────────────────────────────────────────── */
interface TaskItem { id: string; title: string; tag: { label: string; color: string }; source: SourceKind; time: string; dot?: string; }
interface FocusRow { title: string; time: string; color: string; }
interface RecentRow { key: string; app: string; source: SourceKind; badge: string; body: string; time: string; }

/* ── helpers ────────────────────────────────────────────────────────────── */
function readLocal<T>(key: string, fallback: T): T {
    if (typeof window === "undefined") return fallback;
    try { const raw = localStorage.getItem(key); return raw ? (JSON.parse(raw) as T) : fallback; } catch { return fallback; }
}
function writeLocal(key: string, value: unknown) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* ignore */ } }
function jwtName(token: string): string {
    try {
        const [, payload] = token.split(".");
        const json = JSON.parse(atob(payload.replace(/-/g, "+").replace(/_/g, "/"))) as { sub?: string; name?: string };
        const raw = json.name || json.sub || "";
        const local = raw.includes("@") ? raw.split("@")[0] : raw;
        const first = local.split(/[.\-_ ]/)[0];
        return first ? first.charAt(0).toUpperCase() + first.slice(1) : "";
    } catch { return ""; }
}
function fmtTime(iso: string): string {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}
function ago(iso?: string): string {
    if (!iso) return "";
    const t = new Date(iso).getTime();
    if (Number.isNaN(t)) return "";
    const mins = Math.round((Date.now() - t) / 60000);
    if (mins < 1) return "just now";
    if (mins < 60) return `${mins}m ago`;
    const hrs = Math.round(mins / 60);
    if (hrs < 24) return `${hrs}h ago`;
    return `${Math.round(hrs / 24)}d ago`;
}
function fromName(from: string): string {
    const m = from.match(/^\s*"?([^"<]+?)"?\s*</);
    return (m ? m[1] : from).trim() || from;
}

export default function HomeOverview() {
    const { session, product, locale } = useApp();
    const connectorOpts =
        session && product !== "education" ? { token: session.token, product, locale } : null;
    // A1 — the normalized briefing/connector abstraction (fail-soft).
    const {
        briefing,
        connectors,
        loading: connectorsLoading,
    } = useConnectorData(connectorOpts);
    const router = useRouter();
    const cancelled = useRef(false);

    const [inbox, setInbox] = useState<InboxThreadSummary[]>([]);
    const [events, setEvents] = useState<CalendarEventSummary[]>([]);
    const [approvals, setApprovals] = useState<ApprovalRow[]>([]);
    const [files, setFiles] = useState<FileRow[]>([]);
    const [chats, setChats] = useState<ChatRow[]>([]);

    const [ritual, setRitual] = useState<Record<string, boolean>>(() => readLocal("shinrai.home.ritual", { pages: true, breathe: true }));
    const [mood, setMood] = useState<number>(() => readLocal("shinrai.home.mood", 1));
    const [done, setDone] = useState<Record<string, boolean>>(() => readLocal("shinrai.home.done", {}));
    const [starred, setStarred] = useState<Record<string, boolean>>(() => readLocal("shinrai.home.star", {}));
    const [ask, setAsk] = useState("");

    const hasMail = product !== "education";

    const load = useCallback(async () => {
        if (!session || product === "education") return;
        const opts: ApiOptions = { token: session.token, product, locale };
        const now = new Date();
        const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).toISOString();
        const end = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1).toISOString();
        const [inboxR, eventsR, apprR, filesR, chatsR] = await Promise.allSettled([
            hasMail ? listInboxThreads(opts, 15, "inbox") : Promise.resolve([]),
            hasMail ? listCalendarEvents(opts, start, end) : Promise.resolve([]),
            listApprovals(opts, "pending"),
            listFiles(opts),
            listChats(opts),
        ]);
        if (cancelled.current) return;
        setInbox(inboxR.status === "fulfilled" ? inboxR.value : []);
        setEvents(eventsR.status === "fulfilled" ? eventsR.value : []);
        setApprovals(apprR.status === "fulfilled" ? apprR.value : []);
        setFiles(filesR.status === "fulfilled" ? filesR.value : []);
        setChats(chatsR.status === "fulfilled" ? chatsR.value : []);
    }, [session, product, locale, hasMail]);

    useEffect(() => {
        cancelled.current = false;
        void load();
        return () => { cancelled.current = true; };
    }, [load]);

    /* ── derive ─────────────────────────────────────────────────────────── */
    const now = Date.now();
    const unread = useMemo(() => inbox.filter((t) => t.unread), [inbox]);
    const overdue = useMemo(() => approvals.filter((a) => a.expires_at && new Date(a.expires_at).getTime() < now).length, [approvals, now]);

    const completed = useMemo(() => events.filter((e) => new Date(e.ends_at || e.starts_at).getTime() < now).length + Object.values(done).filter(Boolean).length, [events, done, now]);
    const total = Math.max(events.length + approvals.length, 1);
    const pct = Math.min(100, Math.round((completed / total) * 100));

    const tasks = useMemo<TaskItem[]>(() => {
        const ev: TaskItem[] = events.map((e) => {
            const past = new Date(e.ends_at || e.starts_at).getTime() < now;
            const soon = !past && new Date(e.starts_at).getTime() - now < 3 * 3600_000;
            return { id: `ev-${e.event_id}`, title: e.title, tag: { label: "Calendar Prep", color: "bg-sky-50 text-sky-600" }, source: "gcal", time: fmtTime(e.starts_at), dot: past ? "bg-slate-300" : soon ? "bg-red-500" : "bg-blue-500" };
        });
        const ap: TaskItem[] = approvals.slice(0, 4).map((a) => ({ id: `ap-${a.draft_id}`, title: a.title || a.summary || "Approval waiting", tag: { label: "Approval", color: "bg-rose-50 text-rose-600" }, source: "approval", time: "Waiting", dot: "bg-amber-500" }));
        const ml: TaskItem[] = unread.slice(0, 3).map((t) => ({ id: `ml-${t.thread_id}`, title: t.subject || "(no subject)", tag: { label: "Follow-up", color: "bg-orange-50 text-orange-600" }, source: "gmail", time: ago(t.date), dot: "bg-amber-500" }));
        return [...ev, ...ap, ...ml].slice(0, 7);
    }, [events, approvals, unread, now]);

    const focus = useMemo<FocusRow[]>(() => {
        const up = events
            .filter((e) => new Date(e.starts_at).getTime() >= now - 30 * 60000)
            .sort((a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime())
            .slice(0, 3)
            .map((e) => ({ title: e.title, time: fmtTime(e.starts_at), color: new Date(e.starts_at).getTime() - now < 3 * 3600_000 ? "text-red-500" : "text-blue-500" }));
        if (up.length) return up;
        return approvals.slice(0, 3).map((a) => ({ title: a.title || "Approval", time: "Waiting", color: "text-amber-500" }));
    }, [events, approvals, now]);

    const recent = useMemo<RecentRow[]>(() => {
        const out: RecentRow[] = [];
        if (inbox[0]) out.push({ key: "gmail", app: "Gmail", source: "gmail", badge: unread.length ? `${unread.length} new` : "inbox", body: `${fromName(inbox[0].from)} · ${inbox[0].subject}`, time: ago(inbox[0].date) });
        const next = events.filter((e) => new Date(e.starts_at).getTime() >= now).sort((a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime())[0] || events[0];
        if (next) out.push({ key: "gcal", app: "Google Calendar", source: "gcal", badge: events.length ? `${events.length} today` : "today", body: `${next.title} · ${fmtTime(next.starts_at)}`, time: "" });
        if (approvals[0]) out.push({ key: "appr", app: "Approvals", source: "approval", badge: `${approvals.length} pending`, body: approvals[0].title || approvals[0].summary || "Waiting on you", time: ago(approvals[0].created_at) });
        if (files[0]) out.push({ key: "file", app: "Files", source: "gdrive", badge: "updated", body: files[0].name, time: ago(files[0].created_at) });
        if (chats[0] && out.length < 4) out.push({ key: "chat", app: "Assistant", source: "chat", badge: "recent", body: chats[0].title || chats[0].last_turn_preview || "Conversation", time: ago(chats[0].updated_at) });
        return out.slice(0, 4);
    }, [inbox, events, approvals, files, chats, unread, now]);

    const ritualDone = RITUAL.filter((r) => ritual[r.id]).length;
    const name = session ? jwtName(session.token) : "";
    const hour = new Date().getHours();
    const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
    const today = new Date().toLocaleDateString(locale === "ja" ? "ja-JP" : "en-US", { weekday: "long", month: "long", day: "numeric" });

    const toggle = (setter: React.Dispatch<React.SetStateAction<Record<string, boolean>>>, key: string, storeKey: string) =>
        setter((prev) => { const next = { ...prev, [key]: !prev[key] }; writeLocal(storeKey, next); return next; });
    const goAssistant = (q?: string) => {
        const text = (q ?? ask).trim();
        if (text) { try { sessionStorage.setItem("shinrai.composer.prefill", text); } catch { /* ignore */ } }
        router.push(productPath(product, "assistant"));
    };

    /* Fall back to the demo seed whenever a section has no real rows, so the
     * dashboard always reads full (matches the reference) without a backend. */
    const hasData = events.length > 0 || approvals.length > 0 || unread.length > 0 || files.length > 0 || chats.length > 0;
    const realStats = [
        { icon: <TorriIcon />, tint: "bg-red-50", count: String(overdue), label: "Overdue" },
        { icon: <LanternIcon />, tint: "bg-amber-50", count: String(events.length), label: "Due Today" },
        { icon: <KoiIcon />, tint: "bg-sky-50", count: String(unread.length), label: "Follow-ups" },
        { icon: <BambooIcon />, tint: "bg-emerald-50", count: String(approvals.length), label: "Open Loops" },
    ];
    const demoStats = [
        { icon: <TorriIcon />, tint: "bg-red-50", count: "3", label: "Overdue" },
        { icon: <LanternIcon />, tint: "bg-amber-50", count: "5", label: "Due Today" },
        { icon: <KoiIcon />, tint: "bg-sky-50", count: "7", label: "Follow-ups" },
        { icon: <BambooIcon />, tint: "bg-emerald-50", count: "12", label: "Open Loops" },
    ];
    const statsView = hasData ? realStats : demoStats;
    const tasksView = tasks.length ? tasks : DEMO_TASKS;
    const focusView = focus.length ? focus : DEMO_FOCUS;
    const recentView = recent.length ? recent : DEMO_RECENT;
    // Real user name when we have live data; the reference seed name otherwise.
    const nameView = hasData && name ? name : "Hiroshi";
    const ring = hasData ? { pct, completed, total: events.length + approvals.length } : { pct: 33, completed: 4, total: 12 };
    const overdueBadge = hasData ? overdue || approvals.length : 3;

    if (product === "education") {
        return <EducationHomePage />;
    }

    return (
        <div className="relative h-full overflow-y-auto text-slate-800">
            {/* Faded background art */}
            <div className="pointer-events-none absolute inset-0 bg-cover bg-center bg-no-repeat opacity-[0.18]" style={{ backgroundImage: `url(${BG})` }} />
            <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-white/60 via-white/40 to-white" />
            {/* soft ambient blobs */}
            <div className="pointer-events-none absolute -top-40 -left-32 h-96 w-96 rounded-full bg-sky-200/40 blur-3xl" />
            <div className="pointer-events-none absolute top-1/3 -right-40 h-96 w-96 rounded-full bg-rose-200/30 blur-3xl" />
            <div className="pointer-events-none absolute bottom-0 left-1/3 h-80 w-80 rounded-full bg-amber-100/40 blur-3xl" />

            <div className="relative z-[1] mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-10">
                <div className="grid grid-cols-12 gap-6">
                    {/* Left / main */}
                    <main className="col-span-12 space-y-5 lg:col-span-8">
                        {/* Greeting */}
                        <section className="relative overflow-hidden rounded-3xl border border-slate-200/70 bg-white/80 p-7 shadow-[0_20px_60px_-30px_rgba(30,41,90,0.35)] backdrop-blur">
                            <HeroJapanBackdrop />
                            <div className="relative flex items-start justify-between gap-6">
                                <div className="min-w-0">
                                    <div className="mb-3 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-slate-400">
                                        <Sun className="h-3.5 w-3.5 text-amber-400" />
                                        {today}
                                    </div>
                                    <h1 className="font-serif text-4xl leading-tight text-slate-900">
                                        {greeting}, <span className="italic text-indigo-900/90">{nameView}</span>
                                    </h1>
                                    <p className="mt-1.5 text-sm text-slate-400">おはようございます、{nameView}さん</p>
                                    <div className="mt-5 flex max-w-md items-center gap-2 rounded-2xl border border-amber-100 bg-amber-50/60 px-3.5 py-2.5 text-xs text-amber-900/80">
                                        <Quote className="h-3.5 w-3.5 shrink-0 text-amber-500" />
                                        <span className="italic">&ldquo;The quieter you become, the more you can hear.&rdquo;</span>
                                    </div>
                                </div>
                                <div className="flex shrink-0 flex-col items-end gap-3">
                                    <ProgressRing pct={ring.pct} completed={ring.completed} total={ring.total} />
                                </div>
                            </div>
                        </section>

                        {/* Stat cards */}
                        <section className="grid grid-cols-2 gap-3 rounded-2xl border border-slate-200/70 bg-white/80 p-4 shadow-sm backdrop-blur md:grid-cols-4">
                            {statsView.map((sc) => <StatCard key={sc.label} icon={sc.icon} tint={sc.tint} count={sc.count} label={sc.label} />)}
                        </section>

                        {/* Tasks */}
                        <section className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
                            <div className="flex items-center justify-between border-b border-slate-100 px-5 pt-4">
                                <nav className="flex gap-6 text-sm">
                                    <TabItem active>Today</TabItem>
                                    <TabItem>All</TabItem>
                                    <TabItem badge={overdueBadge ? String(overdueBadge) : undefined}>Overdue</TabItem>
                                    <TabItem>Follow-ups</TabItem>
                                    <TabItem>Recurring</TabItem>
                                </nav>
                                <button className="flex items-center gap-1 pb-3 text-sm text-slate-500" onClick={() => router.push(productPath(product, "assistant"))}>
                                    All Sources <ChevronDown className="h-4 w-4" />
                                </button>
                            </div>
                            <ul className="divide-y divide-slate-100">
                                {tasksView.map((t) => (
                                    <TaskRow key={t.id} title={t.title} tag={t.tag} source={<SourceGlyph kind={t.source} />} time={t.time} dot={t.dot}
                                        done={!!done[t.id]} starred={!!starred[t.id]}
                                        onToggle={() => toggle(setDone, t.id, "shinrai.home.done")}
                                        onStar={() => toggle(setStarred, t.id, "shinrai.home.star")} />
                                ))}
                            </ul>
                            <div className="flex items-center justify-between px-5 py-3 text-sm text-slate-500">
                                <button className="flex items-center gap-2 hover:text-slate-700" onClick={() => router.push(productPath(product, hasMail ? "calendar" : "approvals"))}>
                                    <Plus className="h-4 w-4" /> Add a task…
                                </button>
                                <div className="flex items-center gap-3">
                                    <Calendar className="h-4 w-4" />
                                    <Flag className="h-4 w-4" />
                                </div>
                            </div>
                        </section>

                        {/* Recent sources */}
                        <section>
                            <div className="mb-2 flex items-center justify-between">
                                <h3 className="text-sm font-semibold text-slate-700">Recent from your sources</h3>
                                <button className="text-sm text-indigo-500" onClick={() => router.push(productPath(product, "brain"))}>View all</button>
                            </div>
                            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                                {recentView.map((r) => (
                                    <SourceCard key={r.key} app={r.app} icon={<SourceGlyph kind={r.source} />} badge={r.badge} body={r.body} time={r.time} />
                                ))}
                            </div>
                        </section>
                    </main>

                    {/* Right sidebar */}
                    <aside className="col-span-12 space-y-4 lg:col-span-4">
                        <AskAssistant value={ask} onChange={setAsk} onSubmit={() => goAssistant()} onChip={(c) => goAssistant(c)} />

                        {/* A1 — real Today's Briefing (same component as the Assistant).
                            Clicking a line opens the Assistant already grounded on it. */}
                        <BriefingCard
                            briefing={briefing}
                            connectors={connectors}
                            loading={connectorsLoading}
                            locale={locale}
                            title={locale === "ja" ? "本日のブリーフィング" : "Today's briefing"}
                            emptyLabel={
                                locale === "ja"
                                    ? "本日、対応が必要な項目はありません。"
                                    : "Nothing needs you right now."
                            }
                            onItemClick={(item) => goAssistant(briefingText(item, locale))}
                        />

                        {/* A3 — the unified Action layer. The SAME component the
                            Email page and a future Task Center render: ordering,
                            lifecycle and explainability all come from the shared
                            service, so no surface re-decides what matters. */}
                        <ActionCenter
                            opts={connectorOpts}
                            locale={locale === "ja" ? "ja" : "en"}
                            limit={8}
                            title={locale === "ja" ? "あなたの作業" : "Your work"}
                        />

                        <Panel title="Daily Ritual" icon={<Wind className="h-4 w-4 text-slate-500" />}>
                            {RITUAL.map((r) => (
                                <RitualRow key={r.id} icon={r.icon} label={r.label} done={!!ritual[r.id]} onClick={() => toggle(setRitual, r.id, "shinrai.home.ritual")} />
                            ))}
                            <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                                <div className="h-full rounded-full bg-gradient-to-r from-emerald-400 to-sky-400 transition-all" style={{ width: `${(ritualDone / RITUAL.length) * 100}%` }} />
                            </div>
                            <p className="mt-1.5 text-[11px] text-slate-400">{ritualDone} of {RITUAL.length} · a calm start 🌿</p>
                        </Panel>

                        <Panel title="Your Focus" icon={<CheckCircle2 className="h-4 w-4 text-slate-500" />}>
                            {focusView.map((f, i) => <FocusItem key={i} title={f.title} time={f.time} color={f.color} />)}
                            <button className="mt-2 inline-flex items-center gap-1 text-sm text-indigo-500" onClick={() => router.push(productPath(product, hasMail ? "calendar" : "approvals"))}>
                                View full schedule <ArrowUpRight className="h-3.5 w-3.5" />
                            </button>
                        </Panel>

                        <MoodCheck value={mood} onSelect={(i) => { setMood(i); writeLocal("shinrai.home.mood", i); }} />

                        <Panel title="Quick Add" icon={<Pencil className="h-4 w-4 text-slate-500" />}>
                            <div className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2">
                                <input value={ask} onChange={(e) => setAsk(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") goAssistant(); }} className="w-full text-sm outline-none placeholder:text-slate-400" placeholder="Add a task…" />
                                <button className="grid h-6 w-6 place-items-center rounded-md bg-indigo-500 text-white" onClick={() => goAssistant()} aria-label="Add">
                                    <Plus className="h-4 w-4" />
                                </button>
                            </div>
                        </Panel>

                        <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-gradient-to-br from-indigo-50 via-white to-rose-50 p-5 text-center">
                            <div className="pointer-events-none absolute inset-0 bg-cover bg-center opacity-25" style={{ backgroundImage: `url(${BG})` }} />
                            <p className="relative font-serif text-lg italic text-slate-700">Breathe. You have time.</p>
                            <p className="relative mt-1 text-xs text-slate-500">One thing at a time.</p>
                        </div>
                    </aside>
                </div>
            </div>
        </div>
    );
}

/* ── building blocks (verbatim classes from Home Presets) ───────────────── */
function ProgressRing({ pct, completed, total }: { pct: number; completed: number; total: number }) {
    const r = 34;
    const c = 2 * Math.PI * r;
    const off = c - (pct / 100) * c;
    return (
        <div className="relative grid h-24 w-24 place-items-center">
            <svg viewBox="0 0 80 80" className="h-24 w-24 -rotate-90">
                <circle cx="40" cy="40" r={r} strokeWidth="6" className="stroke-slate-100" fill="none" />
                <circle cx="40" cy="40" r={r} strokeWidth="6" fill="none" strokeLinecap="round" stroke="url(#ringGrad)" strokeDasharray={c} strokeDashoffset={off} />
                <defs>
                    <linearGradient id="ringGrad" x1="0" y1="0" x2="1" y2="1">
                        <stop offset="0%" stopColor="#6366f1" />
                        <stop offset="100%" stopColor="#ec4899" />
                    </linearGradient>
                </defs>
            </svg>
            <div className="absolute inset-0 grid place-items-center text-center">
                <div>
                    <div className="text-lg font-semibold text-slate-800">{pct}%</div>
                    <div className="text-[10px] text-slate-400">{completed}/{total} done</div>
                </div>
            </div>
        </div>
    );
}

function AskAssistant({ value, onChange, onSubmit, onChip }: { value: string; onChange: (v: string) => void; onSubmit: () => void; onChip: (c: string) => void }) {
    return (
        <div className="relative overflow-hidden rounded-2xl border border-slate-200/70 bg-gradient-to-br from-indigo-900 via-indigo-800 to-slate-900 p-5 text-white shadow-sm">
            <div className="pointer-events-none absolute -top-16 -right-10 h-40 w-40 rounded-full bg-indigo-400/25 blur-2xl" />
            <div className="pointer-events-none absolute -bottom-20 -left-10 h-40 w-40 rounded-full bg-rose-400/15 blur-3xl" />
            <div className="relative flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-[0.15em] text-indigo-200/80">
                <Sparkles className="h-3.5 w-3.5" /> Assistant
            </div>
            <p className="relative mt-3 font-serif text-xl leading-snug text-white">
                &ldquo;Summarise my inbox and draft replies to anything urgent.&rdquo;
            </p>
            <p className="relative mt-2 text-xs text-indigo-200/70">Ask across mail, calendar, docs &amp; meetings.</p>
            <div className="relative mt-4 flex items-center gap-2 rounded-xl bg-white/10 p-1.5 pl-3 ring-1 ring-white/10 backdrop-blur">
                <MessageSquare className="h-4 w-4 text-indigo-200/80" />
                <input value={value} onChange={(e) => onChange(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") onSubmit(); }} placeholder="Ask Shinrai…" className="flex-1 bg-transparent text-sm text-white outline-none placeholder:text-indigo-200/60" />
                <button className="grid h-8 w-8 place-items-center rounded-lg bg-white text-indigo-900 shadow-md transition hover:scale-105" onClick={onSubmit} aria-label="Ask">
                    <ArrowUpRight className="h-4 w-4" />
                </button>
            </div>
            <div className="relative mt-3 flex flex-wrap gap-1.5">
                {["Today's brief", "Draft reply", "Prep for 2 PM"].map((c) => (
                    <button key={c} onClick={() => onChip(c)} className="rounded-full border border-white/15 bg-white/5 px-2.5 py-1 text-[11px] text-indigo-100 hover:bg-white/10">
                        {c}
                    </button>
                ))}
            </div>
        </div>
    );
}

function RitualRow({ icon, label, done, onClick }: { icon: ReactNode; label: string; done?: boolean; onClick: () => void }) {
    return (
        <button onClick={onClick} className="flex w-full items-center gap-2.5 text-left text-sm">
            <span className={`grid h-6 w-6 place-items-center rounded-full ${done ? "bg-emerald-100 text-emerald-600" : "bg-slate-100 text-slate-400"}`}>{icon}</span>
            <span className={done ? "text-slate-400 line-through" : "text-slate-700"}>{label}</span>
        </button>
    );
}

function MoodCheck({ value, onSelect }: { value: number; onSelect: (i: number) => void }) {
    const moods = ["😌", "🙂", "😐", "😕", "😩"];
    return (
        <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
            <div className="mb-3 flex items-center justify-between">
                <div className="text-sm font-semibold text-slate-700">How&apos;s your energy?</div>
                <span className="text-[11px] text-slate-400">now</span>
            </div>
            <div className="flex items-center justify-between">
                {moods.map((m, i) => (
                    <button key={i} onClick={() => onSelect(i)} className={`grid h-10 w-10 place-items-center rounded-full text-xl transition hover:scale-110 ${value === i ? "bg-gradient-to-br from-amber-100 to-rose-100 ring-2 ring-amber-300" : "hover:bg-slate-50"}`}>
                        {m}
                    </button>
                ))}
            </div>
        </div>
    );
}

function StatCard({ icon, tint, count, label }: { icon: ReactNode; tint: string; count: string; label: string }) {
    return (
        <div className="flex items-center gap-3 rounded-xl p-2 transition hover:bg-slate-50/70">
            <div className={`grid h-10 w-10 place-items-center rounded-full ${tint} ring-1 ring-white`}>{icon}</div>
            <div>
                <div className="text-lg font-semibold text-slate-800">{count}</div>
                <div className="text-xs text-slate-500">{label}</div>
                <a className="text-[11px] text-indigo-500">View all →</a>
            </div>
        </div>
    );
}

function TabItem({ children, active, badge }: { children: ReactNode; active?: boolean; badge?: string }) {
    return (
        <button className={`relative pb-3 text-sm ${active ? "font-semibold text-indigo-600" : "text-slate-500"}`}>
            <span className="inline-flex items-center gap-1.5">
                {children}
                {badge && <span className="rounded-full bg-red-500 px-1.5 text-[10px] text-white">{badge}</span>}
            </span>
            {active && <span className="absolute -bottom-px left-0 right-0 h-0.5 rounded bg-indigo-500" />}
        </button>
    );
}

function TaskRow({ title, tag, source, time, dot, done, starred, onToggle, onStar }: { title: string; tag: { label: string; color: string }; source: ReactNode; time: string; dot?: string; done?: boolean; starred?: boolean; onToggle: () => void; onStar: () => void }) {
    return (
        <li className="group flex items-center gap-4 px-5 py-3 transition hover:bg-slate-50/70">
            <button
                type="button"
                role="checkbox"
                aria-checked={!!done}
                aria-label={done ? "Mark task incomplete" : "Mark task complete"}
                onClick={onToggle}
                className={`grid h-4 w-4 shrink-0 place-items-center rounded-full border transition-colors ${
                    done
                        ? "border-[var(--accent)] bg-[var(--accent)] text-white"
                        : "border-[var(--line)] bg-[var(--surface)] hover:border-[var(--accent)]"
                }`}
            >
                {done ? <Check className="h-3 w-3" strokeWidth={2.5} aria-hidden /> : null}
            </button>
            <div className="flex flex-1 items-center gap-2">
                <span className={`text-sm ${done ? "text-slate-400 line-through" : "text-slate-800"}`}>{title}</span>
                <span className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${tag.color}`}>{tag.label}</span>
            </div>
            <span className="grid h-6 w-6 place-items-center rounded-md bg-slate-50 ring-1 ring-slate-100">{source}</span>
            <span className="w-24 text-right text-sm text-slate-500">{time}</span>
            {dot ? <span className={`h-2 w-2 rounded-full ${dot}`} /> : <span className="w-2" />}
            <button onClick={onStar} aria-label="Star"><Star className={`h-4 w-4 transition ${starred ? "fill-amber-400 text-amber-400" : "text-slate-300 group-hover:text-amber-400"}`} /></button>
        </li>
    );
}

function SourceCard({ app, icon, badge, body, time }: { app: string; icon: ReactNode; badge: string; body: string; time: string }) {
    return (
        <div className="group rounded-xl border border-slate-200 bg-white/80 p-3 shadow-sm backdrop-blur transition hover:-translate-y-0.5 hover:shadow-md">
            <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-sm font-medium text-slate-700">{icon}{app}</span>
                <span className="rounded-md bg-indigo-50 px-1.5 text-[11px] text-indigo-600">{badge}</span>
            </div>
            <p className="mt-2 line-clamp-2 text-sm text-slate-600">{body}</p>
            {time ? <p className="mt-2 text-[11px] text-slate-400">{time}</p> : null}
        </div>
    );
}

function Panel({ title, icon, children }: { title: string; icon?: ReactNode; children: ReactNode }) {
    return (
        <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">
                {icon}
                {title}
            </div>
            <div className="space-y-2">{children}</div>
        </div>
    );
}

function FocusItem({ title, time, color }: { title: string; time: string; color: string }) {
    return (
        <div className="flex items-center justify-between text-sm">
            <span className="min-w-0 truncate text-slate-700">{title}</span>
            <span className={`inline-flex shrink-0 items-center gap-1 font-medium ${color}`}>
                {time} <span className={`h-1.5 w-1.5 rounded-full ${color.replace("text-", "bg-")}`} />
            </span>
        </div>
    );
}

/* Custom hand-drawn Japan-themed stat icons (verbatim from Home Presets) */
function TorriIcon() {
    return (
        <svg viewBox="0 0 24 24" className="h-5 w-5 text-red-500" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
            <path d="M3 6c3 1.5 15 1.5 18 0" /><path d="M2.5 8.5h19" /><path d="M6 8.5V20M18 8.5V20" /><path d="M7.5 12h9" />
        </svg>
    );
}
function LanternIcon() {
    return (
        <svg viewBox="0 0 24 24" className="h-5 w-5 text-amber-500" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
            <path d="M12 2v2M12 20v2" /><rect x="6" y="5" width="12" height="14" rx="6" /><path d="M6 9h12M6 15h12" />
        </svg>
    );
}
function KoiIcon() {
    return (
        <svg viewBox="0 0 24 24" className="h-5 w-5 text-sky-500" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
            <path d="M3 12c3-5 9-5 12 0-3 5-9 5-12 0Z" /><path d="M15 12l6-3v6l-6-3Z" /><circle cx="7" cy="12" r="1" fill="currentColor" />
        </svg>
    );
}
function BambooIcon() {
    return (
        <svg viewBox="0 0 24 24" className="h-5 w-5 text-emerald-500" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
            <path d="M9 3v18M15 3v18" /><path d="M8 7h2M8 12h2M8 17h2M14 7h2M14 12h2M14 17h2" /><path d="M9 5c2-2 4-2 6 0M9 19c2 2 4 2 6 0" />
        </svg>
    );
}
