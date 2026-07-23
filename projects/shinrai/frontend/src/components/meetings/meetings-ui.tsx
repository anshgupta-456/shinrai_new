"use client";

/**
 * Meetings page presentation components — layout-only, no API calls.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type { ReactNode } from "react";
import {
    Calendar,
    CheckCircle2,
    Clock,
    FileUp,
    Mic,
    Radio,
    Search,
    Sparkles,
    Upload,
    Users,
    Video,
    X,
} from "lucide-react";
import { SiGooglecalendar } from "react-icons/si";

const BG = "/bg-japan.jpg";

/** Shared hover wash for meetings card surfaces */
export const MEETINGS_CARD_HOVER =
    "transition-all duration-200 hover:border-indigo-200/90 hover:bg-indigo-50/50 hover:shadow-sm";

/** Primary CTA — product blue accent with visible hover */
export const MEETINGS_BTN_PRIMARY =
    "shinrai-btn shinrai-btn-primary inline-flex items-center justify-center gap-1.5 text-xs transition-all duration-200 hover:brightness-110 hover:shadow-md hover:ring-2 hover:ring-indigo-300/60 active:scale-[0.98] md:text-sm disabled:pointer-events-none disabled:opacity-50";

export const MEETINGS_BTN_GHOST =
    "shinrai-btn shinrai-btn-ghost inline-flex items-center justify-center gap-1.5 text-xs transition-all duration-200 hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-800 hover:shadow-sm active:scale-[0.98] md:text-sm disabled:pointer-events-none disabled:opacity-50";

/** Toolbar / filter / secondary actions */
export const MEETINGS_BTN_TOOLBAR =
    "inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 shadow-sm transition-all duration-200 hover:border-indigo-200 hover:bg-indigo-50 hover:text-indigo-800 hover:shadow-sm active:scale-[0.98]";

export const MEETINGS_BTN_GHOST_SM =
    "shinrai-btn shinrai-btn-ghost text-xs transition-all duration-200 hover:border-indigo-200 hover:bg-indigo-50 hover:text-indigo-800 active:scale-[0.98]";

/** Recording dock controls */
export const MEETINGS_BTN_RECORD_SECONDARY =
    "inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-white px-3 py-1.5 text-xs font-medium text-rose-800 shadow-sm transition-all duration-200 hover:border-rose-300 hover:bg-rose-100 hover:shadow-md active:scale-[0.98]";

export const MEETINGS_BTN_RECORD_STOP =
    "inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition-all duration-200 hover:bg-rose-700 hover:shadow-md hover:ring-2 hover:ring-rose-300/70 active:scale-[0.98]";

export function MeetingsContentScroller({
    children,
    label,
}: {
    children: ReactNode;
    label?: string;
}) {
    return (
        <div
            className="max-h-[min(26rem,48vh)] overflow-y-auto overflow-x-hidden rounded-xl border border-slate-200/80 bg-slate-50/30 pr-1 transition-colors duration-200 hover:border-indigo-200/80 hover:bg-indigo-50/25 [scrollbar-gutter:stable]"
            aria-label={label}
        >
            <div className="space-y-3 p-3">{children}</div>
        </div>
    );
}

export function MeetingsCompactHero({
    title,
    subtitle,
    eyebrow,
    todayCount,
    upcomingCount,
    pendingCount,
    todayLabel,
    upcomingLabel,
    pendingLabel,
    onStartMeeting,
    onUpload,
    startLabel,
    uploadLabel,
}: {
    title: string;
    subtitle: string;
    eyebrow: string;
    todayCount: number;
    upcomingCount: number;
    pendingCount: number;
    todayLabel: string;
    upcomingLabel: string;
    pendingLabel: string;
    onStartMeeting: () => void;
    onUpload: () => void;
    startLabel: string;
    uploadLabel: string;
}) {
    return (
        <section className="relative mb-4 overflow-hidden rounded-xl border border-slate-200/70 bg-white/85 shadow-sm">
            <div
                className="pointer-events-none absolute inset-0 bg-no-repeat opacity-[0.55]"
                style={{ backgroundImage: `url(${BG})`, backgroundSize: "cover", backgroundPosition: "center" }}
            />
            <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-white via-white/70 to-white/20" />
            <div className="relative flex flex-col gap-3 p-3 md:flex-row md:items-center md:justify-between md:p-4">
                <div className="min-w-0">
                    <p className="mb-0.5 text-[10px] font-medium uppercase tracking-[0.16em] text-slate-500">
                        {eyebrow}
                    </p>
                    <h1 className="font-serif text-xl leading-tight text-slate-900 md:text-2xl">{title}</h1>
                    <p className="mt-0.5 max-w-xl text-xs text-slate-500 md:text-sm">{subtitle}</p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                        <HeroChip>{todayCount} {todayLabel}</HeroChip>
                        <HeroChip>{upcomingCount} {upcomingLabel}</HeroChip>
                        {pendingCount > 0 && (
                            <HeroChip tone="amber">{pendingCount} {pendingLabel}</HeroChip>
                        )}
                    </div>
                </div>
                <div className="flex shrink-0 flex-wrap gap-2">
                    <button
                        type="button"
                        onClick={onStartMeeting}
                        className={MEETINGS_BTN_PRIMARY}
                    >
                        <Mic className="h-4 w-4" aria-hidden />
                        {startLabel}
                    </button>
                    <button
                        type="button"
                        onClick={onUpload}
                        className={MEETINGS_BTN_GHOST}
                    >
                        <Upload className="h-4 w-4" aria-hidden />
                        {uploadLabel}
                    </button>
                </div>
            </div>
        </section>
    );
}

function HeroChip({ children, tone = "default" }: { children: ReactNode; tone?: "default" | "amber" }) {
    const cls =
        tone === "amber"
            ? "border-amber-200/80 bg-amber-50/90 text-amber-800"
            : "border-slate-200/80 bg-white/90 text-slate-600";
    return (
        <span className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${cls}`}>{children}</span>
    );
}

export function MeetingsQuickActions({
    actions,
}: {
    actions: Array<{ id: string; label: string; hint: string; icon: ReactNode; onClick: () => void }>;
}) {
    return (
        <section aria-label="Quick actions" className="mb-4 grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-4">
            {actions.map((a) => (
                <button
                    key={a.id}
                    type="button"
                    onClick={a.onClick}
                    className="group flex items-start gap-2.5 rounded-lg border border-slate-200/80 bg-white p-3 text-left shadow-sm transition duration-200 hover:-translate-y-0.5 hover:border-indigo-200/90 hover:bg-indigo-50/45 hover:shadow-md active:scale-[0.99]"
                >
                    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-md bg-slate-50 text-slate-700 ring-1 ring-slate-100 transition duration-200 group-hover:bg-indigo-100 group-hover:text-indigo-700 group-hover:ring-indigo-100">
                        {a.icon}
                    </span>
                    <span className="min-w-0">
                        <span className="block text-xs font-semibold text-slate-900 md:text-sm">{a.label}</span>
                        <span className="mt-0.5 block text-[11px] text-slate-500">{a.hint}</span>
                    </span>
                </button>
            ))}
        </section>
    );
}

export type KpiCard = {
    id: string;
    label: string;
    value: number | string;
    hint?: string;
    icon: ReactNode;
    tone?: "default" | "live" | "warn" | "success";
};

export function MeetingsKpiGrid({ cards }: { cards: KpiCard[] }) {
    return (
        <section aria-label="Meeting overview" className="mb-4 grid grid-cols-2 gap-2 lg:grid-cols-3 xl:grid-cols-6">
            {cards.map((c) => (
                <KpiCardView key={c.id} {...c} />
            ))}
        </section>
    );
}

function KpiCardView({ label, value, hint, icon, tone = "default" }: KpiCard) {
    const toneCfg = {
        default: {
            dot: "bg-slate-300",
            bar: "group-hover:scale-x-100 group-hover:bg-indigo-600",
            hover: "hover:border-indigo-200 hover:bg-gradient-to-br hover:from-indigo-50/90 hover:to-white hover:shadow-md",
            icon: "text-slate-500 transition-colors duration-200 group-hover:text-indigo-700",
            value: "text-slate-900 group-hover:text-indigo-950",
        },
        live: {
            dot: "bg-rose-500 animate-pulse",
            bar: "group-hover:scale-x-100 group-hover:bg-rose-600",
            hover: "hover:border-rose-200 hover:bg-gradient-to-br hover:from-rose-50/90 hover:to-white hover:shadow-md",
            icon: "text-slate-500 transition-colors duration-200 group-hover:text-rose-700",
            value: "text-slate-900 group-hover:text-rose-950",
        },
        warn: {
            dot: "bg-amber-400",
            bar: "group-hover:scale-x-100 group-hover:bg-amber-500",
            hover: "hover:border-amber-200 hover:bg-gradient-to-br hover:from-amber-50/90 hover:to-white hover:shadow-md",
            icon: "text-slate-500 transition-colors duration-200 group-hover:text-amber-700",
            value: "text-slate-900 group-hover:text-amber-950",
        },
        success: {
            dot: "bg-emerald-400",
            bar: "group-hover:scale-x-100 group-hover:bg-emerald-600",
            hover: "hover:border-emerald-200 hover:bg-gradient-to-br hover:from-emerald-50/90 hover:to-white hover:shadow-md",
            icon: "text-slate-500 transition-colors duration-200 group-hover:text-emerald-700",
            value: "text-slate-900 group-hover:text-emerald-950",
        },
    }[tone];
    return (
        <div
            className={`group relative cursor-default overflow-hidden rounded-lg border border-slate-200/70 bg-white p-2.5 shadow-sm transition-all duration-200 ${toneCfg.hover}`}
        >
            <span
                className={`pointer-events-none absolute inset-x-0 top-0 h-0.5 origin-left scale-x-0 transition-transform duration-200 ${toneCfg.bar}`}
                aria-hidden
            />
            <div className="mb-1.5 flex items-center justify-between gap-2">
                <span className={toneCfg.icon}>{icon}</span>
                <span className={`h-1.5 w-1.5 rounded-full ${toneCfg.dot}`} aria-hidden />
            </div>
            <p className={`font-serif text-xl tabular-nums leading-none transition-colors duration-200 ${toneCfg.value}`}>
                {value}
            </p>
            <p className="mt-0.5 text-[10px] font-medium uppercase tracking-wide text-slate-500 transition-colors duration-200 group-hover:text-indigo-800/80">
                {label}
            </p>
            {hint && <p className="mt-0.5 text-[10px] text-slate-400">{hint}</p>}
        </div>
    );
}

export function MeetingsFilterBar({
    search,
    onSearch,
    searchPlaceholder,
    shortcutHint,
    onReset,
    resetLabel,
    children,
}: {
    search: string;
    onSearch: (v: string) => void;
    searchPlaceholder: string;
    shortcutHint: string;
    onReset: () => void;
    resetLabel: string;
    children?: ReactNode;
}) {
    return (
        <div className="sticky top-0 z-20 -mx-4 mb-4 border-b border-slate-200/80 bg-[#f6f8fc]/95 px-4 py-2 backdrop-blur-md md:-mx-6 md:px-6">
            <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
                <div className="relative min-w-0 flex-1">
                    <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                        type="search"
                        value={search}
                        onChange={(e) => onSearch(e.target.value)}
                        placeholder={searchPlaceholder}
                        aria-label={searchPlaceholder}
                        className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-10 pr-24 text-sm text-slate-800 shadow-sm outline-none transition placeholder:text-slate-400 focus:border-slate-400 focus:ring-2 focus:ring-slate-200/80"
                    />
                    <kbd className="pointer-events-none absolute right-3 top-1/2 hidden -translate-y-1/2 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] text-slate-400 sm:inline">
                        {shortcutHint}
                    </kbd>
                </div>
                <div className="flex flex-wrap items-center gap-2">{children}</div>
                <button
                    type="button"
                    onClick={onReset}
                    className={MEETINGS_BTN_TOOLBAR}
                >
                    <X className="h-3.5 w-3.5" aria-hidden />
                    {resetLabel}
                </button>
            </div>
        </div>
    );
}

export type TimelineEntry = {
    id: string;
    time: string;
    title: string;
    meta?: string;
    active?: boolean;
    onClick?: () => void;
};

export function MeetingsDayTimeline({
    title,
    tomorrowTitle,
    todayEntries,
    tomorrowEntries,
    emptyMessage,
    emptyCta,
}: {
    title: string;
    tomorrowTitle: string;
    todayEntries: TimelineEntry[];
    tomorrowEntries: TimelineEntry[];
    emptyMessage: string;
    emptyCta?: ReactNode;
}) {
    const hasAny = todayEntries.length > 0 || tomorrowEntries.length > 0;
    return (
        <section className="mb-6 rounded-xl border border-slate-200/70 bg-white p-4 shadow-sm">
            <h2 className="mb-3 flex items-center gap-2 text-xs font-semibold text-slate-800 md:text-sm">
                <Clock className="h-4 w-4 text-slate-500" aria-hidden />
                {title}
            </h2>
            {!hasAny ? (
                <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/50 px-6 py-10 text-center">
                    <Calendar className="mx-auto mb-3 h-8 w-8 text-slate-300" aria-hidden />
                    <p className="text-sm text-slate-600">{emptyMessage}</p>
                    {emptyCta && <div className="mt-4 flex flex-wrap justify-center gap-2">{emptyCta}</div>}
                </div>
            ) : (
                <div className="space-y-6">
                    {todayEntries.length > 0 && (
                        <TimelineGroup label={title} entries={todayEntries} />
                    )}
                    {tomorrowEntries.length > 0 && (
                        <TimelineGroup label={tomorrowTitle} entries={tomorrowEntries} />
                    )}
                </div>
            )}
        </section>
    );
}

function TimelineGroup({ label, entries }: { label: string; entries: TimelineEntry[] }) {
    return (
        <div>
            <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-400">{label}</p>
            <ol className="relative space-y-0 border-l border-slate-200 pl-4">
                {entries.map((e) => (
                    <li key={e.id} className="relative pb-4 last:pb-0">
                        <span
                            className={`absolute -left-[5px] top-1.5 h-2 w-2 rounded-full ring-2 ring-white ${
                                e.active ? "bg-indigo-600" : "bg-slate-300"
                            }`}
                            aria-hidden
                        />
                        <button
                            type="button"
                            onClick={e.onClick}
                            className={`group w-full rounded-lg border border-transparent px-3 py-2 text-left transition duration-200 hover:border-indigo-100 hover:bg-indigo-50/55 ${
                                e.active
                                    ? "border-indigo-100 bg-indigo-50/40 ring-1 ring-indigo-200/80"
                                    : ""
                            }`}
                        >
                            <span className="tabular text-xs font-medium text-indigo-600 group-hover:text-indigo-700">
                                {e.time}
                            </span>
                            <span className="mt-0.5 block text-sm font-medium text-slate-900 group-hover:text-slate-950">
                                {e.title}
                            </span>
                            {e.meta && <span className="mt-0.5 block text-xs text-slate-500">{e.meta}</span>}
                        </button>
                    </li>
                ))}
            </ol>
        </div>
    );
}

export type PipelineStep = {
    id: string;
    label: string;
    state: "done" | "running" | "waiting" | "error";
    detail?: string;
};

export function MeetingsWorkflowPipeline({ title, steps }: { title: string; steps: PipelineStep[] }) {
    return (
        <section aria-label={title} className="mb-4 rounded-lg border border-slate-200/70 bg-white p-3 shadow-sm transition duration-200 hover:border-indigo-200/70 hover:bg-indigo-50/25">
            <h2 className="mb-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">{title}</h2>
            <ol className="flex flex-col gap-2 md:flex-row md:items-stretch md:gap-0">
                {steps.map((step, i) => (
                    <li key={step.id} className="flex min-w-0 flex-1 items-center gap-2 md:flex-col md:gap-3 md:px-2">
                        <div className="flex w-full min-w-0 flex-1 flex-col items-center text-center">
                            <StepBadge state={step.state} index={i + 1} />
                            <p className="mt-2 text-xs font-semibold text-slate-800">{step.label}</p>
                            {step.detail && (
                                <p className="mt-0.5 line-clamp-2 text-[10px] leading-snug text-slate-500">{step.detail}</p>
                            )}
                        </div>
                        {i < steps.length - 1 && (
                            <span
                                className="hidden shrink-0 text-slate-300 md:block md:pb-8"
                                aria-hidden
                            >
                                →
                            </span>
                        )}
                    </li>
                ))}
            </ol>
        </section>
    );
}

function StepBadge({ state, index }: { state: PipelineStep["state"]; index: number }) {
    const base = "flex h-8 w-8 items-center justify-center rounded-full text-xs font-bold transition";
    if (state === "done") return <span className={`${base} bg-emerald-500 text-white`}>✓</span>;
    if (state === "running")
        return (
            <span className={`${base} bg-indigo-600 text-white ring-4 ring-indigo-100`}>
                <Sparkles className="h-3.5 w-3.5 animate-pulse" aria-hidden />
            </span>
        );
    if (state === "error") return <span className={`${base} bg-rose-500 text-white`}>!</span>;
    return <span className={`${base} bg-slate-100 text-slate-500 ring-1 ring-slate-200`}>{index}</span>;
}

export type AiStage = { label: string; progress: number; state: "done" | "running" | "waiting" | "error" };

export function MeetingsAiPipeline({ title, stages }: { title: string; stages: AiStage[] }) {
    return (
        <section className="mb-4 rounded-lg border border-slate-200/70 bg-slate-50/80 p-3 transition duration-200 hover:border-indigo-200/70 hover:bg-indigo-50/35">
            <h2 className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                <Sparkles className="h-3.5 w-3.5 text-indigo-500" aria-hidden />
                {title}
            </h2>
            <ul className="space-y-3">
                {stages.map((s) => (
                    <li key={s.label}>
                        <div className="mb-1 flex items-center justify-between text-xs">
                            <span className="font-medium text-slate-700">{s.label}</span>
                            <span className="text-slate-400">
                                {s.state === "done" ? "100%" : s.state === "running" ? "…" : "—"}
                            </span>
                        </div>
                        <div className="h-1.5 overflow-hidden rounded-full bg-slate-200">
                            <div
                                className={`h-full rounded-full transition-all duration-300 ${
                                    s.state === "error"
                                        ? "bg-rose-500"
                                        : s.state === "done"
                                          ? "bg-emerald-500"
                                          : s.state === "running"
                                            ? "bg-indigo-500 animate-pulse"
                                            : "bg-slate-300"
                                }`}
                                style={{ width: `${Math.max(0, Math.min(100, s.progress))}%` }}
                            />
                        </div>
                    </li>
                ))}
            </ul>
        </section>
    );
}

export function MeetingsRecordingLive({
    elapsed,
    recording,
    paused,
    onStop,
    onPause,
    onResume,
    stopLabel,
    pauseLabel,
    resumeLabel,
    liveLabel,
    meetingTitle,
    className = "",
    variant = "inline",
}: {
    elapsed: string;
    recording: boolean;
    paused: boolean;
    onStop: () => void;
    onPause: () => void;
    onResume: () => void;
    stopLabel: string;
    pauseLabel: string;
    resumeLabel: string;
    liveLabel: string;
    meetingTitle?: string;
    className?: string;
    variant?: "inline" | "dock";
}) {
    if (!recording) return null;
    const dock = variant === "dock";
    return (
        <div
            className={`rounded-xl border border-rose-200/90 bg-gradient-to-r from-rose-50/95 via-rose-50/80 to-white p-4 shadow-md ring-1 ring-rose-100/80 ${
                dock ? "backdrop-blur-sm" : "mb-4"
            } ${className}`}
            role="region"
            aria-label={liveLabel}
        >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                    <span className="inline-flex items-center gap-2 text-sm font-semibold text-rose-800">
                        <span className="relative flex h-2.5 w-2.5">
                            {!paused && (
                                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-rose-400 opacity-75" />
                            )}
                            <span
                                className={`relative inline-flex h-2.5 w-2.5 rounded-full ${
                                    paused ? "bg-amber-500" : "bg-rose-500"
                                }`}
                            />
                        </span>
                        {paused
                            ? liveLabel.includes("録")
                                ? "一時停止中"
                                : "Recording paused"
                            : liveLabel}
                        <span className="tabular font-mono text-base font-normal text-rose-700">{elapsed}</span>
                    </span>
                    {meetingTitle && (
                        <p className="mt-0.5 truncate text-xs text-rose-700/80">{meetingTitle}</p>
                    )}
                </div>
                <div className="flex shrink-0 flex-wrap gap-2">
                    {paused ? (
                        <button
                            type="button"
                            className={MEETINGS_BTN_RECORD_SECONDARY}
                            onClick={onResume}
                        >
                            {resumeLabel}
                        </button>
                    ) : (
                        <button
                            type="button"
                            className={MEETINGS_BTN_RECORD_SECONDARY}
                            onClick={onPause}
                        >
                            {pauseLabel}
                        </button>
                    )}
                    <button
                        type="button"
                        className={MEETINGS_BTN_RECORD_STOP}
                        onClick={onStop}
                    >
                        ■ {stopLabel}
                    </button>
                </div>
            </div>
            <div className="flex h-10 items-end justify-center gap-0.5" aria-hidden>
                {Array.from({ length: 32 }).map((_, i) => (
                    <span
                        key={i}
                        className={`w-1 rounded-full bg-rose-400/70 ${paused ? "h-2" : "h-3 animate-pulse"}`}
                        style={{
                            animationDelay: `${i * 40}ms`,
                            height: paused ? 8 : undefined,
                            transform: paused ? undefined : `scaleY(${0.4 + (i % 5) * 0.15})`,
                        }}
                    />
                ))}
            </div>
        </div>
    );
}

export function MeetingsPastRow({
    title,
    when,
    duration,
    attendees,
    statusLabel,
    statusTone,
    summaryAvailable,
    onOpen,
    openLabel,
}: {
    title: string;
    when: string;
    duration?: string;
    attendees: number;
    statusLabel: string;
    statusTone: "neutral" | "success" | "warn" | "live";
    summaryAvailable: boolean;
    onOpen: () => void;
    openLabel: string;
}) {
    const toneCls = {
        neutral: "bg-slate-100 text-slate-600",
        success: "bg-emerald-50 text-emerald-700",
        warn: "bg-amber-50 text-amber-800",
        live: "bg-rose-50 text-rose-700",
    }[statusTone];
    return (
        <li className="group -mx-1 flex flex-col gap-3 rounded-lg border border-transparent px-2 py-3 transition duration-200 hover:border-indigo-100/80 hover:bg-indigo-50/40 sm:flex-row sm:items-center">
            <div className="min-w-0 flex-1">
                <button
                    type="button"
                    onClick={onOpen}
                    className="text-left text-sm font-semibold text-slate-900 transition hover:text-indigo-700"
                >
                    {title}
                </button>
                <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
                    <span className="inline-flex items-center gap-1">
                        <Clock className="h-3 w-3" aria-hidden />
                        {when}
                        {duration && ` · ${duration}`}
                    </span>
                    <span className="inline-flex items-center gap-1">
                        <Users className="h-3 w-3" aria-hidden />
                        {attendees}
                    </span>
                    {summaryAvailable && (
                        <span className="inline-flex items-center gap-1 text-emerald-600">
                            <CheckCircle2 className="h-3 w-3" aria-hidden />
                            Summary
                        </span>
                    )}
                </p>
            </div>
            <div className="flex items-center gap-2">
                <span className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${toneCls}`}>{statusLabel}</span>
                <button
                    type="button"
                    onClick={onOpen}
                    className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 opacity-100 transition-all duration-200 hover:border-indigo-300 hover:bg-indigo-600 hover:text-white hover:shadow-sm sm:opacity-0 sm:group-hover:opacity-100 sm:focus:opacity-100"
                >
                    {openLabel}
                </button>
            </div>
        </li>
    );
}

export type ActivityItem = { id: string; text: string; time?: string };

export function MeetingsActivityFeed({
    title,
    groups,
}: {
    title: string;
    groups: Array<{ label: string; items: ActivityItem[] }>;
}) {
    if (groups.every((g) => g.items.length === 0)) return null;
    return (
        <section className="mb-8 rounded-2xl border border-slate-200/70 bg-white p-5 shadow-sm">
            <h2 className="mb-4 text-sm font-semibold text-slate-800">{title}</h2>
            <div className="space-y-5">
                {groups.map(
                    (g) =>
                        g.items.length > 0 && (
                            <div key={g.label}>
                                <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">
                                    {g.label}
                                </p>
                                <ul className="space-y-2">
                                    {g.items.map((item) => (
                                        <li
                                            key={item.id}
                                            className="flex items-start gap-2 text-sm text-slate-700"
                                        >
                                            <CheckCircle2
                                                className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500"
                                                aria-hidden
                                            />
                                            <span>{item.text}</span>
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        ),
                )}
            </div>
        </section>
    );
}

export function MeetingsPageFooter({ children }: { children: ReactNode }) {
    return (
        <footer className="mt-4 border-t border-slate-200/80 pt-6 text-center text-xs text-slate-400">
            {children}
        </footer>
    );
}

export function MeetingsEmptyWorkspace({
    message,
    primaryAction,
    secondaryAction,
}: {
    message: string;
    primaryAction: ReactNode;
    secondaryAction?: ReactNode;
}) {
    return (
        <div className="rounded-2xl border border-dashed border-slate-200 bg-slate-50/60 px-6 py-12 text-center transition duration-200 hover:border-indigo-200/80 hover:bg-indigo-50/35">
            <Video className="mx-auto mb-4 h-10 w-10 text-slate-300" aria-hidden />
            <p className="mx-auto max-w-md text-sm text-slate-600">{message}</p>
            <div className="mt-5 flex flex-wrap justify-center gap-2">
                {primaryAction}
                {secondaryAction}
            </div>
        </div>
    );
}

export function MeetingsSummaryCard({
    title,
    markdown,
    locale,
}: {
    title: string;
    markdown: string;
    locale: string;
}) {
    const sections = parseMinutesSections(markdown);
    return (
        <section className="mb-6 overflow-hidden rounded-xl border border-slate-200/70 bg-white shadow-sm">
            <div className="border-b border-slate-100 bg-slate-50/50 px-4 py-2.5">
                <h3 className="text-xs font-semibold text-slate-800 md:text-sm">
                    {locale === "ja" ? "AI 議事録サマリー" : "AI meeting summary"}
                </h3>
                <p className="mt-0.5 truncate text-xs text-slate-500">{title}</p>
            </div>
            <div className="grid gap-3 p-3 md:grid-cols-2">
                {sections.map((s) => (
                    <div
                        key={s.heading}
                        className={`rounded-lg border border-slate-100 bg-slate-50/40 p-3 ${MEETINGS_CARD_HOVER}`}
                    >
                        <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                            {s.heading}
                        </h4>
                        <ul className="space-y-1.5 text-sm leading-relaxed text-slate-700">
                            {s.items.length === 0 ? (
                                <li className="text-slate-400">—</li>
                            ) : (
                                s.items.map((line, i) => (
                                    <li key={i} className="flex gap-2">
                                        <span className="text-slate-300">·</span>
                                        <span>{line}</span>
                                    </li>
                                ))
                            )}
                        </ul>
                    </div>
                ))}
            </div>
        </section>
    );
}

function parseMinutesSections(md: string): Array<{ heading: string; items: string[] }> {
    const headings = [
        "Summary",
        "要約",
        "Decisions",
        "決定事項",
        "Action Items",
        "アクション",
        "Open Questions",
        "未解決",
        "Notes",
        "メモ",
    ];
    const lines = md.split("\n");
    const out: Array<{ heading: string; items: string[] }> = [];
    let current: { heading: string; items: string[] } | null = null;
    for (const line of lines) {
        const h = line.replace(/^#+\s*/, "").trim();
        if (headings.some((x) => h.toLowerCase().includes(x.toLowerCase()) || h.includes(x))) {
            if (current) out.push(current);
            current = { heading: h, items: [] };
            continue;
        }
        const bullet = line.replace(/^[-*•]\s*/, "").trim();
        if (current && bullet && !line.startsWith("#")) {
            current.items.push(bullet);
        }
    }
    if (current) out.push(current);
    if (out.length === 0) {
        return [{ heading: "Summary", items: md.split("\n").filter(Boolean).slice(0, 6) }];
    }
    return out.slice(0, 6);
}

export { SiGooglecalendar, FileUp, Radio, Mic };
