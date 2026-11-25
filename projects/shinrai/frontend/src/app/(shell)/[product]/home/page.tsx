"use client";

/**
 * Home — the daily overview cockpit.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Layout and visuals follow `Homepage Presets/src/routes/index.tsx` (the design source of truth) inside the SHINRAI app shell.
 * EVERYTHING on it is real data: calendar, actions, approvals, the inbox and its briefing, files and chats, each fail-soft and each
 * shown as it arrives. It used to fall back to a demo seed (invented counts, a made-up name, tasks like "Reply to Arjun about Q2
 * proposal") whenever a source was empty or still loading; now an empty source is an honest zero, and a source still on its way is
 * a skeleton. What the numbers and tabs mean is defined and tested in `lib/homeView.ts`. The soft self-care tiles (Ritual, Mood)
 * are personal and live in localStorage — they are not work data and never pretend to be.
 */
import { useApp } from "@/lib/app-context";
import { BriefingCard, briefingAsk, useConnectorData } from "@/components/connectors/ConnectorSurfaces";
import { ActionCenter } from "@/components/actions/ActionSurfaces";
import {
    fetchInboxBriefing, listActions, listApprovals, listCalendarEvents, listChats, listFiles, listInboxThreads,
    type Action, type ApiOptions, type ApprovalRow, type CalendarEventSummary, type ChatRow,
    type FileRow, type InboxBriefing, type InboxThreadSummary,
} from "@/lib/coreClient";
import { buildHomeView, tasksFor, whenLabel, type HomeTab, type HomeTask } from "@/lib/homeView";
import { productPath } from "@/lib/product-routes";
import { nameFromToken } from "@/lib/sessionName";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
    Sun, Sparkles, CheckCircle2, Plus, Pencil, Wind,
    Coffee, Moon, ArrowUpRight, Quote, MessageSquare, Stamp, Check, ChevronRight,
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

interface RecentRow { key: string; app: string; source: SourceKind; badge: string; body: string; time: string; }

/* ── helpers ────────────────────────────────────────────────────────────── */
function readLocal<T>(key: string, fallback: T): T {
    if (typeof window === "undefined") return fallback;
    try { const raw = localStorage.getItem(key); return raw ? (JSON.parse(raw) as T) : fallback; } catch { return fallback; }
}
function writeLocal(key: string, value: unknown) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* ignore */ } }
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

/** Which sources have answered (success or failure): a section shows a skeleton until its source has. */
type SourceKey = "mail" | "briefing" | "calendar" | "approvals" | "actions" | "files" | "chats";
const NONE_LOADED: Record<SourceKey, boolean> = { mail: false, briefing: false, calendar: false, approvals: false, actions: false, files: false, chats: false };

export default function HomeOverview() {
    const { session, product, locale } = useApp();
    const ja = locale === "ja";
    const t = (en: string, jp: string) => (ja ? jp : en);
    // Memoized: ActionCenter's fetch depends on this object, so a fresh one every render refetched in a loop.
    const connectorOpts = useMemo(
        () => (session && product !== "education" ? { token: session.token, product, locale } : null),
        [session, product, locale],
    );
    // A1 — the normalized briefing/connector abstraction (fail-soft).
    const {
        briefing,
        connectors,
        loading: connectorsLoading,
    } = useConnectorData(connectorOpts);
    const router = useRouter();
    const cancelled = useRef(false);

    const [inbox, setInbox] = useState<InboxThreadSummary[]>([]);
    const [inboxBriefing, setInboxBriefing] = useState<InboxBriefing | null>(null);
    const [events, setEvents] = useState<CalendarEventSummary[]>([]);
    const [actions, setActions] = useState<Action[]>([]);
    const [approvals, setApprovals] = useState<ApprovalRow[]>([]);
    const [files, setFiles] = useState<FileRow[]>([]);
    const [chats, setChats] = useState<ChatRow[]>([]);
    const [loaded, setLoaded] = useState<Record<SourceKey, boolean>>(NONE_LOADED);
    const [tab, setTab] = useState<HomeTab>("today");
    const [now, setNow] = useState(() => Date.now());

    const [ritual, setRitual] = useState<Record<string, boolean>>(() => readLocal("shinrai.home.ritual", { pages: true, breathe: true }));
    const [mood, setMood] = useState<number>(() => readLocal("shinrai.home.mood", 1));
    const [ask, setAsk] = useState("");

    const hasMail = product !== "education";

    // Each source is shown the moment it answers — the page does not wait for the slowest one.
    const load = useCallback(() => {
        if (!session || product === "education") return;
        const opts: ApiOptions = { token: session.token, product, locale };
        const d = new Date();
        const start = new Date(d.getFullYear(), d.getMonth(), d.getDate()).toISOString();
        const end = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1).toISOString();
        const run = <T,>(key: SourceKey, p: Promise<T>, set: (v: T) => void) => {
            p.then((v) => { if (!cancelled.current) set(v); })
                .catch(() => { /* a failed source is an empty one; its skeleton still clears */ })
                .finally(() => { if (!cancelled.current) setLoaded((l) => (l[key] ? l : { ...l, [key]: true })); });
        };
        run("mail", hasMail ? listInboxThreads(opts, 50, "inbox") : Promise.resolve([] as InboxThreadSummary[]), setInbox);
        run("briefing", hasMail ? fetchInboxBriefing(opts) : Promise.resolve(null), setInboxBriefing);
        run("calendar", hasMail ? listCalendarEvents(opts, start, end) : Promise.resolve([] as CalendarEventSummary[]), setEvents);
        run("actions", listActions(opts, { status: ["suggested", "accepted", "scheduled"], limit: 100 }), setActions);
        run("approvals", listApprovals(opts, "pending"), setApprovals);
        run("files", listFiles(opts), setFiles);
        run("chats", listChats(opts), setChats);
    }, [session, product, locale, hasMail]);

    useEffect(() => {
        cancelled.current = false;
        void load();
        // keep it current while the page is open: refresh each minute (and the clock the overdue/today rules read)
        const timer = window.setInterval(() => {
            if (document.visibilityState === "visible") {
                setNow(Date.now());
                void load();
            }
        }, 60_000);
        return () => { cancelled.current = true; window.clearInterval(timer); };
    }, [load]);

    /* ── derive: all of it from real data (lib/homeView.ts) ─────────────── */
    const view = useMemo(
        () => buildHomeView({ now, events, actions, approvals, inbox, briefing: inboxBriefing }),
        [now, events, actions, approvals, inbox, inboxBriefing],
    );
    const counting = !(loaded.mail && loaded.briefing && loaded.calendar && loaded.actions && loaded.approvals);
    const rows = tasksFor(view, tab);

    const recent = useMemo<RecentRow[]>(() => {
        const out: RecentRow[] = [];
        if (inbox[0]) out.push({ key: "gmail", app: "Gmail", source: "gmail", badge: inboxBriefing?.unread ? `${inboxBriefing.unread} unread` : "inbox", body: `${fromName(inbox[0].from)} · ${inbox[0].subject}`, time: ago(inbox[0].date) });
        const nextEv = events.filter((e) => new Date(e.starts_at).getTime() >= now).sort((a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime())[0] || events[0];
        if (nextEv) out.push({ key: "gcal", app: "Google Calendar", source: "gcal", badge: events.length ? `${events.length} today` : "today", body: `${nextEv.title} · ${whenLabel(new Date(nextEv.starts_at).getTime(), now, ja ? "ja" : "en")}`, time: "" });
        if (approvals[0]) out.push({ key: "appr", app: "Approvals", source: "approval", badge: `${approvals.length} pending`, body: approvals[0].title || approvals[0].summary || "Waiting on you", time: ago(approvals[0].created_at) });
        if (files[0]) out.push({ key: "file", app: "Files", source: "gdrive", badge: "updated", body: files[0].name, time: ago(files[0].created_at) });
        if (chats[0] && out.length < 4) out.push({ key: "chat", app: "Assistant", source: "chat", badge: "recent", body: chats[0].title || chats[0].last_turn_preview || "Conversation", time: ago(chats[0].updated_at) });
        return out.slice(0, 4);
    }, [inbox, inboxBriefing, events, approvals, files, chats, now, ja]);

    const ritualDone = RITUAL.filter((r) => ritual[r.id]).length;
    const name = session ? nameFromToken(session.token) : "";
    const hour = new Date(now).getHours();
    const greeting = ja
        ? hour < 12 ? "おはようございます" : hour < 18 ? "こんにちは" : "こんばんは"
        : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
    const today = new Date(now).toLocaleDateString(ja ? "ja-JP" : "en-US", { weekday: "long", month: "long", day: "numeric" });
    const gmailConnected = connectors?.find((c) => c.id === "gmail")?.connected ?? null;

    const toggle = (setter: React.Dispatch<React.SetStateAction<Record<string, boolean>>>, key: string, storeKey: string) =>
        setter((prev) => { const next = { ...prev, [key]: !prev[key] }; writeLocal(storeKey, next); return next; });
    const goAssistant = (q?: string) => {
        const text = (q ?? ask).trim();
        if (text) { try { sessionStorage.setItem("shinrai.composer.prefill", text); } catch { /* ignore */ } }
        router.push(productPath(product, "assistant"));
    };
    const openTask = (task: HomeTask) => {
        const to = task.target.to;
        if (to === "assistant") return goAssistant(task.target.prefill);
        const base = productPath(product, to);
        router.push(task.target.thread ? `${base}?thread=${encodeURIComponent(task.target.thread)}` : base);
    };

    // Chips that are true for today: no "Prep for 2 PM" unless there is a 2 PM.
    const nextEvent = view.focus.find((f) => f.kind === "event");
    const chips = [
        t("Today's brief", "今日のブリーフィング"),
        ...(view.stats.needsReply > 0 ? [t("Draft reply", "返信を下書き")] : []),
        ...(nextEvent && nextEvent.at !== null ? [t(`Prep for ${whenLabel(nextEvent.at, now, "en")}`, `${whenLabel(nextEvent.at, now, "ja")} の準備`)] : []),
    ];

    const stat = (n: number) => (counting ? "–" : String(n));

    if (product === "education") {
        return <EducationHomePage />;
    }

    return (
        <div className="relative h-full overflow-y-auto text-slate-800">
            {/* Faded background art */}
            <div className="pointer-events-none absolute inset-0 bg-cover bg-top opacity-[0.16]" style={{ backgroundImage: `url(${BG})` }} />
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
                                        {greeting}
                                        {name ? <>, <span className="italic text-indigo-900/90">{name}</span></> : null}
                                    </h1>
                                    <p className="mt-1.5 text-sm text-slate-400">
                                        {counting
                                            ? " "
                                            : view.stats.overdue > 0
                                              ? t(`${view.stats.overdue} overdue · ${view.stats.dueToday} still ahead today`, `期限切れ ${view.stats.overdue} 件 · 今日の残り ${view.stats.dueToday} 件`)
                                              : view.stats.dueToday > 0 || view.stats.needsReply > 0
                                                ? t(`${view.stats.dueToday} still ahead today · ${view.stats.needsReply} awaiting your reply`, `今日の残り ${view.stats.dueToday} 件 · 返信待ち ${view.stats.needsReply} 件`)
                                                : t("Nothing needs you right now.", "今、対応が必要なものはありません。")}
                                    </p>
                                    <div className="mt-5 flex max-w-md items-center gap-2 rounded-2xl border border-amber-100 bg-amber-50/60 px-3.5 py-2.5 text-xs text-amber-900/80">
                                        <Quote className="h-3.5 w-3.5 shrink-0 text-amber-500" />
                                        <span className="italic">&ldquo;The quieter you become, the more you can hear.&rdquo;</span>
                                    </div>
                                </div>
                                <div className="flex shrink-0 flex-col items-end gap-3">
                                    <ProgressRing done={view.ring.done} total={view.ring.total} loading={!loaded.calendar} t={t} />
                                </div>
                            </div>
                        </section>

                        {/* Stat cards: each opens the thing it counts */}
                        <section className="grid grid-cols-2 gap-3 rounded-2xl border border-slate-200/70 bg-white/80 p-4 shadow-sm backdrop-blur md:grid-cols-4">
                            <StatCard icon={<TorriIcon />} tint="bg-red-50" count={stat(view.stats.overdue)} label={t("Overdue", "期限切れ")} onClick={() => setTab("overdue")} />
                            <StatCard icon={<LanternIcon />} tint="bg-amber-50" count={stat(view.stats.dueToday)} label={t("Due today", "今日の予定")} onClick={() => setTab("today")} />
                            <StatCard icon={<KoiIcon />} tint="bg-sky-50" count={stat(view.stats.needsReply)} label={t("Needs reply", "要返信")} onClick={() => router.push(productPath(product, "email"))} />
                            <StatCard icon={<BambooIcon />} tint="bg-emerald-50" count={stat(view.stats.openLoops)} label={t("Open loops", "未完了")} onClick={() => router.push(productPath(product, "approvals"))} />
                        </section>

                        {/* Tasks */}
                        <section className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
                            <div className="flex items-center justify-between border-b border-slate-100 px-5 pt-4">
                                <nav className="flex gap-6 text-sm" role="tablist" aria-label={t("Tasks", "タスク")}>
                                    <TabItem active={tab === "today"} onClick={() => setTab("today")} badge={!counting && view.counts.today ? String(view.counts.today) : undefined} tone="slate">{t("Today", "今日")}</TabItem>
                                    <TabItem active={tab === "all"} onClick={() => setTab("all")}>{t("All", "すべて")}</TabItem>
                                    <TabItem active={tab === "overdue"} onClick={() => setTab("overdue")} badge={!counting && view.counts.overdue ? String(view.counts.overdue) : undefined}>{t("Overdue", "期限切れ")}</TabItem>
                                    <TabItem active={tab === "reply"} onClick={() => setTab("reply")} badge={!counting && view.counts.reply ? String(view.counts.reply) : undefined} tone="slate">{t("Needs reply", "要返信")}</TabItem>
                                </nav>
                                <button className="flex items-center gap-1 pb-3 text-sm text-slate-500 hover:text-slate-700" onClick={() => router.push(productPath(product, "assistant"))}>
                                    {t("Ask Assistant", "アシスタントに聞く")} <ChevronRight className="h-4 w-4" />
                                </button>
                            </div>
                            {counting && rows.length === 0 ? (
                                <ul className="divide-y divide-slate-100" aria-busy="true" aria-label={t("Loading", "読み込み中")}>
                                    {[0, 1, 2].map((i) => <li key={i} className="flex items-center gap-4 px-5 py-4"><span className="h-4 w-4 rounded-full bg-slate-100" /><span className="h-3 flex-1 animate-pulse rounded bg-slate-100" /><span className="h-3 w-16 animate-pulse rounded bg-slate-100" /></li>)}
                                </ul>
                            ) : rows.length === 0 ? (
                                <div className="px-5 py-10 text-center text-sm text-slate-400">
                                    {tab === "overdue" ? t("Nothing is overdue.", "期限切れはありません。")
                                        : tab === "reply" ? t("No replies are waiting on you.", "返信待ちはありません。")
                                        : tab === "today" ? t("Nothing is scheduled for today.", "今日の予定はありません。")
                                        : t("Nothing here yet.", "まだありません。")}
                                    {hasMail && gmailConnected === false && (
                                        <button className="mt-3 block w-full text-indigo-500 hover:underline" onClick={() => router.push(productPath(product, "email"))}>
                                            {t("Connect your mail and calendar to see replies and meetings here", "メールとカレンダーを接続すると、返信や予定がここに表示されます")}
                                        </button>
                                    )}
                                </div>
                            ) : (
                                <ul className="divide-y divide-slate-100">
                                    {rows.map((task) => (
                                        <TaskRow key={task.id} task={task} now={now} ja={ja} onOpen={() => openTask(task)} />
                                    ))}
                                </ul>
                            )}
                            <div className="flex items-center justify-between px-5 py-3 text-sm text-slate-500">
                                <button className="flex items-center gap-2 hover:text-slate-700" onClick={() => router.push(productPath(product, hasMail ? "calendar" : "approvals"))}>
                                    <Plus className="h-4 w-4" /> {hasMail ? t("Add to calendar", "予定を追加") : t("Open approvals", "承認を開く")}
                                </button>
                                <span className="text-xs text-slate-400">{rows.length > 0 ? t(`${rows.length} shown`, `${rows.length} 件`) : ""}</span>
                            </div>
                        </section>

                        {/* Recent sources */}
                        <section>
                            <div className="mb-2 flex items-center justify-between">
                                <h3 className="text-sm font-semibold text-slate-700">{t("Recent from your sources", "最近の更新")}</h3>
                                <button className="text-sm text-indigo-500" onClick={() => router.push(productPath(product, "brain"))}>{t("View all", "すべて見る")}</button>
                            </div>
                            {recent.length === 0 && !(loaded.mail && loaded.files && loaded.chats && loaded.calendar) ? (
                                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4" aria-busy="true">
                                    {[0, 1, 2, 3].map((i) => <div key={i} className="h-24 animate-pulse rounded-xl border border-slate-200 bg-white/70" />)}
                                </div>
                            ) : recent.length === 0 ? (
                                <p className="rounded-xl border border-dashed border-slate-200 bg-white/60 px-4 py-6 text-center text-sm text-slate-400">{t("No recent activity yet.", "最近の更新はまだありません。")}</p>
                            ) : (
                                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                                    {recent.map((r) => (
                                        <SourceCard key={r.key} app={r.app} icon={<SourceGlyph kind={r.source} />} badge={r.badge} body={r.body} time={r.time} />
                                    ))}
                                </div>
                            )}
                        </section>
                    </main>

                    {/* Right sidebar */}
                    <aside className="col-span-12 space-y-4 lg:col-span-4">
                        <AskAssistant value={ask} onChange={setAsk} onSubmit={() => goAssistant()} onChip={(c) => goAssistant(c)} chips={chips} t={t} />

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
                            onItemClick={(item) => goAssistant(briefingAsk(item, locale))}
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

                        <Panel title={t("Your focus", "フォーカス")} icon={<CheckCircle2 className="h-4 w-4 text-slate-500" />}>
                            {!loaded.calendar && !loaded.approvals ? (
                                <div className="h-5 animate-pulse rounded bg-slate-100" aria-busy="true" />
                            ) : view.focus.length === 0 ? (
                                <p className="text-sm text-slate-400">{t("A clear day: nothing scheduled and nothing waiting.", "予定も待機中の項目もありません。")}</p>
                            ) : (
                                view.focus.map((f) => (
                                    <FocusItem key={f.id} title={f.title} time={f.kind === "event" ? whenLabel(f.at, now, ja ? "ja" : "en") : t("Waiting", "待機中")} color={f.overdue ? "text-red-500" : f.urgent ? "text-amber-500" : "text-blue-500"} onClick={() => openTask(f)} />
                                ))
                            )}
                            <button className="mt-2 inline-flex items-center gap-1 text-sm text-indigo-500" onClick={() => router.push(productPath(product, hasMail ? "calendar" : "approvals"))}>
                                {t("View full schedule", "予定をすべて見る")} <ArrowUpRight className="h-3.5 w-3.5" />
                            </button>
                        </Panel>

                        <Panel title={t("Daily ritual", "毎日の習慣")} icon={<Wind className="h-4 w-4 text-slate-500" />}>
                            {RITUAL.map((r) => (
                                <RitualRow key={r.id} icon={r.icon} label={r.label} done={!!ritual[r.id]} onClick={() => toggle(setRitual, r.id, "shinrai.home.ritual")} />
                            ))}
                            <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                                <div className="h-full rounded-full bg-gradient-to-r from-emerald-400 to-sky-400 transition-all" style={{ width: `${(ritualDone / RITUAL.length) * 100}%` }} />
                            </div>
                            <p className="mt-1.5 text-[11px] text-slate-400">{ritualDone} of {RITUAL.length} · {t("saved on this device", "この端末に保存")}</p>
                        </Panel>

                        <MoodCheck value={mood} onSelect={(i) => { setMood(i); writeLocal("shinrai.home.mood", i); }} t={t} />

                        <Panel title={t("Quick add", "クイック追加")} icon={<Pencil className="h-4 w-4 text-slate-500" />}>
                            <div className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2">
                                <input value={ask} onChange={(e) => setAsk(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") goAssistant(); }} className="w-full text-sm outline-none placeholder:text-slate-400" placeholder={t("Tell the Assistant what to add…", "追加したい内容をアシスタントに…")} />
                                <button className="grid h-6 w-6 place-items-center rounded-md bg-indigo-500 text-white" onClick={() => goAssistant()} aria-label={t("Send to Assistant", "アシスタントへ送る")}>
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

/* ── building blocks ────────────────────────────────────────────────────── */
function ProgressRing({ done, total, loading, t }: { done: number; total: number; loading: boolean; t: (en: string, jp: string) => string }) {
    const r = 34;
    const c = 2 * Math.PI * r;
    const pct = total > 0 ? Math.round((done / total) * 100) : 0;
    const off = c - (pct / 100) * c;
    return (
        <div className="relative grid h-24 w-24 place-items-center" role="img" aria-label={total > 0 ? t(`${done} of ${total} of today's events done`, `今日の予定 ${total} 件中 ${done} 件終了`) : t("No events today", "今日の予定はありません")}>
            <svg viewBox="0 0 80 80" className="h-24 w-24 -rotate-90">
                <circle cx="40" cy="40" r={r} strokeWidth="6" className="stroke-slate-100" fill="none" />
                {!loading && total > 0 && <circle cx="40" cy="40" r={r} strokeWidth="6" fill="none" strokeLinecap="round" stroke="url(#ringGrad)" strokeDasharray={c} strokeDashoffset={off} />}
                <defs>
                    <linearGradient id="ringGrad" x1="0" y1="0" x2="1" y2="1">
                        <stop offset="0%" stopColor="#6366f1" />
                        <stop offset="100%" stopColor="#ec4899" />
                    </linearGradient>
                </defs>
            </svg>
            <div className="absolute inset-0 grid place-items-center text-center">
                <div>
                    {loading ? (
                        <div className="text-lg font-semibold text-slate-300">–</div>
                    ) : total > 0 ? (
                        <>
                            <div className="text-lg font-semibold text-slate-800">{pct}%</div>
                            <div className="text-[10px] text-slate-400">{done}/{total} {t("events", "予定")}</div>
                        </>
                    ) : (
                        <div className="px-2 text-[10px] leading-tight text-slate-400">{t("No events today", "今日の予定なし")}</div>
                    )}
                </div>
            </div>
        </div>
    );
}

function AskAssistant({ value, onChange, onSubmit, onChip, chips, t }: { value: string; onChange: (v: string) => void; onSubmit: () => void; onChip: (c: string) => void; chips: string[]; t: (en: string, jp: string) => string }) {
    return (
        <div className="relative overflow-hidden rounded-2xl border border-slate-200/70 bg-gradient-to-br from-indigo-900 via-indigo-800 to-slate-900 p-5 text-white shadow-sm">
            <div className="pointer-events-none absolute -top-16 -right-10 h-40 w-40 rounded-full bg-indigo-400/25 blur-2xl" />
            <div className="pointer-events-none absolute -bottom-20 -left-10 h-40 w-40 rounded-full bg-rose-400/15 blur-3xl" />
            <div className="relative flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-[0.15em] text-indigo-200/80">
                <Sparkles className="h-3.5 w-3.5" /> {t("Assistant", "アシスタント")}
            </div>
            <p className="relative mt-3 font-serif text-xl leading-snug text-white">
                &ldquo;{t("Summarise my inbox and draft replies to anything urgent.", "受信トレイを要約し、緊急のものには返信を下書きして。")}&rdquo;
            </p>
            <p className="relative mt-2 text-xs text-indigo-200/70">{t("Ask across mail, calendar, docs & meetings.", "メール・予定・文書・会議をまたいで質問できます。")}</p>
            <div className="relative mt-4 flex items-center gap-2 rounded-xl bg-white/10 p-1.5 pl-3 ring-1 ring-white/10 backdrop-blur">
                <MessageSquare className="h-4 w-4 text-indigo-200/80" />
                <input value={value} onChange={(e) => onChange(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") onSubmit(); }} placeholder={t("Ask Shinrai…", "SHINRAI に聞く…")} className="flex-1 bg-transparent text-sm text-white outline-none placeholder:text-indigo-200/60" />
                <button className="grid h-8 w-8 place-items-center rounded-lg bg-white text-indigo-900 shadow-md transition hover:scale-105" onClick={onSubmit} aria-label={t("Ask", "送信")}>
                    <ArrowUpRight className="h-4 w-4" />
                </button>
            </div>
            <div className="relative mt-3 flex flex-wrap gap-1.5">
                {chips.map((c) => (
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

function MoodCheck({ value, onSelect, t }: { value: number; onSelect: (i: number) => void; t: (en: string, jp: string) => string }) {
    const moods = ["😌", "🙂", "😐", "😕", "😩"];
    return (
        <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
            <div className="mb-3 flex items-center justify-between">
                <div className="text-sm font-semibold text-slate-700">{t("How's your energy?", "今日の調子は？")}</div>
                <span className="text-[11px] text-slate-400">{t("saved on this device", "この端末に保存")}</span>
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

function StatCard({ icon, tint, count, label, onClick }: { icon: ReactNode; tint: string; count: string; label: string; onClick: () => void }) {
    return (
        <button type="button" onClick={onClick} className="flex items-center gap-3 rounded-xl p-2 text-left transition hover:bg-slate-50/70">
            <div className={`grid h-10 w-10 place-items-center rounded-full ${tint} ring-1 ring-white`}>{icon}</div>
            <div>
                <div className="text-lg font-semibold text-slate-800 tabular-nums">{count}</div>
                <div className="text-xs text-slate-500">{label}</div>
                <span className="text-[11px] text-indigo-500">→</span>
            </div>
        </button>
    );
}

function TabItem({ children, active, badge, onClick, tone }: { children: ReactNode; active?: boolean; badge?: string; onClick: () => void; tone?: "slate" }) {
    return (
        <button type="button" role="tab" aria-selected={!!active} onClick={onClick} className={`relative pb-3 text-sm ${active ? "font-semibold text-indigo-600" : "text-slate-500 hover:text-slate-700"}`}>
            <span className="inline-flex items-center gap-1.5">
                {children}
                {badge && <span className={`rounded-full px-1.5 text-[10px] text-white ${tone === "slate" ? "bg-slate-400" : "bg-red-500"}`}>{badge}</span>}
            </span>
            {active && <span className="absolute -bottom-px left-0 right-0 h-0.5 rounded bg-indigo-500" />}
        </button>
    );
}

const KIND_TAG: Record<HomeTask["kind"], { en: string; ja: string; color: string }> = {
    event: { en: "Calendar", ja: "予定", color: "bg-sky-50 text-sky-600" },
    action: { en: "Task", ja: "タスク", color: "bg-indigo-50 text-indigo-600" },
    approval: { en: "Approval", ja: "承認", color: "bg-rose-50 text-rose-600" },
    mail: { en: "Reply", ja: "返信", color: "bg-orange-50 text-orange-600" },
};

function TaskRow({ task, now, ja, onOpen }: { task: HomeTask; now: number; ja: boolean; onOpen: () => void }) {
    const tag = KIND_TAG[task.kind];
    const source: SourceKind = task.kind === "event" ? "gcal" : task.kind === "approval" ? "approval" : task.kind === "mail" ? "gmail" : "chat";
    const dot = task.overdue ? "bg-red-500" : task.done ? "bg-slate-300" : task.urgent ? "bg-amber-500" : "bg-blue-500";
    return (
        <li>
            <button type="button" onClick={onOpen} className="group flex w-full items-center gap-4 px-5 py-3 text-left transition hover:bg-slate-50/70">
                <span className={`grid h-4 w-4 shrink-0 place-items-center rounded-full border ${task.done ? "border-emerald-400 bg-emerald-400 text-white" : task.overdue ? "border-red-300" : "border-slate-300"}`} aria-hidden>
                    {task.done ? <Check className="h-3 w-3" strokeWidth={2.5} /> : null}
                </span>
                <span className="flex min-w-0 flex-1 items-center gap-2">
                    <span className={`truncate text-sm ${task.done ? "text-slate-400 line-through" : "text-slate-800"}`}>{task.title}</span>
                    <span className={`shrink-0 rounded-md px-2 py-0.5 text-[11px] font-medium ${tag.color}`}>{ja ? tag.ja : tag.en}</span>
                </span>
                <span className="grid h-6 w-6 shrink-0 place-items-center rounded-md bg-slate-50 ring-1 ring-slate-100"><SourceGlyph kind={source} /></span>
                <span className={`w-28 shrink-0 text-right text-sm ${task.overdue ? "font-medium text-red-500" : "text-slate-500"}`}>
                    {task.at === null ? (ja ? "期限なし" : "No date") : whenLabel(task.at, now, ja ? "ja" : "en")}
                </span>
                <span className={`h-2 w-2 shrink-0 rounded-full ${dot}`} />
                <ChevronRight className="h-4 w-4 shrink-0 text-slate-300 transition group-hover:text-slate-500" />
            </button>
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

function FocusItem({ title, time, color, onClick }: { title: string; time: string; color: string; onClick: () => void }) {
    return (
        <button type="button" onClick={onClick} className="flex w-full items-center justify-between gap-3 text-left text-sm hover:opacity-80">
            <span className="min-w-0 truncate text-slate-700">{title}</span>
            <span className={`inline-flex shrink-0 items-center gap-1 font-medium ${color}`}>
                {time} <span className={`h-1.5 w-1.5 rounded-full ${color.replace("text-", "bg-")}`} />
            </span>
        </button>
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
