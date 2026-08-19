"use client";

/**
 * ActionSurfaces.tsx — the shared A3 Action surfaces.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Home · Email · Brain · a future Task Center all render work THROUGH these
 * components. None of them contains connector-specific logic, ordering rules or
 * lifecycle rules — those live once, in the BE service — so a new connector
 * needs no page change and two surfaces cannot disagree about what matters.
 *
 * EXPLAINABILITY IS THE DEFAULT, NOT A DETAIL VIEW.
 * Every card shows its reason inline and can expand to the full evidence: the
 * verbatim quotes, the source refs, the confidence and how it was extracted.
 * "Why did SHINRAI create this?" is answerable without trusting the model,
 * because the answer is the source's own words.
 *
 * NO AUTOMATION. Accept / Dismiss / Complete record a human decision and write
 * an audit row. Nothing here sends, schedules or approves anything — real
 * execution stays behind the HMAC approve-then-send moat.
 */
import { useCallback, useEffect, useState } from "react";
import {
    AlertTriangle,
    Calendar as CalendarIcon,
    Check,
    ChevronDown,
    ChevronRight,
    CircleSlash,
    Cpu,
    RefreshCw,
    ScrollText,
    Sparkles,
} from "lucide-react";
import { SiGithub, SiGmail, SiGooglecalendar } from "react-icons/si";
import {
    listActions,
    refreshActions,
    setActionStatus,
    type Action,
    type ActionFilter,
    type ActionPriority,
    type ActionStatus,
    type ApiOptions,
    type ConnectorId,
} from "@/lib/coreClient";

export function actionConnectorGlyph(id: ConnectorId) {
    if (id === "gmail") return <SiGmail className="h-3.5 w-3.5 text-[#EA4335]" />;
    if (id === "google_calendar") return <SiGooglecalendar className="h-3.5 w-3.5 text-[#4285F4]" />;
    return <SiGithub className="h-3.5 w-3.5 text-slate-700" />;
}

/** Verb labels. UI chrome follows the locale; source titles never do. */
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

const PRIORITY_TONE: Record<ActionPriority, string> = {
    urgent: "border-rose-300 bg-rose-50 text-rose-700",
    high: "border-amber-300 bg-amber-50 text-amber-700",
    normal: "border-slate-200 bg-slate-50 text-slate-600",
    low: "border-slate-200 bg-white text-slate-500",
};

/** One fetch, shared shape. Fail-soft — never throws into a page. */
export function useActions(opts: ApiOptions | null, filter: ActionFilter = {}) {
    const [actions, setActions] = useState<Action[]>([]);
    const [loading, setLoading] = useState(true);
    const [refreshing, setRefreshing] = useState(false);
    const [failures, setFailures] = useState<{ connector: ConnectorId; detail: string }[]>([]);

    const key = JSON.stringify(filter);

    const reload = useCallback(async () => {
        if (!opts) return;
        setLoading(true);
        setActions(await listActions(opts, JSON.parse(key) as ActionFilter));
        setLoading(false);
    }, [opts, key]);

    /** Explicit connector refresh — never fired automatically on render. */
    const refresh = useCallback(async () => {
        if (!opts) return;
        setRefreshing(true);
        const result = await refreshActions(opts);
        if (result) {
            setActions(result.actions);
            setFailures(result.failures);
        }
        setRefreshing(false);
    }, [opts]);

    const decide = useCallback(
        async (id: string, status: ActionStatus) => {
            if (!opts) return;
            const updated = await setActionStatus(opts, id, status);
            // A rejected transition leaves the list untouched rather than
            // optimistically lying about a state the server refused.
            if (updated) setActions((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
        },
        [opts],
    );

    useEffect(() => {
        void reload();
    }, [reload]);

    return { actions, loading, refreshing, failures, reload, refresh, decide };
}

function dueLabel(action: Action, locale: "en" | "ja"): string | null {
    if (!action.deadline) return null; // no stated deadline → say nothing
    const d = new Date(action.deadline);
    if (Number.isNaN(d.getTime())) return null;
    return new Intl.DateTimeFormat(locale === "ja" ? "ja-JP" : "en-US", {
        month: "short",
        day: "numeric",
        timeZone: "UTC",
    }).format(d);
}

/**
 * The explainability panel. Deliberately not hidden behind a separate page: an
 * unexplained recommendation is the thing this product exists not to ship.
 */
function EvidencePanel({ action, locale }: { action: Action; locale: "en" | "ja" }) {
    return (
        <div className="mt-3 space-y-2 rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs">
            <div className="flex flex-wrap items-center gap-3 text-slate-500">
                <span className="inline-flex items-center gap-1">
                    {actionConnectorGlyph(action.source_connector)} {action.source}
                </span>
                <span className="inline-flex items-center gap-1">
                    {action.suggested_by === "deterministic" ? (
                        <>
                            <ScrollText className="h-3 w-3" />
                            {locale === "ja" ? "ルールベース抽出" : "rule-based extraction"}
                        </>
                    ) : (
                        <>
                            <Cpu className="h-3 w-3" />
                            {locale === "ja" ? "推論（引用検証済み）" : "inferred (quote-verified)"}
                        </>
                    )}
                </span>
                <span>
                    {locale === "ja" ? "確度" : "confidence"} {Math.round(action.confidence * 100)}%
                </span>
                <span>{new Date(action.updated_at).toISOString().slice(0, 10)}</span>
            </div>

            <div className="text-slate-700">
                <span className="font-semibold">{locale === "ja" ? "理由: " : "Why: "}</span>
                {action.reasoning}
            </div>

            <div>
                <div className="mb-1 font-semibold text-slate-600">
                    {locale === "ja" ? "根拠" : "Evidence"}
                </div>
                <ul className="space-y-1">
                    {action.evidence.map((e, i) => (
                        <li key={`${e.kind}-${e.ref}-${i}`} className="text-slate-600">
                            <span className="rounded bg-slate-200 px-1 py-0.5 font-mono text-[10px]">
                                {e.kind}
                            </span>{" "}
                            {/* Verbatim source words — the proof, not a summary. */}
                            {e.quote ? <span className="italic">“{e.quote}”</span> : <span>{e.ref}</span>}
                            {e.url && (
                                <a
                                    href={e.url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="ml-1 text-indigo-600 underline"
                                >
                                    {locale === "ja" ? "開く" : "open"}
                                </a>
                            )}
                        </li>
                    ))}
                </ul>
            </div>
        </div>
    );
}

function ActionCard({
    action,
    locale,
    onDecide,
}: {
    action: Action;
    locale: "en" | "ja";
    onDecide: (id: string, status: ActionStatus) => void;
}) {
    const [open, setOpen] = useState(false);
    const verb = VERB[action.action_type] ?? { en: action.action_type, ja: action.action_type };
    const due = dueLabel(action, locale);
    const decided = action.status === "completed" || action.status === "dismissed";

    return (
        <li className="rounded-xl border border-slate-200 bg-white p-3">
            <div className="flex items-start gap-3">
                <button
                    type="button"
                    onClick={() => setOpen((v) => !v)}
                    aria-label={locale === "ja" ? "根拠を表示" : "Show evidence"}
                    className="mt-0.5 text-slate-400 hover:text-slate-700"
                >
                    {open ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                </button>

                <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[11px] font-semibold text-indigo-700">
                            {locale === "ja" ? verb.ja : verb.en}
                        </span>
                        <span
                            className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${PRIORITY_TONE[action.priority]}`}
                        >
                            {action.priority}
                        </span>
                        {due && (
                            <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
                                <CalendarIcon className="h-3 w-3" /> {due}
                            </span>
                        )}
                        {actionConnectorGlyph(action.source_connector)}
                        {decided && (
                            <span className="text-[10px] uppercase tracking-wide text-slate-400">
                                {action.status}
                            </span>
                        )}
                    </div>

                    {/* Source title, verbatim — user content is never rewritten. */}
                    <div className={`mt-1 truncate text-sm ${decided ? "text-slate-400 line-through" : "text-slate-800"}`}>
                        {action.title}
                    </div>
                    <div className="mt-0.5 truncate text-xs text-slate-500">{action.reasoning}</div>

                    {open && <EvidencePanel action={action} locale={locale} />}
                </div>

                {!decided && (
                    <div className="flex shrink-0 items-center gap-1">
                        <button
                            type="button"
                            onClick={() => onDecide(action.id, "completed")}
                            title={locale === "ja" ? "完了" : "Mark done"}
                            className="rounded-lg border border-slate-200 p-1.5 text-slate-500 hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-700"
                        >
                            <Check className="h-3.5 w-3.5" />
                        </button>
                        <button
                            type="button"
                            onClick={() => onDecide(action.id, "dismissed")}
                            title={locale === "ja" ? "却下" : "Dismiss"}
                            className="rounded-lg border border-slate-200 p-1.5 text-slate-500 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-700"
                        >
                            <CircleSlash className="h-3.5 w-3.5" />
                        </button>
                    </div>
                )}
            </div>
        </li>
    );
}

/**
 * The Action Center. One component, every surface.
 * `limit` lets Home show a compact digest while a Task Center shows everything —
 * without either re-deciding what "most important" means.
 */
export function ActionCenter({
    opts,
    locale,
    limit,
    title,
}: {
    opts: ApiOptions | null;
    locale: "en" | "ja";
    limit?: number;
    title?: string;
}) {
    const { actions, loading, refreshing, failures, refresh, decide } = useActions(opts, {
        status: ["suggested", "accepted", "scheduled"],
        limit: limit ?? 50,
    });

    return (
        <div className="rounded-2xl border border-slate-200 bg-white/80 p-4 shadow-sm">
            <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                    <Sparkles className="h-4 w-4 text-indigo-500" />
                    {title ?? (locale === "ja" ? "アクション" : "Your work")}
                    {actions.length > 0 && (
                        <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-[11px] font-bold tabular-nums text-indigo-700">
                            {actions.length}
                        </span>
                    )}
                </div>
                <button
                    type="button"
                    disabled={refreshing || !opts}
                    onClick={() => void refresh()}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50 disabled:opacity-50"
                >
                    <RefreshCw className={`h-3 w-3 ${refreshing ? "animate-spin" : ""}`} />
                    {locale === "ja" ? "更新" : "Refresh"}
                </button>
            </div>

            {/* A failed connector is SHOWN, never silently treated as "no work" —
                the user must be able to tell "nothing to do" from "we couldn't look". */}
            {failures.length > 0 && (
                <div className="mb-2 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2 text-xs text-amber-800">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <div>
                        {locale === "ja"
                            ? "一部のコネクタを読み取れませんでした:"
                            : "Some connectors could not be read:"}{" "}
                        {failures.map((f) => f.connector).join(", ")}
                    </div>
                </div>
            )}

            {loading ? (
                <div className="py-6 text-center text-xs text-slate-400">
                    {locale === "ja" ? "読み込み中…" : "Loading…"}
                </div>
            ) : actions.length === 0 ? (
                <div className="py-6 text-center text-xs text-slate-400">
                    {locale === "ja"
                        ? "対応が必要な作業はありません。"
                        : "Nothing needs you right now."}
                </div>
            ) : (
                <ul className="space-y-2">
                    {actions.map((a) => (
                        <ActionCard key={a.id} action={a} locale={locale} onDecide={decide} />
                    ))}
                </ul>
            )}
        </div>
    );
}
