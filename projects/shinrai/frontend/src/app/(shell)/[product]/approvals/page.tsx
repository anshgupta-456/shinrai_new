"use client";

/**
 * Approvals — the real approve-then-send queue (Homepage Presets `routes/approvals.tsx` layout: PageHeader with
 * Pending/Today/Overdue pills, underline tabs, the request list, and a Recent decisions rail).
 *
 * Every pending item renders through the real `ApprovalCard` (信 hanko seal + HMAC approve/reject); the approved and
 * rejected tabs are the resolved audit trail. Everything on this page comes from listApprovals.
 *
 * There is NO sample content. The page used to fall back to the design mock's request cards ("Datadog Japan — MSA
 * renewal", fake counts, an "Assistant recommends" card, delegates) whenever the queue was empty OR could not be
 * loaded — so a failed or slow request looked like a queue of real requests whose Approve buttons did nothing. Now an
 * empty queue says it is empty, and a queue that could not be loaded says so and offers to try again.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { EmptyState } from "@/components/ui/EmptyState";
import { NavIconApprovals } from "@/components/ui/NavIcons";
import { PageHeader } from "@/components/shell/PageHeader";
import { PageJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { useApp } from "@/lib/app-context";
import { listApprovals, type ApprovalRow } from "@/lib/coreClient";
import type { ApprovalActionKind } from "@core-events";
import { Clock, RotateCw } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

type Tab = "pending" | "approved" | "rejected";
type ApprovalCounts = Record<Tab, number>;
type DecisionView = { label: string; verdict: string; tone: string; when: string };

function isTypingTarget(el: Element | null): boolean {
    if (!el) return false;
    const tag = el.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
    return (el as HTMLElement).isContentEditable;
}

function isToday(dateStr?: string): boolean {
    if (!dateStr) return false;
    const d = new Date(dateStr);
    if (isNaN(d.getTime())) return false;
    return d.toDateString() === new Date().toDateString();
}

function isOverdue(expiresAt?: string): boolean {
    if (!expiresAt) return false;
    const t = new Date(expiresAt).getTime();
    return !isNaN(t) && t < Date.now();
}

function relativeWhen(dateStr?: string): string {
    if (!dateStr) return "";
    const then = new Date(dateStr).getTime();
    if (isNaN(then)) return "";
    const days = Math.floor((Date.now() - then) / 86_400_000);
    if (days <= 0) return "today";
    if (days >= 7) return `${Math.floor(days / 7)}w`;
    return `${days}d`;
}

export default function ApprovalsPage() {
    const { session, product, messages, locale } = useApp();
    const ja = locale === "ja";
    const [tab, setTab] = useState<Tab>("pending");
    const [rows, setRows] = useState<ApprovalRow[]>([]);
    // null until the first answer: nothing is shown as a count before Core has said what it is.
    const [counts, setCounts] = useState<ApprovalCounts | null>(null);
    const [meta, setMeta] = useState<{ today: number; overdue: number }>({ today: 0, overdue: 0 });
    const [recent, setRecent] = useState<DecisionView[]>([]);
    const [loading, setLoading] = useState(false);
    const [loadFailed, setLoadFailed] = useState(false);
    const cardRefs = useRef<(HTMLElement | null)[]>([]);
    const education = product === "education";

    const loadCounts = useCallback(async () => {
        if (!session) return;
        try {
            const [pending, approved, rejected] = await Promise.all([
                listApprovals({ token: session.token, product }, "pending"),
                listApprovals({ token: session.token, product }, "approved"),
                listApprovals({ token: session.token, product }, "rejected"),
            ]);
            setCounts({ pending: pending.length, approved: approved.length, rejected: rejected.length });
            setMeta({
                today: pending.filter((p) => isToday(p.created_at)).length,
                overdue: pending.filter((p) => isOverdue(p.expires_at)).length,
            });
            const decisions: DecisionView[] = [
                ...approved.map((a) => ({ row: a, ok: true })),
                ...rejected.map((r) => ({ row: r, ok: false })),
            ]
                .sort(
                    (a, b) =>
                        new Date(b.row.created_at || 0).getTime() -
                        new Date(a.row.created_at || 0).getTime(),
                )
                .slice(0, 3)
                .map(({ row, ok }) => ({
                    label: row.title,
                    verdict: ok ? messages.approvalsTabApproved : messages.approvalsTabRejected,
                    tone: ok ? "text-emerald-600" : "text-rose-600",
                    when: relativeWhen(row.created_at),
                }));
            setRecent(decisions);
        } catch {
            // Keep what was last known; the list's own load reports the failure.
            setLoadFailed(true);
        }
    }, [session, product, messages]);

    const reload = useCallback(async () => {
        if (!session) return;
        setLoading(true);
        try {
            setRows(await listApprovals({ token: session.token, product }, tab));
            setLoadFailed(false);
        } catch {
            setRows([]);
            setLoadFailed(true);
        } finally {
            setLoading(false);
        }
    }, [session, product, tab]);

    const retry = useCallback(() => {
        setLoadFailed(false);
        void reload();
        void loadCounts();
    }, [reload, loadCounts]);

    useEffect(() => {
        void reload();
    }, [reload]);

    useEffect(() => {
        void loadCounts();
    }, [loadCounts]);

    useEffect(() => {
        if (tab !== "pending") return;
        const onKeyDown = (e: KeyboardEvent) => {
            if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
            if (isTypingTarget(document.activeElement)) return;
            const cards = cardRefs.current.filter(Boolean) as HTMLElement[];
            const active = document.activeElement;
            const idx = cards.findIndex((c) => c.contains(active));
            if (idx < 0) return;
            e.preventDefault();
            const next =
                e.key === "ArrowDown" ? Math.min(cards.length - 1, idx + 1) : Math.max(0, idx - 1);
            cards[next]?.querySelector<HTMLElement>(".approval-approve-btn")?.focus();
            cards[next]?.scrollIntoView({ block: "nearest" });
        };
        window.addEventListener("keydown", onKeyDown);
        return () => window.removeEventListener("keydown", onKeyDown);
    }, [tab, rows.length]);

    const tabs: { key: Tab; label: string }[] = [
        { key: "pending", label: messages.approvalsTabPending },
        { key: "approved", label: messages.approvalsTabApproved },
        { key: "rejected", label: messages.approvalsTabRejected },
    ];
    const shown = (n: number | undefined) => (n === undefined ? "–" : String(n));

    const subtitle = education
        ? ja
            ? "採点と試験の確定は、印鑑で承認してから記録に残ります。"
            : "Grades and exams become official records only after you seal them."
        : ja
          ? "SHINRAI が下書きしたメール・予定・議事録・ファイル操作は、あなたが承認するまでここで待ちます。"
          : "Every email, event, meeting minute and file action SHINRAI drafts waits here until you approve it.";

    const title = education
        ? ja
            ? "印鑑で確定する"
            : "Seal to commit"
        : ja
          ? "内容を確かめて承認する"
          : "Decide, with the context in front of you";

    return (
        // The shell's #shinrai-main is overflow-hidden — the page owns its scroll.
        <div
            className={`relative h-full overflow-y-auto text-slate-800${
                education ? " edu-workspace edu-approvals-page" : ""
            }`}
        >
            <PageJapanBackdrop />
        <div className="relative z-[1] mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-10">
            <PageHeader
                eyebrow={`${messages.approvals} · 承認`}
                title={title}
                subtitle={subtitle}
                right={
                    <div className="hidden shrink-0 items-center gap-3 md:flex">
                        <Stat label={ja ? "保留中" : "Pending"} value={shown(counts?.pending)} tone="text-amber-600" />
                        <Stat label={ja ? "今日" : "Today"} value={counts ? String(meta.today) : "–"} tone="text-indigo-600" />
                        <Stat label={ja ? "期限切れ" : "Overdue"} value={counts ? String(meta.overdue) : "–"} tone="text-rose-600" />
                    </div>
                }
            />

            <div className="grid grid-cols-12 gap-5">
                <main className="col-span-12 space-y-4 lg:col-span-8">
                    <section className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
                        <div
                            className="flex items-center justify-between border-b border-slate-100 px-5 pt-4"
                            role="tablist"
                            aria-label={messages.approvals}
                        >
                            <nav className="flex gap-6 text-sm">
                                {tabs.map((t) => {
                                    const active = tab === t.key;
                                    return (
                                        <button
                                            key={t.key}
                                            type="button"
                                            role="tab"
                                            aria-selected={active}
                                            onClick={() => setTab(t.key)}
                                            className={`relative pb-3 text-sm ${active ? "font-semibold text-indigo-600" : "text-slate-500"}`}
                                        >
                                            <span className="inline-flex items-center gap-1">
                                                {t.label}
                                                <span
                                                    className={`ml-1 rounded-full px-1.5 text-[10px] ${active ? "bg-indigo-50 text-indigo-600" : "text-slate-400"}`}
                                                >
                                                    {shown(counts?.[t.key])}
                                                </span>
                                            </span>
                                            {active && (
                                                <span className="absolute -bottom-px left-0 right-0 h-0.5 rounded bg-indigo-500" />
                                            )}
                                        </button>
                                    );
                                })}
                            </nav>
                        </div>

                        <div className="px-5 pb-3 pt-3 text-[11px] text-slate-400">
                            {counts &&
                                messages.approvalsCurrentQueue
                                    .replace("{tab}", tabs.find((t) => t.key === tab)?.label ?? tab)
                                    .replace("{count}", String(counts[tab]))}
                            {loading && (
                                <span className="ml-2 text-slate-400" role="status">
                                    {messages.approvalsLoading}
                                </span>
                            )}
                        </div>

                        {loadFailed ? (
                            <div className="px-5 pb-6" role="alert">
                                <div className="rounded-xl border border-rose-200/70 bg-rose-50/70 p-5 text-sm text-rose-700">
                                    <p className="font-medium">
                                        {ja ? "承認キューを読み込めませんでした。" : "The approval queue could not be loaded."}
                                    </p>
                                    <p className="mt-1 text-rose-600/90">
                                        {ja
                                            ? "サーバーが応答していないか、ログインの有効期限が切れています。"
                                            : "The server did not answer, or your sign-in has expired."}
                                    </p>
                                    <button
                                        type="button"
                                        onClick={retry}
                                        className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-white px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-50"
                                    >
                                        <RotateCw className="h-3.5 w-3.5" /> {ja ? "再試行" : "Try again"}
                                    </button>
                                </div>
                            </div>
                        ) : rows.length === 0 ? (
                            <div className="px-5 pb-6">
                                {!loading && (
                                    <EmptyState
                                        icon={<NavIconApprovals className="h-7 w-7" />}
                                        title={messages.noApprovals}
                                        description={
                                            education
                                                ? messages.approvalsEducationEmptyHint
                                                : messages.approvalsCorporateEmptyHint
                                        }
                                    />
                                )}
                            </div>
                        ) : tab === "pending" ? (
                            /* REAL pending queue — the moat: 信 hanko seal + HMAC approve/reject */
                            <div className="space-y-4 px-5 pb-5 pt-1">
                                {rows.map((d, i) => (
                                    // The consistency verdict renders INSIDE the card (ApprovalDetail), beside the evidence verdict.
                                    <div
                                        key={d.draft_id}
                                        ref={(el) => {
                                            cardRefs.current[i] = el;
                                        }}
                                    >
                                        <ApprovalCard
                                            draft={{
                                                draft_id: d.draft_id,
                                                action_kind: d.action_kind as ApprovalActionKind,
                                                title: d.title,
                                                summary: d.summary,
                                                expires_at: d.expires_at,
                                                body: d.body,
                                                body_unavailable: d.body_unavailable,
                                                meta: d.meta,
                                            }}
                                            onResolved={() => {
                                                void reload();
                                                void loadCounts();
                                            }}
                                        />
                                    </div>
                                ))}
                            </div>
                        ) : (
                            /* resolved AUDIT TRAIL (approved / rejected) */
                            <div className="divide-y divide-slate-100">
                                {rows.map((d) => (
                                    <div key={d.draft_id} className="px-5 py-4">
                                        <div className="flex items-center gap-2 text-[11px]">
                                            <span className="font-medium uppercase tracking-wider text-slate-400">
                                                {d.action_kind}
                                            </span>
                                            <span className="text-slate-300">·</span>
                                            <span
                                                className={`rounded-md px-1.5 py-0.5 font-medium ${
                                                    tab === "approved"
                                                        ? "bg-emerald-50 text-emerald-700"
                                                        : "bg-rose-50 text-rose-700"
                                                }`}
                                            >
                                                {tab === "approved"
                                                    ? messages.approvalsTabApproved
                                                    : messages.approvalsTabRejected}
                                            </span>
                                            {d.created_at && (
                                                <span className="ml-auto text-slate-400">
                                                    {new Date(d.created_at).toLocaleString(ja ? "ja-JP" : "en-US")}
                                                </span>
                                            )}
                                        </div>
                                        <div className="mt-1 text-[15px] font-semibold text-slate-800">{d.title}</div>
                                        <p className="mt-1 text-sm text-slate-600">{d.summary}</p>
                                    </div>
                                ))}
                            </div>
                        )}
                    </section>
                </main>

                <aside className="col-span-12 space-y-4 lg:col-span-4">
                    <Panel title={ja ? "最近の決定" : "Recent decisions"} icon={<Clock className="h-4 w-4 text-slate-500" />}>
                        {recent.length === 0 ? (
                            <p className="text-sm text-slate-500">{ja ? "まだ決定はありません。" : "No decisions yet."}</p>
                        ) : (
                            recent.map((d, i) => (
                                <Decision key={i} label={d.label} tone={d.tone} verdict={d.verdict} when={d.when} />
                            ))
                        )}
                    </Panel>
                </aside>
            </div>
        </div>
        </div>
    );
}

function Stat({ label, value, tone }: { label: string; value: string; tone: string }) {
    return (
        <div className="rounded-xl border border-slate-200 bg-white/80 px-3 py-2 text-center shadow-sm">
            <div className={`font-serif text-xl ${tone}`}>{value}</div>
            <div className="text-[10px] uppercase tracking-wider text-slate-400">{label}</div>
        </div>
    );
}

function Panel({ title, icon, children }: { title: string; icon?: ReactNode; children: ReactNode }) {
    return (
        <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">{icon}{title}</div>
            <div className="space-y-2">{children}</div>
        </div>
    );
}

function Decision({ label, verdict, tone, when }: { label: string; verdict: string; tone: string; when: string }) {
    return (
        <div className="flex items-center justify-between rounded-lg px-2 py-1.5 text-sm">
            <span className="truncate text-slate-700">{label}</span>
            <span className="flex items-center gap-2 text-[11px]">
                <span className={`font-medium ${tone}`}>{verdict}</span>
                <span className="text-slate-400">{when}</span>
            </span>
        </div>
    );
}
