"use client";

/**
 * Approvals — VERBATIM Homepage Presets `routes/approvals.tsx` design (PageHeader
 * hero with Pending/Today/Overdue Stat pills, underline Tabs + Filter, the request
 * Card list, and the right aside: Assistant-recommends gradient card · Policy checks ·
 * Delegates · Recent decisions), wired to the REAL approvals moat.
 *
 * THE MOAT IS KEPT (option a): every real pending item renders through the real
 * `ApprovalCard` (信 hanko seal + real HMAC approve/reject) inside the mock's card
 * container. Real wiring preserved: listApprovals (pending/approved/rejected) + counts,
 * tab state, keyboard nav, the resolved audit trail, product-awareness, i18n. When
 * there are NO real approvals (empty / no backend) the page falls back to the mock's
 * SAMPLE request cards + sample rail so the design renders fully (mirrors email/page).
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
import {
    CheckSquare, Clock, ShieldCheck, Sparkles, ArrowUpRight, Filter,
    ThumbsUp, ThumbsDown, MessageSquare, Users,
} from "lucide-react";
import { SiGmail, SiNotion, SiGoogledrive } from "react-icons/si";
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
    const [tab, setTab] = useState<Tab>("pending");
    const [rows, setRows] = useState<ApprovalRow[]>([]);
    const [counts, setCounts] = useState<ApprovalCounts>({ pending: 0, approved: 0, rejected: 0 });
    const [meta, setMeta] = useState<{ today: number; overdue: number }>({ today: 0, overdue: 0 });
    const [recent, setRecent] = useState<DecisionView[]>([]);
    const [loading, setLoading] = useState(false);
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
            setCounts({ pending: 0, approved: 0, rejected: 0 });
            setMeta({ today: 0, overdue: 0 });
            setRecent([]);
        }
    }, [session, product, messages]);

    const reload = useCallback(async () => {
        if (!session) return;
        setLoading(true);
        try {
            setRows(await listApprovals({ token: session.token, product }, tab));
        } catch {
            setRows([]);
        } finally {
            setLoading(false);
        }
    }, [session, product, tab]);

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

    // Fall back to the mock's sample cards + sample rail when there is no real
    // approval data at all (empty queue / no backend) — mirrors email/page.tsx.
    const totalReal = counts.pending + counts.approved + counts.rejected;
    const usingSample = totalReal === 0;

    const tabs: { key: Tab; label: string }[] = [
        { key: "pending", label: messages.approvalsTabPending },
        { key: "approved", label: messages.approvalsTabApproved },
        { key: "rejected", label: messages.approvalsTabRejected },
    ];

    const subtitle =
        "Requests come in from mail, docs, and workflows — each packaged with the rationale, budget, and owner in one calm view.";

    return (
        // The shell's #shinrai-main is overflow-hidden — the page owns its scroll.
        <div className="relative h-full overflow-y-auto text-slate-800">
            <PageJapanBackdrop />
        <div className="relative z-[1] mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-10">
            <PageHeader
                eyebrow={`${messages.approvals} · 承認`}
                title="Decide, with the context in front of you"
                subtitle={subtitle}
                right={
                    <div className="hidden shrink-0 items-center gap-3 md:flex">
                        <Stat
                            label="Pending"
                            value={usingSample ? "7" : String(counts.pending)}
                            tone="text-amber-600"
                        />
                        <Stat
                            label="Today"
                            value={usingSample ? "3" : String(meta.today)}
                            tone="text-indigo-600"
                        />
                        <Stat
                            label="Overdue"
                            value={usingSample ? "1" : String(meta.overdue)}
                            tone="text-rose-600"
                        />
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
                            {usingSample ? (
                                <nav className="flex gap-6 text-sm">
                                    <Tab active>
                                        Awaiting you{" "}
                                        <span className="ml-1 rounded-full bg-indigo-50 px-1.5 text-[10px] text-indigo-600">7</span>
                                    </Tab>
                                    <Tab>
                                        Waiting on others <span className="ml-1 text-slate-400">4</span>
                                    </Tab>
                                    <Tab>
                                        Approved <span className="ml-1 text-slate-400">128</span>
                                    </Tab>
                                    <Tab>
                                        Rejected <span className="ml-1 text-slate-400">12</span>
                                    </Tab>
                                </nav>
                            ) : (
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
                                                        {counts[t.key]}
                                                    </span>
                                                </span>
                                                {active && (
                                                    <span className="absolute -bottom-px left-0 right-0 h-0.5 rounded bg-indigo-500" />
                                                )}
                                            </button>
                                        );
                                    })}
                                </nav>
                            )}
                            <button
                                type="button"
                                className="flex items-center gap-1 pb-3 text-sm text-slate-500"
                            >
                                <Filter className="h-3.5 w-3.5" /> Filter
                            </button>
                        </div>

                        {usingSample ? (
                            /* preset SAMPLE request cards (visual fallback) */
                            <div className="divide-y divide-slate-100">
                                <Card
                                    priority="Overdue · 1d"
                                    priorityTone="bg-rose-50 text-rose-700"
                                    title="Datadog Japan — MSA renewal (¥18.4M)"
                                    requester="Legal · Naomi Sato"
                                    summary="Auto-renewal triggers Oct 14. Terms unchanged vs v3. Finance has provisioned budget."
                                    context={[
                                        { icon: <SiNotion className="h-3.5 w-3.5 text-slate-800" />, label: "Vendor review · Q3" },
                                        { icon: <SiGmail className="h-3.5 w-3.5 text-[#EA4335]" />, label: "Thread with Arjun (7 msgs)" },
                                    ]}
                                />
                                <Card
                                    priority="Today"
                                    priorityTone="bg-amber-50 text-amber-700"
                                    title="Platform hiring — Senior SRE (backfill)"
                                    requester="People Ops · Ken Watanabe"
                                    summary="Backfill approved in Q2 plan. Within the 12-FTE cap. Panel ready, offer at ¥12.6M base."
                                    context={[
                                        { icon: <SiGoogledrive className="h-3.5 w-3.5 text-[#0F9D58]" />, label: "Comp benchmark sheet" },
                                        { icon: <SiNotion className="h-3.5 w-3.5 text-slate-800" />, label: "Role scorecard" },
                                    ]}
                                />
                                <Card
                                    priority="This week"
                                    priorityTone="bg-indigo-50 text-indigo-700"
                                    title="Marketing spend — Autumn campaign (¥6.2M)"
                                    requester="Brand · Aiko Tanaka"
                                    summary="Two channels (print + LinkedIn). Expected reach 1.2M. Guardrail: pause if CPL > ¥2,400."
                                    context={[
                                        { icon: <SiGoogledrive className="h-3.5 w-3.5 text-[#0F9D58]" />, label: "Campaign brief" },
                                    ]}
                                />
                            </div>
                        ) : (
                            <>
                                <div className="px-5 pb-3 pt-3 text-[11px] text-slate-400">
                                    {messages.approvalsCurrentQueue
                                        .replace("{tab}", tabs.find((t) => t.key === tab)?.label ?? tab)
                                        .replace("{count}", String(counts[tab]))}
                                    {loading && (
                                        <span className="ml-2 text-slate-400" role="status">
                                            {messages.approvalsLoading}
                                        </span>
                                    )}
                                </div>

                                {rows.length === 0 ? (
                                    <div className="px-5 pb-6">
                                        <EmptyState
                                            icon={<NavIconApprovals className="h-7 w-7" />}
                                            title={messages.noApprovals}
                                            description={
                                                education
                                                    ? messages.approvalsEducationEmptyHint
                                                    : messages.approvalsCorporateEmptyHint
                                            }
                                        />
                                    </div>
                                ) : tab === "pending" ? (
                                    /* REAL pending queue — the moat: 信 hanko seal + HMAC approve/reject */
                                    <div className="space-y-4 px-5 pb-5 pt-1">
                                        {rows.map((d, i) => {
                                            let advisory: { consistency?: string; recheck_scores?: number[] } = {};
                                            try {
                                                advisory = JSON.parse(d.meta || "{}");
                                            } catch {
                                                /* display-only */
                                            }
                                            return (
                                                <div
                                                    key={d.draft_id}
                                                    ref={(el) => {
                                                        cardRefs.current[i] = el;
                                                    }}
                                                >
                                                    {advisory.consistency === "disagree" && (
                                                        <p className="mb-2 inline-flex items-center gap-1 rounded-md bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-700">
                                                            ⚠ {messages.consistencyReview}
                                                            {Array.isArray(advisory.recheck_scores) &&
                                                                ` (${messages.consistencyRecheck}: ${advisory.recheck_scores.join("/")})`}
                                                        </p>
                                                    )}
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
                                            );
                                        })}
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
                                                            {new Date(d.created_at).toLocaleString(
                                                                locale === "ja" ? "ja-JP" : "en-US",
                                                            )}
                                                        </span>
                                                    )}
                                                </div>
                                                <div className="mt-1 text-[15px] font-semibold text-slate-800">{d.title}</div>
                                                <p className="mt-1 text-sm text-slate-600">{d.summary}</p>
                                            </div>
                                        ))}
                                    </div>
                                )}
                            </>
                        )}
                    </section>
                </main>

                <aside className="col-span-12 space-y-4 lg:col-span-4">
                    <div className="relative overflow-hidden rounded-2xl border border-indigo-100 bg-gradient-to-br from-indigo-50 via-white to-rose-50 p-5 shadow-sm">
                        <div className="mb-2 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-indigo-500">
                            <Sparkles className="h-3.5 w-3.5" /> Assistant recommends
                        </div>
                        <p className="font-serif text-[15px] leading-relaxed text-slate-800">
                            Approve the Datadog renewal today — it matches your last three vendor decisions and stays within the Q3 cap.
                        </p>
                        <button className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-indigo-600">
                            Review reasoning <ArrowUpRight className="h-3.5 w-3.5" />
                        </button>
                    </div>

                    <Panel title="Policy checks" icon={<ShieldCheck className="h-4 w-4 text-emerald-500" />}>
                        <Policy ok label="Budget within Q3 cap" />
                        <Policy ok label="Two signers present" />
                        <Policy label="Vendor risk review · pending" />
                    </Panel>

                    <Panel title="Delegates" icon={<Users className="h-4 w-4 text-slate-500" />}>
                        <Delegate name="Arjun Mehta" scope="Platform · up to ¥5M" />
                        <Delegate name="Naomi Sato" scope="Legal · up to ¥2M" />
                    </Panel>

                    <Panel title="Recent decisions" icon={<Clock className="h-4 w-4 text-slate-500" />}>
                        {usingSample || recent.length === 0 ? (
                            <>
                                <Decision label="GitHub Enterprise renewal" tone="text-emerald-600" verdict="Approved" when="2d" />
                                <Decision label="Contractor extension · Q3" tone="text-emerald-600" verdict="Approved" when="4d" />
                                <Decision label="Off-site venue upgrade" tone="text-rose-600" verdict="Declined" when="1w" />
                            </>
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

function Tab({ children, active }: { children: ReactNode; active?: boolean }) {
    return (
        <button className={`relative pb-3 text-sm ${active ? "font-semibold text-indigo-600" : "text-slate-500"}`}>
            <span className="inline-flex items-center gap-1">{children}</span>
            {active && <span className="absolute -bottom-px left-0 right-0 h-0.5 rounded bg-indigo-500" />}
        </button>
    );
}

function Card({ priority, priorityTone, title, requester, summary, context }: {
    priority: string; priorityTone: string; title: string; requester: string; summary: string;
    context: { icon: ReactNode; label: string }[];
}) {
    return (
        <div className="px-5 py-5">
            <div className="flex items-center gap-2 text-[11px]">
                <span className={`rounded-md px-1.5 py-0.5 font-medium ${priorityTone}`}>{priority}</span>
                <span className="text-slate-400">Requested by {requester}</span>
            </div>
            <div className="mt-1 text-[15px] font-semibold text-slate-800">{title}</div>
            <p className="mt-1 text-sm text-slate-600">{summary}</p>
            <div className="mt-3 flex flex-wrap gap-1.5">
                {context.map((c) => (
                    <span key={c.label} className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-600">
                        {c.icon} {c.label}
                    </span>
                ))}
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
                <button className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white shadow-sm hover:bg-emerald-700">
                    <ThumbsUp className="h-3.5 w-3.5" /> Approve
                </button>
                <button className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-sm hover:bg-slate-50">
                    <MessageSquare className="h-3.5 w-3.5 text-indigo-500" /> Ask for more
                </button>
                <button className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-sm hover:bg-slate-50">
                    <ThumbsDown className="h-3.5 w-3.5 text-rose-500" /> Decline
                </button>
            </div>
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

function Policy({ label, ok }: { label: string; ok?: boolean }) {
    return (
        <div className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm">
            <CheckSquare className={`h-3.5 w-3.5 ${ok ? "text-emerald-500" : "text-slate-300"}`} />
            <span className={ok ? "text-slate-700" : "text-slate-500"}>{label}</span>
        </div>
    );
}

function Delegate({ name, scope }: { name: string; scope: string }) {
    return (
        <div className="flex items-center justify-between rounded-lg px-2 py-1.5">
            <div className="text-sm text-slate-700">{name}</div>
            <div className="text-[11px] text-slate-400">{scope}</div>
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
