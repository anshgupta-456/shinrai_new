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
import { EmailReaderPane } from "@/components/email/EmailReaderPane";
import type { EmailFolderId } from "@/components/email/FolderSidebar";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { PageHeader } from "@/components/shell/PageHeader";
import { PageJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { slugToProduct } from "@/lib/product-routes";
import { useGoogleMailConnect } from "@/components/mail/MailProviderConnectCard";
import { fetchMailProviderStatus } from "@/lib/mailProviders";
import {
    Inbox, Star, Send, FileText, Trash2, Tag, Sparkles,
    Search, ChevronDown, Archive,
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

/** Full reader content for each preview thread (mockup-faithful). */
const SAMPLE_PREVIEW: Record<
    string,
    {
        from: string;
        dateLabel: string;
        needsReplyToday?: boolean;
        overview: string[];
        body: string;
        attachment?: { name: string; size: string };
        chips?: string[];
    }
> = {
    s1: {
        from: "Arjun Mehta <arjun@shinrai.co>",
        dateLabel: "Jul 12, 09:42",
        needsReplyToday: true,
        overview: [
            "Arjun confirms the ¥42.8M Q3 cap and a hard 12-FTE hiring limit until Oct 1. He needs your acknowledgement before end of day.",
        ],
        body: "Hi Hiroshi,\n\nConfirming ¥42.8M ceiling for Q3. Please treat 12 FTE as the hard hiring limit until Oct 1. Any overflow needs to route through the exec committee — I've attached the intake form.\n\nThanks,\nArjun",
        attachment: { name: "overflow-intake.pdf", size: "214 KB" },
        chips: ["Acknowledge", "Ask about overflow process", "Loop in finance"],
    },
    s2: {
        from: "Sana Ito <sana@shinrai.co>",
        dateLabel: "Jul 12, 09:10",
        needsReplyToday: true,
        overview: [
            "Sana shared the v4 design deck for tomorrow's review. Two open questions remain on the settings flow navigation.",
        ],
        body: "Hi Hiroshi,\n\nAttached is the latest deck for tomorrow's design review. Could you skim sections 3–5 before we meet? I flagged two open questions on the settings flow.\n\nBest,\nSana",
        chips: ["Confirm review time", "Ask about settings flow", "Share with product"],
    },
    s3: {
        from: "Kenji Sato <kenji@shinrai.co>",
        dateLabel: "Jul 12, 08:31",
        overview: [
            "Datadog renewal is Aug 12. Kenji asks whether to target the same 18% discount as last year.",
        ],
        body: "Hi,\n\nHeads up — Datadog renewal hits Aug 12. Last year we got 18% off. Want me to open with the same ask?\n\nKenji",
        chips: ["Approve negotiation", "Ask for alternatives", "Loop in finance"],
    },
    s4: {
        from: "HR Team <hr@shinrai.co>",
        dateLabel: "Jul 11",
        overview: ["July payroll processed with 3 exceptions that need your review by Friday."],
        body: "Hi Hiroshi,\n\nJuly payroll has been processed. Three exceptions are attached — please review by Friday EOD.\n\nHR Team",
        chips: ["Review exceptions", "Ask for details"],
    },
    s5: {
        from: "Notion <notifications@notion.so>",
        dateLabel: "Jul 11",
        overview: ["Four workspace pages were updated this week including Roadmap and Q3 Planning."],
        body: "Your weekly digest:\n\n• Roadmap\n• Q3 Planning\n• Vendor list\n• +1 more page edited",
        chips: ["Open in Notion"],
    },
};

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

function replySubject(subject: string): string {
    const s = subject.trim();
    return /^re:/i.test(s) ? s : `Re: ${s || "(no subject)"}`;
}

function replySeed(
    threadId: string,
    to: string,
    subject: string,
    body = "",
): ComposeSeed {
    return {
        mode: "reply",
        threadId,
        to,
        subject: replySubject(subject),
        body,
    };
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
            setAccountLabel(null);
            setThreads([]);
            setTriage(null);
            setSelectedId(null);
            setThread(null);
        } finally {
            setLoading(false);
        }
    }, [apiOpts, blocked, folder, activeLabel, refreshPending]);

    const mailConnect = useGoogleMailConnect(
        apiOpts,
        pathname || `/${routeProduct}/email`,
        () => void refresh(),
    );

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
        if (!apiOpts || blocked || !connected || !selectedId) {
            if (!connected) {
                setThread(null);
                setDetailLoading(false);
                setDetailError(null);
            }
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
    }, [apiOpts, blocked, connected, selectedId, threads, messages.emailThreadLoadFailed]);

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
    const previewSelectedId =
        selectedId && SAMPLE_PREVIEW[selectedId] ? selectedId : (SAMPLE_THREADS[0]?.id ?? null);
    const selectedViewThread = usingPreview
        ? SAMPLE_THREADS.find((t) => t.id === previewSelectedId)
        : viewThreads.find((t) => t.id === selectedId);
    const readerMsg = thread?.messages?.[thread.messages.length - 1];
    const previewDetail = previewSelectedId ? SAMPLE_PREVIEW[previewSelectedId] : null;
    const connectedSuggestChips =
        thread?.overview?.suggested_reply?.trim()
            ? [
                  thread.overview.suggested_reply.trim().slice(0, 48) +
                      (thread.overview.suggested_reply.trim().length > 48 ? "…" : ""),
                  "Acknowledge",
                  "Ask for more detail",
              ]
            : undefined;

    // Hero chips. Sample keeps the preset's 4; real data uses the deterministic
    // triage buckets (E1) — "Auto-archived" is intentionally absent because
    // nothing archives mail, so there is no honest number for it.
    const chips = usingPreview
        ? [
              { label: "Needs reply", count: "5", variant: "needs_reply" as const },
              { label: "Waiting on", count: "8", variant: "waiting_on" as const },
              { label: "FYI", count: "24", variant: "fyi" as const },
              { label: "Auto-archived", count: "61", variant: "archived" as const },
          ]
        : triage
          ? [
                { label: "Needs reply", count: String(triage.counts.needs_reply), variant: "needs_reply" as const },
                { label: "Waiting on", count: String(triage.counts.waiting_on), variant: "waiting_on" as const },
                { label: "FYI", count: String(triage.counts.fyi), variant: "fyi" as const },
            ]
          : [
                { label: "Unread", count: String(unreadCount), variant: "needs_reply" as const },
                { label: "Inbox", count: String(threads.length), variant: "fyi" as const },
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
                    <div className="hidden shrink-0 flex-col items-end gap-1.5 md:flex">
                        <div className="flex flex-wrap items-center justify-end gap-2">
                            <div className={`flex items-center gap-2 rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-500 shadow-sm ${EMAIL_HOVER} hover:bg-slate-50 hover:border-slate-300 hover:shadow-md`}>
                                <SiGmail className="h-3.5 w-3.5 text-[#EA4335]" />
                                <span>
                                    {connected
                                        ? accountLabel ?? "Gmail · connected"
                                        : (messages.googleNotConnected ?? "Not connected")}
                                </span>
                            </div>
                            {!connected && (
                                <button
                                    type="button"
                                    disabled={mailConnect.busy || !apiOpts}
                                    onClick={() => void mailConnect.connect()}
                                    className={`email-page-btn-primary rounded-full px-4 py-2 text-xs font-semibold shadow-md disabled:opacity-60 disabled:hover:translate-y-0 disabled:hover:shadow-md ${EMAIL_HOVER} ${BTN_PRIMARY_HOVER}`}
                                >
                                    {messages.connectGoogleWorkspace}
                                </button>
                            )}
                        </div>
                        {!loading && (
                            <div className="text-[11px] text-slate-400">
                                {connected ? "Last synced just now" : "Preview"}
                            </div>
                        )}
                    </div>
                }
                accent={
                    <div className="mt-4 flex flex-wrap gap-2">
                        {chips.map((c) => (
                            <Stat key={c.label} label={c.label} count={c.count} variant={c.variant} />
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

            {!connected && mailConnect.error && (
                <p className="mb-4 rounded-xl border border-slate-200 bg-white/80 px-4 py-2 text-sm text-slate-600">
                    {mailConnect.error}
                </p>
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
                    <div className="email-page-pane rounded-2xl p-3">
                        <button
                            type="button"
                            onClick={() => openCompose()}
                            className={`email-page-btn-primary mb-3 flex w-full items-center justify-center gap-2 rounded-xl py-2.5 text-sm font-semibold shadow-md ${EMAIL_HOVER} ${BTN_PRIMARY_HOVER}`}
                        >
                            <Sparkles className="h-4 w-4" /> {messages.compose ?? "Compose with AI"}
                        </button>
                        {!connected && (
                            <button
                                type="button"
                                disabled={mailConnect.busy || !apiOpts}
                                onClick={() => void mailConnect.connect()}
                                className={`email-page-btn-outline mb-3 flex w-full items-center justify-center gap-2 rounded-xl py-2.5 text-sm font-medium disabled:opacity-60 ${EMAIL_HOVER} ${BTN_OUTLINE_HOVER}`}
                            >
                                <SiGmail className="h-4 w-4 shrink-0 text-[#EA4335]" />
                                <span className="truncate">{messages.connectGoogleWorkspace}</span>
                            </button>
                        )}
                        <NavItem icon={<Inbox className="h-4 w-4" />} label={messages.inboxFolder} count={usingPreview ? "12" : String(threads.length)} active={folder === "inbox"} onClick={() => handleFolderSelect("inbox")} />
                        <NavItem icon={<Star className="h-4 w-4" />} label="Starred" />
                        <NavItem icon={<Send className="h-4 w-4" />} label="Sent" active={folder === "sent"} onClick={() => handleFolderSelect("sent")} />
                        <NavItem icon={<Archive className="h-4 w-4" />} label="Archive" />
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
                    <div className="email-page-pane rounded-2xl">
                        <div className="email-page-pane-header flex items-center justify-between px-4 py-3">
                            <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                                <Inbox className="h-4 w-4" /> {messages.inboxFolder}
                                <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-[11px] font-bold tabular-nums text-indigo-700">
                                    {usingPreview ? "12" : threads.length}
                                </span>
                            </div>
                            <div className={`flex items-center gap-2 text-xs text-slate-500 ${EMAIL_HOVER} rounded-lg px-2 py-1 hover:bg-slate-100 hover:text-slate-700`}>
                                <Search className="h-3.5 w-3.5" />
                                <span>Filter</span>
                                <ChevronDown className="h-3.5 w-3.5" />
                            </div>
                        </div>
                        <ul className="divide-y divide-slate-100">
                            {viewThreads.map((t) => {
                                const activeId = usingPreview ? previewSelectedId : selectedId;
                                const isActive = activeId === t.id;
                                return (
                                    <li
                                        key={t.id}
                                        onClick={() => setSelectedId(t.id)}
                                        data-active={isActive ? "true" : "false"}
                                        className={`group flex gap-3 px-4 py-3 ${EMAIL_HOVER} ${THREAD_ROW_HOVER} ${isActive ? "bg-indigo-50/90" : ""}`}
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
                                                {t.tag && (
                                                    <span
                                                        className={`rounded-md px-1.5 py-0.5 text-[10px] font-medium transition-all duration-200 ${t.tagColor} group-hover:ring-1 group-hover:ring-indigo-200`}
                                                    >
                                                        {t.tag}
                                                    </span>
                                                )}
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

                {/* Reader — mockup layout via EmailReaderPane */}
                <section className="col-span-12 flex min-h-[min(720px,calc(100vh-10rem))] flex-col lg:col-span-5">
                    {usingPreview && selectedViewThread && previewDetail ? (
                        <EmailReaderPane
                            subject={selectedViewThread.subject}
                            from={previewDetail.from}
                            dateLabel={previewDetail.dateLabel}
                            initials={selectedViewThread.initials}
                            tag={selectedViewThread.tag}
                            tagColor={selectedViewThread.tagColor}
                            needsReplyToday={previewDetail.needsReplyToday}
                            overviewBullets={previewDetail.overview}
                            bodyText={previewDetail.body}
                            attachments={
                                previewDetail.attachment
                                    ? [
                                          {
                                              attachment_id: `${selectedViewThread.id}-att`,
                                              filename: previewDetail.attachment.name,
                                              mime_type: "application/pdf",
                                              size: 219136,
                                          },
                                      ]
                                    : []
                            }
                            suggestChips={previewDetail.chips}
                            onReply={() => openCompose()}
                            onForward={() => openCompose()}
                            onSuggest={() => openCompose()}
                        />
                    ) : connected && thread && readerMsg ? (
                        <EmailReaderPane
                            subject={thread.subject || "(no subject)"}
                            from={readerMsg.from}
                            dateLabel={shortTime(readerMsg.date, locale === "ja" ? "ja" : "en")}
                            initials={initialsOf(readerMsg.from)}
                            tag={selectedViewThread?.tag}
                            tagColor={selectedViewThread?.tagColor}
                            needsReplyToday={
                                triage?.threads[thread.thread_id] === "needs_reply" ||
                                thread.overview?.urgency === "urgent"
                            }
                            overviewBullets={thread.overview?.bullets}
                            bodyText={readerMsg.body_text}
                            bodyHtml={readerMsg.body_html}
                            attachments={readerMsg.attachments}
                            suggestChips={connectedSuggestChips}
                            loading={detailLoading}
                            onReply={() =>
                                openCompose(
                                    replySeed(
                                        thread.thread_id,
                                        readerMsg.from,
                                        thread.subject || "",
                                        thread.overview?.suggested_reply ?? "",
                                    ),
                                )
                            }
                            onForward={() =>
                                openCompose({
                                    mode: "forward",
                                    subject: thread.subject || "",
                                    body: readerMsg.body_text || "",
                                })
                            }
                            onArchive={() => void archiveThread(thread.thread_id)}
                            onSuggest={(chip) => {
                                const body =
                                    chip === connectedSuggestChips?.[0] &&
                                    thread.overview?.suggested_reply?.trim()
                                        ? thread.overview.suggested_reply.trim()
                                        : chip;
                                openCompose(
                                    replySeed(
                                        thread.thread_id,
                                        readerMsg.from,
                                        thread.subject || "",
                                        body,
                                    ),
                                );
                            }}
                        />
                    ) : (
                        <EmailReaderPane
                            subject=""
                            from=""
                            dateLabel=""
                            initials=""
                            empty
                            loading={detailLoading || (connected && !!selectedId && !thread && !detailError)}
                            error={detailError}
                            emptyTitle={
                                connected && threads.length === 0
                                    ? messages.mailInboxEmpty
                                    : messages.selectThread
                            }
                            emptyHint={connected && threads.length > 0 ? messages.emailSelectHint : undefined}
                            onReply={() => openCompose()}
                            onForward={() => openCompose()}
                        />
                    )}
                </section>
            </div>

            <ComposeModal open={composeOpen} onClose={closeCompose} seed={composeSeed} />
        </div>
        </div>
    );
}

const EMAIL_HOVER =
    "cursor-pointer transition-all duration-200 ease-out motion-reduce:transition-none";

const STAT_HOVER = {
    needs_reply: "hover:bg-rose-50 hover:border-rose-300 hover:shadow-md hover:-translate-y-0.5",
    waiting_on: "hover:bg-amber-50 hover:border-amber-300 hover:shadow-md hover:-translate-y-0.5",
    fyi: "hover:bg-sky-50 hover:border-sky-300 hover:shadow-md hover:-translate-y-0.5",
    archived: "hover:bg-emerald-50 hover:border-emerald-300 hover:shadow-md hover:-translate-y-0.5",
} as const;

const BTN_PRIMARY_HOVER =
    "hover:brightness-110 hover:shadow-lg hover:-translate-y-0.5 active:translate-y-0 active:scale-[0.98] active:brightness-105";

const BTN_OUTLINE_HOVER =
    "hover:bg-indigo-50 hover:border-indigo-400 hover:text-indigo-800 hover:shadow-md hover:-translate-y-0.5 active:translate-y-0";

const THREAD_ROW_HOVER = "hover:bg-indigo-50/70 active:bg-indigo-100/80";

function Stat({
    label,
    count,
    variant,
}: {
    label: string;
    count: string;
    variant: "needs_reply" | "waiting_on" | "fyi" | "archived";
}) {
    const styles = {
        needs_reply: { border: "border-rose-200/90", count: "text-rose-600" },
        waiting_on: { border: "border-amber-200/90", count: "text-amber-600" },
        fyi: { border: "border-sky-200/90", count: "text-sky-600" },
        archived: { border: "border-emerald-200/90", count: "text-emerald-600" },
    }[variant];

    return (
        <div
            className={`flex items-center gap-2 rounded-full border bg-white px-3.5 py-1.5 text-xs shadow-sm ${EMAIL_HOVER} ${styles.border} ${STAT_HOVER[variant]}`}
        >
            <span className={`text-sm font-bold tabular-nums leading-none ${styles.count}`}>{count}</span>
            <span className="font-medium text-slate-600">{label}</span>
        </div>
    );
}

function NavItem({ icon, label, count, active, onClick }: { icon: ReactNode; label: string; count?: string; active?: boolean; onClick?: () => void }) {
    return (
        <button
            type="button"
            onClick={onClick}
            className={`flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-sm ${EMAIL_HOVER} ${
                active
                    ? "bg-indigo-50 font-medium text-indigo-700 hover:bg-indigo-100 hover:text-indigo-800"
                    : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
            }`}
        >
            <span className="flex items-center gap-2">{icon}{label}</span>
            {count && <span className="text-[11px] text-slate-400">{count}</span>}
        </button>
    );
}
