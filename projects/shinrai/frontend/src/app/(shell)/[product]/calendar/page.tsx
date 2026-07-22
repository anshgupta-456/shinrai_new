"use client";

/**
 * Calendar — EXACT Homepage Presets `routes/calendar.tsx` design (serif "Week of"
 * hero + Google Calendar pill, week grid with a 56px + 7-col template, and the
 * right rail: Suggested indigo card · Up next · This week), wired to the real
 * Google Calendar (events, week navigation, New-event moat, pending approvals)
 * with the preset's sample events as a fail-soft fallback so the grid renders
 * fully before a calendar is connected. The moat (pending calendar approvals) is
 * kept.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useSearchParams } from "next/navigation";
import { ChevronLeft, ChevronRight, Plus, Sparkles, MapPin, Users, Video, Clock } from "lucide-react";
import { SiGooglecalendar, SiGooglemeet } from "react-icons/si";
import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { EventModal } from "@/components/calendar/EventModal";
import { DayAgendaView } from "@/components/calendar/DayAgendaView";
import { MonthGrid } from "@/components/calendar/MonthGrid";
import { PageHeader } from "@/components/shell/PageHeader";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { useApp } from "@/lib/app-context";
import { useCalendarFormatter } from "@/lib/calendarDisplay";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { startOfWeek, addDays } from "@/components/calendar/WeekGrid";
import {
    addMonths,
    startOfDay,
    startOfMonth,
    type CalendarView,
} from "@/components/calendar/calendarUtils";
import {
    getGoogleStatus,
    listApprovals,
    listCalendarEvents,
    type CalendarEventSummary,
} from "@/lib/coreClient";

const CALENDAR_ACTIONS = new Set(["calendar_create_event", "calendar_update_event"]);

const hours = ["8", "9", "10", "11", "12", "1", "2", "3", "4", "5", "6"];

type GridEvent = {
    day: number;
    start: number;
    span: number;
    title: string;
    tone: string;
    icon?: React.ReactNode;
    where?: string;
    ref?: CalendarEventSummary;
};

/* ── preset sample content (fallback so the design renders before a calendar is connected) ── */
const SAMPLE_EVENTS: GridEvent[] = [
    { day: 0, start: 1, span: 1, title: "Standup", tone: "bg-sky-100/80 border-sky-200 text-sky-800" },
    { day: 0, start: 3, span: 2, title: "Roadmap sync", tone: "bg-indigo-100/80 border-indigo-200 text-indigo-800", icon: <SiGooglemeet className="h-3 w-3 text-[#00897B]" /> },
    { day: 1, start: 2, span: 1, title: "1:1 · Sana", tone: "bg-rose-100/80 border-rose-200 text-rose-800" },
    { day: 1, start: 5, span: 2, title: "Vendor review", tone: "bg-amber-100/80 border-amber-200 text-amber-800", where: "Room 3-A" },
    { day: 2, start: 1, span: 1, title: "Focus block", tone: "bg-emerald-100/80 border-emerald-200 text-emerald-800" },
    { day: 2, start: 4, span: 2, title: "Design review", tone: "bg-indigo-100/80 border-indigo-200 text-indigo-800", icon: <SiGooglemeet className="h-3 w-3 text-[#00897B]" /> },
    { day: 3, start: 2, span: 1, title: "Budget sign-off", tone: "bg-rose-100/80 border-rose-200 text-rose-800" },
    { day: 3, start: 6, span: 1, title: "Coffee · Kenji", tone: "bg-amber-100/80 border-amber-200 text-amber-800" },
    { day: 4, start: 1, span: 3, title: "Offsite planning", tone: "bg-sky-100/80 border-sky-200 text-sky-800" },
];

const TONES = [
    "bg-sky-100/80 border-sky-200 text-sky-800",
    "bg-indigo-100/80 border-indigo-200 text-indigo-800",
    "bg-rose-100/80 border-rose-200 text-rose-800",
    "bg-amber-100/80 border-amber-200 text-amber-800",
    "bg-emerald-100/80 border-emerald-200 text-emerald-800",
];

function hm(date: string, locale: "en" | "ja"): string {
    const d = new Date(date);
    if (isNaN(d.getTime())) return date;
    return d.toLocaleTimeString(locale === "ja" ? "ja-JP" : "en-US", { hour: "2-digit", minute: "2-digit" });
}
function fmtDuration(ms: number): string {
    const mins = Math.max(0, Math.round(ms / 60000));
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    return m ? `${h}h ${m}m` : `${h}h`;
}

export default function CalendarPage() {
    return (
        <Suspense>
            <CalendarPageInner />
        </Suspense>
    );
}

function CalendarPageInner() {
    const blocked = useProductSegmentGuard("corporate");
    const params = useSearchParams();
    const { messages, session, locale } = useApp();
    const { formatter, mode: displayMode, setMode: setDisplayMode } = useCalendarFormatter();
    const [connected, setConnected] = useState(false);
    const [weekStart, setWeekStart] = useState(() => startOfWeek(new Date()));
    const [view, setView] = useState<CalendarView>("week");
    const [focusDay, setFocusDay] = useState(() => startOfDay(new Date()));
    const [monthAnchor, setMonthAnchor] = useState(() => startOfMonth(new Date()));
    const [events, setEvents] = useState<CalendarEventSummary[]>([]);
    const [selected, setSelected] = useState<CalendarEventSummary | null>(null);
    const [eventModalOpen, setEventModalOpen] = useState(false);
    const [pending, setPending] = useState<Awaited<ReturnType<typeof listApprovals>>>([]);

    // render-loop CLASS guard (2026-06-11/12 gotcha): apiOpts must be
    // referentially stable or every effect depending on it refetches forever
    const apiOpts = useMemo(
        () => (session ? { token: session.token, product: session.product } : null),
        [session?.token, session?.product],
    );

    const weekEvents = useMemo(
        () =>
            events.filter((ev) => {
                const s = new Date(ev.starts_at);
                return s >= weekStart && s < addDays(weekStart, 7);
            }),
        [events, weekStart],
    );

    const refreshPending = useCallback(async () => {
        if (!apiOpts || blocked) return;
        try {
            const rows = await listApprovals(apiOpts, "pending");
            setPending(rows.filter((a) => CALENDAR_ACTIONS.has(a.action_kind)));
        } catch {
            setPending([]);
        }
    }, [apiOpts, blocked]);

    const load = useCallback(async () => {
        if (!apiOpts || blocked) return;
        try {
            const status = await getGoogleStatus(apiOpts);
            setConnected(status.connected);
            if (!status.connected) {
                setEvents([]);
                return;
            }
            const from = weekStart.toISOString();
            const to = addDays(weekStart, 28).toISOString();
            try {
                setEvents(await listCalendarEvents(apiOpts, from, to));
            } catch {
                setEvents([]);
            }
            await refreshPending();
        } catch {
            setConnected(false);
            setEvents([]);
        }
    }, [apiOpts, blocked, weekStart, refreshPending]);

    useEffect(() => {
        void load();
    }, [load]);

    useEffect(() => {
        const eventId = params.get("event");
        if (!eventId || events.length === 0) return;
        const ev = events.find((e) => e.event_id === eventId);
        if (ev) setSelected(ev);
    }, [params, events]);

    useEffect(() => {
        const t = setInterval(() => void refreshPending(), 8000);
        return () => clearInterval(t);
    }, [refreshPending]);

    useEffect(() => {
        const onCommitted = (e: Event) => {
            const kind = (e as CustomEvent<{ action_kind?: string }>).detail?.action_kind;
            if (kind === "calendar_create_event" || kind === "calendar_update_event") {
                void load();
            }
        };
        window.addEventListener("shinrai:action-committed", onCommitted);
        return () => window.removeEventListener("shinrai:action-committed", onCommitted);
    }, [load]);

    // ── real events → the preset week-grid block shape (position by weekday + hour) ──
    const realGridEvents: GridEvent[] = useMemo(
        () =>
            weekEvents
                .map((ev, i) => {
                    const s = new Date(ev.starts_at);
                    const e = new Date(ev.ends_at);
                    const dayIdx = Math.floor((startOfDay(s).getTime() - weekStart.getTime()) / 86400000);
                    let row = s.getHours() - 8;
                    if (row < 0) row = 0;
                    if (row > hours.length - 1) row = hours.length - 1;
                    const durHrs = Math.max(1, Math.round((e.getTime() - s.getTime()) / 3600000));
                    const span = Math.min(durHrs, hours.length - row);
                    return {
                        day: dayIdx,
                        start: row,
                        span,
                        title: ev.title,
                        tone: TONES[i % TONES.length],
                        where: ev.location || undefined,
                        icon: ev.attendees.length > 0 ? <SiGooglemeet className="h-3 w-3 text-[#00897B]" /> : undefined,
                        ref: ev,
                    } as GridEvent;
                })
                .filter((g) => g.day >= 0 && g.day < 7),
        [weekEvents, weekStart],
    );

    const usingSample = realGridEvents.length === 0;
    const gridEvents = usingSample ? SAMPLE_EVENTS : realGridEvents;

    // ── the 7 day-column headers, derived from the navigated week ──
    // All date presentation flows through the CalendarFormatter (the single place
    // era conversion lives). Gregorian output is unchanged; japanese/dual add era.
    const dayCols = useMemo(
        () => Array.from({ length: 7 }, (_, i) => formatter.formatDayColumn(addDays(weekStart, i))),
        [formatter, weekStart],
    );
    const hero = formatter.formatHero(weekStart);
    // The toolbar label tracks the active view (month → month header, day → day,
    // week → range), so the era header matches what is on screen.
    const navLabel =
        view === "month"
            ? formatter.formatMonth(monthAnchor)
            : view === "day"
              ? formatter.formatDay(focusDay)
              : formatter.formatWeek(weekStart);

    // ── Up next (real upcoming events, else preset sample) ──
    const upNext = useMemo(() => {
        const now = new Date();
        return [...events]
            .filter((ev) => new Date(ev.starts_at) >= now)
            .sort((a, b) => +new Date(a.starts_at) - +new Date(b.starts_at))
            .slice(0, 3);
    }, [events]);

    // ── This week stats (real, else preset sample) ──
    const stats = useMemo(() => {
        const meetingMs = weekEvents.reduce(
            (acc, ev) => acc + Math.max(0, +new Date(ev.ends_at) - +new Date(ev.starts_at)),
            0,
        );
        const withPeople = weekEvents.reduce((acc, ev) => acc + ev.attendees.length, 0);
        const focusMs = weekEvents
            .filter((ev) => ev.attendees.length === 0)
            .reduce((acc, ev) => acc + Math.max(0, +new Date(ev.ends_at) - +new Date(ev.starts_at)), 0);
        return {
            inMeetings: fmtDuration(meetingMs),
            withPeople: String(withPeople),
            focus: fmtDuration(focusMs),
        };
    }, [weekEvents]);

    const navigatePrev = () => {
        if (view === "month") setMonthAnchor((m) => addMonths(m, -1));
        else if (view === "day") setFocusDay((d) => addDays(d, -1));
        else setWeekStart((w) => addDays(w, -7));
    };
    const navigateNext = () => {
        if (view === "month") setMonthAnchor((m) => addMonths(m, 1));
        else if (view === "day") setFocusDay((d) => addDays(d, 1));
        else setWeekStart((w) => addDays(w, 7));
    };
    const jumpToday = () => {
        const now = new Date();
        setWeekStart(startOfWeek(now));
        setFocusDay(startOfDay(now));
        setMonthAnchor(startOfMonth(now));
    };

    if (blocked) return <FeatureUnavailablePage />;

    return (
        // The shell's #shinrai-main is overflow-hidden — the page owns its scroll.
        <div className="relative h-full overflow-y-auto bg-[#f6f8fc] text-slate-800">
        <div className="relative mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
            <PageHeader
                eyebrow="Calendar · 予定"
                title={hero.primary}
                subtitle="A calmer week. Two focus blocks protected. One meeting suggested for a decline."
                accent={
                    hero.secondary ? (
                        <div key={displayMode} className="cal-era-fade mt-1 text-sm font-medium text-slate-500">
                            {hero.secondary}
                        </div>
                    ) : undefined
                }
                right={
                    <div className="hidden shrink-0 flex-col items-end gap-2 md:flex">
                        <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-white/80 px-3 py-1.5 text-xs text-slate-600 shadow-sm">
                            <SiGooglecalendar className="h-3.5 w-3.5 text-[#4285F4]" /> {connected ? "Google Calendar" : "Google Calendar · preview"}
                        </div>
                        <button
                            onClick={() => setEventModalOpen(true)}
                            className="flex items-center gap-1.5 rounded-full bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white shadow-md hover:bg-indigo-700"
                        >
                            <Plus className="h-3.5 w-3.5" /> New event
                        </button>
                    </div>
                }
            />

            {pending.length > 0 && (
                <div className="stagger-in mb-4 space-y-2">
                    {pending.map((d) => (
                        <ApprovalCard
                            key={d.draft_id}
                            draft={{
                                draft_id: d.draft_id,
                                action_kind: d.action_kind as never,
                                title: d.title,
                                summary: d.summary,
                                expires_at: d.expires_at,
                            }}
                            onResolved={() => void refreshPending()}
                        />
                    ))}
                </div>
            )}

            <div className="grid grid-cols-12 gap-4 lg:gap-5">
                <main className="col-span-12 lg:col-span-9">
                    <div className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
                        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
                            <div className="flex items-center gap-2">
                                <button onClick={navigatePrev} className="rounded-lg p-1 hover:bg-slate-100"><ChevronLeft className="h-4 w-4 text-slate-500" /></button>
                                <button onClick={jumpToday} aria-label={navLabel.aria} className="text-sm font-semibold text-slate-800 hover:text-indigo-700" title="Jump to today"><span key={`${displayMode}-${view}`} className="cal-era-fade inline-block">{navLabel.primary}</span></button>
                                <button onClick={navigateNext} className="rounded-lg p-1 hover:bg-slate-100"><ChevronRight className="h-4 w-4 text-slate-500" /></button>
                            </div>
                            <div className="flex flex-wrap items-center justify-end gap-2">
                                {/* Date-format switcher — Gregorian / Japanese Era / Dual.
                                    Presentation only: stored dates stay ISO/Gregorian. */}
                                <div
                                    role="radiogroup"
                                    aria-label={messages.calendarDisplayLabel}
                                    title={messages.calendarDisplayLabel}
                                    className="flex items-center gap-1 rounded-lg border border-slate-200 p-0.5 text-xs"
                                >
                                    {([
                                        ["gregorian", messages.calendarDisplayGregorian],
                                        ["japanese", messages.calendarDisplayJapanese],
                                        ["dual", messages.calendarDisplayDual],
                                    ] as const).map(([key, label]) => {
                                        const active = displayMode === key;
                                        return (
                                            <button
                                                key={key}
                                                type="button"
                                                role="radio"
                                                aria-checked={active}
                                                onClick={() => setDisplayMode(key)}
                                                className={`rounded-md px-2.5 py-1 ${active ? "bg-indigo-600 text-white" : "text-slate-500 hover:bg-slate-50"}`}
                                            >
                                                {label}
                                            </button>
                                        );
                                    })}
                                </div>
                                <div className="flex items-center gap-1 rounded-lg border border-slate-200 p-0.5 text-xs">
                                    {["Day", "Week", "Month"].map((v) => {
                                        const key = v.toLowerCase() as CalendarView;
                                        const active = view === key;
                                        return (
                                            <button
                                                key={v}
                                                onClick={() => setView(key)}
                                                className={`rounded-md px-2.5 py-1 ${active ? "bg-indigo-600 text-white" : "text-slate-500 hover:bg-slate-50"}`}
                                            >
                                                {v}
                                            </button>
                                        );
                                    })}
                                </div>
                            </div>
                        </div>

                        {view === "week" ? (
                            // 7 day-columns + a 56px gutter cannot fit a phone: below
                            // ~760px the grid scrolls horizontally instead of crushing
                            // each day to an unreadable sliver.
                            <div className="overflow-x-auto">
                            <div className="grid min-w-[760px]" style={{ gridTemplateColumns: "56px repeat(7, minmax(0, 1fr))" }}>
                                <div />
                                {dayCols.map((col, di) => (
                                    <div key={di} title={col.aria} className="border-b border-slate-100 px-2 py-2 text-center text-[11px] font-medium uppercase tracking-wider text-slate-500">
                                        {col.eraYear ? (
                                            <span key={displayMode} className="cal-era-fade flex flex-col items-center leading-tight">
                                                <span>{col.weekday} {col.day}</span>
                                                <span className="cal-era-label" lang="ja">{col.eraYear}</span>
                                            </span>
                                        ) : (
                                            <>{col.weekday} {col.day}</>
                                        )}
                                    </div>
                                ))}

                                {hours.map((h, hi) => (
                                    <React.Fragment key={h}>
                                        <div className="border-t border-slate-100 pr-2 pt-1 text-right text-[10px] text-slate-400">{h}</div>
                                        {dayCols.map((_, di) => (
                                            <div key={`c-${hi}-${di}`} className="relative min-h-14 border-l border-t border-slate-100">
                                                {gridEvents
                                                    .filter((e) => e.day === di && e.start === hi)
                                                    .map((e, ei) => (
                                                        <div
                                                            key={ei}
                                                            onClick={() => e.ref && setSelected(e.ref)}
                                                            className={`absolute inset-x-1 top-1 rounded-lg border px-2 py-1.5 text-[11px] shadow-sm ${e.tone} ${e.ref ? "cursor-pointer" : ""}`}
                                                            style={{ height: `calc(${e.span * 3.5}rem - 0.5rem)` }}
                                                        >
                                                            <div className="flex items-center gap-1 font-medium">{e.icon}{e.title}</div>
                                                            {e.where && <div className="mt-0.5 flex items-center gap-1 text-[10px] opacity-80"><MapPin className="h-2.5 w-2.5" />{e.where}</div>}
                                                        </div>
                                                    ))}
                                            </div>
                                        ))}
                                    </React.Fragment>
                                ))}
                            </div>
                            </div>
                        ) : view === "month" ? (
                            <div className="p-3">
                                <MonthGrid
                                    monthStart={monthAnchor}
                                    events={events}
                                    onSelectDay={(day) => {
                                        setFocusDay(startOfDay(day));
                                        setView("day");
                                    }}
                                    onSelectEvent={setSelected}
                                />
                            </div>
                        ) : (
                            <div className="p-3">
                                <DayAgendaView day={focusDay} events={events} onSelect={setSelected} />
                            </div>
                        )}
                    </div>
                </main>

                <aside className="col-span-12 space-y-4 lg:col-span-3">
                    <div className="relative overflow-hidden rounded-2xl border border-slate-200/70 bg-gradient-to-br from-indigo-900 via-indigo-800 to-slate-900 p-5 text-white shadow-sm">
                        <div className="pointer-events-none absolute -top-16 -right-10 h-40 w-40 rounded-full bg-indigo-400/25 blur-2xl" />
                        <div className="mb-2 flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-indigo-200/80">
                            <Sparkles className="h-3.5 w-3.5" /> Suggested
                        </div>
                        <p className="font-serif text-lg leading-snug">Decline the 4 PM sync on Wed — no agenda posted and Sana is out.</p>
                        <div className="mt-3 flex gap-2">
                            <button className="rounded-lg bg-white px-3 py-1.5 text-xs font-medium text-indigo-900">Decline politely</button>
                            <button className="rounded-lg border border-white/20 px-3 py-1.5 text-xs text-white/90">Keep</button>
                        </div>
                    </div>

                    <Panel title="Up next">
                        {usingSample || upNext.length === 0 ? (
                            <>
                                <UpNext time="10:00" title="Roadmap sync" join />
                                <UpNext time="11:30" title="1:1 with Arjun" />
                                <UpNext time="14:00" title="Design review" join />
                            </>
                        ) : (
                            upNext.map((ev) => (
                                <UpNext
                                    key={ev.event_id}
                                    time={hm(ev.starts_at, locale === "ja" ? "ja" : "en")}
                                    title={ev.title}
                                    join={ev.attendees.length > 0}
                                />
                            ))
                        )}
                    </Panel>

                    <Panel title="This week">
                        <Stat icon={<Clock className="h-3.5 w-3.5 text-slate-500" />} label="In meetings" value={usingSample ? "14h 30m" : stats.inMeetings} />
                        <Stat icon={<Users className="h-3.5 w-3.5 text-slate-500" />} label="With people" value={usingSample ? "22" : stats.withPeople} />
                        <Stat icon={<Sparkles className="h-3.5 w-3.5 text-emerald-500" />} label="Focus protected" value={usingSample ? "6h" : stats.focus} />
                    </Panel>
                </aside>
            </div>

            <EventModal open={eventModalOpen} onClose={() => setEventModalOpen(false)} />
            <AssistantDock
                page="calendar"
                context={
                    selected
                        ? `Selected event: "${selected.title}" (event_id: ${selected.event_id}), ${selected.starts_at} – ${selected.ends_at}, attendees: ${selected.attendees?.join(", ") || "none"}. ${selected.description || ""}`
                        : `Visible week starting ${weekStart.toISOString().slice(0, 10)}: ${
                              weekEvents.map((ev) => `"${ev.title}" at ${ev.starts_at}`).join("; ") ||
                              "no events"
                          }`
                }
                suggestions={[
                    { label: messages.agentCalendarPrepWeek, prompt: messages.agentCalendarPrepWeekPrompt },
                    { label: messages.dockFindSlot, prompt: messages.dockFindSlotPrompt },
                    { label: messages.dockWeekSummary, prompt: messages.dockWeekSummaryPrompt },
                ]}
            />
        </div>
        </div>
    );
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
    return (
        <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
            <div className="mb-3 text-sm font-semibold text-slate-700">{title}</div>
            <div className="space-y-2">{children}</div>
        </div>
    );
}
function UpNext({ time, title, join }: { time: string; title: string; join?: boolean }) {
    return (
        <div className="flex items-center justify-between rounded-lg px-2 py-1.5 hover:bg-slate-50">
            <div>
                <div className="text-sm text-slate-700">{title}</div>
                <div className="text-[11px] text-slate-400">{time}</div>
            </div>
            {join && (
                <button className="flex items-center gap-1 rounded-md bg-emerald-50 px-2 py-1 text-[11px] font-medium text-emerald-700">
                    <Video className="h-3 w-3" /> Join
                </button>
            )}
        </div>
    );
}
function Stat({ icon, label, value }: { icon: React.ReactNode; label: string; value: string }) {
    return (
        <div className="flex items-center justify-between text-sm">
            <span className="flex items-center gap-2 text-slate-600">{icon}{label}</span>
            <span className="font-semibold text-slate-800">{value}</span>
        </div>
    );
}
