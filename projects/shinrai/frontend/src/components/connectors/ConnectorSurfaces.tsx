"use client";

/**
 * ConnectorSurfaces.tsx — the shared A1/A2 surfaces.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Assistant · Home · Brain all render connector data THROUGH these components,
 * so none of them contains provider-specific logic and a new connector needs no
 * page change. They consume only the normalized `ConnectorStatus`/`BriefingItem`
 * from coreClient — never Gmail/Calendar/GitHub APIs.
 *
 * HONESTY RULES ENCODED HERE
 *  - The briefing renders ONLY the BE's deterministic lines. There is no local
 *    prose, no "looks busy" fallback: no items ⇒ an explicit "nothing to report"
 *    rather than an invented sentence.
 *  - Each line shows WHICH connectors produced it (the audit trail).
 *  - A failed connector is shown as failed ("couldn't sync"), never hidden and
 *    never silently treated as empty — the user must be able to tell "nothing
 *    to report" from "we couldn't look".
 */
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Shield, Sparkles } from "lucide-react";
import { SiGithub, SiGmail, SiGooglecalendar } from "react-icons/si";
import {
    getBriefing,
    listConnectors,
    type ApiOptions,
    type Briefing,
    type BriefingItem,
    type ConnectorId,
    type ConnectorStatus,
} from "@/lib/coreClient";

export function connectorGlyph(id: ConnectorId) {
    if (id === "gmail") return <SiGmail className="h-4 w-4 text-[#EA4335]" />;
    if (id === "google_calendar") return <SiGooglecalendar className="h-4 w-4 text-[#4285F4]" />;
    return <SiGithub className="h-4 w-4 text-slate-800" />;
}

/** One fetch, shared shape. Fail-soft — never throws into a page. */
export function useConnectorData(opts: ApiOptions | null) {
    const [briefing, setBriefing] = useState<Briefing | null>(null);
    const [connectors, setConnectors] = useState<ConnectorStatus[]>([]);
    const [loading, setLoading] = useState(true);

    const reload = useCallback(async () => {
        if (!opts) return;
        setLoading(true);
        try {
            // The briefing already carries connector health; only fall back to
            // /connectors if it is unavailable, so this is one request normally.
            const b = await getBriefing(opts);
            if (b) {
                setBriefing(b);
                setConnectors(b.connectors);
            } else {
                setBriefing(null);
                setConnectors(await listConnectors(opts));
            }
        } catch {
            setBriefing(null);
            setConnectors([]);
        } finally {
            setLoading(false);
        }
    }, [opts?.token, opts?.product]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        void reload();
    }, [reload]);

    return { briefing, connectors, loading, reload };
}

/** Locale-correct line text (chrome follows UI locale — never auto-translated). */
export function briefingText(item: BriefingItem, locale: string): string {
    return locale === "ja" ? item.text.ja : item.text.en;
}

/**
 * What a click on a briefing line asks: fixed per kind, in the UI language. The line itself is not the user's ask and
 * can carry an outsider's text (the next meeting's title is whatever its organiser wrote), so it is never sent as the
 * user's words, nor put in a composer for them to send. The agent reads the same facts in its fenced briefing block
 * (chats.ts), as data. Shared by every page with a clickable BriefingCard (Assistant, Home).
 */
const BRIEFING_ASK: Record<BriefingItem["kind"], { en: string; ja: string }> = {
    meeting_today: { en: "Tell me more about my meetings today.", ja: "本日の会議について詳しく教えてください。" },
    email_needs_reply: {
        en: "Tell me more about the emails that need my reply.",
        ja: "返信が必要なメールについて詳しく教えてください。",
    },
    email_waiting_on: {
        en: "Tell me more about the conversations waiting on someone else.",
        ja: "相手からの返信待ちのやり取りについて詳しく教えてください。",
    },
    pr_review_requested: {
        en: "Tell me more about the pull requests waiting for my review.",
        ja: "レビューを依頼されているプルリクエストについて詳しく教えてください。",
    },
    issue_assigned: {
        en: "Tell me more about the issues assigned to me.",
        ja: "自分に割り当てられたイシューについて詳しく教えてください。",
    },
};

export function briefingAsk(item: BriefingItem, locale: string): string {
    const ask: { en: string; ja: string } | undefined = BRIEFING_ASK[item.kind];
    if (!ask) return locale === "ja" ? "本日のブリーフィングについて詳しく教えてください。" : "Tell me more about today's briefing.";
    return locale === "ja" ? ask.ja : ask.en;
}

/**
 * A1 — Today's Briefing. Renders the BE's deterministic lines verbatim; the
 * only thing this component decides is layout.
 */
export function BriefingCard({
    briefing,
    connectors,
    loading,
    locale,
    title,
    emptyLabel,
    onItemClick,
}: {
    briefing: Briefing | null;
    connectors: ConnectorStatus[];
    loading: boolean;
    locale: string;
    title: string;
    emptyLabel: string;
    onItemClick?: (item: BriefingItem) => void;
}) {
    const items = briefing?.items ?? [];
    const failed = connectors.filter((c) => c.sync.state === "error");
    const anyConnected = connectors.some((c) => c.connected);

    return (
        <div className="relative overflow-hidden rounded-2xl border border-indigo-100 bg-gradient-to-br from-indigo-50 via-white to-rose-50 p-5 shadow-sm">
            <div className="mb-2 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-indigo-500">
                <Sparkles className="h-3.5 w-3.5" /> {title}
            </div>

            {loading ? (
                <p className="text-sm text-slate-400">…</p>
            ) : items.length > 0 ? (
                <ul className="space-y-2">
                    {items.map((i) => (
                        <li key={i.id}>
                            <button
                                type="button"
                                onClick={() => onItemClick?.(i)}
                                disabled={!onItemClick}
                                className={`w-full text-left font-serif text-[15px] leading-relaxed text-slate-800 ${
                                    onItemClick ? "hover:text-indigo-700" : "cursor-default"
                                }`}
                            >
                                {briefingText(i, locale)}
                            </button>
                            {/* the audit trail: which sources produced this line */}
                            <span className="mt-0.5 flex items-center gap-1.5 text-[11px] text-slate-400">
                                {i.sources.map((s) => (
                                    <span key={s} className="inline-flex items-center gap-1">
                                        {connectorGlyph(s)}
                                    </span>
                                ))}
                            </span>
                        </li>
                    ))}
                </ul>
            ) : (
                // Honest empty states — "nothing to report" is NOT the same as
                // "no sources connected" or "we couldn't look".
                <p className="text-sm text-slate-500">
                    {anyConnected ? emptyLabel : locale === "ja" ? "接続されたソースがありません。" : "No connected sources yet."}
                </p>
            )}

            {failed.length > 0 && (
                <p className="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-amber-50 px-2 py-1 text-[11px] text-amber-800">
                    <AlertTriangle className="h-3 w-3 shrink-0" />
                    {locale === "ja"
                        ? `${failed.map((f) => f.name).join("・")}を同期できませんでした（この分は未反映です）。`
                        : `Couldn't sync ${failed.map((f) => f.name).join(", ")} — those sources are missing from this briefing.`}
                </p>
            )}
        </div>
    );
}

/**
 * A2 — connector health. The Assistant's "Grounded on" rail and Brain's
 * "Connected sources" are the SAME component: one truth, two placements.
 */
export function ConnectorRail({
    connectors,
    locale,
    title,
    state,
}: {
    connectors: ConnectorStatus[];
    locale: string;
    title: string;
    /** While the status is being read, or when it could not be: never shown as "nothing connected". */
    state?: "loading" | "failed";
}) {
    return (
        <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">
                <Shield className="h-4 w-4 text-emerald-500" />
                {title}
            </div>
            <div className="space-y-2">
                {state === "loading" && connectors.length === 0 ? (
                    <p className="text-sm text-slate-400" role="status">
                        {locale === "ja" ? "接続状況を確認しています…" : "Checking connections…"}
                    </p>
                ) : state === "failed" && connectors.length === 0 ? (
                    <p className="text-sm text-rose-600" role="alert">
                        {locale === "ja" ? "接続状況を確認できませんでした。" : "Could not check the connections right now."}
                    </p>
                ) : connectors.length === 0 ? (
                    <p className="text-sm text-slate-400">
                        {locale === "ja" ? "接続されたソースがありません。" : "No connected sources yet."}
                    </p>
                ) : (
                    connectors.map((c) => <ConnectorRow key={c.id} c={c} locale={locale} />)
                )}
            </div>
        </div>
    );
}

function ConnectorRow({ c, locale, }: { c: ConnectorStatus; locale: string }) {
    const ja = locale === "ja";
    // A stored account whose login Google no longer accepts is not "connected": nothing new is syncing.
    const stat = !c.connected
        ? ja ? "未接続" : "Not connected"
        : c.needs_reconnect
          ? ja ? "再接続が必要" : "Reconnect needed"
          : c.sync.state === "error"
            ? ja ? "確認できません" : "Could not check"
            : c.account ?? (ja ? "接続済み" : "Connected");
    const tone =
        c.sync.state === "error"
            ? "bg-amber-400"
            : c.connected
              ? "bg-emerald-400"
              : "bg-slate-300";
    return (
        <div className="flex items-center justify-between rounded-lg px-2 py-1.5 hover:bg-slate-50">
            <div className="flex min-w-0 items-center gap-2 text-sm text-slate-700">
                {connectorGlyph(c.id)}
                <span className="truncate">{c.name}</span>
            </div>
            <div className="flex shrink-0 items-center gap-1.5 text-[11px] text-slate-400">
                <span className={`h-1.5 w-1.5 rounded-full ${tone}`} />
                <span className="max-w-[10rem] truncate" title={c.sync.detail ?? stat}>
                    {stat}
                </span>
            </div>
        </div>
    );
}
