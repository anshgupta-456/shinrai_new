"use client";

/**
 * InsightsPane.tsx — the inbox-level intelligence pane (A6).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Shown in the right column when NO thread is open. Ported from the founder's
 * `email.tsx`, wired to real backends:
 *   AI insights   ← deterministic thematic grouping + measured health metrics
 *   Action center ← the shared Action store (accept / dismiss, audited)
 *   Follow-ups    ← the briefing's deterministic stale-outbound detection
 *   Today         ← real upcoming calendar events
 *
 * The mock's narrative paragraph ("Two threads are blocking other people…") is
 * COMPOSED FROM COUNTED FACTS here rather than generated, so it can never
 * describe an inbox the user does not have. When there is nothing to say it says
 * that, instead of reaching for a reassuring sentence.
 */
import { useEffect, useState } from "react";
import {
    AlertTriangle,
    Check,
    CircleSlash,
    Clock,
    Hourglass,
    ListTodo,
    ShieldCheck,
    Sparkles,
} from "lucide-react";
import { SiGooglecalendar } from "react-icons/si";
import {
    listActions,
    listCalendarEvents,
    setActionStatus,
    type Action,
    type ActionStatus,
    type ApiOptions,
    type CalendarEventSummary,
    type InboxBriefing,
    type InboxHealth,
    type InboxInsight,
    type SmartFollowUp,
} from "@/lib/coreClient";
import { Card, CardHead, ContextRow, Metric, tr, type Loc } from "@/components/email/primitives";
import { formatLocalDateTime } from "@/lib/emailFormat";

/**
 * The headline sentence. Assembled from counted facts — there is no generator
 * here, so it cannot describe work that does not exist.
 */
function headline(health: InboxHealth | null, briefing: InboxBriefing | null, locale: Loc): string {
    const blocking = health?.metrics.find((m) => m.key === "blocking_others")?.value ?? 0;
    const needsReply = briefing?.counts.needs_reply ?? 0;
    const approvals = briefing?.counts.approvals ?? 0;
    const parts: string[] = [];

    if (blocking > 0) {
        parts.push(
            tr(
                locale,
                `${blocking} ${blocking === 1 ? "thread is" : "threads are"} blocking other people`,
                `${blocking} 件で相手を待たせています`,
            ),
        );
    }
    if (needsReply > 0) {
        parts.push(tr(locale, `${needsReply} need a reply`, `${needsReply} 件が要返信`));
    }
    if (approvals > 0) {
        parts.push(tr(locale, `${approvals} awaiting approval`, `${approvals} 件が承認待ち`));
    }
    if (parts.length === 0) {
        return tr(
            locale,
            "Nothing is waiting on you right now. Everything else is triaged and quiet.",
            "対応が必要な作業はありません。その他は仕分け済みです。",
        );
    }
    return `${parts.join(tr(locale, " · ", " · "))}${tr(
        locale,
        ". Everything else can wait.",
        "。その他は後回しで問題ありません。",
    )}`;
}

export function InsightsPane({
    opts,
    locale,
    bucketTitle,
    health,
    briefing,
    insights,
    onInsightSelect,
    activeInsight,
}: {
    opts: ApiOptions | null;
    locale: Loc;
    bucketTitle: string;
    health: InboxHealth | null;
    briefing: InboxBriefing | null;
    insights: InboxInsight[];
    onInsightSelect: (ids: string[] | null, anchor: string | null) => void;
    activeInsight: string | null;
}) {
    const [actions, setActions] = useState<Action[]>([]);
    const [events, setEvents] = useState<CalendarEventSummary[]>([]);
    const t = (en: string, ja: string) => tr(locale, en, ja);

    useEffect(() => {
        if (!opts) return;
        let cancelled = false;
        void listActions(opts, { status: ["suggested", "accepted"], limit: 8 }).then(
            (a) => !cancelled && setActions(a),
        );
        const now = new Date();
        void listCalendarEvents(
            opts,
            now.toISOString(),
            new Date(now.getTime() + 7 * 86_400_000).toISOString(),
        ).then((e) => !cancelled && setEvents(e.slice(0, 3)));
        return () => {
            cancelled = true;
        };
    }, [opts]);

    async function decide(id: string, status: ActionStatus) {
        if (!opts) return;
        const updated = await setActionStatus(opts, id, status);
        if (updated) setActions((prev) => prev.filter((a) => a.id !== updated.id));
    }

    const followUps: SmartFollowUp[] = briefing?.follow_ups ?? [];
    const metric = (k: string) => health?.metrics.find((m) => m.key === k);
    const replyMetric = metric("avg_reply_hours");

    return (
        <div className="space-y-4">
            {/* ── AI insights ─────────────────────────────────────────────── */}
            <Card className="ring-1 ring-indigo-100">
                <CardHead
                    icon={<Sparkles className="h-3.5 w-3.5" />}
                    title={t("AI insights", "AI インサイト")}
                    note={`${t("for", "対象")} ${bucketTitle}`}
                />
                <div className="bg-gradient-to-br from-indigo-50/60 via-white to-rose-50/40 px-5 py-5 text-sm text-slate-700">
                    <p className="text-[15px] leading-relaxed">{headline(health, briefing, locale)}</p>

                    {insights.length > 0 && (
                        <div className="mt-4 flex flex-wrap gap-2">
                            {insights.slice(0, 4).map((ins) => {
                                const on = activeInsight === ins.anchor;
                                return (
                                    <button
                                        key={`${ins.kind}-${ins.anchor}`}
                                        type="button"
                                        onClick={() =>
                                            onInsightSelect(on ? null : ins.thread_ids, on ? null : ins.anchor)
                                        }
                                        className={`whitespace-nowrap rounded-full border px-3 py-1.5 text-[11px] font-medium shadow-sm ${
                                            on
                                                ? "border-amber-300 bg-amber-50 text-amber-800"
                                                : "border-indigo-200 bg-white text-indigo-700 hover:bg-indigo-50"
                                        }`}
                                    >
                                        {ins.text[locale]}
                                    </button>
                                );
                            })}
                        </div>
                    )}
                </div>

                {health && (
                    <div className="grid grid-cols-2 gap-px bg-slate-100">
                        <Metric
                            icon={<AlertTriangle className="h-3.5 w-3.5 text-rose-500" />}
                            value={String(metric("blocking_others")?.value ?? 0)}
                            label={t("Blocking others", "相手を待たせている")}
                        />
                        <Metric
                            icon={<Hourglass className="h-3.5 w-3.5 text-amber-500" />}
                            value={String(metric("waiting_on_others")?.value ?? 0)}
                            label={t("Waiting on", "返信待ち")}
                        />
                        <Metric
                            icon={<ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />}
                            value={String(metric("approvals")?.value ?? 0)}
                            label={t("Pending approvals", "承認待ち")}
                        />
                        <Metric
                            icon={<Clock className="h-3.5 w-3.5 text-indigo-500" />}
                            // -1 is the BE's "not enough data" sentinel. A rendered
                            // 0h would claim instant replies the data never showed.
                            value={
                                !replyMetric || replyMetric.value < 0 ? "—" : `${replyMetric.value}h`
                            }
                            label={t("Median reply", "返信中央値")}
                        />
                    </div>
                )}
            </Card>

            {/* ── Action center ───────────────────────────────────────────── */}
            <Card>
                <CardHead
                    icon={<ListTodo className="h-3.5 w-3.5" />}
                    title={t("Action center", "アクションセンター")}
                    note={t("suggested · nothing runs without you", "提案 · 自動実行はしません")}
                />
                {actions.length === 0 ? (
                    <p className="px-5 py-6 text-center text-xs text-slate-400">
                        {t("No open work extracted.", "抽出された作業はありません。")}
                    </p>
                ) : (
                    <ul className="divide-y divide-slate-100">
                        {actions.map((a) => (
                            <li key={a.id} className="flex items-start gap-3 px-5 py-3">
                                <div className="min-w-0 flex-1">
                                    <div className="truncate text-sm text-slate-800">{a.title}</div>
                                    <div className="text-[11px] text-slate-400">
                                        {a.deadline
                                            ? `${t("Due", "期限")} ${a.deadline.slice(0, 10)} · `
                                            : ""}
                                        {a.priority} · {a.source}
                                    </div>
                                </div>
                                <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-[10px] text-slate-500">
                                    {a.suggested_by === "deterministic"
                                        ? t("Deterministic", "ルール")
                                        : t("Model", "推論")}
                                </span>
                                <div className="flex shrink-0 gap-1">
                                    <button
                                        type="button"
                                        onClick={() => void decide(a.id, "accepted")}
                                        title={t("Accept", "承認")}
                                        className="rounded border border-slate-200 p-1 text-slate-500 hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-700"
                                    >
                                        <Check className="h-3 w-3" />
                                    </button>
                                    <button
                                        type="button"
                                        onClick={() => void decide(a.id, "dismissed")}
                                        title={t("Dismiss", "却下")}
                                        className="rounded border border-slate-200 p-1 text-slate-500 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-700"
                                    >
                                        <CircleSlash className="h-3 w-3" />
                                    </button>
                                </div>
                            </li>
                        ))}
                    </ul>
                )}
                <div className="border-t border-slate-100 px-5 py-3 text-[11px] text-slate-400">
                    {t(
                        "Suggested → Accepted → Completed. Your decisions survive the next sync.",
                        "提案 → 承認 → 完了。判断は次回同期後も保持されます。",
                    )}
                </div>
            </Card>

            {/* ── Follow-ups ──────────────────────────────────────────────── */}
            {followUps.length > 0 && (
                <Card>
                    <CardHead
                        icon={<Hourglass className="h-3.5 w-3.5" />}
                        title={t("Follow-ups", "フォローアップ")}
                        note={t("you sent last, no reply yet", "自分が最後に送信・未返信")}
                    />
                    <ul className="divide-y divide-slate-100">
                        {followUps.slice(0, 4).map((f) => (
                            <li key={f.thread_id} className="flex items-center gap-3 px-5 py-3 text-sm">
                                <div className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-slate-100 text-[11px] font-semibold text-slate-600">
                                    {(f.counterpart || "?").slice(0, 2).toUpperCase()}
                                </div>
                                <div className="min-w-0 flex-1">
                                    <div className="truncate text-slate-800">{f.subject || "(no subject)"}</div>
                                    <div className="truncate text-[11px] text-slate-400">
                                        {f.counterpart} ·{" "}
                                        {t(`waiting ${f.days_waiting} days`, `${f.days_waiting} 日待機`)}
                                    </div>
                                </div>
                            </li>
                        ))}
                    </ul>
                </Card>
            )}

            {/* ── Today's context ─────────────────────────────────────────── */}
            {events.length > 0 && (
                <Card>
                    <CardHead title={t("Today's context", "本日のコンテキスト")} />
                    <div className="space-y-2 px-4 py-4">
                        {events.map((e) => (
                            <ContextRow
                                key={e.event_id}
                                icon={<SiGooglecalendar className="h-4 w-4 text-[#1a73e8]" />}
                                title={e.title || "(untitled)"}
                                meta={formatLocalDateTime(e.starts_at, locale)}
                            />
                        ))}
                    </div>
                </Card>
            )}
        </div>
    );
}
