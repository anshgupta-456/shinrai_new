"use client";

/**
 * MeetingsView — full Corporate meetings cockpit (single-page scroll layout).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
    Mic,
    Settings,
    Upload,
    Video,
} from "lucide-react";
import { SiGooglecalendar } from "react-icons/si";
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { Markdown } from "@/components/trace/Markdown";
import { MeetingAudio, type MeetingAudioHandle, type MeetingAudioPendingAction, type MeetingRecordingState } from "@/components/meetings/MeetingAudio";
import { LiveCaptions } from "@/components/meetings/LiveCaptions";
import { GoogleMeetImportCard } from "@/components/meetings/GoogleMeetImportCard";
import { MeetRecorderCard } from "@/components/meetings/MeetRecorderCard";
import { joinPlan } from "@/lib/recorderExtension";
import { useRecorderExtension } from "@/lib/useRecorderExtension";
import { activityName, recordedOnlyMeetings } from "@/components/meetings/meetingsHelpers";
import { AddToProject } from "@/components/projects/AddToProject";
import {
    MeetingsActivityFeed,
    MeetingsAiPipeline,
    MeetingsCompactHero,
    MeetingsDayTimeline,
    MeetingsEmptyWorkspace,
    MeetingsFilterBar,
    MeetingsPastRow,
    MeetingsQuickActions,
    MeetingsRecordingLive,
    MeetingsSummaryCard,
    MeetingsWorkflowPipeline,
    MEETINGS_BTN_GHOST,
    MEETINGS_BTN_GHOST_SM,
    MEETINGS_BTN_PRIMARY,
    MEETINGS_BTN_TOOLBAR,
    MEETINGS_CARD_HOVER,
    type ActivityItem,
    type AiStage,
    type PipelineStep,
} from "@/components/meetings/meetings-ui";
import { SkeletonThreadList } from "@/components/ui/Skeleton";
import { useApp } from "@/lib/app-context";
import {
    agentApiBase,
    listApprovals,
    listCalendarEvents,
    listFiles,
    type ApprovalRow,
    type CalendarEventSummary,
    type FileRow,
    isGoogleMeetUrl,
} from "@/lib/coreClient";

type Group = "today" | "upcoming" | "past";
type StatusFilter = "all" | "today" | "upcoming" | "past";

const ADHOC_MEETING_ID = "adhoc-workspace";

function groupOf(ev: CalendarEventSummary, now: Date): Group {
    const start = new Date(ev.starts_at);
    const dayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const dayEnd = new Date(dayStart);
    dayEnd.setDate(dayEnd.getDate() + 1);
    if (start >= dayStart && start < dayEnd) return "today";
    return start >= dayEnd ? "upcoming" : "past";
}

function metaOf(row: FileRow): Record<string, unknown> {
    try {
        return JSON.parse(row.meta) as Record<string, unknown>;
    } catch {
        return {};
    }
}

function minutesFor(files: FileRow[], eventId: string): FileRow[] {
    return files.filter((f) => {
        if (f.kind !== "minutes") return false;
        try {
            const m = JSON.parse(f.meta) as { meeting_id?: string };
            return m.meeting_id === eventId;
        } catch {
            return f.name.includes(eventId);
        }
    });
}

function filesForMeeting(files: FileRow[], eventId: string, kind: string): FileRow[] {
    return files.filter((f) => {
        if (f.kind !== kind) return false;
        try {
            const m = JSON.parse(f.meta) as { meeting_id?: string; superseded?: boolean };
            // Google's own transcript of the same meeting replaced this one (kept on the server, not shown).
            return m.meeting_id === eventId && m.superseded !== true;
        } catch {
            return false;
        }
    });
}

function durationLabel(startIso: string, endIso: string, locale: string): string {
    const ms = new Date(endIso).getTime() - new Date(startIso).getTime();
    const mins = Math.max(1, Math.round(ms / 60000));
    return locale === "ja" ? `${mins}分` : `${mins}m`;
}

function formatRecordingElapsed(sec: number): string {
    return `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;
}

export function MeetingsView({
    calendarConnected,
    pendingMinutesCount,
    onSelect,
}: {
    calendarConnected: boolean;
    pendingMinutesCount: number;
    onSelect?: (ev: CalendarEventSummary | null) => void;
}) {
    const { session, product, locale, messages } = useApp();
    const recorder = useRecorderExtension();
    const audioRef = useRef<MeetingAudioHandle>(null);
    const [events, setEvents] = useState<CalendarEventSummary[]>([]);
    const [selected, setSelected] = useState<CalendarEventSummary | null>(null);
    const [minutes, setMinutes] = useState<FileRow[]>([]);
    const [allFiles, setAllFiles] = useState<FileRow[]>([]);
    const [pending, setPending] = useState<ApprovalRow[]>([]);
    const [loading, setLoading] = useState(true);
    const [search, setSearch] = useState("");
    const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
    const [sortAsc, setSortAsc] = useState(true);
    const [recordingLive, setRecordingLive] = useState(false);
    const [recordingUi, setRecordingUi] = useState<MeetingRecordingState>({
        active: false,
        paused: false,
        elapsedSec: 0,
    });
    const [pendingAudioAction, setPendingAudioAction] = useState<MeetingAudioPendingAction | null>(
        null,
    );

    const adhocEvent = useMemo((): CalendarEventSummary => {
        const now = new Date();
        const end = new Date(now);
        end.setHours(end.getHours() + 1);
        return {
            event_id: ADHOC_MEETING_ID,
            title: messages.adhocMeetingTitle,
            starts_at: now.toISOString(),
            ends_at: end.toISOString(),
            location: "",
            attendees: [],
            description: messages.adhocMeetingHint,
            status: "confirmed",
            meet_url: "",
        };
    }, [messages.adhocMeetingTitle, messages.adhocMeetingHint]);

    const captureMeeting = selected ?? adhocEvent;

    const scrollToWorkspace = useCallback(() => {
        document.getElementById("meeting-workspace")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, []);

    const refresh = useCallback(async () => {
        if (!session) return;
        const opts = { token: session.token, product };
        const from = new Date();
        from.setDate(from.getDate() - 14);
        const to = new Date();
        to.setDate(to.getDate() + 14);
        const [evsR, filesR, approvalsR] = await Promise.allSettled([
            listCalendarEvents(opts, from.toISOString(), to.toISOString()),
            listFiles(opts),
            listApprovals(opts, "pending"),
        ]);
        if (evsR.status === "fulfilled") setEvents(evsR.value);
        if (filesR.status === "fulfilled") {
            setAllFiles(filesR.value);
            setMinutes(filesR.value.filter((f) => f.kind === "minutes"));
        }
        if (approvalsR.status === "fulfilled") {
            setPending(
                approvalsR.value.filter((a) => a.action_kind === "meeting_minutes_writeback"),
            );
        }
        setLoading(false);
    }, [session, product]);

    const syncFromBackend = useCallback(() => refresh(), [refresh]);

    const refreshLocal = useCallback(async () => {
        if (!session) return;
        const opts = { token: session.token, product };
        const [filesR, approvalsR] = await Promise.allSettled([
            listFiles(opts),
            listApprovals(opts, "pending"),
        ]);
        if (filesR.status === "fulfilled") {
            setAllFiles(filesR.value);
            setMinutes(filesR.value.filter((f) => f.kind === "minutes"));
        }
        if (approvalsR.status === "fulfilled") {
            setPending(
                approvalsR.value.filter((a) => a.action_kind === "meeting_minutes_writeback"),
            );
        }
    }, [session, product]);

    useEffect(() => {
        void refresh();
        const tLocal = setInterval(() => void refreshLocal(), 8000);
        const tCal = setInterval(() => void refresh(), 60000);
        return () => {
            clearInterval(tLocal);
            clearInterval(tCal);
        };
    }, [refresh, refreshLocal]);

    // A meeting the person chose (a click, "Start instant meeting", "Upload audio") stays chosen. The page used to jump from
    // the instant meeting to today's first calendar event, so what was recorded "instantly" was filed under that event.
    const userPickedRef = useRef(false);

    useEffect(() => {
        if (loading || userPickedRef.current) return;
        const onAdhoc = selected?.event_id === ADHOC_MEETING_ID;
        if (events.length === 0) {
            if (!selected || onAdhoc) {
                setSelected(adhocEvent);
                onSelect?.(adhocEvent);
            }
            return;
        }
        // Upgrade from adhoc → first real meeting once calendar events arrive.
        if (selected && !onAdhoc) return;
        const tick = new Date();
        const today = events.filter((e) => groupOf(e, tick) === "today");
        const upcoming = events.filter((e) => groupOf(e, tick) === "upcoming");
        const past = events.filter((e) => groupOf(e, tick) === "past");
        const pick = today[0] ?? upcoming[0] ?? past[past.length - 1] ?? null;
        if (pick) {
            setSelected(pick);
            onSelect?.(pick);
        }
    }, [loading, events, selected, adhocEvent, onSelect]);

    const pickMeeting = (ev: CalendarEventSummary) => {
        userPickedRef.current = true;
        setSelected(ev);
        onSelect?.(ev);
    };

    const openAdhoc = () => pickMeeting(adhocEvent);

    const joinGoogleMeet = (url: string, ev?: { event_id: string; title: string }) => {
        if (!isGoogleMeetUrl(url)) return;
        // Opened in this click, before anything is awaited, so the browser does not block the new tab.
        window.open(url, "_blank", "noopener,noreferrer");
        // Never the browser's screen-share dialog here. With the Meet-recorder extension the meeting is announced to it
        // (pairing it first when needed) and it asks inside the Meet tab — only when Google is not transcribing. Without
        // it nothing is recorded: the recorder card below says how to add it, and "Record Meet" stays an explicit choice.
        const plan = joinPlan({ installed: recorder.installed, paired: recorder.paired, url });
        if (ev && (plan === "announce" || plan === "pair_then_announce")) void recorder.prepareMeeting(url, ev.event_id, ev.title);
    };

    const recordMeetWithExtension = useCallback(
        () => recorder.recordMeet(captureMeeting.meet_url, captureMeeting.event_id, captureMeeting.title),
        [recorder, captureMeeting.meet_url, captureMeeting.event_id, captureMeeting.title],
    );

    const requestRecord = useCallback(
        (opts?: { instant?: boolean }) => {
            if (opts?.instant || !selected) {
                pickMeeting(adhocEvent);
            }
            setPendingAudioAction("record");
            scrollToWorkspace();
        },
        [selected, adhocEvent, scrollToWorkspace],
    );

    const requestUpload = useCallback(() => {
        if (!selected) {
            pickMeeting(adhocEvent);
        }
        setPendingAudioAction("upload");
        scrollToWorkspace();
    }, [selected, adhocEvent, scrollToWorkspace]);

    const now = new Date();
    const fmtTime = (iso: string) =>
        new Date(iso).toLocaleTimeString(locale === "ja" ? "ja-JP" : "en-US", {
            hour: "2-digit",
            minute: "2-digit",
        });
    const fmtDate = (iso: string) =>
        new Date(iso).toLocaleString(locale === "ja" ? "ja-JP" : "en-US", {
            month: "short",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
        });

    // Calendar events, plus the meetings known only from their recordings or transcripts (a Meet recorded without a calendar
    // event, or an event outside the ±14-day window): before, those could not be opened from this page at all.
    const listedMeetings = useMemo(
        () => [
            ...events,
            ...recordedOnlyMeetings(allFiles, new Set(events.map((e) => e.event_id)), {
                locale: locale === "ja" ? "ja" : "en",
                adhocId: ADHOC_MEETING_ID,
            }),
        ],
        [events, allFiles, locale],
    );
    // `?meeting=<id>` (a project page, a link): open that meeting once it is listed. Read from the URL here rather than
    // with useSearchParams, which would make every page rendering this view need its own Suspense boundary.
    const deepLinked = useRef(false);
    useEffect(() => {
        if (deepLinked.current || typeof window === "undefined") return;
        const want = new URLSearchParams(window.location.search).get("meeting");
        if (!want) {
            deepLinked.current = true;
            return;
        }
        const hit = listedMeetings.find((e) => e.event_id === want);
        if (hit) {
            deepLinked.current = true;
            pickMeeting(hit);
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [listedMeetings]);
    const todayEvents = listedMeetings.filter((e) => groupOf(e, now) === "today");
    const upcomingEvents = listedMeetings.filter((e) => groupOf(e, now) === "upcoming");
    const pastEvents = listedMeetings.filter((e) => groupOf(e, now) === "past");

    const tomorrow = new Date(now);
    tomorrow.setDate(tomorrow.getDate() + 1);
    const tomorrowStart = new Date(tomorrow.getFullYear(), tomorrow.getMonth(), tomorrow.getDate());
    const tomorrowEnd = new Date(tomorrowStart);
    tomorrowEnd.setDate(tomorrowEnd.getDate() + 1);
    const tomorrowEvents = upcomingEvents.filter((e) => {
        const s = new Date(e.starts_at);
        return s >= tomorrowStart && s < tomorrowEnd;
    });

    const timelineToday = todayEvents.map((e) => ({
        id: e.event_id,
        time: fmtTime(e.starts_at),
        title: e.title,
        meta:
            e.attendees.length > 0
                ? `${e.attendees.length} ${messages.attendeesCount}`
                : undefined,
        active: selected?.event_id === e.event_id,
        onClick: () => pickMeeting(e),
    }));

    const timelineTomorrow = tomorrowEvents.map((e) => ({
        id: e.event_id,
        time: fmtTime(e.starts_at),
        title: e.title,
        meta:
            e.attendees.length > 0
                ? `${e.attendees.length} ${messages.attendeesCount}`
                : undefined,
        active: selected?.event_id === e.event_id,
        onClick: () => pickMeeting(e),
    }));

    const filteredMeetings = useMemo(() => {
        let list =
            statusFilter === "today"
                ? [...todayEvents]
                : statusFilter === "upcoming"
                  ? [...upcomingEvents]
                  : statusFilter === "past"
                    ? [...pastEvents]
                    : [...todayEvents, ...upcomingEvents, ...pastEvents];
        if (search.trim()) {
            const q = search.trim().toLowerCase();
            list = list.filter((e) => e.title.toLowerCase().includes(q));
        }
        list.sort((a, b) => {
            const da = new Date(a.starts_at).getTime();
            const db = new Date(b.starts_at).getTime();
            return sortAsc ? da - db : db - da;
        });
        return list;
    }, [statusFilter, todayEvents, upcomingEvents, pastEvents, search, sortAsc]);

    const workflowSteps = useMemo((): PipelineStep[] => {
        if (!selected) return [];
        const recs = filesForMeeting(allFiles, selected.event_id, "recording");
        const trans = filesForMeeting(allFiles, selected.event_id, "transcript");
        const mins = minutesFor(minutes, selected.event_id);
        const pendingSel = pending.some((d) => {
            try {
                const m = JSON.parse(d.meta || "{}") as { meeting_id?: string };
                return m.meeting_id === selected.event_id;
            } catch {
                return d.summary.includes(selected.event_id);
            }
        });
        const recFailed = recs.some((f) => metaOf(f).status === "failed");
        const recDone = recs.some((f) => metaOf(f).status === "done");
        const recRunning = recs.some((f) => metaOf(f).status === "transcribing");

        return [
            {
                id: "record",
                label: locale === "ja" ? "録音" : "Record",
                state: recFailed ? "error" : recDone || recRunning || recordingLive ? "done" : "waiting",
                detail: messages.record,
            },
            {
                id: "transcribe",
                label: messages.transcript,
                state: recRunning ? "running" : trans.length > 0 ? "done" : recDone ? "running" : "waiting",
            },
            {
                id: "summarize",
                label: locale === "ja" ? "要約" : "Summarize",
                state: trans.length > 0 ? "done" : "waiting",
            },
            {
                id: "review",
                label: locale === "ja" ? "確認" : "Review",
                state: pendingSel ? "running" : trans.length > 0 ? "done" : "waiting",
            },
            {
                id: "approve",
                label: messages.pendingApproval,
                state: pendingSel ? "running" : mins.length > 0 ? "done" : "waiting",
            },
            {
                id: "publish",
                label: locale === "ja" ? "公開" : "Publish",
                state: mins.length > 0 ? "done" : "waiting",
                detail: mins.length > 0 ? messages.minutes : messages.noMinutes,
            },
        ];
    }, [selected, allFiles, minutes, pending, recordingLive, locale, messages]);

    const aiStages = useMemo((): AiStage[] => {
        if (!selected) return [];
        const recs = filesForMeeting(allFiles, selected.event_id, "recording");
        const trans = filesForMeeting(allFiles, selected.event_id, "transcript");
        const primary = recs[0];
        const st = primary ? String(metaOf(primary).status ?? "") : "";
        const hasPreview = pending.some((d) => {
            try {
                return JSON.parse(d.meta || "{}").meeting_id === selected.event_id;
            } catch {
                return false;
            }
        });
        const hasMins = minutesFor(minutes, selected.event_id).length > 0;

        return [
            {
                label: messages.recordings,
                progress: recs.length > 0 ? 100 : recordingLive ? 60 : 0,
                state: recs.length > 0 ? "done" : recordingLive ? "running" : "waiting",
            },
            {
                label: messages.transcribing,
                progress: st === "transcribing" ? 65 : trans.length > 0 ? 100 : st === "done" ? 80 : 0,
                state: st === "transcribing" ? "running" : trans.length > 0 ? "done" : "waiting",
            },
            {
                label: messages.generatingMinutes,
                progress: hasPreview ? 70 : hasMins ? 100 : trans.length > 0 ? 30 : 0,
                state: hasMins ? "done" : hasPreview ? "running" : "waiting",
            },
            {
                label: locale === "ja" ? "準備完了" : "Ready",
                progress: hasMins ? 100 : 0,
                state: hasMins ? "done" : "waiting",
            },
        ];
    }, [selected, allFiles, minutes, pending, recordingLive, locale, messages]);

    const activityGroups = useMemo(() => {
        const todayItems: ActivityItem[] = [];
        const yesterdayItems: ActivityItem[] = [];
        const todayStr = now.toDateString();
        const yest = new Date(now);
        yest.setDate(yest.getDate() - 1);
        const yestStr = yest.toDateString();
        // Each line names its meeting as the list above does, not the file's internal name.
        const titles = new Map(listedMeetings.map((e) => [e.event_id, e.title] as const));

        for (const p of pending) {
            todayItems.push({
                id: `p-${p.draft_id}`,
                text:
                    locale === "ja"
                        ? `議事録が承認待ち：${p.title}`
                        : `Minutes awaiting approval: ${p.title}`,
            });
        }
        for (const f of allFiles.filter((x) => x.kind === "recording").slice(0, 8)) {
            const created = new Date(f.created_at ?? 0);
            const item = {
                id: `r-${f.file_id}`,
                text:
                    locale === "ja"
                        ? `録音をアップロード：${activityName(f, titles)}`
                        : `Recording uploaded: ${activityName(f, titles)}`,
            };
            if (created.toDateString() === todayStr) todayItems.push(item);
            else if (created.toDateString() === yestStr) yesterdayItems.push(item);
        }
        for (const m of minutes.slice(0, 6)) {
            const created = new Date(m.created_at ?? 0);
            const item = {
                id: `m-${m.file_id}`,
                text:
                    locale === "ja"
                        ? `議事録を保存：${activityName(m, titles)}`
                        : `Minutes saved: ${activityName(m, titles)}`,
            };
            if (created.toDateString() === todayStr) todayItems.push(item);
            else if (created.toDateString() === yestStr) yesterdayItems.push(item);
        }

        return [
            { label: locale === "ja" ? "今日" : "Today", items: todayItems.slice(0, 8) },
            { label: locale === "ja" ? "昨日" : "Yesterday", items: yesterdayItems.slice(0, 8) },
        ];
    }, [pending, allFiles, minutes, locale, now, listedMeetings]);

    const selectedMinutesMd = useMemo(() => {
        if (!selected) return null;
        const rows = minutesFor(minutes, selected.event_id);
        if (rows.length === 0) return null;
        try {
            return (JSON.parse(rows[0].meta) as { minutes_md?: string }).minutes_md ?? null;
        } catch {
            return null;
        }
    }, [selected, minutes]);

    const quickActions = [
        {
            id: "instant",
            label: locale === "ja" ? "即時会議を開始" : "Start instant meeting",
            hint: messages.adhocMeetingHint,
            icon: <Mic className="h-5 w-5" aria-hidden />,
            onClick: () => requestRecord({ instant: true }),
        },
        {
            id: "upload",
            label: messages.uploadAudio,
            hint: locale === "ja" ? "既存の音声ファイルを取り込む" : "Import an existing audio file",
            icon: <Upload className="h-5 w-5" aria-hidden />,
            onClick: () => requestUpload(),
        },
        {
            id: "scheduled",
            label: locale === "ja" ? "予定会議に参加" : "Join scheduled meeting",
            hint:
                calendarConnected
                    ? locale === "ja"
                        ? "Meet がある予定は新しいタブで開きます"
                        : "Opens Google Meet when the event has a room"
                    : messages.meetingsCommandCoverageOptional,
            icon: <Video className="h-5 w-5" aria-hidden />,
            onClick: () => {
                const next = todayEvents[0] ?? upcomingEvents[0];
                if (next) {
                    pickMeeting(next);
                    if (next.meet_url) joinGoogleMeet(next.meet_url, next);
                } else openAdhoc();
            },
        },
        {
            id: "calendar",
            label: locale === "ja" ? "カレンダーを連携" : "Import calendar",
            hint: calendarConnected
                ? locale === "ja"
                    ? "Google カレンダー接続済み · 設定で管理"
                    : "Google Calendar connected · manage in Settings"
                : locale === "ja"
                  ? "設定で Google カレンダーを接続"
                  : "Connect Google Calendar in Settings",
            icon: <SiGooglecalendar className="h-5 w-5 text-[#4285F4]" aria-hidden />,
            onClick: () => {
                window.location.href = `/${product}/settings`;
            },
        },
    ];

    if (loading) {
        return (
            <div className="space-y-6">
                <div className="h-28 animate-pulse rounded-2xl bg-white/80" />
                <SkeletonThreadList count={4} />
            </div>
        );
    }

    return (
        <div className="space-y-0">
            {recordingUi.active && (
                <div className="sticky top-0 z-30 mb-4">
                    <MeetingsRecordingLive
                        variant="dock"
                        recording={recordingUi.active}
                        paused={recordingUi.paused}
                        elapsed={formatRecordingElapsed(recordingUi.elapsedSec)}
                        onStop={() => audioRef.current?.stopRecording()}
                        onPause={() => audioRef.current?.pauseRecording()}
                        onResume={() => audioRef.current?.resumeRecording()}
                        stopLabel={messages.stopRecording}
                        pauseLabel={locale === "ja" ? "一時停止" : "Pause"}
                        resumeLabel={locale === "ja" ? "再開" : "Resume"}
                        liveLabel={locale === "ja" ? "録音中" : "Recording"}
                        meetingTitle={captureMeeting.title}
                    />
                </div>
            )}

            <MeetingsCompactHero
                eyebrow="Meetings · 会議"
                title={messages.meetings}
                subtitle={messages.meetingsSubtitle}
                todayCount={todayEvents.length}
                upcomingCount={upcomingEvents.length}
                pendingCount={pending.length || pendingMinutesCount}
                todayLabel={messages.todayMeetings}
                upcomingLabel={messages.upcoming}
                pendingLabel={messages.pendingApproval}
                startLabel={messages.record}
                uploadLabel={messages.uploadAudio}
                onStartMeeting={() => requestRecord({ instant: true })}
                onUpload={() => requestUpload()}
            />

            <MeetingsQuickActions actions={quickActions} />

            <MeetingsFilterBar
                search={search}
                onSearch={setSearch}
                searchPlaceholder={
                    locale === "ja" ? "会議・議事録を検索…" : "Search meetings and minutes…"
                }
                shortcutHint="⌘K"
                resetLabel={locale === "ja" ? "リセット" : "Reset"}
                onReset={() => {
                    setSearch("");
                    setStatusFilter("all");
                    setSortAsc(true);
                }}
            >
                <select
                    aria-label={locale === "ja" ? "ステータス" : "Status"}
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value as StatusFilter)}
                    className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700 transition-colors duration-200 hover:border-indigo-200 focus:border-indigo-300 focus:outline-none focus:ring-2 focus:ring-indigo-200/80"
                >
                    <option value="all">{locale === "ja" ? "すべて" : "All"}</option>
                    <option value="today">{messages.todayMeetings}</option>
                    <option value="upcoming">{messages.upcoming}</option>
                    <option value="past">{messages.past}</option>
                </select>
                <button
                    type="button"
                    onClick={() => setSortAsc((v) => !v)}
                    className={MEETINGS_BTN_TOOLBAR}
                >
                    {sortAsc
                        ? locale === "ja"
                            ? "古い順"
                            : "Oldest first"
                        : locale === "ja"
                          ? "新しい順"
                          : "Newest first"}
                </button>
                <Link
                    href={`/${product}/settings`}
                    className={MEETINGS_BTN_TOOLBAR}
                >
                    <Settings className="h-3.5 w-3.5" aria-hidden />
                    {locale === "ja" ? "設定" : "Settings"}
                </Link>
            </MeetingsFilterBar>

            <MeetingsDayTimeline
                title={messages.todayMeetings}
                tomorrowTitle={locale === "ja" ? "明日" : "Tomorrow"}
                todayEntries={timelineToday}
                tomorrowEntries={timelineTomorrow}
                emptyMessage={
                    locale === "ja"
                        ? "今日の予定はありません。即時会議を開始するか、録音をアップロードしてください。"
                        : "No meetings scheduled today. Start an instant meeting or upload a recording."
                }
                emptyCta={
                    <>
                        <button
                            type="button"
                            className={MEETINGS_BTN_PRIMARY}
                            onClick={() => requestRecord({ instant: true })}
                        >
                            {messages.record}
                        </button>
                        <button
                            type="button"
                            className={MEETINGS_BTN_GHOST}
                            onClick={() => requestUpload()}
                        >
                            {messages.uploadAudio}
                        </button>
                    </>
                }
            />

            {pending.length > 0 && (
                <section className="mb-8 space-y-3" aria-label={messages.pendingApproval}>
                    {pending.map((d) => (
                        <ApprovalCard
                            key={d.draft_id}
                            draft={{
                                draft_id: d.draft_id,
                                action_kind: d.action_kind as never,
                                title: d.title,
                                summary: d.summary,
                                expires_at: d.expires_at,
                                body: d.body,
                                body_unavailable: d.body_unavailable,
                                meta: d.meta,
                            }}
                            onResolved={() => void refresh()}
                        />
                    ))}
                </section>
            )}

            <section
                id="meeting-workspace"
                className="mb-6 rounded-xl border border-slate-200/70 bg-white p-4 shadow-sm transition duration-200 hover:border-indigo-200/60 hover:shadow-md"
                aria-label={locale === "ja" ? "会議ワークスペース" : "Meeting workspace"}
            >
                <div className="mb-4 flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3">
                    <div className="min-w-0">
                        <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                            {locale === "ja" ? "ワークスペース" : "Workspace"}
                        </p>
                        <h2 className="mt-0.5 font-serif text-xl text-slate-900">
                            {selected?.title ?? messages.pickMeeting}
                        </h2>
                        {selected && (
                            <p className="mt-0.5 text-xs text-slate-500 md:text-sm">
                                {fmtDate(selected.starts_at)} – {fmtTime(selected.ends_at)}
                                {selected.attendees.length > 0 &&
                                    ` · ${selected.attendees.join(", ")}`}
                            </p>
                        )}
                        {selected && selected.event_id !== ADHOC_MEETING_ID && (
                            <AddToProject kind="meeting" id={selected.event_id} title={selected.title} className="mt-2" />
                        )}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                        {selected?.meet_url ? (
                            <button
                                type="button"
                                className={MEETINGS_BTN_PRIMARY}
                                onClick={() => joinGoogleMeet(selected.meet_url, selected)}
                            >
                                <Video className="mr-1.5 inline h-3.5 w-3.5" aria-hidden />
                                {messages.joinGoogleMeet}
                            </button>
                        ) : null}
                        {selected && (
                            <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-600">
                                {durationLabel(selected.starts_at, selected.ends_at, locale)}
                            </span>
                        )}
                    </div>
                </div>

                {!selected ? (
                    <MeetingsEmptyWorkspace
                        message={messages.pickMeeting}
                        primaryAction={
                            <button
                                type="button"
                                className={MEETINGS_BTN_PRIMARY}
                                onClick={() => requestRecord({ instant: true })}
                            >
                                {messages.openAdhocMeeting}
                            </button>
                        }
                        secondaryAction={
                            <button
                                type="button"
                                className={MEETINGS_BTN_GHOST}
                                onClick={() => requestUpload()}
                            >
                                {messages.uploadAudio}
                            </button>
                        }
                    />
                ) : (
                    <>
                        <MeetingsWorkflowPipeline
                            title={locale === "ja" ? "会議ワークフロー" : "Meeting workflow"}
                            steps={workflowSteps}
                        />

                        {(recordingLive ||
                            filesForMeeting(allFiles, selected.event_id, "recording").some(
                                (f) => metaOf(f).status === "transcribing",
                            ) ||
                            filesForMeeting(allFiles, selected.event_id, "transcript").length === 0) && (
                            <MeetingsAiPipeline
                                title={locale === "ja" ? "AI 処理状況" : "AI processing status"}
                                stages={aiStages}
                            />
                        )}
                    </>
                )}

                {/* Live captions for the meeting being captured. Audio goes up as
                    PCM chunks and captions come back on the existing SSE; the
                    recorder above is unaffected and keeps producing the archive.
                    When captioning stops the captions become the meeting's
                    transcript, so the files are read again then. */}
                {session?.token && (
                    <LiveCaptions
                        meetingId={captureMeeting.event_id}
                        apiBase={agentApiBase()}
                        token={session.token}
                        product={product}
                        locale={locale === "ja" ? "ja" : "en"}
                        onStopped={() => void refreshLocal()}
                    />
                )}

                <MeetingAudio
                    ref={audioRef}
                    meetingId={captureMeeting.event_id}
                    meetingTitle={captureMeeting.title}
                    meetUrl={captureMeeting.meet_url}
                    extension={{ installed: recorder.installed, paired: recorder.paired }}
                    onRecordMeetWithExtension={recordMeetWithExtension}
                    files={allFiles}
                    attendees={captureMeeting.attendees}
                    onChanged={syncFromBackend}
                    onRecordingChange={setRecordingLive}
                    onRecordingStateChange={setRecordingUi}
                    pendingAction={pendingAudioAction}
                    onPendingActionHandled={() => setPendingAudioAction(null)}
                    suppressLiveBanner={recordingUi.active}
                    scrollLabel={
                        locale === "ja" ? "会議ファイルと議事録" : "Meeting files and minutes"
                    }
                    extraScrollContent={
                        selected ? (
                            <>
                                {selectedMinutesMd && (
                                    <MeetingsSummaryCard
                                        title={selected.title}
                                        markdown={selectedMinutesMd}
                                        locale={locale}
                                    />
                                )}
                                <div>
                                    <h3 className="mb-2 font-display text-sm font-semibold text-slate-900">
                                        {messages.minutes}
                                    </h3>
                                    {minutesFor(minutes, selected.event_id).length === 0 ? (
                                        <p className="text-xs text-slate-500">{messages.noMinutes}</p>
                                    ) : (
                                        minutesFor(minutes, selected.event_id).map((m) => {
                                            let md = "";
                                            try {
                                                md =
                                                    (JSON.parse(m.meta) as { minutes_md?: string })
                                                        .minutes_md ?? "";
                                            } catch {
                                                md = "";
                                            }
                                            return (
                                                <div
                                                    key={m.file_id}
                                                    className={`mt-2 rounded-lg border border-slate-200 bg-white p-3 text-sm ${MEETINGS_CARD_HOVER}`}
                                                >
                                                    {md ? (
                                                        <Markdown
                                                            content={md}
                                                            citations={[]}
                                                            activeRef={null}
                                                            onCitationClick={() => undefined}
                                                        />
                                                    ) : (
                                                        m.name
                                                    )}
                                                </div>
                                            );
                                        })
                                    )}
                                </div>
                            </>
                        ) : undefined
                    }
                />
            </section>

            <MeetRecorderCard {...recorder} />
            <GoogleMeetImportCard />

            <section className="mb-6 rounded-xl border border-slate-200/70 bg-white shadow-sm">
                <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
                    <h2 className="text-sm font-semibold text-slate-800">
                        {locale === "ja" ? "過去の会議" : "Past meetings"}
                    </h2>
                    <span className="text-xs text-slate-400">{filteredMeetings.length}</span>
                </div>
                <ul className="max-h-[min(20rem,40vh)] divide-y divide-slate-100 overflow-y-auto px-3 [scrollbar-gutter:stable]">
                    {filteredMeetings.length === 0 ? (
                        <li className="py-10 text-center text-sm text-slate-500">{messages.noMeetings}</li>
                    ) : (
                        filteredMeetings.slice(0, 12).map((ev) => {
                            const hasMins = minutesFor(minutes, ev.event_id).length > 0;
                            const hasPending = pending.some((d) => {
                                try {
                                    return JSON.parse(d.meta || "{}").meeting_id === ev.event_id;
                                } catch {
                                    return false;
                                }
                            });
                            return (
                                <MeetingsPastRow
                                    key={ev.event_id}
                                    title={ev.title}
                                    when={fmtDate(ev.starts_at)}
                                    duration={durationLabel(ev.starts_at, ev.ends_at, locale)}
                                    attendees={ev.attendees.length}
                                    summaryAvailable={hasMins}
                                    statusLabel={
                                        hasPending
                                            ? messages.pendingApproval
                                            : hasMins
                                              ? messages.minutes
                                              : messages.transcript
                                    }
                                    statusTone={hasPending ? "warn" : hasMins ? "success" : "neutral"}
                                    onOpen={() => pickMeeting(ev)}
                                    openLabel={locale === "ja" ? "開く" : "Open"}
                                />
                            );
                        })
                    )}
                </ul>
            </section>

            <MeetingsActivityFeed
                title={locale === "ja" ? "最近のアクティビティ" : "Recent activity"}
                groups={activityGroups}
            />
        </div>
    );
}
