"use client";

/**
 * Email reader — matches the Homepage Presets / mockup reader column:
 * status badges, serif subject, sender line, AI summary paragraph, suggest chips,
 * body (HTML iframe or plain text), attachments, Reply / Forward / Archive bar.
 */
import {
    Archive,
    Forward,
    MoreHorizontal,
    Paperclip,
    Reply,
    Sparkles,
} from "lucide-react";
import { EmailHtmlFrame } from "@/components/email/EmailHtmlFrame";
import { buildEmailSrcDoc } from "@/components/email/emailUtils";
import type { InboxAttachment } from "@/lib/coreClient";

export type EmailReaderPaneProps = {
    subject: string;
    from: string;
    dateLabel: string;
    initials: string;
    tag?: string;
    tagColor?: string;
    /** When true, show "Priority · needs reply today" beside the tag. */
    needsReplyToday?: boolean;
    overviewBullets?: string[];
    bodyText?: string;
    bodyHtml?: string;
    attachments?: InboxAttachment[];
    suggestChips?: string[];
    loading?: boolean;
    error?: string | null;
    empty?: boolean;
    emptyTitle?: string;
    emptyHint?: string;
    onReply: () => void;
    onForward: () => void;
    onArchive?: () => void;
    onSuggest?: (chip: string) => void;
};

const DEFAULT_CHIPS = ["Acknowledge", "Ask about overflow process", "Loop in finance"];

function parseFrom(from: string): { name: string; email: string } {
    const trimmed = from.trim();
    const angle = trimmed.match(/^(.+?)\s*<([^>]+)>$/);
    if (angle) {
        return {
            name: angle[1].replace(/^["']|["']$/g, "").trim(),
            email: angle[2].trim(),
        };
    }
    if (trimmed.includes("@")) {
        const local = trimmed.split("@")[0] ?? trimmed;
        const name = local.replace(/[._]/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
        return { name, email: trimmed };
    }
    return { name: trimmed, email: "" };
}

function formatFileSize(bytes: number): string {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** One paragraph from overview bullets — mockup shows prose, not a bullet list. */
function overviewParagraph(bullets: string[]): string {
    return bullets.map((b) => b.replace(/^[•\-]\s*/, "").trim()).filter(Boolean).join(" ");
}

export function EmailReaderPane({
    subject,
    from,
    dateLabel,
    initials,
    tag,
    tagColor = "bg-emerald-50 text-emerald-700",
    needsReplyToday = false,
    overviewBullets,
    bodyText,
    bodyHtml,
    attachments = [],
    suggestChips,
    loading = false,
    error = null,
    empty = false,
    emptyTitle,
    emptyHint,
    onReply,
    onForward,
    onArchive,
    onSuggest,
}: EmailReaderPaneProps) {
    const chips = suggestChips ?? (overviewBullets?.length ? DEFAULT_CHIPS : []);
    const { name, email } = parseFrom(from);
    const hasOverview = (overviewBullets?.length ?? 0) > 0;
    const srcDoc = bodyHtml ? buildEmailSrcDoc(bodyHtml, false) : "";

    if (error) {
        return (
            <div className="email-page-pane flex min-h-0 flex-1 flex-col rounded-2xl">
                <div className="flex flex-1 items-center justify-center p-10 text-sm text-rose-600">{error}</div>
            </div>
        );
    }

    if (empty) {
        return (
            <div className="email-page-pane flex min-h-0 flex-1 flex-col rounded-2xl">
                <div className="flex flex-1 flex-col items-center justify-center p-10 text-center text-sm text-slate-500">
                    {loading ? (
                        "…"
                    ) : (
                        <>
                            {emptyTitle && <p className="font-medium text-slate-700">{emptyTitle}</p>}
                            {emptyHint && <p className="mt-2 max-w-xs text-xs">{emptyHint}</p>}
                        </>
                    )}
                </div>
            </div>
        );
    }

    return (
        <div className="email-page-pane flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl">
            <div className="email-page-pane-header shrink-0 p-5">
                {(tag || needsReplyToday) && (
                    <div className="mb-2 flex flex-wrap items-center gap-2 text-[11px] uppercase tracking-wider">
                        {tag && (
                            <span className={`rounded-md px-1.5 py-0.5 font-semibold ${tagColor}`}>{tag}</span>
                        )}
                        {needsReplyToday && (
                            <span className="font-medium text-slate-400">Priority · needs reply today</span>
                        )}
                    </div>
                )}
                <h2 className="font-serif text-xl leading-snug text-slate-900">{subject}</h2>
                <div className="mt-3 flex items-center gap-2 text-xs text-slate-500">
                    <div className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-gradient-to-br from-indigo-100 to-rose-100 text-[11px] font-semibold text-indigo-900">
                        {initials}
                    </div>
                    <div className="min-w-0">
                        <div className="truncate text-slate-700">
                            {name}
                            {email ? (
                                <span className="text-slate-400"> &lt;{email}&gt;</span>
                            ) : null}
                        </div>
                        <div className="text-[11px] text-slate-400">to you · {dateLabel}</div>
                    </div>
                </div>
            </div>

            {hasOverview && (
                <div className="email-page-ai-band shrink-0 p-5">
                    <div className="email-page-ai-label mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider">
                        <Sparkles className="h-3.5 w-3.5" /> AI summary
                    </div>
                    <p className="text-sm leading-relaxed text-slate-800">
                        {overviewParagraph(overviewBullets!)}
                    </p>
                    {chips.length > 0 && (
                        <div className="mt-3 flex flex-wrap gap-1.5">
                            {chips.map((c) => (
                                <button
                                    key={c}
                                    type="button"
                                    onClick={() => (onSuggest ? onSuggest(c) : onReply())}
                                    className="cursor-pointer rounded-full border border-indigo-200/80 bg-white px-2.5 py-1 text-[11px] font-medium text-indigo-700 transition-all duration-200 ease-out hover:-translate-y-0.5 hover:border-indigo-400 hover:bg-indigo-50 hover:text-indigo-900 hover:shadow-sm active:translate-y-0"
                                >
                                    {c}
                                </button>
                            ))}
                        </div>
                    )}
                </div>
            )}

            <div className="email-page-body min-h-0 flex-1 overflow-y-auto p-5 text-sm leading-relaxed">
                {loading ? (
                    <span className="text-slate-400">…</span>
                ) : bodyHtml ? (
                    <EmailHtmlFrame srcDoc={srcDoc} title={subject} fillViewport={false} />
                ) : (
                    <div className="whitespace-pre-wrap">{bodyText}</div>
                )}

                {attachments.length > 0 && (
                    <div className="mt-4 space-y-2">
                        {attachments.map((a) => (
                            <div
                                key={a.attachment_id}
                                className="cursor-pointer rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600 transition-all duration-200 ease-out hover:border-slate-300 hover:bg-white hover:shadow-sm"
                            >
                                <Paperclip className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                                <span className="truncate font-medium">{a.filename}</span>
                                <span className="shrink-0 text-slate-400">· {formatFileSize(a.size)}</span>
                            </div>
                        ))}
                    </div>
                )}
            </div>

            <div className="email-page-pane-header flex shrink-0 items-center gap-2 border-t p-3">
                <button
                    type="button"
                    onClick={onReply}
                    className="email-page-btn-primary flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium shadow-sm transition-all duration-200 ease-out hover:-translate-y-0.5 hover:brightness-110 hover:shadow-lg active:translate-y-0 active:scale-[0.98]"
                >
                    <Reply className="h-3.5 w-3.5" /> Reply
                </button>
                <button
                    type="button"
                    onClick={onForward}
                    className="flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-700 transition-all duration-200 ease-out hover:border-slate-300 hover:bg-slate-100 hover:text-slate-900 hover:shadow-sm"
                >
                    <Forward className="h-3.5 w-3.5" /> Forward
                </button>
                {onArchive && (
                    <button
                        type="button"
                        onClick={onArchive}
                        className="flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-700 transition-all duration-200 ease-out hover:border-slate-300 hover:bg-slate-100 hover:text-slate-900 hover:shadow-sm"
                    >
                        <Archive className="h-3.5 w-3.5" /> Archive
                    </button>
                )}
                <button
                    type="button"
                    className="ml-auto cursor-pointer rounded-lg p-1.5 text-slate-500 transition-all duration-200 ease-out hover:bg-slate-100 hover:text-slate-800"
                    aria-label="More actions"
                >
                    <MoreHorizontal className="h-4 w-4 text-slate-500" />
                </button>
            </div>
        </div>
    );
}
