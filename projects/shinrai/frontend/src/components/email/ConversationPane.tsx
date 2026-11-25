"use client";

/**
 * ConversationPane.tsx — the tabbed conversation intelligence pane (A6).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Ported from the founder's `email.tsx` design, wired to REAL data. Each tab maps
 * onto a backend surface that already exists — nothing here is a placeholder:
 *   Summary  ← conversation summary (citation-verified) + the lead Action
 *   Timeline ← the summary's deterministic timeline (read off message rows)
 *   People   ← thread context participants + measured relationship history
 *   Tasks    ← Actions scoped to this thread from the shared Action store
 *   Files    ← real attachments + connector items matched to this thread
 *   Evidence ← the verbatim spans behind every claim above
 *
 * WHERE THIS DEPARTS FROM THE MOCK, AND WHY
 * The mock's `Impact: Blocks pipeline deployment` tile is not rendered. Nothing
 * in the pipeline measures impact, so that tile could only ever be generated
 * prose — the most plausible-looking lie available on a trust-first page. The
 * fact grid shows only tiles with a grounded value and omits the rest.
 *
 * Likewise every count here is real or absent: a relationship with no measurable
 * latency shows "—", never a flattering "4.2h".
 */
import { useCallback, useEffect, useState } from "react";
import {
    AlertTriangle,
    Archive,
    ArrowRight,
    Check,
    CheckCircle2,
    ChevronDown,
    CircleSlash,
    Clock,
    MoreHorizontal,
    Paperclip,
    Reply,
    ShieldCheck,
    Sparkles,
    Users,
    X,
} from "lucide-react";
import { SiGithub, SiGooglecalendar } from "react-icons/si";
import {
    fetchConversationSummary,
    fetchReplyDraft,
    fetchThreadContext,
    listActions,
    requestReplyDraft,
    setActionStatus,
    type Action,
    type ActionStatus,
    type ApiOptions,
    type ConversationSummary,
    type InboxAttachment,
    type ReplyDraft,
    type ThreadContext,
} from "@/lib/coreClient";
import { Card, CardHead, ContextRow, Fact, type Loc, tr } from "@/components/email/primitives";
import { formatLocalDateTime } from "@/lib/emailFormat";
import { AddToProject } from "@/components/projects/AddToProject";
import { EmailHtmlFrame } from "@/components/email/EmailHtmlFrame";
import { buildEmailSrcDoc } from "@/components/email/emailUtils";

const TABS = ["summary", "timeline", "people", "tasks", "files", "evidence"] as const;
type Tab = (typeof TABS)[number];

const TAB_LABEL: Record<Tab, { en: string; ja: string }> = {
    summary: { en: "Summary", ja: "要約" },
    timeline: { en: "Timeline", ja: "経緯" },
    people: { en: "People", ja: "参加者" },
    tasks: { en: "Tasks", ja: "タスク" },
    files: { en: "Files", ja: "ファイル" },
    evidence: { en: "Evidence", ja: "根拠" },
};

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

export interface ConversationSubject {
    threadId: string;
    subject: string;
    from: string;
    email: string;
    initials: string;
    dateLabel: string;
    /** Deterministic bucket reason — the "why this is in your queue" text. */
    reason?: string;
    attachments?: InboxAttachment[];
    /** The message itself. Intelligence never replaces reading the mail. */
    bodyText?: string;
    bodyHtml?: string;
}

function Action_({
    icon,
    label,
    primary,
    onClick,
}: {
    icon: React.ReactNode;
    label: string;
    primary?: boolean;
    onClick?: () => void;
}) {
    return (
        <button
            type="button"
            onClick={onClick}
            className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs ${
                primary
                    ? "bg-indigo-600 text-white hover:bg-indigo-700"
                    : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
        >
            {icon} {label}
        </button>
    );
}

export function ConversationPane({
    opts,
    locale,
    subject,
    onClose,
    onReply,
    onDraftReply,
    onForward,
    onArchive,
}: {
    opts: ApiOptions | null;
    locale: Loc;
    subject: ConversationSubject;
    onClose: () => void;
    onReply: () => void;
    /** Open the compose form with an AI draft grounded in the thread and the knowledge base. */
    onDraftReply?: (draft: ReplyDraft) => void;
    onForward: () => void;
    onArchive: () => void;
}) {
    const [tab, setTab] = useState<Tab>("summary");
    const [summary, setSummary] = useState<ConversationSummary | null>(null);
    const [ctx, setCtx] = useState<ThreadContext | null>(null);
    const [actions, setActions] = useState<Action[]>([]);
    const [loading, setLoading] = useState(false);
    const [asked, setAsked] = useState(false);
    // The reply draft: one the background drafter already prepared for this thread's newest message, or one written
    // on request. Either way it opens in the compose form for the human to edit — nothing is sent from here.
    const [storedDraft, setStoredDraft] = useState<ReplyDraft | null>(null);
    const [drafting, setDrafting] = useState(false);
    const [draftFailed, setDraftFailed] = useState(false);
    const canDraft = onDraftReply !== undefined;

    const threadId = subject.threadId;

    // Context + Actions are pure store reads — free, so they load with the thread.
    // The SUMMARY costs a model call and is therefore requested explicitly.
    useEffect(() => {
        setSummary(null);
        setAsked(false);
        setTab("summary");
        setStoredDraft(null);
        setDraftFailed(false);
        setDrafting(false);
        if (!opts || !threadId) return;
        let cancelled = false;
        void fetchThreadContext(opts, threadId).then((c) => !cancelled && setCtx(c));
        if (canDraft) void fetchReplyDraft(opts, threadId).then((d) => !cancelled && setStoredDraft(d));
        void listActions(opts, { status: ["suggested", "accepted", "scheduled"], limit: 100 }).then(
            (all) => !cancelled && setActions(all.filter((a) => a.source_reference.id === threadId)),
        );
        return () => {
            cancelled = true;
        };
    }, [opts, threadId, canDraft]);

    const loadSummary = useCallback(async () => {
        if (!opts || !threadId) return;
        setLoading(true);
        setAsked(true);
        setSummary(await fetchConversationSummary(opts, threadId));
        setLoading(false);
    }, [opts, threadId]);

    const draftReply = useCallback(async () => {
        if (!opts || !threadId || !onDraftReply || drafting) return;
        if (storedDraft) {
            onDraftReply(storedDraft);
            return;
        }
        setDrafting(true);
        setDraftFailed(false);
        const draft = await requestReplyDraft(opts, threadId);
        setDrafting(false);
        if (!draft) {
            setDraftFailed(true);
            return;
        }
        setStoredDraft(draft);
        onDraftReply(draft);
    }, [opts, threadId, onDraftReply, drafting, storedDraft]);

    const decide = useCallback(
        async (id: string, status: ActionStatus) => {
            if (!opts) return;
            const updated = await setActionStatus(opts, id, status);
            if (updated) setActions((prev) => prev.filter((a) => a.id !== updated.id));
        },
        [opts],
    );

    const lead = actions[0];
    const t = (en: string, ja: string) => tr(locale, en, ja);

    return (
        <Card>
            {/* toolbar */}
            <div className="flex items-center gap-1 border-b border-slate-100 px-3 py-2">
                <button
                    type="button"
                    onClick={onClose}
                    aria-label={t("Close thread", "スレッドを閉じる")}
                    className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
                >
                    <X className="h-4 w-4" />
                </button>
                <button
                    type="button"
                    onClick={onArchive}
                    aria-label={t("Archive", "アーカイブ")}
                    className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
                >
                    <Archive className="h-4 w-4" />
                </button>
                <div className="ml-auto flex items-center gap-2">
                    <AddToProject kind="email_thread" id={subject.threadId} title={subject.subject} />
                    <button
                        type="button"
                        onClick={onReply}
                        className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-sm text-white hover:bg-indigo-700"
                    >
                        <Reply className="h-3.5 w-3.5" /> {t("Reply", "返信")}
                    </button>
                    <button
                        type="button"
                        onClick={onForward}
                        className="flex items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1.5 text-sm text-slate-600 hover:bg-slate-50"
                    >
                        {t("More", "その他")} <ChevronDown className="h-3.5 w-3.5" />
                    </button>
                </div>
            </div>

            {/* header */}
            <div className="px-5 pt-4">
                <h2 className="font-serif text-xl leading-snug text-slate-900">{subject.subject}</h2>
                <div className="mt-3 flex items-center gap-2 text-xs text-slate-500">
                    <div className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-indigo-100 text-[11px] font-semibold text-indigo-900">
                        {subject.initials}
                    </div>
                    <div className="min-w-0">
                        <div className="truncate text-slate-700">
                            {subject.from}{" "}
                            {subject.email && <span className="text-slate-400">&lt;{subject.email}&gt;</span>}
                        </div>
                        <div className="text-[11px]">
                            {t("to me", "宛先: 自分")} · {subject.dateLabel}
                        </div>
                    </div>
                </div>
            </div>

            {/* tabs */}
            <div className="mt-3 flex gap-4 overflow-x-auto border-b border-slate-100 px-5">
                {TABS.map((id) => {
                    const count =
                        id === "tasks"
                            ? actions.length
                            : id === "people"
                              ? ctx?.people.length ?? 0
                              : id === "files"
                                ? (subject.attachments?.length ?? 0) + (ctx?.related_items.length ?? 0)
                                : 0;
                    return (
                        <button
                            key={id}
                            type="button"
                            onClick={() => setTab(id)}
                            className={`-mb-px whitespace-nowrap border-b-2 pb-2 pt-1 text-xs ${
                                tab === id
                                    ? "border-indigo-600 font-semibold text-indigo-700"
                                    : "border-transparent text-slate-500 hover:text-slate-700"
                            }`}
                        >
                            {TAB_LABEL[id][locale]}
                            {count > 0 && <span className="ml-1 text-[10px] text-slate-400">{count}</span>}
                        </button>
                    );
                })}
            </div>

            {/* ── Summary ─────────────────────────────────────────────────── */}
            {tab === "summary" && (
                <>
                    <div className="bg-gradient-to-br from-indigo-50/60 via-white to-rose-50/40 px-5 py-4">
                        <div className="mb-2 flex items-center gap-2">
                            <span className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-indigo-600">
                                <Sparkles className="h-3.5 w-3.5" /> {t("AI summary", "AI 要約")}
                            </span>
                            {lead && (
                                <span className="ml-auto flex items-center gap-1.5 rounded-full border border-emerald-200 bg-white px-2 py-0.5 text-[10px] text-emerald-700">
                                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                                    {t("Confidence", "確度")} {Math.round(lead.confidence * 100)}%
                                </span>
                            )}
                        </div>

                        {summary?.summary ? (
                            <p className="text-sm leading-relaxed text-slate-700">{summary.summary}</p>
                        ) : lead ? (
                            // Before the model summary is requested, state the
                            // DETERMINISTIC reason. Always true, always instant.
                            <p className="text-sm leading-relaxed text-slate-700">{lead.reasoning}</p>
                        ) : (
                            <p className="text-sm text-slate-400">
                                {t("No action detected in this thread.", "このスレッドに作業は検出されませんでした。")}
                            </p>
                        )}

                        {!asked && (
                            <button
                                type="button"
                                onClick={() => void loadSummary()}
                                className="mt-2 inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-600 hover:text-indigo-800"
                            >
                                {t("Summarize full conversation", "会話全体を要約")}
                                <ArrowRight className="h-3 w-3" />
                            </button>
                        )}
                        {loading && (
                            <div className="mt-2 text-[11px] text-slate-400">{t("Reading…", "読み込み中…")}</div>
                        )}

                        {/* Fact grid — grounded tiles only. No "Impact" tile: nothing
                            measures impact, so it could only be invented. */}
                        {lead && (
                            <div className="mt-4 grid grid-cols-2 gap-y-3 text-xs">
                                {lead.deadline && (
                                    <Fact
                                        label={t("Deadline", "期限")}
                                        value={new Date(lead.deadline).toISOString().slice(0, 10)}
                                        tone="text-rose-600"
                                    />
                                )}
                                <Fact
                                    label={t("Request type", "依頼種別")}
                                    value={(VERB[lead.action_type] ?? { en: lead.action_type, ja: lead.action_type })[locale]}
                                />
                                <Fact label={t("Priority", "優先度")} value={lead.priority} />
                                <Fact
                                    label={t("Extracted by", "抽出方法")}
                                    value={
                                        lead.suggested_by === "deterministic"
                                            ? t("Rule", "ルール")
                                            : t("Model · quote-verified", "推論・引用検証済み")
                                    }
                                />
                            </div>
                        )}

                        {summary && (
                            <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-indigo-100 pt-2 text-[10px] text-slate-400">
                                <span className="inline-flex items-center gap-1">
                                    <ShieldCheck className="h-3 w-3" />
                                    {summary.grounded_on.messages_analyzed}/{summary.grounded_on.messages_total}{" "}
                                    {t("messages", "件のメッセージ")}
                                </span>
                                {summary.grounded_on.dropped_uncited > 0 && (
                                    <span className="text-amber-600">
                                        {summary.grounded_on.dropped_uncited}{" "}
                                        {t("unverifiable claim(s) withheld", "件の未検証の主張を除外")}
                                    </span>
                                )}
                            </div>
                        )}
                    </div>

                    <div className="border-t border-slate-100 px-5 py-4">
                        <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                            {t("Suggested actions", "提案アクション")}
                        </div>
                        {storedDraft?.cached && (
                            <div className="mb-3 rounded-lg border border-indigo-100 bg-indigo-50/60 px-3 py-2">
                                <div className="flex items-center gap-1.5 text-[11px] font-semibold text-indigo-700">
                                    <Sparkles className="h-3.5 w-3.5" />
                                    {t("AI reply draft ready", "AIの返信下書きがあります")}
                                    {storedDraft.citations.length > 0 && (
                                        <span className="font-normal text-indigo-500">
                                            {"· "}
                                            {t(
                                                `grounded on ${storedDraft.citations.length} source(s)`,
                                                `${storedDraft.citations.length} 件の資料に基づく`,
                                            )}
                                        </span>
                                    )}
                                </div>
                                <p className="mt-1 line-clamp-2 whitespace-pre-line text-xs text-slate-600">{storedDraft.body}</p>
                            </div>
                        )}
                        <div className="flex flex-wrap gap-2">
                            {canDraft && (
                                <Action_
                                    primary
                                    icon={<Sparkles className="h-3.5 w-3.5" />}
                                    label={
                                        drafting
                                            ? t("Drafting…", "下書き中…")
                                            : storedDraft
                                              ? t("Review AI draft", "AIの下書きを確認")
                                              : t("Draft reply with AI", "AIで返信を下書き")
                                    }
                                    onClick={() => void draftReply()}
                                />
                            )}
                            <Action_
                                primary={!canDraft}
                                icon={<Reply className="h-3.5 w-3.5" />}
                                label={t("Reply", "返信")}
                                onClick={onReply}
                            />
                            <Action_ icon={<CheckCircle2 className="h-3.5 w-3.5" />} label={t("Add to Tasks", "タスクに追加")} onClick={() => setTab("tasks")} />
                        </div>
                        {draftFailed && (
                            <p role="alert" className="mt-2 text-[11px] text-amber-700">
                                {t(
                                    "Could not draft a reply right now — reply yourself, or try again shortly.",
                                    "現在、返信を下書きできません。ご自身で返信するか、しばらくしてから再度お試しください。",
                                )}
                            </p>
                        )}
                        <p className="mt-2 text-[11px] text-slate-400">
                            {t(
                                "AI drafts use your documents, mail and meetings, and stay drafts — nothing sends until you approve.",
                                "AIの下書きは資料・メール・会議をもとに作成され、承認するまで送信されません。",
                            )}
                        </p>
                    </div>

                    {asked && !loading && !summary && (
                        <div className="mx-5 mb-4 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2 text-[11px] text-amber-800">
                            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                            {t("Could not summarize this thread.", "この会話を要約できませんでした。")}
                        </div>
                    )}

                    {/* THE MESSAGE ITSELF. Intelligence sits above the mail, it does
                        not replace it — a summary you cannot check against the
                        original is exactly the thing this product argues against.
                        HTML goes through the SAME sandboxed frame the reader used
                        (scripts blocked, remote content gated). */}
                    <div className="border-t border-slate-100 px-5 py-4 text-sm leading-relaxed text-slate-700">
                        {subject.bodyHtml ? (
                            <EmailHtmlFrame
                                srcDoc={buildEmailSrcDoc(subject.bodyHtml, false)}
                                title={subject.subject}
                                fillViewport={false}
                            />
                        ) : (
                            <div className="whitespace-pre-wrap">{subject.bodyText}</div>
                        )}

                        {(subject.attachments ?? []).length > 0 && (
                            <div className="mt-4 space-y-2">
                                {subject.attachments!.map((a) => (
                                    <div
                                        key={a.attachment_id}
                                        className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600"
                                    >
                                        <Paperclip className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                                        <span className="truncate font-medium">{a.filename}</span>
                                        <span className="ml-auto shrink-0 text-slate-400">
                                            {Math.max(1, Math.round(a.size / 1024))} KB
                                        </span>
                                    </div>
                                ))}
                            </div>
                        )}
                    </div>
                </>
            )}

            {/* ── Timeline ────────────────────────────────────────────────── */}
            {tab === "timeline" && (
                <div className="px-5 py-4">
                    {!summary ? (
                        <button
                            type="button"
                            onClick={() => void loadSummary()}
                            className="text-[11px] font-semibold text-indigo-600 hover:text-indigo-800"
                        >
                            {loading ? t("Reading…", "読み込み中…") : t("Load conversation timeline", "会話の経緯を読み込む")}
                        </button>
                    ) : (
                        <ol className="space-y-4">
                            {summary.timeline.map((m) => (
                                <li key={m.n} className="relative pl-5">
                                    <span className="absolute left-0 top-1.5 h-2 w-2 rounded-full bg-indigo-400" />
                                    <span className="absolute left-[3px] top-4 h-full w-px bg-slate-100" />
                                    <div className="text-[11px] text-slate-400">
                                        [{m.n}] {formatLocalDateTime(m.sent_at, locale)}
                                    </div>
                                    <div className="text-sm text-slate-800">
                                        {m.is_me ? t("You", "あなた") : m.from}
                                    </div>
                                    <div className="text-sm text-slate-600">{m.preview}</div>
                                </li>
                            ))}
                        </ol>
                    )}
                </div>
            )}

            {/* ── People ──────────────────────────────────────────────────── */}
            {tab === "people" && (
                <ul className="divide-y divide-slate-100">
                    {(ctx?.people ?? []).map((p) => (
                        <li key={p.address} className="flex items-center gap-3 px-5 py-3">
                            <div className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-slate-100 text-[11px] font-semibold text-slate-600">
                                {(p.name || p.address).slice(0, 2).toUpperCase()}
                            </div>
                            <div className="min-w-0 flex-1">
                                <div className="truncate text-sm text-slate-800">
                                    {p.is_me ? t("You", "あなた") : p.name}
                                </div>
                                <div className="truncate text-[11px] text-slate-400">
                                    {p.address}
                                    {p.messages > 0 &&
                                        ` · ${p.messages} ${t("in thread", "件（本スレッド）")}`}
                                    {ctx?.relationship?.counterpart === p.address && (
                                        <>
                                            {" · "}
                                            {ctx.relationship.emails} {t("emails", "メール")}
                                            {ctx.relationship.median_reply_hours !== null &&
                                                ` · ${ctx.relationship.median_reply_hours}h ${t("median reply", "返信中央値")}`}
                                        </>
                                    )}
                                </div>
                            </div>
                            <Users className="h-4 w-4 shrink-0 text-slate-300" />
                        </li>
                    ))}
                    {(ctx?.people.length ?? 0) === 0 && (
                        <li className="px-5 py-6 text-center text-xs text-slate-400">
                            {t("No participants resolved.", "参加者を特定できませんでした。")}
                        </li>
                    )}
                </ul>
            )}

            {/* ── Tasks ───────────────────────────────────────────────────── */}
            {tab === "tasks" && (
                <div className="px-5 py-4">
                    <div className="mb-2 flex items-center justify-between text-[11px] text-slate-400">
                        <span className="font-semibold uppercase tracking-wider text-indigo-600">
                            {t("Your tasks from this email", "このメールからのタスク")}
                        </span>
                        <span>
                            {actions.length} {t("suggested", "件の提案")}
                        </span>
                    </div>
                    {actions.length === 0 ? (
                        <p className="py-4 text-center text-xs text-slate-400">
                            {t("No work extracted from this thread.", "このスレッドからの作業はありません。")}
                        </p>
                    ) : (
                        <ul className="space-y-2">
                            {actions.map((a) => (
                                <li
                                    key={a.id}
                                    className="flex items-start gap-3 rounded-xl border border-slate-200 px-3 py-2.5"
                                >
                                    <div className="min-w-0 flex-1">
                                        <div className="flex flex-wrap items-center gap-1.5">
                                            <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-700">
                                                {(VERB[a.action_type] ?? { en: a.action_type, ja: a.action_type })[locale]}
                                            </span>
                                            <span className="text-[10px] text-slate-400">{a.priority}</span>
                                        </div>
                                        <div className="mt-0.5 text-sm text-slate-800">{a.title}</div>
                                        {a.deadline && (
                                            <div className="text-[11px] text-rose-600">
                                                {t("Due", "期限")} {a.deadline.slice(0, 10)}
                                            </div>
                                        )}
                                        <div className="truncate text-[11px] text-slate-400">{a.reasoning}</div>
                                    </div>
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
                    <p className="mt-2 text-[11px] text-slate-400">
                        {t(
                            "Suggested → Accepted → Completed. Your decisions survive the next sync.",
                            "提案 → 承認 → 完了。判断は次回同期後も保持されます。",
                        )}
                    </p>
                </div>
            )}

            {/* ── Files ───────────────────────────────────────────────────── */}
            {tab === "files" && (
                <div className="space-y-2 px-5 py-4">
                    {(subject.attachments ?? []).map((f) => (
                        <ContextRow
                            key={f.attachment_id}
                            icon={<Paperclip className="h-4 w-4 text-slate-500" />}
                            title={f.filename}
                            meta={`${t("Attached", "添付")} · ${Math.max(1, Math.round(f.size / 1024))} KB`}
                        />
                    ))}
                    {(ctx?.related_items ?? []).map((it) => (
                        <ContextRow
                            key={`${it.connector}-${it.id}`}
                            icon={<SiGithub className="h-4 w-4 text-slate-800" />}
                            title={it.title}
                            meta={`${it.connector} · ${it.kind} · ${t("shared topic", "共通トピック")}: ${it.matched_on[0]}`}
                            {...(it.url ? { href: it.url } : {})}
                        />
                    ))}
                    {(subject.attachments?.length ?? 0) === 0 && (ctx?.related_items.length ?? 0) === 0 && (
                        <p className="py-4 text-center text-xs text-slate-400">
                            {t("No attachments or related files.", "添付ファイル・関連ファイルはありません。")}
                        </p>
                    )}
                </div>
            )}

            {/* ── Evidence ────────────────────────────────────────────────── */}
            {tab === "evidence" && (
                <div className="space-y-3 px-5 py-4">
                    {actions.flatMap((a) =>
                        a.evidence
                            .filter((e) => e.quote)
                            .map((e, i) => (
                                <div key={`${a.id}-${i}`} className="rounded-xl border border-slate-200 p-3">
                                    <div className="flex items-center gap-1.5 text-xs font-medium text-slate-800">
                                        <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" /> {a.title}
                                    </div>
                                    <p className="mt-1.5 border-l-2 border-indigo-200 pl-2 text-xs italic text-slate-600">
                                        “{e.quote}”
                                    </p>
                                    <div className="mt-1.5 text-[11px] text-slate-400">
                                        {e.kind} · {e.ref} · {t("verified against source", "出典と照合済み")}
                                    </div>
                                </div>
                            )),
                    )}
                    {summary?.decisions.map((d, i) => (
                        <div key={`d-${i}`} className="rounded-xl border border-slate-200 p-3">
                            <div className="flex items-center gap-1.5 text-xs font-medium text-slate-800">
                                <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" /> {d.text}
                            </div>
                            <div className="mt-1.5 text-[11px] text-slate-400">
                                {t("Message", "メッセージ")} [{d.evidence_n.join("][")}]
                            </div>
                        </div>
                    ))}
                    {actions.every((a) => a.evidence.every((e) => !e.quote)) &&
                        !summary?.decisions.length && (
                            <p className="py-4 text-center text-xs text-slate-400">
                                {t("No evidence collected yet.", "根拠はまだありません。")}
                            </p>
                        )}
                    <p className="text-[11px] text-slate-400">
                        {t(
                            "Claims without a verbatim, verifiable span are discarded before display.",
                            "逐語で検証できない主張は表示前に破棄されます。",
                        )}
                    </p>
                </div>
            )}
        </Card>
    );
}

/* ══ Context column below the conversation ═══════════════════════════════ */

export function ThreadContextCards({
    opts,
    locale,
    subject,
}: {
    opts: ApiOptions | null;
    locale: Loc;
    subject: ConversationSubject;
}) {
    const [ctx, setCtx] = useState<ThreadContext | null>(null);
    const t = (en: string, ja: string) => tr(locale, en, ja);

    useEffect(() => {
        setCtx(null);
        if (!opts || !subject.threadId) return;
        let cancelled = false;
        void fetchThreadContext(opts, subject.threadId).then((c) => !cancelled && setCtx(c));
        return () => {
            cancelled = true;
        };
    }, [opts, subject.threadId]);

    const first = subject.from.split(" ")[0] ?? subject.from;

    return (
        <div className="space-y-5">
            <Card>
                <CardHead title={t("Context", "コンテキスト")} note={first} />
                <div className="space-y-4 px-4 py-4">
                    {(ctx?.related_events.length ?? 0) > 0 && (
                        <div>
                            <div className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                                {t("Related events", "関連する予定")}
                            </div>
                            <div className="space-y-2">
                                {ctx!.related_events.map((e) => (
                                    <ContextRow
                                        key={e.event_id}
                                        icon={<SiGooglecalendar className="h-4 w-4 text-[#1a73e8]" />}
                                        title={e.title}
                                        meta={`${formatLocalDateTime(e.starts_at, locale)}${e.location ? ` · ${e.location}` : ""} · ${
                                            e.matched_by === "attendee"
                                                ? `${t("shared attendee", "共通の参加者")}: ${e.matched_on[0]}`
                                                : `${t("shared topic", "共通トピック")}: ${e.matched_on[0]}`
                                        }`}
                                    />
                                ))}
                            </div>
                        </div>
                    )}

                    {(ctx?.related_items.length ?? 0) > 0 && (
                        <div>
                            <div className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                                {t("Related work", "関連する作業")}
                            </div>
                            <div className="space-y-2">
                                {ctx!.related_items.map((it) => (
                                    <ContextRow
                                        key={`${it.connector}-${it.id}`}
                                        icon={<SiGithub className="h-4 w-4 text-slate-800" />}
                                        title={it.title}
                                        meta={`${it.connector} · ${it.kind}`}
                                        {...(it.url ? { href: it.url } : {})}
                                    />
                                ))}
                            </div>
                        </div>
                    )}

                    {(ctx?.people.length ?? 0) > 0 && (
                        <div>
                            <div className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                                {t("People in thread", "参加者")}
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5">
                                {ctx!.people.slice(0, 5).map((p) => (
                                    <span
                                        key={p.address}
                                        title={p.address}
                                        className="grid h-7 w-7 place-items-center rounded-full bg-slate-100 text-[10px] font-semibold text-slate-600"
                                    >
                                        {(p.name || p.address).slice(0, 2).toUpperCase()}
                                    </span>
                                ))}
                                {ctx!.people.length > 5 && (
                                    <span className="text-[11px] text-slate-400">+{ctx!.people.length - 5}</span>
                                )}
                            </div>
                        </div>
                    )}

                    {ctx?.relationship && (
                        <div>
                            <div className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                                {t(`History with ${ctx.relationship.name}`, `${ctx.relationship.name} との履歴`)}
                            </div>
                            <div className="grid grid-cols-3 gap-2 text-center">
                                <div className="rounded-xl bg-slate-50 py-2">
                                    <div className="text-sm font-semibold tabular-nums text-slate-800">
                                        {ctx.relationship.emails}
                                    </div>
                                    <div className="text-[10px] text-slate-400">{t("Emails", "メール")}</div>
                                </div>
                                <div className="rounded-xl bg-slate-50 py-2">
                                    <div className="text-sm font-semibold tabular-nums text-slate-800">
                                        {ctx.relationship.meetings}
                                    </div>
                                    <div className="text-[10px] text-slate-400">{t("Meetings", "会議")}</div>
                                </div>
                                <div className="rounded-xl bg-slate-50 py-2">
                                    <div className="text-sm font-semibold tabular-nums text-slate-800">
                                        {/* Measured, or an honest dash — never a flattering number. */}
                                        {ctx.relationship.median_reply_hours === null
                                            ? "—"
                                            : `${ctx.relationship.median_reply_hours}h`}
                                    </div>
                                    <div className="text-[10px] text-slate-400">{t("Avg reply", "平均返信")}</div>
                                </div>
                            </div>
                        </div>
                    )}

                    {ctx &&
                        ctx.related_events.length === 0 &&
                        ctx.related_items.length === 0 &&
                        !ctx.relationship && (
                            <p className="text-center text-xs text-slate-400">
                                {t("No related events, work or history found.", "関連情報は見つかりませんでした。")}
                            </p>
                        )}
                </div>
            </Card>

            {subject.reason && (
                <Card>
                    <CardHead title={t("Why this is in your queue", "キューに入っている理由")} />
                    <p className="px-4 py-4 text-xs leading-relaxed text-slate-600">
                        {subject.reason}
                    </p>
                </Card>
            )}
        </div>
    );
}

export { Clock, MoreHorizontal };
