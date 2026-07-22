"use client";

/**
 * Email — EXACT Homepage Presets `routes/email.tsx` design (Inbox-quieted hero +
 * stat chips, 3-column: folders · inbox list · AI-summary reader), wired to the
 * real inbox (threads, thread detail, AI overview, compose, archive) with the
 * preset's sample content as a fail-soft fallback so the layout renders fully
 * before a mailbox is connected. The moat (pending email approvals) is kept.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useSearchParams, usePathname, useParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { useApp } from "@/lib/app-context";
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { ComposeModal, type ComposeSeed } from "@/components/email/ComposeModal";
import type { EmailFolderId } from "@/components/email/FolderSidebar";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { PageHeader } from "@/components/shell/PageHeader";
import { PageJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { slugToProduct } from "@/lib/product-routes";
import { MailProviderConnectCard, MailProviderStatusBadge } from "@/components/mail/MailProviderConnectCard";
import { fetchMailProviderStatus, mailProviderLabel, type MailProviderId } from "@/lib/mailProviders";
import {
    Inbox, Star, Send, FileText, Trash2, Tag, Paperclip, Sparkles,
    Search, ChevronDown, Reply, Forward, Archive, MoreHorizontal,
} from "lucide-react";
import { SiGmail } from "react-icons/si";
import {
    archiveInboxThread,
    getInboxThread,
    getInboxTriage,
    listApprovals,
    listInboxLabels,
    listInboxThreads,
    markInboxThreadRead,
    summarizeInboxThread,
    RateLimitedError,
    type ApprovalRow,
    type GmailLabel,
    type InboxThreadDetail,
    type InboxThreadSummary,
    type InboxTriage,
} from "@/lib/coreClient";

const EMAIL_ACTIONS = new Set(["email_send_new_draft", "email_send_reply_draft"]);

/* ── preset sample content (fallback so the design renders before a mailbox is connected) ── */
type ViewThread = {
    id: string;
    initials: string;
    from: string;
    subject: string;
    preview: string;
    time: string;
    unread: boolean;
    tag?: string;
    tagColor?: string;
};
const SAMPLE_THREADS: ViewThread[] = [
    { id: "s1", initials: "AM", from: "Arjun Mehta", subject: "Re: Budget sign-off — final numbers", preview: "Confirming ¥42.8M ceiling. Please treat 12 FTE as the hard hiring limit until Oct 1.", time: "9:42", unread: true, tag: "Finance", tagColor: "bg-emerald-50 text-emerald-700" },
    { id: "s2", initials: "SI", from: "Sana Ito", subject: "Design review deck — v4", preview: "Attaching the latest deck for tomorrow's review. Two open questions on the settings flow.", time: "9:10", unread: true, tag: "Product", tagColor: "bg-sky-50 text-sky-700" },
    { id: "s3", initials: "KS", from: "Kenji Sato", subject: "Vendor renewal — Datadog", preview: "Renewal date is Aug 12. Want me to negotiate the same 18% discount as last year?", time: "8:31", unread: false, tag: "Ops", tagColor: "bg-amber-50 text-amber-700" },
    { id: "s4", initials: "HR", from: "HR Team", subject: "July 2026 payroll summary", preview: "Payroll processed. 3 exceptions attached, please review by Friday.", time: "Yesterday", unread: false, tag: "HR", tagColor: "bg-rose-50 text-rose-700" },
    { id: "s5", initials: "N", from: "Notion", subject: "Weekly digest — 4 pages updated", preview: "Roadmap, Q3 Planning, Vendor list, and 1 more page were edited this week.", time: "Yesterday", unread: false, tag: "Digest", tagColor: "bg-slate-100 text-slate-600" },
];

/** Preset's label rail, shown only in preview (no mailbox connected). */
const SAMPLE_LABELS: GmailLabel[] = [
    { id: "s-fin", name: "Finance", type: "user" },
    { id: "s-prod", name: "Product", type: "user" },
    { id: "s-ops", name: "Ops", type: "user" },
    { id: "s-hr", name: "HR", type: "user" },
];

/* Gmail labels carry an arbitrary user colour, but the preset's chips are a fixed
   slate/indigo palette. Rather than inject raw Gmail hex (which would break the
   design language), map a label to a stable tone by hashing its name — the same
   label always gets the same colour. */
const LABEL_TONES = [
    "bg-emerald-50 text-emerald-700",
    "bg-sky-50 text-sky-700",
    "bg-amber-50 text-amber-700",
    "bg-rose-50 text-rose-700",
    "bg-indigo-50 text-indigo-700",
    "bg-slate-100 text-slate-600",
];
const LABEL_ICON_TONES = [
    "text-emerald-500",
    "text-sky-500",
    "text-amber-500",
    "text-rose-500",
    "text-indigo-500",
    "text-slate-400",
];
function labelToneIndex(l: GmailLabel): number {
    let h = 0;
    for (let i = 0; i < l.name.length; i++) h = (h * 31 + l.name.charCodeAt(i)) >>> 0;
    return h % LABEL_TONES.length;
}
function labelTone(l: GmailLabel): string {
    return LABEL_TONES[labelToneIndex(l)];
}
function labelIconTone(l: GmailLabel): string {
    return LABEL_ICON_TONES[labelToneIndex(l)];
}

function cleanName(from: string): string {
    const m = from.match(/^\s*"?([^"<]+?)"?\s*(?:<.*>)?\s*$/);
    return (m ? m[1] : from).trim() || from;
}
function initialsOf(from: string): string {
    const name = cleanName(from);
    const parts = name.split(/\s+/).filter(Boolean);
    if (parts.length === 0) return "?";
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}
function shortTime(date: string, locale: "en" | "ja"): string {
    const d = new Date(date);
    if (isNaN(d.getTime())) return date;
    const now = new Date();
    const sameDay = d.toDateString() === now.toDateString();
    return sameDay
        ? d.toLocaleTimeString(locale === "ja" ? "ja-JP" : "en-US", { hour: "2-digit", minute: "2-digit" })
        : d.toLocaleDateString(locale === "ja" ? "ja-JP" : "en-US", { month: "short", day: "numeric" });
}

export default function EmailPage() {
    return (
        <Suspense>
            <EmailPageInner />
        </Suspense>
    );
}

function EmailPageInner() {
    const blocked = useProductSegmentGuard(["corporate", "factory"]);
    const params = useSearchParams();
    const pathname = usePathname();
    const routeParams = useParams();
    const { messages, session, product, locale } = useApp();
    const routeProduct = slugToProduct(String(routeParams.product ?? "")) ?? product;
    const [connected, setConnected] = useState(false);
    const [providerId, setProviderId] = useState<MailProviderId | null>(null);
    const [accountLabel, setAccountLabel] = useState<string | null>(null);
    const [folder, setFolder] = useState<EmailFolderId>("inbox");
    const [threads, setThreads] = useState<InboxThreadSummary[]>([]);
    const [selectedId, setSelectedId] = useState<string | null>(null);
    const [thread, setThread] = useState<InboxThreadDetail | null>(null);
    const [loading, setLoading] = useState(true);
    const [rateLimited, setRateLimited] = useState(false);
    const [detailLoading, setDetailLoading] = useState(false);
    const [detailError, setDetailError] = useState<string | null>(null);
    const [composeOpen, setComposeOpen] = useState(false);
    const [composeSeed, setComposeSeed] = useState<ComposeSeed | null>(null);
    const [pending, setPending] = useState<ApprovalRow[]>([]);
    const [oauthNotice, setOauthNotice] = useState<string | null>(null);
    // E2 — real Gmail labels: the rail + the per-thread tag chip.
    const [labels, setLabels] = useState<GmailLabel[]>([]);
    const [activeLabel, setActiveLabel] = useState<string | null>(null);
    // E1 — real triage buckets for the hero chips (deterministic, fail-soft null).
    const [triage, setTriage] = useState<InboxTriage | null>(null);

    const apiOpts = useMemo(
        () => (session ? { token: session.token, product: routeProduct, locale } : null),
        [session?.token, routeProduct, locale],
    );

    const refreshPending = useCallback(async () => {
        if (!apiOpts) return;
        try {
            const rows = await listApprovals(apiOpts, "pending");
            setPending(rows.filter((a) => EMAIL_ACTIONS.has(a.action_kind)));
        } catch {
            setPending([]);
        }
    }, [apiOpts]);

    const refresh = useCallback(async () => {
        if (!apiOpts || blocked) return;
        setLoading(true);
        setRateLimited(false);
        try {
            let status;
            try {
                status = await fetchMailProviderStatus(apiOpts);
            } catch {
                await new Promise((r) => setTimeout(r, 1500));
                status = await fetchMailProviderStatus(apiOpts);
            }
            setConnected(status.connected);
            setProviderId(status.providerId);
            setAccountLabel(status.accountLabel);

            if (!status.connected) {
                setThreads([]);
                setTriage(null);
                setSelectedId(null);
                setThread(null);
                await refreshPending();
                return;
            }

            try {
                const [list, tri] = await Promise.all([
                    listInboxThreads(apiOpts, 50, folder, activeLabel ?? undefined),
                    getInboxTriage(apiOpts, 50, folder).catch(() => null),
                    refreshPending(),
                ]);
                setThreads(list);
                setTriage(tri);
            } catch (err) {
                if (err instanceof RateLimitedError) {
                    setRateLimited(true);
                }
                // Stay connected — a transient inbox fetch must not revert to preview sample data.
                setThreads([]);
                setTriage(null);
            }
        } catch {
            setConnected(false);
            setProviderId(null);
            setAccountLabel(null);
            setThreads([]);
            setTriage(null);
            setSelectedId(null);
            setThread(null);
        } finally {
            setLoading(false);
        }
    }, [apiOpts, blocked, folder, activeLabel, refreshPending]);

    useEffect(() => {
        if (typeof window === "undefined") return;
        const q = new URLSearchParams(window.location.search);
        const oauth = q.get("oauth");
        const reason = q.get("reason");
        if (oauth === "ok") {
            setOauthNotice(messages.googleOAuthOk);
            void refresh();
        } else if (oauth === "error") {
            setOauthNotice(
                reason === "redirect_uri_mismatch"
                    ? `${messages.googleOAuthError} (redirect_uri_mismatch)`
                    : messages.googleOAuthError,
            );
        }
        if (oauth) {
            const url = new URL(window.location.href);
            url.searchParams.delete("oauth");
            url.searchParams.delete("reason");
            window.history.replaceState({}, "", `${url.pathname}${url.search}${url.hash}`);
        }
    }, [messages.googleOAuthError, messages.googleOAuthOk, refresh]);

    useEffect(() => {
        void refresh();
    }, [refresh]);

    // When live mail is connected, select the first thread (or URL ?thread=) — never keep preview reader.
    useEffect(() => {
        if (!connected || threads.length === 0) return;
        const urlThread = params.get("thread");
        if (urlThread && threads.some((t) => t.thread_id === urlThread)) {
            setSelectedId(urlThread);
            return;
        }
        setSelectedId((cur) => {
            if (cur && threads.some((t) => t.thread_id === cur)) return cur;
            return threads[0]?.thread_id ?? null;
        });
    }, [connected, threads, params]);

    // E2 — load the mailbox's real labels once connected (fail-soft: [] keeps the rail empty).
    useEffect(() => {
        if (!apiOpts || blocked || !connected) return;
        let cancelled = false;
        void listInboxLabels(apiOpts)
            .then((rows) => {
                if (!cancelled) setLabels(rows);
            })
            .catch(() => {
                if (!cancelled) setLabels([]);
            });
        return () => {
            cancelled = true;
        };
    }, [apiOpts, blocked, connected]);

    useEffect(() => {
        const t = setInterval(() => void refreshPending(), 8000);
        return () => clearInterval(t);
    }, [refreshPending]);

    useEffect(() => {
        if (!apiOpts || blocked || !selectedId) {
            setThread(null);
            return;
        }
        let cancelled = false;
        setDetailLoading(true);
        setDetailError(null);
        const wasUnread = threads.find((t) => t.thread_id === selectedId)?.unread;

        void getInboxThread(apiOpts, selectedId)
            .then((detail) => {
                if (cancelled) return;
                setThread(detail);
                setDetailLoading(false);
                setDetailError(null);
                if (wasUnread) {
                    void markInboxThreadRead(apiOpts, selectedId).then(() => {
                        setThreads((prev) =>
                            prev.map((t) => (t.thread_id === selectedId ? { ...t, unread: false } : t)),
                        );
                    });
                }
                if (!detail.overview) {
                    void summarizeInboxThread(apiOpts, selectedId)
                        .then((overview) => {
                            if (!cancelled) {
                                setThread((prev) =>
                                    prev?.thread_id === selectedId ? { ...prev, overview } : prev,
                                );
                            }
                        })
                        .catch(() => {});
                }
            })
            .catch(() => {
                if (!cancelled) {
                    setThread(null);
                    setDetailError(messages.emailThreadLoadFailed);
                }
                setDetailLoading(false);
            });
        return () => {
            cancelled = true;
        };
    }, [apiOpts, blocked, selectedId, threads, messages.emailThreadLoadFailed]);

    const openCompose = useCallback((seed: ComposeSeed | null = null) => {
        setComposeSeed(seed);
        setComposeOpen(true);
    }, []);
    const closeCompose = useCallback(() => {
        setComposeOpen(false);
        setComposeSeed(null);
    }, []);
    const archiveThread = useCallback(
        async (threadId: string) => {
            if (!apiOpts) return;
            await archiveInboxThread(apiOpts, threadId);
            setThreads((prev) => prev.filter((t) => t.thread_id !== threadId));
            setSelectedId(null);
        },
        [apiOpts],
    );
    const handleFolderSelect = useCallback((next: EmailFolderId) => {
        setFolder(next);
        setSelectedId(null);
        setThread(null);
    }, []);

    // E2 — resolve a thread's Gmail label ids to the first user label (the tag chip).
    const labelById = useMemo(() => new Map(labels.map((l) => [l.id, l])), [labels]);
    const tagOf = useCallback(
        (t: InboxThreadSummary): { tag?: string; tagColor?: string } => {
            const hit = (t.label_ids ?? []).map((id) => labelById.get(id)).find(Boolean);
            if (!hit) return {};
            return { tag: hit.name, tagColor: labelTone(hit) };
        },
        [labelById],
    );

    // Preview sample content only before a mail provider is connected.
    const usingPreview = !connected;
    const viewThreads: ViewThread[] = usingPreview
        ? SAMPLE_THREADS
        : threads.map((t) => ({
              id: t.thread_id,
              initials: initialsOf(t.from),
              from: cleanName(t.from),
              subject: t.subject || "(no subject)",
              preview: t.snippet,
              time: shortTime(t.date, locale === "ja" ? "ja" : "en"),
              unread: t.unread,
              ...tagOf(t),
          }));

    const unreadCount = threads.filter((t) => t.unread).length;
    const showRealReader = connected && !!thread;
    const readerMsg = thread?.messages?.[thread.messages.length - 1];

    // Hero chips. Sample keeps the preset's 4; real data uses the deterministic
    // triage buckets (E1) — "Auto-archived" is intentionally absent because
    // nothing archives mail, so there is no honest number for it.
    const chips = usingPreview
        ? [
              { label: "Needs reply", count: "5", tone: "text-rose-600 bg-rose-50" },
              { label: "Waiting on", count: "8", tone: "text-amber-600 bg-amber-50" },
              { label: "FYI", count: "24", tone: "text-slate-600 bg-slate-100" },
              { label: "Auto-archived", count: "61", tone: "text-emerald-700 bg-emerald-50" },
          ]
        : triage
          ? [
                { label: "Needs reply", count: String(triage.counts.needs_reply), tone: "text-rose-600 bg-rose-50" },
                { label: "Waiting on", count: String(triage.counts.waiting_on), tone: "text-amber-600 bg-amber-50" },
                { label: "FYI", count: String(triage.counts.fyi), tone: "text-slate-600 bg-slate-100" },
            ]
          : [
                // triage unavailable → fall back to what the list alone proves
                { label: "Unread", count: String(unreadCount), tone: "text-rose-600 bg-rose-50" },
                { label: "Inbox", count: String(threads.length), tone: "text-slate-600 bg-slate-100" },
            ];

    if (blocked) return <FeatureUnavailablePage />;

    return (
        // The shell's #shinrai-main is overflow-hidden — every page owns its own
        // scroll (same contract home/files already follow), or content below the
        // fold is unreachable. Padding tightens on small screens.
        <div className="relative h-full overflow-y-auto text-slate-800">
            <PageJapanBackdrop />
        <div className="relative z-[1] mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-10">
            <PageHeader
                eyebrow="Email · メール"
                title={usingPreview ? "Inbox, quieted." : messages.email}
                subtitle="Only what needs you today. Everything else is triaged, tagged, and waiting."
                right={
                    <div className="hidden shrink-0 flex-col items-end gap-2 md:flex">
                        <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-white/80 px-3 py-1.5 text-xs text-slate-600 shadow-sm">
                            <SiGmail className="h-3.5 w-3.5 text-[#EA4335]" />
                            Gmail · {connected ? "connected" : (messages.googleNotConnected ?? "not connected")}
                        </div>
                        {loading ? (
                            <div className="text-[11px] text-slate-400">…</div>
                        ) : (
                            <div className="text-[11px] text-slate-400">
                                {connected ? "Synced" : "Preview"}
                            </div>
                        )}
                    </div>
                }
                accent={
                    <div className="mt-4 flex flex-wrap gap-2">
                        {chips.map((c) => (
                            <Stat key={c.label} label={c.label} count={c.count} tone={c.tone} />
                        ))}
                    </div>
                }
            />

            {oauthNotice && (
                <div
                    className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900"
                    role="status"
                >
                    {oauthNotice}
                </div>
            )}

            {rateLimited && (
                <p className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2 text-sm text-amber-800">
                    {messages.mailRateLimited}
                </p>
            )}

            {!connected && (
                <div className="mb-4">
                    <MailProviderConnectCard
                        apiOpts={apiOpts}
                        returnTo={pathname || `/${routeProduct}/email`}
                        onConnected={() => void refresh()}
                    />
                </div>
            )}

            {connected && providerId && (
                <div className="mb-4 rounded-xl border border-emerald-200/80 bg-emerald-50/60 px-4 py-3 text-sm text-emerald-950">
                    <div className="text-[11px] font-semibold uppercase tracking-wide text-emerald-800/80">
                        {messages.mailProviderConnectedTitle}
                    </div>
                    <div className="mt-1 font-medium">{mailProviderLabel(providerId, messages)}</div>
                    <div className="mt-0.5 text-xs text-emerald-900/80">
                        {messages.mailProviderStatusConnected}
                        {accountLabel ? ` · ${accountLabel}` : ""}
                        {!loading ? ` · ${messages.mailProviderStatusSynced}` : ""}
                    </div>
                </div>
            )}
            {pending.length > 0 && (
                <div id="email-pending-approvals" className="stagger-in mb-4 space-y-2">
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
                            onResolved={() => void refreshPending()}
                        />
                    ))}
                </div>
            )}

            <div className="grid grid-cols-12 gap-5">
                {/* Folder rail */}
                <aside className="col-span-12 lg:col-span-2">
                    <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-3 shadow-sm backdrop-blur">
                        <button
                            onClick={() => openCompose()}
                            className="mb-3 flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 py-2 text-sm font-medium text-white shadow-md hover:bg-indigo-700"
                        >
                            <Sparkles className="h-4 w-4" /> {messages.compose ?? "Compose with AI"}
                        </button>
                        <NavItem icon={<Inbox className="h-4 w-4" />} label={messages.inboxFolder} count={usingPreview ? "12" : String(threads.length)} active={folder === "inbox"} onClick={() => handleFolderSelect("inbox")} />
                        <NavItem icon={<Star className="h-4 w-4" />} label="Starred" />
                        <NavItem icon={<Send className="h-4 w-4" />} label="Sent" active={folder === "sent"} onClick={() => handleFolderSelect("sent")} />
                        <NavItem icon={<FileText className="h-4 w-4" />} label="Drafts" active={folder === "drafts"} onClick={() => handleFolderSelect("drafts")} />
                        <NavItem icon={<Trash2 className="h-4 w-4" />} label="Trash" active={folder === "trash"} onClick={() => handleFolderSelect("trash")} />
                        {/* E2 — the mailbox's REAL labels; sample list only in preview. */}
                        {(usingPreview ? SAMPLE_LABELS : labels).length > 0 && (
                            <div className="mt-4 mb-1 px-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                                Labels
                            </div>
                        )}
                        {usingPreview
                            ? SAMPLE_LABELS.map((l) => (
                                  <NavItem key={l.id} icon={<Tag className={`h-4 w-4 ${labelIconTone(l)}`} />} label={l.name} />
                              ))
                            : labels.map((l) => (
                                  <NavItem
                                      key={l.id}
                                      icon={<Tag className={`h-4 w-4 ${labelIconTone(l)}`} />}
                                      label={l.name}
                                      active={activeLabel === l.id}
                                      onClick={() => {
                                          setActiveLabel((cur) => (cur === l.id ? null : l.id));
                                          setSelectedId(null);
                                          setThread(null);
                                      }}
                                  />
                              ))}
                    </div>
                </aside>

                {/* Inbox list */}
                <section className="col-span-12 lg:col-span-5">
                    <div className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
                        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
                            <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                                <Inbox className="h-4 w-4" /> {messages.inboxFolder}
                                <span className="rounded-full bg-indigo-50 px-1.5 text-[10px] text-indigo-600">
                                    {usingPreview ? "12" : threads.length}
                                </span>
                            </div>
                            <div className="flex items-center gap-2 text-xs text-slate-500">
                                <Search className="h-3.5 w-3.5" />
                                <span>Filter</span>
                                <ChevronDown className="h-3.5 w-3.5" />
                            </div>
                        </div>
                        <ul className="divide-y divide-slate-100">
                            {viewThreads.map((t) => {
                                const isActive = connected
                                    ? selectedId === t.id
                                    : selectedId === t.id || (!selectedId && t.id === SAMPLE_THREADS[0]?.id);
                                return (
                                    <li
                                        key={t.id}
                                        onClick={() => {
                                            if (connected) setSelectedId(t.id);
                                        }}
                                        className={`group flex gap-3 px-4 py-3 transition hover:bg-slate-50/70 ${connected ? "cursor-pointer" : "cursor-default"} ${isActive ? "bg-indigo-50/40" : ""}`}
                                    >
                                        <div className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-indigo-100 to-rose-100 text-xs font-semibold text-indigo-900">
                                            {t.initials}
                                        </div>
                                        <div className="min-w-0 flex-1">
                                            <div className="flex items-center justify-between">
                                                <span className={`truncate text-sm ${t.unread ? "font-semibold text-slate-900" : "text-slate-600"}`}>{t.from}</span>
                                                <span className="text-[11px] text-slate-400">{t.time}</span>
                                            </div>
                                            <div className={`truncate text-sm ${t.unread ? "text-slate-800" : "text-slate-600"}`}>{t.subject}</div>
                                            <div className="mt-0.5 flex items-center gap-2">
                                                {t.tag && <span className={`rounded-md px-1.5 py-0.5 text-[10px] font-medium ${t.tagColor}`}>{t.tag}</span>}
                                                <span className="truncate text-xs text-slate-500">{t.preview}</span>
                                            </div>
                                        </div>
                                    </li>
                                );
                            })}
                            {viewThreads.length === 0 && (
                                <li className="px-4 py-10 text-center text-sm text-slate-400">
                                    {loading ? "…" : "Inbox zero."}
                                </li>
                            )}
                        </ul>
                    </div>
                </section>

                {/* Reader */}
                <section className="col-span-12 lg:col-span-5">
                    <div className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
                        {showRealReader && readerMsg ? (
                            <>
                                <div className="border-b border-slate-100 p-5">
                                    <h2 className="font-serif text-xl text-slate-900">{thread!.subject}</h2>
                                    <div className="mt-3 flex items-center gap-2 text-xs text-slate-500">
                                        <div className="grid h-7 w-7 place-items-center rounded-full bg-indigo-100 text-[11px] font-semibold text-indigo-900">
                                            {initialsOf(readerMsg.from)}
                                        </div>
                                        <div>
                                            <div className="text-slate-700">{cleanName(readerMsg.from)}</div>
                                            <div className="text-[11px]">{shortTime(readerMsg.date, locale === "ja" ? "ja" : "en")}</div>
                                        </div>
                                    </div>
                                </div>
                                {thread!.overview && thread!.overview.bullets.length > 0 && (
                                    <div className="border-b border-slate-100 bg-gradient-to-br from-indigo-50/50 via-white to-rose-50/40 p-5">
                                        <div className="mb-2 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-indigo-600">
                                            <Sparkles className="h-3.5 w-3.5" /> AI summary
                                        </div>
                                        <ul className="space-y-1 text-sm text-slate-700">
                                            {thread!.overview.bullets.map((b, i) => (
                                                <li key={i}>• {b}</li>
                                            ))}
                                        </ul>
                                    </div>
                                )}
                                <div className="whitespace-pre-wrap p-5 text-sm leading-relaxed text-slate-700">
                                    {detailLoading ? "…" : readerMsg.body_text}
                                </div>
                                <div className="flex items-center gap-2 border-t border-slate-100 p-3">
                                    <button onClick={() => openCompose()} className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-sm text-white hover:bg-indigo-700">
                                        <Reply className="h-3.5 w-3.5" /> {"Reply"}
                                    </button>
                                    <button onClick={() => openCompose()} className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
                                        <Forward className="h-3.5 w-3.5" /> {"Forward"}
                                    </button>
                                    <button onClick={() => void archiveThread(thread!.thread_id)} className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
                                        <Archive className="h-3.5 w-3.5" /> {"Archive"}
                                    </button>
                                    <button className="ml-auto rounded-lg p-1.5 hover:bg-slate-100"><MoreHorizontal className="h-4 w-4 text-slate-500" /></button>
                                </div>
                            </>
                        ) : detailError ? (
                            <div className="p-10 text-center text-sm text-rose-600">{detailError}</div>
                        ) : connected ? (
                            <div className="flex min-h-[320px] flex-col items-center justify-center p-10 text-center text-sm text-slate-500">
                                {detailLoading || (selectedId && !thread && !detailError) ? (
                                    "…"
                                ) : threads.length === 0 ? (
                                    messages.mailInboxEmpty
                                ) : (
                                    <>
                                        <p className="font-medium text-slate-700">{messages.selectThread}</p>
                                        <p className="mt-2 max-w-xs text-xs">{messages.emailSelectHint}</p>
                                    </>
                                )}
                            </div>
                        ) : (
                            /* preset sample reader — preview only before a provider is connected */
                            <>
                                <div className="border-b border-slate-100 p-5">
                                    <div className="mb-2 flex items-center gap-2 text-[11px] uppercase tracking-wider text-emerald-700">
                                        <span className="rounded-md bg-emerald-50 px-1.5 py-0.5 font-medium">Finance</span>
                                        <span className="text-slate-400">Priority · needs reply today</span>
                                    </div>
                                    <h2 className="font-serif text-xl text-slate-900">Re: Budget sign-off — final numbers</h2>
                                    <div className="mt-3 flex items-center gap-2 text-xs text-slate-500">
                                        <div className="grid h-7 w-7 place-items-center rounded-full bg-indigo-100 text-[11px] font-semibold text-indigo-900">AM</div>
                                        <div>
                                            <div className="text-slate-700">Arjun Mehta <span className="text-slate-400">&lt;arjun@shinrai.co&gt;</span></div>
                                            <div className="text-[11px]">to you · Jul 12, 09:42</div>
                                        </div>
                                    </div>
                                </div>
                                <div className="border-b border-slate-100 bg-gradient-to-br from-indigo-50/50 via-white to-rose-50/40 p-5">
                                    <div className="mb-2 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-indigo-600">
                                        <Sparkles className="h-3.5 w-3.5" /> AI summary
                                    </div>
                                    <p className="text-sm text-slate-700">
                                        Arjun confirms the <b>¥42.8M Q3 cap</b> and a <b>hard 12-FTE hiring limit</b> until Oct 1. He needs your acknowledgement before end of day.
                                    </p>
                                    <div className="mt-3 flex flex-wrap gap-1.5">
                                        {["Acknowledge", "Ask about overflow process", "Loop in finance"].map((c) => (
                                            <button key={c} onClick={() => openCompose()} className="rounded-full border border-indigo-200 bg-white px-2.5 py-1 text-[11px] text-indigo-700 hover:bg-indigo-50">{c}</button>
                                        ))}
                                    </div>
                                </div>
                                <div className="p-5 text-sm leading-relaxed text-slate-700">
                                    <p>Hi Hiroshi,</p>
                                    <p className="mt-3">Confirming <b>¥42.8M</b> ceiling for Q3. Please treat <b>12 FTE</b> as the hard hiring limit until Oct 1. Any overflow needs to route through the exec committee — I've attached the intake form.</p>
                                    <p className="mt-3">Thanks,<br />Arjun</p>
                                    <div className="mt-4 flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
                                        <Paperclip className="h-3.5 w-3.5" /> overflow-intake.pdf · 214 KB
                                    </div>
                                </div>
                                <div className="flex items-center gap-2 border-t border-slate-100 p-3">
                                    <button onClick={() => openCompose()} className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-sm text-white hover:bg-indigo-700">
                                        <Reply className="h-3.5 w-3.5" /> Reply
                                    </button>
                                    <button onClick={() => openCompose()} className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
                                        <Forward className="h-3.5 w-3.5" /> Forward
                                    </button>
                                    <button className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
                                        <Archive className="h-3.5 w-3.5" /> Archive
                                    </button>
                                    <button className="ml-auto rounded-lg p-1.5 hover:bg-slate-100"><MoreHorizontal className="h-4 w-4 text-slate-500" /></button>
                                </div>
                            </>
                        )}
                    </div>
                </section>
            </div>

            <ComposeModal open={composeOpen} onClose={closeCompose} seed={composeSeed} />
        </div>
        </div>
    );
}

function Stat({ label, count, tone }: { label: string; count: string; tone: string }) {
    return (
        <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-white/80 px-3 py-1.5 text-xs shadow-sm">
            <span className={`grid h-5 min-w-5 place-items-center rounded-full px-1 text-[11px] font-semibold ${tone}`}>{count}</span>
            <span className="text-slate-600">{label}</span>
        </div>
    );
}

function NavItem({ icon, label, count, active, onClick }: { icon: ReactNode; label: string; count?: string; active?: boolean; onClick?: () => void }) {
    return (
        <button
            onClick={onClick}
            className={`flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-sm ${active ? "bg-indigo-50 font-medium text-indigo-700" : "text-slate-600 hover:bg-slate-50"}`}
        >
            <span className="flex items-center gap-2">{icon}{label}</span>
            {count && <span className="text-[11px] text-slate-400">{count}</span>}
        </button>
    );
}
