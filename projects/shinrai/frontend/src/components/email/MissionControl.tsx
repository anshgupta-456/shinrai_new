"use client";

/**
 * MissionControl.tsx — the Email page's intelligence surfaces (A4/A5).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * THE REFRAME
 * A mail client answers "what arrived?". This answers "what needs me?" — which is
 * the question people actually wake up with. Folders are demoted; the work queue,
 * the day's briefing and the evidence behind every claim are the frame.
 *
 * WHAT IS AND IS NOT GENERATED
 * Every number, chip, bucket, insight, health metric and related item on this page
 * is COUNTED or JOINED deterministically on the BE. The only model-derived surface
 * is the conversation summary, which is explicitly requested and whose claims are
 * citation-verified before they arrive.
 *
 * A tile with no grounding is OMITTED, never filled with a plausible value. That
 * is why the fact grid can show three tiles instead of four, and why a relationship
 * with no measured latency says "not enough data" instead of "0h".
 *
 * NOTHING HERE EXECUTES. Accepting a suggested action records intent through the
 * shared Action service; sending still travels mint → human approve → executor.
 */
import { useCallback, useEffect, useState } from "react";
import {
    AlertTriangle,
    ArrowRight,
    CalendarClock,
    Check,
    CircleSlash,
    Clock,
    ExternalLink,
    FileText,
    Inbox as InboxIcon,
    Landmark,
    Lightbulb,
    ListChecks,
    Mail,
    MessageSquare,
    Newspaper,
    ShieldCheck,
    Sparkles,
    Stamp,
    TriangleAlert,
    Users,
} from "lucide-react";
import { SiGithub, SiGooglecalendar } from "react-icons/si";
import {
    fetchConversationSummary,
    fetchInboxHealth,
    fetchInboxInsights,
    fetchThreadContext,
    listActions,
    setActionStatus,
    type Action,
    type ActionStatus,
    type ApiOptions,
    type ConversationSummary,
    type InboxBriefing,
    type InboxHealth,
    type InboxInsight,
    type SmartBucket,
    type ThreadContext,
} from "@/lib/coreClient";

type Loc = "en" | "ja";
const t = (loc: Loc, en: string, ja: string) => (loc === "ja" ? ja : en);

const CARD = "rounded-2xl border border-slate-200 bg-white/90 shadow-sm";
const CARD_TITLE =
    "text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-400";

/* ══ 1. Work Queue — the primary navigation ═══════════════════════════════ */

const QUEUE: { bucket: SmartBucket; en: string; ja: string; icon: typeof InboxIcon; tone: string }[] = [
    { bucket: "needs_reply", en: "Needs Reply", ja: "要返信", icon: MessageSquare, tone: "text-indigo-500" },
    { bucket: "urgent", en: "Urgent", ja: "緊急", icon: TriangleAlert, tone: "text-rose-500" },
    { bucket: "waiting_on", en: "Waiting On", ja: "返信待ち", icon: Clock, tone: "text-amber-500" },
    { bucket: "approvals", en: "Approvals", ja: "承認", icon: Stamp, tone: "text-violet-500" },
    { bucket: "finance", en: "Finance", ja: "金融・お支払い", icon: Landmark, tone: "text-emerald-500" },
    { bucket: "security", en: "Security", ja: "セキュリティ", icon: ShieldCheck, tone: "text-sky-600" },
    { bucket: "team_updates", en: "Team Updates", ja: "チーム更新", icon: Users, tone: "text-sky-500" },
    { bucket: "newsletters", en: "Newsletters", ja: "ニュースレター", icon: Newspaper, tone: "text-slate-400" },
    { bucket: "fyi", en: "FYI", ja: "参考", icon: InboxIcon, tone: "text-slate-400" },
];

export function WorkQueueRail({
    counts,
    active,
    onSelect,
    locale,
    actionCount,
    unreadCount,
}: {
    counts: Record<SmartBucket, number> | null;
    active: SmartBucket | null;
    onSelect: (bucket: SmartBucket | null) => void;
    locale: Loc;
    actionCount: number;
    unreadCount: number;
}) {
    const Row = ({
        icon: Icon,
        tone,
        label,
        count,
        on,
        onClick,
    }: {
        icon: typeof InboxIcon;
        tone: string;
        label: string;
        count: number;
        on: boolean;
        onClick: () => void;
    }) => (
        <button
            type="button"
            onClick={onClick}
            className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition ${
                on
                    ? "bg-indigo-50 font-semibold text-indigo-700"
                    : "text-slate-600 hover:bg-slate-50"
            }`}
        >
            <Icon className={`h-4 w-4 shrink-0 ${on ? "text-indigo-600" : tone}`} />
            <span className="min-w-0 flex-1 truncate text-left">{label}</span>
            <span className="shrink-0 tabular-nums text-xs text-slate-400">{count}</span>
        </button>
    );

    return (
        <div className={`${CARD} p-3`}>
            <div className={`mb-2 px-1.5 ${CARD_TITLE}`}>{t(locale, "Work queue", "作業キュー")}</div>

            <div className="space-y-0.5">
                {QUEUE.map((q) => {
                    const n = counts?.[q.bucket] ?? 0;
                    // An empty bucket is clutter, not navigation.
                    if (n === 0 && active !== q.bucket) return null;
                    return (
                        <Row
                            key={q.bucket}
                            icon={q.icon}
                            tone={q.tone}
                            label={locale === "ja" ? q.ja : q.en}
                            count={n}
                            on={active === q.bucket}
                            onClick={() => onSelect(active === q.bucket ? null : q.bucket)}
                        />
                    );
                })}

                {actionCount > 0 && (
                    <div className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm text-slate-600">
                        <ListChecks className="h-4 w-4 shrink-0 text-emerald-500" />
                        <span className="min-w-0 flex-1 truncate text-left">
                            {t(locale, "Tasks", "タスク")}
                        </span>
                        <span className="shrink-0 tabular-nums text-xs text-slate-400">{actionCount}</span>
                    </div>
                )}

                <div className="!mt-2 border-t border-slate-100 pt-2">
                    <Row
                        icon={Mail}
                        tone="text-slate-400"
                        label={t(locale, "All mail", "すべて")}
                        count={unreadCount}
                        on={active === null}
                        onClick={() => onSelect(null)}
                    />
                </div>
            </div>
        </div>
    );
}

/* ══ 2. The three intelligence cards ══════════════════════════════════════ */

/** Briefing rendered as stat tiles. Each tile filters to its own evidence. */
function BriefingCardTiles({
    briefing,
    activeBucket,
    onBucketSelect,
    locale,
}: {
    briefing: InboxBriefing | null;
    activeBucket: SmartBucket | null;
    onBucketSelect: (b: SmartBucket | null) => void;
    locale: Loc;
}) {
    const LINE_TO_BUCKET: Record<string, SmartBucket | null> = {
        unread: null,
        needs_reply: "needs_reply",
        urgent: "urgent",
        approvals: "approvals",
        meetings: null,
        waiting_on: "waiting_on",
        follow_up: null,
    };
    const ICONS: Record<string, typeof InboxIcon> = {
        unread: Mail,
        needs_reply: MessageSquare,
        urgent: TriangleAlert,
        approvals: Stamp,
        meetings: CalendarClock,
        waiting_on: Clock,
        follow_up: Clock,
    };

    return (
        <div className={`${CARD} p-4`}>
            <div className={`mb-3 ${CARD_TITLE}`}>{t(locale, "Today's briefing", "本日のブリーフィング")}</div>
            {!briefing || briefing.lines.length === 0 ? (
                <div className="py-3 text-xs text-slate-400">
                    {t(locale, "Nothing needs you right now.", "対応が必要な項目はありません。")}
                </div>
            ) : (
                <div className="grid grid-cols-2 gap-x-3 gap-y-3 sm:grid-cols-3">
                    {briefing.lines.slice(0, 6).map((line, i) => {
                        const target = LINE_TO_BUCKET[line.kind] ?? null;
                        const Icon = ICONS[line.kind] ?? Mail;
                        const on = target !== null && activeBucket === target;
                        // A tile's number and its label are split so the count reads
                        // as data; the text stays the BE's own deterministic wording.
                        const num =
                            line.kind === "follow_up" ? `${line.count}d` : String(line.count);
                        const label = line.text.replace(/^[\d.]+\s*/, "");
                        return (
                            <button
                                key={`${line.kind}-${i}`}
                                type="button"
                                disabled={target === null}
                                onClick={() => onBucketSelect(on ? null : target)}
                                title={t(locale, "Show these threads", "該当スレッドを表示")}
                                className={`flex items-start gap-2 rounded-xl border px-2.5 py-2 text-left transition ${
                                    on
                                        ? "border-indigo-300 bg-indigo-50"
                                        : "border-transparent bg-slate-50/70"
                                } ${target === null ? "cursor-default" : "hover:border-indigo-200 hover:bg-indigo-50/60"}`}
                            >
                                <Icon
                                    className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${on ? "text-indigo-600" : "text-slate-400"}`}
                                />
                                <span className="min-w-0">
                                    <span className="block text-lg font-bold leading-none tabular-nums text-slate-800">
                                        {num}
                                    </span>
                                    <span className="mt-1 block text-[11px] leading-tight text-slate-500">
                                        {label}
                                    </span>
                                </span>
                            </button>
                        );
                    })}
                </div>
            )}
        </div>
    );
}

function InsightsCard({
    insights,
    activeInsight,
    onInsightSelect,
    locale,
}: {
    insights: InboxInsight[];
    activeInsight: string | null;
    onInsightSelect: (ids: string[] | null, anchor: string | null) => void;
    locale: Loc;
}) {
    return (
        <div className={`${CARD} p-4`}>
            <div className={`mb-3 flex items-center gap-1.5 ${CARD_TITLE}`}>
                <Lightbulb className="h-3 w-3 text-amber-500" />
                {t(locale, "AI insights", "インサイト")}
            </div>
            {insights.length === 0 ? (
                <div className="py-3 text-xs text-slate-400">
                    {t(locale, "No recurring themes found.", "共通のテーマは見つかりませんでした。")}
                </div>
            ) : (
                <ul className="space-y-1.5">
                    {insights.slice(0, 5).map((ins) => {
                        const on = activeInsight === ins.anchor;
                        return (
                            <li key={`${ins.kind}-${ins.anchor}`}>
                                <button
                                    type="button"
                                    onClick={() =>
                                        onInsightSelect(on ? null : ins.thread_ids, on ? null : ins.anchor)
                                    }
                                    className={`flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left text-xs transition ${
                                        on
                                            ? "bg-amber-50 font-medium text-amber-900"
                                            : "text-slate-600 hover:bg-slate-50"
                                    }`}
                                >
                                    <span className={`mt-1.5 h-1 w-1 shrink-0 rounded-full ${on ? "bg-amber-500" : "bg-slate-300"}`} />
                                    <span className="min-w-0 flex-1">{ins.text[locale]}</span>
                                </button>
                            </li>
                        );
                    })}
                </ul>
            )}
        </div>
    );
}

/** Circular gauge. Pure SVG — no chart dependency for one arc. */
function HealthGauge({ score }: { score: number }) {
    const R = 30;
    const C = 2 * Math.PI * R;
    const pct = Math.max(0, Math.min(100, score)) / 100;
    const tone = score >= 85 ? "#059669" : score >= 60 ? "#d97706" : "#e11d48";
    return (
        <div className="relative h-[76px] w-[76px] shrink-0">
            <svg viewBox="0 0 76 76" className="h-full w-full -rotate-90">
                <circle cx="38" cy="38" r={R} fill="none" stroke="#e2e8f0" strokeWidth="7" />
                <circle
                    cx="38"
                    cy="38"
                    r={R}
                    fill="none"
                    stroke={tone}
                    strokeWidth="7"
                    strokeLinecap="round"
                    strokeDasharray={`${C * pct} ${C}`}
                />
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center">
                <span className="text-lg font-bold leading-none tabular-nums text-slate-800">{score}</span>
                <span className="text-[9px] text-slate-400">/100</span>
            </div>
        </div>
    );
}

function HealthCard({
    health,
    onMetricSelect,
    locale,
}: {
    health: InboxHealth | null;
    onMetricSelect: (ids: string[] | null, anchor: string | null) => void;
    locale: Loc;
}) {
    return (
        <div className={`${CARD} p-4`}>
            <div className={`mb-3 flex items-center gap-1.5 ${CARD_TITLE}`}>
                <ShieldCheck className="h-3 w-3 text-emerald-500" />
                {t(locale, "Inbox health", "受信箱の健全性")}
            </div>
            {!health ? (
                <div className="py-3 text-xs text-slate-400">{t(locale, "Not available.", "利用できません。")}</div>
            ) : (
                <div className="flex items-center gap-4">
                    <HealthGauge score={health.score} />
                    <div className="min-w-0 flex-1 space-y-1">
                        {health.metrics.map((m) => {
                            const isTime = m.key === "avg_reply_hours";
                            // -1 is the honest "not enough data" sentinel; printing a
                            // 0 would claim instant replies the data never showed.
                            const value = isTime
                                ? m.value < 0
                                    ? t(locale, "n/a", "—")
                                    : `${m.value}h`
                                : String(m.value);
                            const clickable = !isTime && m.thread_ids.length > 0;
                            return (
                                <button
                                    key={m.key}
                                    type="button"
                                    disabled={!clickable}
                                    onClick={() => onMetricSelect(m.thread_ids, m.key)}
                                    className={`flex w-full items-center justify-between gap-2 rounded px-1 py-0.5 text-[11px] ${
                                        clickable ? "hover:bg-slate-50" : "cursor-default"
                                    }`}
                                >
                                    <span className="min-w-0 truncate text-left text-slate-500">
                                        {m.label[locale]}
                                    </span>
                                    <span
                                        className={`shrink-0 font-semibold tabular-nums ${
                                            m.negative && m.value > 0 ? "text-rose-600" : "text-slate-700"
                                        }`}
                                    >
                                        {value}
                                    </span>
                                </button>
                            );
                        })}
                    </div>
                </div>
            )}
        </div>
    );
}

export function IntelligenceRow({
    briefing,
    insights,
    health,
    activeBucket,
    onBucketSelect,
    activeInsight,
    onInsightSelect,
    locale,
}: {
    briefing: InboxBriefing | null;
    insights: InboxInsight[];
    health: InboxHealth | null;
    activeBucket: SmartBucket | null;
    onBucketSelect: (b: SmartBucket | null) => void;
    activeInsight: string | null;
    onInsightSelect: (ids: string[] | null, anchor: string | null) => void;
    locale: Loc;
}) {
    return (
        <div className="mb-5 grid grid-cols-1 gap-4 lg:grid-cols-3">
            <BriefingCardTiles
                briefing={briefing}
                activeBucket={activeBucket}
                onBucketSelect={onBucketSelect}
                locale={locale}
            />
            <InsightsCard
                insights={insights}
                activeInsight={activeInsight}
                onInsightSelect={onInsightSelect}
                locale={locale}
            />
            <HealthCard health={health} onMetricSelect={onInsightSelect} locale={locale} />
        </div>
    );
}

/* ══ 3. Reader intelligence — the AI summary block under the message ══════ */

function FactTile({ label, value }: { label: string; value: string }) {
    return (
        <div className="rounded-lg bg-slate-50 px-2.5 py-2">
            <div className="text-[9px] font-semibold uppercase tracking-wider text-slate-400">{label}</div>
            <div className="mt-0.5 text-xs font-medium text-slate-700">{value}</div>
        </div>
    );
}

const VERB: Record<string, { en: string; ja: string }> = {
    reply: { en: "Reply", ja: "返信" },
    review: { en: "Review", ja: "レビュー" },
    approve: { en: "Approve", ja: "承認" },
    schedule: { en: "Schedule", ja: "日程調整" },
    attend: { en: "Attend", ja: "出席" },
    follow_up: { en: "Follow up", ja: "フォローアップ" },
    complete_task: { en: "Complete", ja: "対応" },
    read: { en: "Read", ja: "確認" },
};

/**
 * The AI summary block. The FACT GRID is built only from grounded values:
 * deadline, request type and priority come from the deterministic Action; a tile
 * with no backing value is simply not rendered. There is deliberately no
 * "Impact" tile — nothing in the pipeline measures impact, so inventing one
 * would be the single most plausible-looking lie on the page.
 */
export function ReaderIntelligence({
    opts,
    threadId,
    locale,
    onCompose,
}: {
    opts: ApiOptions | null;
    threadId: string | null;
    locale: Loc;
    onCompose?: () => void;
}) {
    const [actions, setActions] = useState<Action[]>([]);
    const [summary, setSummary] = useState<ConversationSummary | null>(null);
    const [loading, setLoading] = useState(false);
    const [asked, setAsked] = useState(false);

    useEffect(() => {
        setSummary(null);
        setAsked(false);
        setActions([]);
        if (!opts || !threadId) return;
        let cancelled = false;
        void listActions(opts, { status: ["suggested", "accepted", "scheduled"], limit: 100 }).then(
            (all) => {
                if (!cancelled) setActions(all.filter((a) => a.source_reference.id === threadId));
            },
        );
        return () => {
            cancelled = true;
        };
    }, [opts, threadId]);

    const loadSummary = useCallback(async () => {
        if (!opts || !threadId) return;
        setLoading(true);
        setAsked(true);
        setSummary(await fetchConversationSummary(opts, threadId));
        setLoading(false);
    }, [opts, threadId]);

    const decide = useCallback(
        async (id: string, status: ActionStatus) => {
            if (!opts) return;
            const updated = await setActionStatus(opts, id, status);
            if (updated) setActions((prev) => prev.filter((a) => a.id !== updated.id));
        },
        [opts],
    );

    if (!threadId) return null;

    const lead = actions[0];
    const confidence = lead ? Math.round(lead.confidence * 100) : null;

    return (
        <div className="space-y-3">
            {/* ── AI summary ─────────────────────────────────────────────── */}
            <div className="rounded-xl border border-indigo-100 bg-indigo-50/40 p-3">
                <div className="mb-2 flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
                        <Sparkles className="h-3.5 w-3.5" />
                        {t(locale, "AI summary", "AI 要約")}
                    </div>
                    {confidence !== null && (
                        <span className="rounded-full bg-white px-2 py-0.5 text-[10px] font-medium text-emerald-700 ring-1 ring-emerald-200">
                            {t(locale, `Confidence ${confidence}%`, `確度 ${confidence}%`)}
                        </span>
                    )}
                </div>

                {summary?.summary ? (
                    <p className="text-xs leading-relaxed text-slate-700">{summary.summary}</p>
                ) : lead ? (
                    // Before the (model-backed) summary is requested, show the
                    // DETERMINISTIC reason the Action fired. Always something true.
                    <p className="text-xs leading-relaxed text-slate-700">{lead.reasoning}</p>
                ) : (
                    <p className="text-xs text-slate-400">
                        {t(locale, "No action detected in this thread.", "このスレッドに作業は検出されませんでした。")}
                    </p>
                )}

                {!asked && (
                    <button
                        type="button"
                        onClick={() => void loadSummary()}
                        className="mt-2 inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-600 hover:text-indigo-800"
                    >
                        {t(locale, "Summarize full conversation", "会話全体を要約")}
                        <ArrowRight className="h-3 w-3" />
                    </button>
                )}
                {loading && (
                    <div className="mt-2 text-[11px] text-slate-400">{t(locale, "Reading…", "読み込み中…")}</div>
                )}

                {/* Fact grid — only grounded tiles are rendered. */}
                {lead && (
                    <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
                        {lead.deadline && (
                            <FactTile
                                label={t(locale, "Deadline", "期限")}
                                value={new Date(lead.deadline).toISOString().slice(0, 10)}
                            />
                        )}
                        <FactTile
                            label={t(locale, "Request type", "依頼種別")}
                            value={(VERB[lead.action_type] ?? { en: lead.action_type, ja: lead.action_type })[locale]}
                        />
                        <FactTile label={t(locale, "Priority", "優先度")} value={lead.priority} />
                    </div>
                )}

                {summary && (
                    <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-indigo-100 pt-2 text-[10px] text-slate-400">
                        <span className="inline-flex items-center gap-1">
                            <ShieldCheck className="h-3 w-3" />
                            {t(
                                locale,
                                `${summary.grounded_on.messages_analyzed}/${summary.grounded_on.messages_total} messages`,
                                `${summary.grounded_on.messages_total} 件中 ${summary.grounded_on.messages_analyzed} 件`,
                            )}
                        </span>
                        {/* The guard is only trustworthy if you can watch it work. */}
                        {summary.grounded_on.dropped_uncited > 0 && (
                            <span className="text-amber-600">
                                {t(
                                    locale,
                                    `${summary.grounded_on.dropped_uncited} unverifiable claim(s) withheld`,
                                    `${summary.grounded_on.dropped_uncited} 件の未検証の主張を除外`,
                                )}
                            </span>
                        )}
                    </div>
                )}
            </div>

            {/* ── suggested actions ──────────────────────────────────────── */}
            {actions.length > 0 && (
                <div>
                    <div className={`mb-1.5 ${CARD_TITLE}`}>
                        {t(locale, "Suggested actions", "提案アクション")}
                    </div>
                    <div className="space-y-1.5">
                        {actions.map((a) => (
                            <div
                                key={a.id}
                                className="flex items-start gap-2 rounded-lg border border-slate-200 bg-white px-2.5 py-2"
                            >
                                <div className="min-w-0 flex-1">
                                    <div className="flex flex-wrap items-center gap-1.5">
                                        <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-700">
                                            {(VERB[a.action_type] ?? { en: a.action_type, ja: a.action_type })[locale]}
                                        </span>
                                        {a.deadline && (
                                            <span className="text-[10px] text-rose-600">
                                                {t(locale, "Due", "期限")} {a.deadline.slice(5, 10)}
                                            </span>
                                        )}
                                        <span className="text-[10px] text-slate-400">{a.priority}</span>
                                    </div>
                                    <div className="mt-0.5 truncate text-xs text-slate-700">{a.title}</div>
                                    <div className="truncate text-[10px] text-slate-400">{a.reasoning}</div>
                                </div>
                                <div className="flex shrink-0 gap-1">
                                    <button
                                        type="button"
                                        onClick={() => void decide(a.id, "accepted")}
                                        title={t(locale, "Accept", "承認")}
                                        className="rounded border border-slate-200 p-1 text-slate-500 hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-700"
                                    >
                                        <Check className="h-3 w-3" />
                                    </button>
                                    <button
                                        type="button"
                                        onClick={() => void decide(a.id, "dismissed")}
                                        title={t(locale, "Dismiss", "却下")}
                                        className="rounded border border-slate-200 p-1 text-slate-500 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-700"
                                    >
                                        <CircleSlash className="h-3 w-3" />
                                    </button>
                                </div>
                            </div>
                        ))}
                    </div>
                    <div className="mt-1.5 flex items-center gap-1 text-[10px] text-slate-400">
                        <ShieldCheck className="h-3 w-3" />
                        {t(
                            locale,
                            "Accepting records intent — nothing is sent or scheduled.",
                            "承認は意図の記録です。送信や予定作成は行われません。",
                        )}
                    </div>
                </div>
            )}

            {/* ── decisions / open questions, when summarized ─────────────── */}
            {summary && (summary.decisions.length > 0 || summary.pending_questions.length > 0) && (
                <div className="space-y-2">
                    {summary.decisions.length > 0 && (
                        <div>
                            <div className={`mb-1 ${CARD_TITLE}`}>{t(locale, "Decisions", "決定事項")}</div>
                            <ul className="space-y-0.5 text-xs text-slate-600">
                                {summary.decisions.map((d, i) => (
                                    <li key={i}>
                                        • {d.text}{" "}
                                        <span className="text-[10px] text-indigo-500">[{d.evidence_n.join("][")}]</span>
                                    </li>
                                ))}
                            </ul>
                        </div>
                    )}
                    {summary.pending_questions.length > 0 && (
                        <div>
                            <div className={`mb-1 ${CARD_TITLE}`}>{t(locale, "Open questions", "未解決の質問")}</div>
                            <ul className="space-y-0.5 text-xs text-slate-600">
                                {summary.pending_questions.map((q, i) => (
                                    <li key={i}>
                                        • {q.text}{" "}
                                        <span className="text-[10px] text-indigo-500">[{q.evidence_n.join("][")}]</span>
                                    </li>
                                ))}
                            </ul>
                        </div>
                    )}
                </div>
            )}

            {asked && !loading && !summary && (
                <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2 text-[11px] text-amber-800">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    {t(locale, "Could not summarize this thread.", "この会話を要約できませんでした。")}
                </div>
            )}
        </div>
    );
}

/* ══ 4. Context column — related events, files, people, history ═══════════ */

function connectorGlyph(connector: string) {
    if (connector === "github") return <SiGithub className="h-3.5 w-3.5 text-slate-700" />;
    return <SiGooglecalendar className="h-3.5 w-3.5 text-[#4285F4]" />;
}

export function ThreadContextPanel({
    opts,
    threadId,
    locale,
}: {
    opts: ApiOptions | null;
    threadId: string | null;
    locale: Loc;
}) {
    const [ctx, setCtx] = useState<ThreadContext | null>(null);
    const [loading, setLoading] = useState(false);

    useEffect(() => {
        setCtx(null);
        if (!opts || !threadId) return;
        let cancelled = false;
        setLoading(true);
        void fetchThreadContext(opts, threadId).then((c) => {
            if (cancelled) return;
            setCtx(c);
            setLoading(false);
        });
        return () => {
            cancelled = true;
        };
    }, [opts, threadId]);

    if (!threadId) {
        return (
            <div className={`${CARD} p-4 text-center text-xs text-slate-400`}>
                {t(locale, "Open a conversation to see context.", "会話を開くとコンテキストが表示されます。")}
            </div>
        );
    }

    const Section = ({ title, children }: { title: string; children: React.ReactNode }) => (
        <div className="border-t border-slate-100 px-3 py-3 first:border-t-0">
            <div className={`mb-2 ${CARD_TITLE}`}>{title}</div>
            {children}
        </div>
    );

    const empty =
        ctx &&
        ctx.related_events.length === 0 &&
        ctx.related_items.length === 0 &&
        !ctx.relationship;

    return (
        <div className={`${CARD} max-h-[calc(100vh-12rem)] overflow-y-auto`}>
            <div className="px-3 pt-3">
                <div className={CARD_TITLE}>{t(locale, "Context", "コンテキスト")}</div>
            </div>

            {loading && (
                <div className="p-4 text-center text-xs text-slate-400">
                    {t(locale, "Loading…", "読み込み中…")}
                </div>
            )}

            {ctx && (
                <div className="mt-1">
                    {ctx.related_events.length > 0 && (
                        <Section title={t(locale, "Related events", "関連する予定")}>
                            <ul className="space-y-2">
                                {ctx.related_events.map((e) => (
                                    <li key={e.event_id} className="rounded-lg bg-slate-50 p-2">
                                        <div className="flex items-start gap-1.5">
                                            <SiGooglecalendar className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#4285F4]" />
                                            <div className="min-w-0">
                                                <div className="truncate text-xs font-medium text-slate-700">
                                                    {e.title}
                                                </div>
                                                <div className="text-[10px] text-slate-500">
                                                    {new Date(e.starts_at).toISOString().slice(0, 16).replace("T", " ")}
                                                    {e.location ? ` · ${e.location}` : ""}
                                                </div>
                                                {/* Say WHY it matched — a surprising item can be judged. */}
                                                <div className="mt-0.5 text-[9px] text-slate-400">
                                                    {e.matched_by === "attendee"
                                                        ? t(locale, `shared attendee: ${e.matched_on[0]}`, `共通の参加者: ${e.matched_on[0]}`)
                                                        : t(locale, `shared topic: ${e.matched_on[0]}`, `共通のトピック: ${e.matched_on[0]}`)}
                                                </div>
                                            </div>
                                        </div>
                                    </li>
                                ))}
                            </ul>
                        </Section>
                    )}

                    {ctx.related_items.length > 0 && (
                        <Section title={t(locale, "Related work", "関連する作業")}>
                            <ul className="space-y-2">
                                {ctx.related_items.map((it) => (
                                    <li key={`${it.connector}-${it.id}`} className="rounded-lg bg-slate-50 p-2">
                                        <div className="flex items-start gap-1.5">
                                            {connectorGlyph(it.connector)}
                                            <div className="min-w-0 flex-1">
                                                <div className="truncate text-xs font-medium text-slate-700">
                                                    {it.title}
                                                </div>
                                                <div className="text-[10px] text-slate-500">
                                                    {it.connector} · {it.kind}
                                                </div>
                                                <div className="mt-0.5 text-[9px] text-slate-400">
                                                    {t(locale, `shared topic: ${it.matched_on[0]}`, `共通のトピック: ${it.matched_on[0]}`)}
                                                </div>
                                            </div>
                                            {it.url && (
                                                <a
                                                    href={it.url}
                                                    target="_blank"
                                                    rel="noreferrer"
                                                    className="shrink-0 text-slate-400 hover:text-indigo-600"
                                                >
                                                    <ExternalLink className="h-3 w-3" />
                                                </a>
                                            )}
                                        </div>
                                    </li>
                                ))}
                            </ul>
                        </Section>
                    )}

                    {ctx.people.length > 0 && (
                        <Section title={t(locale, "People in thread", "参加者")}>
                            <ul className="space-y-1">
                                {ctx.people.slice(0, 6).map((p) => (
                                    <li key={p.address} className="flex items-center gap-2">
                                        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-slate-200 text-[10px] font-semibold text-slate-600">
                                            {(p.name || p.address).slice(0, 2).toUpperCase()}
                                        </span>
                                        <span className="min-w-0 flex-1 truncate text-xs text-slate-700">
                                            {p.is_me ? t(locale, "You", "あなた") : p.name}
                                        </span>
                                        {p.messages > 0 && (
                                            <span className="shrink-0 text-[10px] text-slate-400">
                                                {p.messages}
                                            </span>
                                        )}
                                    </li>
                                ))}
                            </ul>
                        </Section>
                    )}

                    {ctx.relationship && (
                        <Section
                            title={t(
                                locale,
                                `History with ${ctx.relationship.name}`,
                                `${ctx.relationship.name} との履歴`,
                            )}
                        >
                            <div className="grid grid-cols-3 gap-2 text-center">
                                <div className="rounded-lg bg-slate-50 py-1.5">
                                    <div className="text-sm font-bold tabular-nums text-slate-800">
                                        {ctx.relationship.emails}
                                    </div>
                                    <div className="text-[9px] text-slate-400">{t(locale, "Emails", "メール")}</div>
                                </div>
                                <div className="rounded-lg bg-slate-50 py-1.5">
                                    <div className="text-sm font-bold tabular-nums text-slate-800">
                                        {ctx.relationship.meetings}
                                    </div>
                                    <div className="text-[9px] text-slate-400">{t(locale, "Meetings", "会議")}</div>
                                </div>
                                <div className="rounded-lg bg-slate-50 py-1.5">
                                    <div className="text-sm font-bold tabular-nums text-slate-800">
                                        {/* Measured per-person. null renders as "—", never 0. */}
                                        {ctx.relationship.median_reply_hours === null
                                            ? "—"
                                            : `${ctx.relationship.median_reply_hours}h`}
                                    </div>
                                    <div className="text-[9px] text-slate-400">
                                        {t(locale, "Reply time", "返信時間")}
                                    </div>
                                </div>
                            </div>
                            {ctx.relationship.last_contact && (
                                <div className="mt-2 text-center text-[10px] text-slate-400">
                                    {t(locale, "Last contact", "最終連絡")}{" "}
                                    {ctx.relationship.last_contact.slice(0, 10)}
                                </div>
                            )}
                        </Section>
                    )}

                    {empty && (
                        <div className="p-4 text-center text-xs text-slate-400">
                            {t(
                                locale,
                                "No related events, work or history found.",
                                "関連する予定・作業・履歴は見つかりませんでした。",
                            )}
                        </div>
                    )}
                </div>
            )}
        </div>
    );
}

/* ══ shared data hook ═════════════════════════════════════════════════════ */

export function useInboxIntelligence(opts: ApiOptions | null, refreshKey: unknown) {
    const [health, setHealth] = useState<InboxHealth | null>(null);
    const [insights, setInsights] = useState<InboxInsight[]>([]);

    useEffect(() => {
        if (!opts) {
            setHealth(null);
            setInsights([]);
            return;
        }
        let cancelled = false;
        void Promise.all([fetchInboxHealth(opts), fetchInboxInsights(opts)]).then(([h, i]) => {
            if (cancelled) return;
            setHealth(h);
            setInsights(i);
        });
        return () => {
            cancelled = true;
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [opts, refreshKey]);

    return { health, insights };
}

/* ══ list-row bucket chips ════════════════════════════════════════════════ */

const CHIP_TONE: Record<SmartBucket, string> = {
    needs_reply: "bg-indigo-50 text-indigo-700",
    urgent: "bg-rose-50 text-rose-700",
    waiting_on: "bg-amber-50 text-amber-700",
    approvals: "bg-violet-50 text-violet-700",
    finance: "bg-emerald-50 text-emerald-700",
    security: "bg-sky-50 text-sky-700",
    team_updates: "bg-sky-50 text-sky-700",
    newsletters: "bg-slate-100 text-slate-500",
    fyi: "bg-slate-100 text-slate-500",
};

const CHIP_LABEL: Record<SmartBucket, { en: string; ja: string }> = {
    needs_reply: { en: "Needs reply", ja: "要返信" },
    urgent: { en: "Urgent", ja: "緊急" },
    waiting_on: { en: "Waiting", ja: "返信待ち" },
    approvals: { en: "Approval", ja: "承認" },
    finance: { en: "Finance", ja: "金融" },
    security: { en: "Security", ja: "セキュリティ" },
    team_updates: { en: "Team", ja: "チーム" },
    newsletters: { en: "Newsletter", ja: "ニュースレター" },
    fyi: { en: "FYI", ja: "参考" },
};

/** Bucket chips for a list row. Deterministic — each is a classified fact. */
export function BucketChips({
    buckets,
    deadline,
    locale,
    max = 2,
}: {
    buckets: SmartBucket[] | undefined;
    deadline?: string | null;
    locale: Loc;
    max?: number;
}) {
    if (!buckets || buckets.length === 0) return null;
    return (
        <span className="inline-flex flex-wrap items-center gap-1">
            {buckets.slice(0, max).map((b) => (
                <span
                    key={b}
                    className={`rounded px-1.5 py-0.5 text-[9px] font-semibold ${CHIP_TONE[b]}`}
                >
                    {CHIP_LABEL[b][locale]}
                </span>
            ))}
            {deadline && (
                <span className="rounded bg-rose-50 px-1.5 py-0.5 text-[9px] font-semibold text-rose-700">
                    {t(locale, "Due", "期限")} {deadline.slice(5, 10)}
                </span>
            )}
        </span>
    );
}

export type { Loc };
