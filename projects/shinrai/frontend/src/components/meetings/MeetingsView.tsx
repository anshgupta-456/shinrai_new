"use client";

/**
 * MeetingsView — MeetingList (today/upcoming/past from the live calendar) +
 * MeetingWorkspace (detail + committed minutes records) — P8·7 slice 6.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * v1 doctrine: meetings ARE calendar events; minutes land via the
 * meeting_minutes_writeback moat path and read back from files kind:"minutes".
 */
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { Markdown } from "@/components/trace/Markdown";
import { MeetingAudio } from "@/components/meetings/MeetingAudio";
import { SkeletonThreadList } from "@/components/ui/Skeleton";
import { WorkflowRail } from "@/components/ui/WorkflowRail";
import { useApp } from "@/lib/app-context";
import {
    listApprovals,
    listCalendarEvents,
    listFiles,
    type ApprovalRow,
    type CalendarEventSummary,
    type FileRow,
} from "@/lib/coreClient";
import { useCallback, useEffect, useMemo, useState } from "react";

type Group = "today" | "upcoming" | "past";

const ADHOC_MEETING_ID = "adhoc-workspace";

function groupOf(ev: CalendarEventSummary, now: Date): Group {
    const start = new Date(ev.starts_at);
    const dayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const dayEnd = new Date(dayStart);
    dayEnd.setDate(dayEnd.getDate() + 1);
    if (start >= dayStart && start < dayEnd) return "today";
    return start >= dayEnd ? "upcoming" : "past";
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
            const m = JSON.parse(f.meta) as { meeting_id?: string };
            return m.meeting_id === eventId;
        } catch {
            return false;
        }
    });
}

export function MeetingsView({
    onSelect,
}: {
    onSelect?: (ev: CalendarEventSummary | null) => void;
}) {
    const { session, product, locale, messages } = useApp();
    const [events, setEvents] = useState<CalendarEventSummary[]>([]);
    const [selected, setSelected] = useState<CalendarEventSummary | null>(null);
    const [minutes, setMinutes] = useState<FileRow[]>([]);
    const [allFiles, setAllFiles] = useState<FileRow[]>([]);
    const [pending, setPending] = useState<ApprovalRow[]>([]);
    const [loading, setLoading] = useState(true);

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
        };
    }, [messages.adhocMeetingTitle, messages.adhocMeetingHint]);

    const refresh = useCallback(async () => {
        if (!session) return;
        const opts = { token: session.token, product };
        const from = new Date();
        from.setDate(from.getDate() - 14);
        const to = new Date();
        to.setDate(to.getDate() + 14);
        // partial-tolerant: one failing endpoint never blanks the page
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

    /** local-data poll (files + approvals) every 8s; the Google calendar
     *  fetch is quota-bearing — once on mount + every 60s only. */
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

    /** Always land on a workspace: adhoc when empty, else today's first / upcoming / latest. */
    useEffect(() => {
        if (loading || selected) return;
        if (events.length === 0) {
            setSelected(adhocEvent);
            onSelect?.(adhocEvent);
            return;
        }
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

    const now = new Date();

    const groups: { key: Group; label: string }[] = [
        { key: "today", label: messages.todayMeetings },
        { key: "upcoming", label: messages.upcoming },
        { key: "past", label: messages.past },
    ];
    const fmt = (iso: string) =>
        new Date(iso).toLocaleString(locale === "ja" ? "ja-JP" : "en-US", {
            month: "short",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
        });

    return (
        <div className="flex h-full min-h-0 flex-col gap-6 overflow-y-auto lg:flex-row lg:overflow-hidden">
            <section className="lg:min-h-0 lg:w-[38%] lg:overflow-y-auto">
                {loading ? (
                    <SkeletonThreadList count={4} />
                ) : events.length === 0 ? (
                    <div className="shinrai-card space-y-3 p-4">
                        <p className="text-sm text-[var(--color-muted)]">{messages.noMeetings}</p>
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-primary text-sm"
                            onClick={() => {
                                setSelected(adhocEvent);
                                onSelect?.(adhocEvent);
                            }}
                        >
                            {messages.openAdhocMeeting}
                        </button>
                    </div>
                ) : (
                    <>
                    <div className="mb-4">
                        <button
                            type="button"
                            onClick={() => {
                                setSelected(adhocEvent);
                                onSelect?.(adhocEvent);
                            }}
                            className={`shinrai-card shinrai-card-interactive mb-3 w-full p-3 text-left text-sm ${
                                selected?.event_id === ADHOC_MEETING_ID
                                    ? "border-[var(--accent)]"
                                    : ""
                            }`}
                        >
                            <span className="block font-medium">{messages.openAdhocMeeting}</span>
                            <span className="text-xs text-[var(--color-muted)]">
                                {messages.adhocMeetingHint}
                            </span>
                        </button>
                    </div>
                    {groups.map(({ key, label }) => {
                        const list = events.filter((e) => groupOf(e, now) === key);
                        if (list.length === 0) return null;
                        return (
                            <div key={key} className="mb-4">
                                <h2 className="mb-1 text-xs font-medium uppercase tracking-wide text-[var(--color-muted)]">
                                    {label}
                                </h2>
                                <ul className="stagger-in space-y-1.5">
                                    {list.map((ev) => (
                                        <li key={ev.event_id}>
                                            <button
                                                type="button"
                                                onClick={() => {
                                                    setSelected(ev);
                                                    onSelect?.(ev);
                                                }}
                                                className={`shinrai-card shinrai-card-interactive w-full p-3 text-left text-sm ${
                                                    selected?.event_id === ev.event_id
                                                        ? "border-[var(--accent)]"
                                                        : ""
                                                }`}
                                            >
                                                <span className="block truncate font-medium">
                                                    {ev.title}
                                                </span>
                                                <span className="tabular text-xs text-[var(--color-muted)]">
                                                    {fmt(ev.starts_at)}
                                                    {ev.attendees.length > 0 &&
                                                        ` · ${ev.attendees.length} ${messages.attendeesCount}`}
                                                </span>
                                            </button>
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        );
                    })}
                    </>
                )}
            </section>
            <section className="min-w-0 flex-1 lg:min-h-0 lg:overflow-y-auto">
                {pending.length > 0 && (
                    <div className="stagger-in mb-4 space-y-3">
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
                                onResolved={() => void refresh()}
                            />
                        ))}
                    </div>
                )}
                {!selected ? (
                    <p className="text-sm text-[var(--color-muted)]">{messages.pickMeeting}</p>
                ) : (
                    <article className="shinrai-card space-y-3 p-5">
                        <h2 className="font-display text-xl font-semibold">{selected.title}</h2>
                        <p className="tabular text-sm text-[var(--color-muted)]">
                            {fmt(selected.starts_at)} – {fmt(selected.ends_at)}
                        </p>
                        {selected.attendees.length > 0 && (
                            <p className="text-sm">
                                <span className="text-[var(--color-muted)]">
                                    {messages.attendeesCount}:
                                </span>{" "}
                                {selected.attendees.join(", ")}
                            </p>
                        )}
                        {selected.description && (
                            <p className="text-sm whitespace-pre-wrap">{selected.description}</p>
                        )}
                        <WorkflowRail
                            title={locale === "ja" ? "会議ワークフロー" : "Meeting workflow"}
                            steps={[
                                {
                                    label: locale === "ja" ? "予定/ワークスペース" : "Workspace",
                                    detail:
                                        selected.event_id === ADHOC_MEETING_ID
                                            ? messages.adhocMeetingHint
                                            : selected.title,
                                },
                                {
                                    label: messages.recordings,
                                    detail:
                                        filesForMeeting(allFiles, selected.event_id, "recording").length > 0
                                            ? `${filesForMeeting(allFiles, selected.event_id, "recording").length} ${messages.recordings.toLowerCase()}`
                                            : messages.uploadAudio,
                                    state:
                                        filesForMeeting(allFiles, selected.event_id, "recording").some((f) => {
                                            try {
                                                return JSON.parse(f.meta).status === "failed";
                                            } catch {
                                                return false;
                                            }
                                        })
                                            ? "attention"
                                            : filesForMeeting(allFiles, selected.event_id, "recording").length > 0
                                              ? "ready"
                                              : "waiting",
                                },
                                {
                                    label: messages.transcript,
                                    detail:
                                        filesForMeeting(allFiles, selected.event_id, "transcript").length > 0
                                            ? locale === "ja"
                                                ? "Brainへ索引済み"
                                                : "Indexed into Brain"
                                            : messages.transcribing,
                                    state:
                                        filesForMeeting(allFiles, selected.event_id, "transcript").length > 0
                                            ? "ready"
                                            : "waiting",
                                },
                                {
                                    label: messages.minutesPreview,
                                    detail:
                                        pending.filter((d) => {
                                            try {
                                                const m = JSON.parse(d.meta || "{}") as { meeting_id?: string };
                                                return m.meeting_id === selected.event_id;
                                            } catch {
                                                return d.summary.includes(selected.event_id);
                                            }
                                        }).length > 0
                                            ? messages.pendingApproval
                                            : messages.generateMinutes,
                                    state:
                                        pending.some((d) => {
                                            try {
                                                const m = JSON.parse(d.meta || "{}") as { meeting_id?: string };
                                                return m.meeting_id === selected.event_id;
                                            } catch {
                                                return d.summary.includes(selected.event_id);
                                            }
                                        })
                                            ? "attention"
                                            : filesForMeeting(allFiles, selected.event_id, "transcript").length > 0
                                              ? "ready"
                                              : "waiting",
                                },
                                {
                                    label: messages.minutes,
                                    detail:
                                        minutesFor(minutes, selected.event_id).length > 0
                                            ? locale === "ja"
                                                ? "Files / Meetings に保存済み"
                                                : "Saved in Files and Meetings"
                                            : messages.noMinutes,
                                    state:
                                        minutesFor(minutes, selected.event_id).length > 0 ? "ready" : "waiting",
                                },
                            ]}
                        />
                        <MeetingAudio
                            meetingId={selected.event_id}
                            meetingTitle={selected.title}
                            files={allFiles}
                            onChanged={() => void refresh()}
                        />
                        <div>
                            <h3 className="font-display mb-1 text-base font-semibold">
                                {messages.minutes}
                            </h3>
                            {minutesFor(minutes, selected.event_id).length === 0 ? (
                                <p className="text-sm text-[var(--color-muted)]">
                                    {messages.noMinutes}
                                </p>
                            ) : (
                                minutesFor(minutes, selected.event_id).map((m) => {
                                    let md = "";
                                    try {
                                        md = (JSON.parse(m.meta) as { minutes_md?: string })
                                            .minutes_md ?? "";
                                    } catch {
                                        md = "";
                                    }
                                    return (
                                        <div
                                            key={m.file_id}
                                            className="mt-2 rounded-lg border border-[var(--line)] p-3 text-sm"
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
                    </article>
                )}
            </section>
        </div>
    );
}
