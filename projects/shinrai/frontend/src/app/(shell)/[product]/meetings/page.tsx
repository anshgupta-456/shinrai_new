"use client";

/**
 * Meetings — record → transcribe → approve minutes cockpit.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Visuals are ported from `Homepage Presets/src/routes/meetings.tsx` (the design
 * source of truth) — the shared serif `PageHeader` hero, real-count chips, and the
 * raw slate/indigo status cards (`rounded-2xl border border-slate-200/70 bg-white/85
 * shadow-sm backdrop-blur`). The heavy functional core is UNCHANGED: `MeetingsView`
 * still owns the calendar meeting list + workspace, audio upload → ASR transcript,
 * minutes generation → moat writeback, and playback; `AssistantDock` is the agent
 * rail. The three status cards carry the same real signals the old command-center
 * rail did (workflow · schedule coverage · trust gate), each fail-soft.
 * The mock's decorative "AI recap / recent list / action items" panels have no
 * page-level backend beyond what MeetingsView already renders, so they are not
 * fabricated here — MeetingsView is the honest source of that data.
 */
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { MeetingsView } from "@/components/meetings/MeetingsView";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { LoadingPane } from "@/components/ui/Skeleton";
import { PageHeader } from "@/components/shell/PageHeader";
import { useApp } from "@/lib/app-context";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import {
    getGoogleStatus,
    listApprovals,
    listCalendarEvents,
    type CalendarEventSummary,
} from "@/lib/coreClient";
import { Video, Sparkles, CheckCircle2 } from "lucide-react";
import { SiGooglecalendar } from "react-icons/si";

const BG = "/bg-japan.jpg";

type CardState = "ready" | "waiting" | "attention";

function groupOf(ev: CalendarEventSummary, now: Date): "today" | "upcoming" | "past" {
    const start = new Date(ev.starts_at);
    const dayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const dayEnd = new Date(dayStart);
    dayEnd.setDate(dayEnd.getDate() + 1);
    if (start >= dayStart && start < dayEnd) return "today";
    return start >= dayEnd ? "upcoming" : "past";
}

export default function MeetingsPage() {
    const blocked = useProductSegmentGuard("corporate");
    const { session, product, messages } = useApp();
    const [connected, setConnected] = useState<boolean | null>(null);
    const [selected, setSelected] = useState<CalendarEventSummary | null>(null);
    const [events, setEvents] = useState<CalendarEventSummary[]>([]);
    const [pendingMinutes, setPendingMinutes] = useState(0);
    const [loadingEvents, setLoadingEvents] = useState(false);

    const loadEvents = useCallback(async () => {
        if (!session || blocked) return;
        setLoadingEvents(true);
        try {
            const from = new Date();
            from.setDate(from.getDate() - 14);
            const to = new Date();
            to.setDate(to.getDate() + 14);
            setEvents(
                await listCalendarEvents(
                    { token: session.token, product },
                    from.toISOString(),
                    to.toISOString(),
                ),
            );
        } catch {
            setEvents([]);
        } finally {
            setLoadingEvents(false);
        }
    }, [session, product, blocked]);

    useEffect(() => {
        if (!session || blocked) return;
        void getGoogleStatus({ token: session.token, product })
            .then((s) => {
                setConnected(s.connected);
                if (s.connected) void loadEvents();
            })
            .catch(() => setConnected(false));
    }, [session, product, blocked, loadEvents]);

    useEffect(() => {
        if (!session || blocked) return;
        void listApprovals({ token: session.token, product }, "pending")
            .then((rows) =>
                setPendingMinutes(
                    rows.filter((a) => a.action_kind === "meeting_minutes_writeback").length,
                ),
            )
            .catch(() => setPendingMinutes(0));
    }, [session, product, blocked]);

    const now = new Date();
    const todayCount = useMemo(
        () => events.filter((e) => groupOf(e, now) === "today").length,
        [events],
    );
    const upcomingCount = useMemo(
        () => events.filter((e) => groupOf(e, now) === "upcoming").length,
        [events],
    );

    if (blocked) {
        return <FeatureUnavailablePage />;
    }

    // Meetings is record → transcribe → approve minutes — it does NOT require Google.
    // Calendar sync is an ENHANCEMENT (shows scheduled meetings when connected); the
    // audio/transcript/minutes core works fully without it. Connect Google lives in
    // Settings; here we just render and let the calendar list fill in if present.
    if (connected === null) {
        return <LoadingPane label={messages.meetings} />;
    }

    return (
        <div className="relative flex h-full min-h-0 flex-col bg-[#f6f8fc] text-slate-800">
            {/* Faded background art (matches Home Presets) */}
            <div
                className="pointer-events-none absolute inset-0 bg-cover bg-center bg-no-repeat opacity-[0.15]"
                style={{ backgroundImage: `url(${BG})` }}
            />
            <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-white/60 via-white/40 to-white" />

            <div className="relative flex h-full min-h-0 flex-col px-4 pt-4 md:px-6">
                <div className="shrink-0">
                    <PageHeader
                        eyebrow="Meetings · 会議"
                        title={messages.meetings}
                        subtitle={messages.meetingsSubtitle}
                        accent={
                            <div className="mt-4 flex flex-wrap gap-2">
                                <Chip>
                                    {todayCount} {messages.todayMeetings}
                                </Chip>
                                <Chip>
                                    {upcomingCount} {messages.upcoming}
                                </Chip>
                                {pendingMinutes > 0 && (
                                    <Chip>
                                        {pendingMinutes} {messages.pendingApproval}
                                    </Chip>
                                )}
                            </div>
                        }
                    />

                    {/* Real signals in the mock's card aesthetic (was the command-center rail). */}
                    <div className="mb-5 grid grid-cols-1 gap-4 md:grid-cols-3">
                        <StatusCard
                            icon={<Video className="h-3.5 w-3.5" />}
                            label={messages.meetingsCommandWorkflow}
                            value={messages.meetingsCommandWorkflowValue}
                            detail={messages.meetingsCommandWorkflowDetail}
                            state="ready"
                        />
                        <StatusCard
                            icon={<SiGooglecalendar className="h-3.5 w-3.5 text-[#4285F4]" />}
                            label={messages.meetingsCommandCoverage}
                            value={messages.meetingsCommandCoverageValue
                                .replace("{today}", String(todayCount))
                                .replace("{upcoming}", String(upcomingCount))}
                            detail={
                                connected
                                    ? messages.meetingsCommandCoverageConnected
                                    : messages.meetingsCommandCoverageOptional
                            }
                            state={connected ? "ready" : "waiting"}
                        />
                        <StatusCard
                            icon={<CheckCircle2 className="h-3.5 w-3.5" />}
                            label={messages.meetingsCommandTrust}
                            value={messages.meetingsCommandTrustValue.replace(
                                "{pending}",
                                String(pendingMinutes),
                            )}
                            detail={messages.meetingsCommandTrustDetail}
                            state={pendingMinutes > 0 ? "attention" : "ready"}
                        />
                    </div>
                </div>

                {/* Functional core — unchanged wiring (list · audio → ASR · minutes → moat). */}
                <section className="relative mb-4 flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
                    <div className="flex items-center justify-between gap-2 border-b border-slate-100 px-5 py-3">
                        <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                            <Video className="h-4 w-4" /> {messages.meetings}
                        </div>
                        {loadingEvents && (
                            <span className="inline-flex items-center gap-1.5 text-[11px] text-indigo-500">
                                <Sparkles className="h-3 w-3 animate-pulse" /> …
                            </span>
                        )}
                    </div>
                    <div className="min-h-0 flex-1 p-4 md:p-5">
                        <MeetingsView onSelect={setSelected} />
                    </div>
                </section>
            </div>

            <AssistantDock
                page="meetings"
                context={
                    selected
                        ? `Selected meeting: "${selected.title}" (meeting_id/event_id: ${selected.event_id}), ${selected.starts_at} – ${selected.ends_at}, attendees: ${selected.attendees.join(", ") || "none"}. Description: ${selected.description || "none"}`
                        : todayCount > 0
                          ? `Today's meetings (${todayCount}): ${events
                                .filter((e) => groupOf(e, now) === "today")
                                .map((e) => `"${e.title}" at ${e.starts_at}`)
                                .join("; ")}`
                          : null
                }
                suggestions={[
                    { label: messages.agentMeetingsPrepToday, prompt: messages.agentMeetingsPrepTodayPrompt },
                    { label: messages.dockDraftMinutes, prompt: messages.dockDraftMinutesPrompt },
                    { label: messages.dockPrepMeeting, prompt: messages.dockPrepMeetingPrompt },
                ]}
            />
        </div>
    );
}

/* ── building blocks (verbatim classes from the Home Presets meetings mock) ── */
function Chip({ children }: { children: ReactNode }) {
    return (
        <span className="rounded-full border border-slate-200 bg-white/80 px-3 py-1 text-xs text-slate-600 shadow-sm">
            {children}
        </span>
    );
}

function StatusCard({
    icon,
    label,
    value,
    detail,
    state,
}: {
    icon: ReactNode;
    label: string;
    value: string;
    detail: string;
    state: CardState;
}) {
    const dot =
        state === "ready"
            ? "bg-emerald-400"
            : state === "attention"
              ? "bg-amber-400"
              : "bg-slate-300";
    return (
        <div className="relative overflow-hidden rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
            <div className="mb-1 flex items-center gap-2 text-[11px] uppercase tracking-wider text-indigo-500">
                {icon} {label}
                <span className={`ml-auto h-2 w-2 rounded-full ${dot}`} />
            </div>
            <h2 className="font-serif text-lg text-slate-900">{value}</h2>
            <p className="mt-1 flex items-start gap-1.5 text-xs text-slate-500">
                <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-300" />
                <span>{detail}</span>
            </p>
        </div>
    );
}
