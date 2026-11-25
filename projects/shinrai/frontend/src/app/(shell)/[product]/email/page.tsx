"use client";

/**
 * Email — EXACT Homepage Presets `routes/email.tsx` design (Inbox-quieted hero +
 * stat chips, 3-column: folders · inbox list · AI-summary reader), wired to the
 * real inbox (threads, thread detail, AI overview, compose, archive) with the
 * preset's sample content as a fail-soft fallback so the layout renders fully
 * before a mailbox is connected. The moat (pending email approvals) is kept.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { GoogleReconnectBanner } from "@/components/google/GoogleReconnectBanner";
import { useSearchParams, usePathname, useParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { useApp } from "@/lib/app-context";
import { oauthFailureText } from "@/lib/googleConnection";
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { ComposeModal, type ComposeSeed } from "@/components/email/ComposeModal";
import type { EmailFolderId } from "@/components/email/FolderSidebar";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { PageHeader } from "@/components/shell/PageHeader";
import { PageJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { slugToProduct } from "@/lib/product-routes";
import { useGoogleMailConnect } from "@/components/mail/MailProviderConnectCard";
import { fetchMailProviderStatus } from "@/lib/mailProviders";
import { bareAddress, headerSender, listSender } from "@/lib/emailFormat";
import {
    Inbox, Send, FileText, Trash2, Tag, Sparkles,
    Search, ChevronDown, ChevronLeft, ChevronRight,
} from "lucide-react";
import { SiGmail } from "react-icons/si";
import {
    archiveInboxThread,
    batchClassifyThreads,
    getInboxThread,
    getInboxTriage,
    listApprovals,
    fetchInboxBriefing,
    listInboxLabels,
    listInboxThreads,
    listInboxPage,
    markInboxThreadRead,
    summarizeInboxThread,
    RateLimitedError,
    type ApprovalRow,
    type GmailLabel,
    type InboxBriefing,
    type InboxThreadDetail,
    type InboxThreadSummary,
    type InboxTriage,
    type SmartBucket,
    listActions,
} from "@/lib/coreClient";
import { BucketChips, useInboxIntelligence } from "@/components/email/MissionControl";
import { ConversationPane, ThreadContextCards, type ConversationSubject } from "@/components/email/ConversationPane";
import { InsightsPane } from "@/components/email/InsightsPane";
import {
    setEmailBucket,
    setEmailRailData,
    clearEmailRailData,
    useEmailBucket,
    WORK_TO_SMART,
    labelOf,
    sortNewestFirst,
} from "@/lib/email-view";

const EMAIL_ACTIONS = new Set(["email_send_new_draft", "email_send_reply_draft"]);
/** Threads per page, like Gmail. The pager moves through the whole synced inbox, however many threads it holds. */
const INBOX_PAGE_SIZE = 50;
/** A filtered view (a bucket, an insight) needs every thread, so it reads the inbox in chunks of this size. */
const INBOX_FETCH_CHUNK = 500;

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
        // The address the mail is really from, read as Core reads it: the display name is the sender's to write, so
        // `"<ceo@…>" <mallory@…>` prefills mallory, never the first <…>, and a From that names no single mailbox
        // prefills nothing. Bare, because the To field is type="email" and "Name <a@b>" fails its validation.
        to: bareAddress(to),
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
    // The mail service could not be reached at all: say so, never fall back to sample mail as if it were the mailbox.
    const [loadFailed, setLoadFailed] = useState(false);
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
    // Gmail-style paging. Plain "All Threads" pages on the server (offset); a filtered view loads every thread and pages
    // its filtered list here, so "Needs reply" shows ALL of them across its pages, not just those on one inbox page.
    const [pageIndex, setPageIndex] = useState(0);
    const [inboxTotal, setInboxTotal] = useState(0);
    // E4 — the grounded morning briefing + the smart-bucket filter it drives.
    const [briefing, setBriefing] = useState<InboxBriefing | null>(null);
    // A6 — the active bucket lives in the SIDEBAR rail (lib/email-view), so the
    // page subscribes to it rather than owning a local filter.
    const bucket = useEmailBucket();
    // A4 — Mission Control: an insight can also scope the list, to the exact
    // threads that insight was counted from.
    const [insightFilter, setInsightFilter] = useState<string[] | null>(null);
    const serverPaged = folder === "inbox" && !activeLabel && bucket === "all" && !insightFilter;
    // -1: this view loads everything and pages locally; otherwise the offset of the page the server is asked for.
    const fetchOffset = serverPaged ? pageIndex * INBOX_PAGE_SIZE : -1;
    const [insightAnchor, setInsightAnchor] = useState<string | null>(null);
    const [openActionCount, setOpenActionCount] = useState(0);
    // "Meetings" and "Tasks" are DERIVED sets, not classifications: a thread is in
    // Meetings because triage extracted a calendar candidate from it, and in Tasks
    // because it produced an Action. Both come from data already fetched.
    const meetingThreadIds = useMemo(
        () => briefing?.lines.find((l) => l.kind === "meetings")?.thread_ids ?? [],
        [briefing],
    );
    const [actionThreadIds, setActionThreadIds] = useState<string[]>([]);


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
        setLoadFailed(false);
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
                const loadThreads = async (): Promise<{ threads: InboxThreadSummary[]; total: number }> => {
                    if (fetchOffset >= 0) {
                        return listInboxPage(apiOpts, {
                            limit: INBOX_PAGE_SIZE,
                            offset: fetchOffset,
                            folder,
                            label: activeLabel ?? undefined,
                        });
                    }
                    // Filtered view: read the whole inbox, chunk by chunk, until the server says there is no more.
                    const all: InboxThreadSummary[] = [];
                    let total = 0;
                    for (;;) {
                        const part = await listInboxPage(apiOpts, {
                            limit: INBOX_FETCH_CHUNK,
                            offset: all.length,
                            folder,
                            label: activeLabel ?? undefined,
                        });
                        total = part.total;
                        all.push(...part.threads);
                        if (part.threads.length === 0 || all.length >= total) break;
                    }
                    return { threads: all, total: all.length };
                };
                const [list, tri] = await Promise.all([
                    loadThreads(),
                    getInboxTriage(apiOpts, INBOX_PAGE_SIZE, folder).catch(() => null),
                    refreshPending(),
                ]);
                setThreads(list.threads);
                setInboxTotal(list.total);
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
            setLoadFailed(true);
            setConnected(false);
            setAccountLabel(null);
            setThreads([]);
            setTriage(null);
            setSelectedId(null);
            setThread(null);
        } finally {
            setLoading(false);
        }
    }, [apiOpts, blocked, folder, activeLabel, fetchOffset, refreshPending]);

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
            setOauthNotice(oauthFailureText(reason, locale));
        }
        if (oauth) {
            const url = new URL(window.location.href);
            url.searchParams.delete("oauth");
            url.searchParams.delete("reason");
            window.history.replaceState({}, "", `${url.pathname}${url.search}${url.hash}`);
        }
    }, [messages.googleOAuthOk, refresh, locale]);

    useEffect(() => {
        void refresh();
    }, [refresh]);

    // When live mail is connected, select the first thread (or URL ?thread=) — never keep preview reader.
    useEffect(() => {
        if (!connected || threads.length === 0) return;
        const urlThread = params.get("thread");
        if (urlThread && threads.some((t) => t.thread_id === urlThread)) {
            setSelectedId(urlThread);
            // A link to one thread (an email citation, "Open email thread") shows it in a list that contains it,
            // not under a bucket it is not in.
            setEmailBucket("all");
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

    // E3 — fire batch-classify after threads load to enrich triage data (fire-and-forget).
    useEffect(() => {
        if (!apiOpts || !connected || threads.length === 0) return;
        // Only classify threads that don't already have triage data
        const uncached = threads.filter((t) => !t.triage).map((t) => t.thread_id);
        if (uncached.length === 0) return;
        let cancelled = false;
        void batchClassifyThreads(apiOpts, uncached).then((results) => {
            if (cancelled || results.length === 0) return;
            const map = new Map(results.map((r) => [r.thread_id, r]));
            setThreads((prev) =>
                prev.map((t) => {
                    const r = map.get(t.thread_id);
                    if (!r || t.triage) return t;
                    return {
                        ...t,
                        triage: {
                            urgency: r.urgency,
                            suggested_actions: r.suggested_actions,
                        },
                    };
                }),
            );
        });
        return () => { cancelled = true; };
    }, [apiOpts, connected, threads.length]); // eslint-disable-line react-hooks/exhaustive-deps

    // E4 — the briefing is DETERMINISTIC on the BE (no model call, no Gmail
    // quota), so it is cheap to refetch whenever the thread set changes.
    useEffect(() => {
        if (!apiOpts || blocked || !connected) {
            setBriefing(null);
            return;
        }
        let cancelled = false;
        void fetchInboxBriefing(apiOpts).then((b) => {
            if (!cancelled) setBriefing(b);
        });
        return () => { cancelled = true; };
    }, [apiOpts, blocked, connected, threads.length]); // eslint-disable-line react-hooks/exhaustive-deps

    // A4 — deterministic health + insights (no model, no Gmail quota).
    const { health, insights } = useInboxIntelligence(apiOpts, threads.length);

    // Open-work count for the queue rail — a pure store read.
    useEffect(() => {
        if (!apiOpts || blocked || !connected) { setOpenActionCount(0); return; }
        let cancelled = false;
        void listActions(apiOpts, { status: ["suggested", "accepted", "scheduled"], limit: 200 })
            .then((rows) => {
                if (cancelled) return;
                setOpenActionCount(rows.length);
                setActionThreadIds([...new Set(rows.map((r) => r.source_reference.id))]);
            });
        return () => { cancelled = true; };
    }, [apiOpts, blocked, connected, threads.length]);

    // A6 — publish the rail's counts. The sidebar renders them WITHOUT issuing
    // its own fetch (labels in particular cost real Gmail quota).
    useEffect(() => {
        if (!connected) {
            clearEmailRailData();
            return;
        }
        const c = briefing?.counts;
        setEmailRailData({
            counts: {
                "needs-reply": c?.needs_reply ?? 0,
                urgent: c?.urgent ?? 0,
                "waiting-on": c?.waiting_on ?? 0,
                approvals: c?.approvals ?? 0,
                finance: c?.finance ?? 0,
                security: c?.security ?? 0,
                "team-updates": c?.team_updates ?? 0,
                newsletters: c?.newsletters ?? 0,
                fyi: c?.fyi ?? 0,
                meetings: meetingThreadIds.length,
                tasks: actionThreadIds.length,
            },
            unread: briefing?.unread ?? threads.filter((t) => t.unread).length,
            total: serverPaged ? inboxTotal : (briefing?.scanned ?? threads.length),
            labels: labels.map((l) => ({ id: l.id, name: l.name })),
        });
    }, [connected, briefing, threads, labels, meetingThreadIds, actionThreadIds, serverPaged, inboxTotal]);

    // Clear the rail when the Email page unmounts so a stale badge never
    // outlives the page that produced it.
    useEffect(() => () => clearEmailRailData(), []);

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
            setInboxTotal((n) => Math.max(0, n - 1));
            setSelectedId(null);
        },
        [apiOpts],
    );
    // Another folder, bucket or insight is another list: back to its first page.
    useEffect(() => {
        setPageIndex(0);
    }, [folder, activeLabel, bucket, insightFilter]);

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
    // Sample mail only for a mailbox that is KNOWN not to be connected: not while the first answer is still on its way (that flashed
    // demo data for as long as the server took), and not when the service could not be reached.
    // Off for good: invented mail (names, subjects, counts) is never shown. A mailbox that is not connected shows its connect prompt and an empty list.
    const usingPreview = false as boolean;


    // Greeting resolves after mount: the server has no clock for the user's
    // timezone, and a mismatched greeting is a hydration error.
    const [greeting, setGreeting] = useState("");
    useEffect(() => {
        const h = new Date().getHours();
        setGreeting(h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening");
    }, []);
    // Name comes from the CONNECTED MAILBOX we already fetched — no JWT parsing,
    // and it is empty rather than guessed when no mailbox is linked.
    const displayName = useMemo(() => {
        const mailbox = briefing?.grounded_on.mailbox ?? "";
        const local = mailbox.split("@")[0] ?? "";
        const word = local.split(/[.-_+]/)[0] ?? "";
        return word ? word.charAt(0).toUpperCase() + word.slice(1) : "";
    }, [briefing]);
    const greetingTitle =
        locale === "ja"
            ? displayName ? `${displayName} さん、おかえりなさい。` : "おかえりなさい。"
            : greeting
              ? displayName ? `${greeting}, ${displayName}.` : `${greeting}.`
              : "Welcome back.";

    /** Subtitle composed from COUNTED facts only — no estimates, no invented
     *  "~12 min to clear" figures. Silence when there is nothing to report. */
    const headerSubtitle = useMemo(() => {
        const needs = briefing?.counts.needs_reply ?? 0;
        const due = openActionCount;
        if (!connected) {
            return locale === "ja"
                ? "メールボックスを接続すると、実際の作業キューが表示されます。"
                : "Connect a mailbox to see your real work queue.";
        }
        if (needs === 0 && due === 0) {
            return locale === "ja"
                ? "対応が必要な作業はありません。その他は仕分け済みです。"
                : "Nothing needs you right now. Everything else is triaged and quiet.";
        }
        return locale === "ja"
            ? `要返信 ${needs} 件・未処理の作業 ${due} 件。その他は仕分け済みです。`
            : `${needs} awaiting your reply, ${due} open action${due === 1 ? "" : "s"}. Everything else is triaged and quiet.`;
    }, [connected, briefing, openActionCount, locale]);

    const bucketTitle = useMemo(() => {
        const label = labelOf(bucket);
        if (label) return labels.find((l) => l.id === label)?.name ?? label;
        const titles: Record<string, { en: string; ja: string }> = {
            "needs-reply": { en: "Needs Reply", ja: "要返信" },
            urgent: { en: "Urgent", ja: "緊急" },
            "waiting-on": { en: "Waiting On", ja: "返信待ち" },
            approvals: { en: "Approvals", ja: "承認" },
            finance: { en: "Finance", ja: "金融・お支払い" },
            security: { en: "Security", ja: "セキュリティ" },
            meetings: { en: "Meetings", ja: "会議" },
            tasks: { en: "Tasks", ja: "タスク" },
            "team-updates": { en: "Team Updates", ja: "チーム更新" },
            newsletters: { en: "Newsletters", ja: "ニュースレター" },
            fyi: { en: "FYI", ja: "参考" },
            unread: { en: "All Unread", ja: "未読すべて" },
            all: { en: "All Threads", ja: "すべて" },
            sent: { en: "Sent", ja: "送信済み" },
            drafts: { en: "Drafts", ja: "下書き" },
            archive: { en: "Archive", ja: "アーカイブ" },
        };
        const e = titles[bucket];
        return e ? (locale === "ja" ? e.ja : e.en) : "Inbox";
    }, [bucket, labels, locale]);

    // Newest first, always: every view (All Threads, Needs reply, Urgent, a label, an insight) is in date-time order. Urgency is shown
    // on each row as a chip; it no longer reorders the list.
    // E4 — the smart-bucket chip filters BEFORE sorting. Buckets are multi-label,
    // so "Urgent" shows every urgent thread, not only those whose primary is urgent.
    const sortedThreads = useMemo(() => {
        if (usingPreview) return threads;
        let filtered = threads;
        const smart = WORK_TO_SMART[bucket];
        if (smart) {
            filtered = filtered.filter((t) => t.smart?.buckets?.includes(smart as SmartBucket));
        } else if (bucket === "meetings") {
            // Not a thread classification — these are threads with an extracted
            // calendar candidate, which the briefing already counted.
            const ids = new Set(meetingThreadIds);
            filtered = filtered.filter((t) => ids.has(t.thread_id));
        } else if (bucket === "tasks") {
            const ids = new Set(actionThreadIds);
            filtered = filtered.filter((t) => ids.has(t.thread_id));
        } else if (bucket === "unread") {
            filtered = filtered.filter((t) => t.unread);
        } else {
            const label = labelOf(bucket);
            if (label) filtered = filtered.filter((t) => (t.label_ids ?? []).includes(label));
        }
        // An insight scopes to the exact threads it was counted from — the claim
        // and its evidence are the same object.
        if (insightFilter) {
            const set = new Set(insightFilter);
            filtered = filtered.filter((t) => set.has(t.thread_id));
        }
        return sortNewestFirst(filtered);
    }, [threads, usingPreview, bucket, insightFilter, meetingThreadIds, actionThreadIds]);

    // The reader follows the list being shown: a thread the list does not contain is replaced by the list's first
    // (Needs Reply listed one thread while the reader showed another). No selection stays none — closing the
    // reader, or picking an insight, deliberately shows the inbox panel instead.
    useEffect(() => {
        if (usingPreview || !connected || sortedThreads.length === 0) return;
        setSelectedId((cur) =>
            cur !== null && !sortedThreads.some((t) => t.thread_id === cur) ? (sortedThreads[0]?.thread_id ?? cur) : cur,
        );
    }, [usingPreview, connected, sortedThreads]);

    // A filtered view pages its filtered list here; the plain inbox already holds just its page.
    const pageThreads = serverPaged || usingPreview ? sortedThreads : sortedThreads.slice(pageIndex * INBOX_PAGE_SIZE, (pageIndex + 1) * INBOX_PAGE_SIZE);
    const listTotal = serverPaged ? inboxTotal : sortedThreads.length;
    const rangeFrom = listTotal === 0 ? 0 : pageIndex * INBOX_PAGE_SIZE + 1;
    const rangeTo = Math.min(listTotal, pageIndex * INBOX_PAGE_SIZE + pageThreads.length);
    const hasPrev = pageIndex > 0;
    const hasNext = (pageIndex + 1) * INBOX_PAGE_SIZE < listTotal;
    const viewThreads: ViewThread[] = usingPreview
        ? SAMPLE_THREADS
        : pageThreads.map((t) => ({
              id: t.thread_id,
              initials: initialsOf(t.from),
              // a name written to look like an address is listed beside the address the mail is really from
              from: listSender(t.from, cleanName(t.from)),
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
    const conversationSubject: ConversationSubject | null = useMemo(() => {
        if (!thread || !readerMsg) return null;
        const real = threads.find((t) => t.thread_id === thread.thread_id);
        const why = real?.smart?.reasons?.[real.smart.primary];
        // The sender's real address beside the name (the LAST <…> once quoted names are out), never one the name holds.
        const sender = headerSender(readerMsg.from, cleanName(readerMsg.from));
        return {
            threadId: thread.thread_id,
            subject: thread.subject || "(no subject)",
            from: sender.name,
            email: sender.email,
            initials: initialsOf(readerMsg.from),
            dateLabel: shortTime(readerMsg.date, locale === "ja" ? "ja" : "en"),
            ...(why ? { reason: why } : {}),
            ...(readerMsg.attachments ? { attachments: readerMsg.attachments } : {}),
            ...(readerMsg.body_text ? { bodyText: readerMsg.body_text } : {}),
            ...(readerMsg.body_html ? { bodyHtml: readerMsg.body_html } : {}),
        };
    }, [thread, readerMsg, threads, locale]);
    const previewDetail = previewSelectedId ? SAMPLE_PREVIEW[previewSelectedId] : null;
    // E3 — use AI-generated suggested_actions when available, fall back to suggested_reply chips.
    const connectedSuggestChips = useMemo(() => {
        if (!thread?.overview) return undefined;
        // Prefer suggested_actions from the overview (AI-generated action labels)
        if (thread.overview.suggested_actions && thread.overview.suggested_actions.length > 0) {
            return thread.overview.suggested_actions.slice(0, 3);
        }
        // Fall back to suggested_reply + generic chips
        if (thread.overview.suggested_reply?.trim()) {
            const reply = thread.overview.suggested_reply.trim();
            return [
                reply.slice(0, 48) + (reply.length > 48 ? "…" : ""),
                "Acknowledge",
                "Ask for more detail",
            ];
        }
        return undefined;
    }, [thread?.overview]);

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
          : loading || loadFailed
            ? [] // nothing real to count yet: no zeros, no sample numbers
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
            {connected && <GoogleReconnectBanner apiOpts={apiOpts} locale={locale} className="mb-4" />}
            <PageHeader
                eyebrow={locale === "ja" ? "メール · 今日の全体像" : "Mail · メール · Day at a glance"}
                title={usingPreview ? "Inbox, quieted." : greetingTitle}
                subtitle={headerSubtitle}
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

            {loadFailed && (
                <p role="alert" className="mb-4 flex flex-wrap items-center gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2 text-sm text-rose-800">
                    {locale === "ja" ? "メールサービスに接続できません。" : "Could not reach the mail service."}
                    <button type="button" onClick={() => void refresh()} className="rounded-full border border-rose-300 bg-white px-3 py-0.5 text-xs font-semibold text-rose-800 hover:bg-rose-100">
                        {locale === "ja" ? "再試行" : "Try again"}
                    </button>
                </p>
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
                                body: d.body,
                                body_unavailable: d.body_unavailable,
                                meta: d.meta,
                            }}
                            onResolved={() => void refreshPending()}
                        />
                    ))}
                </div>
            )}

            {/* A6 — the two-column workspace: threads on the left, everything
                SHINRAI knows on the right. The right column SWAPS: inbox-level
                intelligence when nothing is open, conversation intelligence when
                a thread is. Buckets live in the sidebar rail, not here. */}
            <div className="grid grid-cols-12 gap-5 lg:gap-6">
                {/* Thread list */}
                <section className="col-span-12 lg:col-span-7">
                    <div className="overflow-hidden rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
                        <div className="flex items-center justify-between border-b border-slate-100 bg-white/80 px-5 py-3">
                            <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                                <Inbox className="h-4 w-4" /> {bucketTitle}
                                <span className="rounded-full bg-indigo-50 px-1.5 text-[10px] text-indigo-600">
                                    {usingPreview ? viewThreads.length : listTotal}
                                </span>
                            </div>
                            <div className="flex min-w-0 items-center gap-2">
                                {!usingPreview && briefing?.grounded_on.mailbox && (
                                    <span className="hidden truncate text-[11px] text-slate-400 xl:inline">
                                        {briefing.grounded_on.mailbox}
                                    </span>
                                )}
                                {!usingPreview && listTotal > 0 && (
                                    <div className="flex shrink-0 items-center gap-1 text-[12px] text-slate-500" role="navigation" aria-label={locale === "ja" ? "ページ" : "Pages"}>
                                        <span className="tabular-nums">
                                            {locale === "ja"
                                                ? `${listTotal} 件中 ${rangeFrom}–${rangeTo} 件`
                                                : `${rangeFrom}–${rangeTo} of ${listTotal}`}
                                        </span>
                                        <button
                                            type="button"
                                            disabled={!hasPrev || loading}
                                            onClick={() => setPageIndex((i) => Math.max(0, i - 1))}
                                            aria-label={locale === "ja" ? "前のページ" : "Newer"}
                                            title={locale === "ja" ? "前のページ" : "Newer"}
                                            className="grid h-7 w-7 place-items-center rounded-full text-slate-600 transition hover:bg-slate-100 disabled:cursor-default disabled:opacity-30 disabled:hover:bg-transparent"
                                        >
                                            <ChevronLeft className="h-4 w-4" />
                                        </button>
                                        <button
                                            type="button"
                                            disabled={!hasNext || loading}
                                            onClick={() => setPageIndex((i) => i + 1)}
                                            aria-label={locale === "ja" ? "次のページ" : "Older"}
                                            title={locale === "ja" ? "次のページ" : "Older"}
                                            className="grid h-7 w-7 place-items-center rounded-full text-slate-600 transition hover:bg-slate-100 disabled:cursor-default disabled:opacity-30 disabled:hover:bg-transparent"
                                        >
                                            <ChevronRight className="h-4 w-4" />
                                        </button>
                                    </div>
                                )}
                            </div>
                        </div>
                        <ul className="max-h-[70vh] divide-y divide-slate-100 overflow-y-auto overscroll-contain lg:max-h-[calc(100vh-16rem)]">
                            {viewThreads.map((t) => {
                                const activeId = usingPreview ? previewSelectedId : selectedId;
                                const isActive = activeId === t.id;
                                const real = usingPreview
                                    ? undefined
                                    : sortedThreads.find((rt) => rt.thread_id === t.id);
                                const why = real?.smart?.reasons?.[real.smart.primary];
                                return (
                                    <li key={t.id}>
                                        <button
                                            type="button"
                                            onClick={() => setSelectedId(t.id)}
                                            className={`flex w-full gap-3 px-5 py-3.5 text-left transition hover:bg-slate-50/70 ${isActive ? "bg-indigo-50/50" : ""}`}
                                        >
                                            <div className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-indigo-100 to-rose-100 text-xs font-semibold text-indigo-900">
                                                {t.initials}
                                            </div>
                                            <div className="min-w-0 flex-1">
                                                <div className="flex items-center justify-between gap-2">
                                                    <span className={`truncate text-sm ${t.unread ? "font-semibold text-slate-900" : "font-medium text-slate-600"}`}>
                                                        {t.from}
                                                    </span>
                                                    <span className="shrink-0 text-[11px] text-slate-400">{t.time}</span>
                                                </div>
                                                <div className={`truncate text-[15px] leading-6 ${t.unread ? "font-medium text-slate-900" : "text-slate-700"}`}>
                                                    {t.subject}
                                                </div>
                                                <div className="mt-1 flex min-w-0 items-center gap-2">
                                                    {!usingPreview && (
                                                        <BucketChips
                                                            buckets={real?.smart?.buckets}
                                                            locale={locale === "ja" ? "ja" : "en"}
                                                            max={1}
                                                        />
                                                    )}
                                                    {usingPreview && t.tag && (
                                                        <span className={`rounded-md px-1.5 py-0.5 text-[10px] font-medium ${t.tagColor}`}>
                                                            {t.tag}
                                                        </span>
                                                    )}
                                                    <span className="truncate text-[13px] text-slate-500">{t.preview}</span>
                                                </div>
                                                {/* "Why here" — the deterministic classifier own
                                                    reason. Every row explains its own placement. */}
                                                {why && (
                                                    <div className="mt-1 truncate text-[11px] text-slate-400">
                                                        <span className="font-medium text-slate-500">
                                                            {locale === "ja" ? "理由: " : "Why here: "}
                                                        </span>
                                                        {why}
                                                    </div>
                                                )}
                                            </div>
                                        </button>
                                    </li>
                                );
                            })}
                            {viewThreads.length === 0 && (
                                <li className="px-5 py-10 text-center text-sm text-slate-400">
                                    {loading
                                        ? "…"
                                        : locale === "ja"
                                          ? "ここには何もありません。"
                                          : "Nothing here. Quiet is good."}
                                </li>
                            )}
                        </ul>
                    </div>
                </section>

                {/* Right column — swaps between inbox and conversation intelligence */}
                <section className="col-span-12 lg:col-span-5">
                    <div className="space-y-4">
                        {!usingPreview && connected && conversationSubject ? (
                            <>
                                <ConversationPane
                                    opts={apiOpts}
                                    locale={locale === "ja" ? "ja" : "en"}
                                    subject={conversationSubject}
                                    onClose={() => { setSelectedId(null); setThread(null); }}
                                    onReply={() =>
                                        readerMsg && thread
                                            ? openCompose(replySeed(thread.thread_id, readerMsg.from, thread.subject || "", ""))
                                            : openCompose()
                                    }
                                    onDraftReply={(draft) =>
                                        openCompose({
                                            mode: "reply",
                                            threadId: draft.thread_id,
                                            to: draft.to,
                                            subject: draft.subject,
                                            body: draft.body,
                                            draft,
                                        })
                                    }
                                    onForward={() =>
                                        thread && readerMsg
                                            ? openCompose({ mode: "forward", subject: thread.subject || "", body: readerMsg.body_text || "" })
                                            : openCompose()
                                    }
                                    onArchive={() => { if (thread) void archiveThread(thread.thread_id); }}
                                />
                                <ThreadContextCards
                                    opts={apiOpts}
                                    locale={locale === "ja" ? "ja" : "en"}
                                    subject={conversationSubject}
                                />
                            </>
                        ) : (
                            <InsightsPane
                                opts={apiOpts}
                                locale={locale === "ja" ? "ja" : "en"}
                                bucketTitle={bucketTitle}
                                health={health}
                                briefing={briefing}
                                insights={insights}
                                activeInsight={insightAnchor}
                                onInsightSelect={(ids: string[] | null, anchor: string | null) => {
                                    setInsightFilter(ids);
                                    setInsightAnchor(anchor);
                                    setSelectedId(null);
                                    setThread(null);
                                }}
                            />
                        )}
                    </div>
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
