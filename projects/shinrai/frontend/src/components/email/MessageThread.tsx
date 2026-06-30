"use client";

import { useEffect, useState } from "react";
import { EmptyState } from "@/components/ui/EmptyState";
import { NavIconEmail } from "@/components/ui/NavIcons";
import { useApp } from "@/lib/app-context";
import { formatFileSize, parseSenderName, senderInitial } from "@/lib/emailFormat";
import type { InboxAttachment, InboxThreadDetail } from "@/lib/coreClient";
import { EmailHtmlFrame } from "./EmailHtmlFrame";
import {
    buildEmailSrcDoc,
    formatPlainBody,
    hasRemoteResources,
    isHtmlOnlyNotice,
    looksLikeHtmlBody,
    resolvedThemeDark,
} from "./emailUtils";

function MessageSkeleton() {
    return (
        <div className="flex min-h-0 flex-1 flex-col p-6" aria-hidden="true">
            <div className="mb-4 space-y-2">
                <div className="shinrai-skeleton h-6 w-3/4" />
                <div className="shinrai-skeleton h-3 w-1/3" />
            </div>
            <div className="space-y-6">
                {Array.from({ length: 2 }).map((_, i) => (
                    <div key={i} className="space-y-2">
                        <div className="shinrai-skeleton h-3 w-24" />
                        <div className="shinrai-skeleton h-16 w-full" />
                    </div>
                ))}
            </div>
        </div>
    );
}

export interface MessageThreadProps {
    thread: InboxThreadDetail | null;
    loading: boolean;
    error?: string | null;
    onRetry?: () => void;
}

/** Gmail-style accordion thread reader — latest message expanded by default. */
export function MessageThread({ thread, loading, error, onRetry }: MessageThreadProps) {
    const { messages, locale, theme } = useApp();
    const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());
    const [remoteAllowedIds, setRemoteAllowedIds] = useState<Set<string>>(new Set());

    useEffect(() => {
        if (!thread?.messages.length) {
            setExpandedIds(new Set());
            setRemoteAllowedIds(new Set());
            return;
        }
        const last = thread.messages[thread.messages.length - 1];
        setExpandedIds(new Set([last.message_id]));
        setRemoteAllowedIds(new Set());
    }, [thread?.thread_id]);

    if (loading) return <MessageSkeleton />;
    if (!thread && error) {
        return (
            <EmptyState
                className="flex-1"
                icon={<NavIconEmail className="h-7 w-7" />}
                title={error}
                description={messages.emailSelectHint}
                action={
                    onRetry ? (
                        <button type="button" className="shinrai-btn shinrai-btn-primary" onClick={onRetry}>
                            {messages.retryAnswer}
                        </button>
                    ) : undefined
                }
            />
        );
    }
    if (!thread) {
        return (
            <EmptyState
                className="flex-1"
                icon={<NavIconEmail className="h-7 w-7" />}
                title={messages.selectThread}
                description={messages.emailSelectHint}
            />
        );
    }

    const loc = locale === "ja" ? "ja-JP" : "en-US";
    const isDark = resolvedThemeDark(theme);
    const multiMessage = thread.messages.length > 1;
    const lastId = thread.messages[thread.messages.length - 1]?.message_id ?? "";

    const toggleExpanded = (messageId: string) => {
        setExpandedIds((prev) => {
            if (prev.has(messageId)) return new Set([lastId]);
            return new Set([messageId]);
        });
    };

    const selectMessage = (messageId: string) => {
        setExpandedIds(new Set([messageId]));
    };

    return (
        <div
            className={
                multiMessage
                    ? "email-gmail-messages email-gmail-messages--thread"
                    : "email-gmail-messages email-gmail-messages--solo"
            }
        >
            {thread.messages.map((m) => {
                const htmlSource =
                    m.body_html || (looksLikeHtmlBody(m.body_text || "") ? m.body_text : "");
                const hasRich = !!htmlSource;
                const showRich = hasRich;
                const noticeInPlain = isHtmlOnlyNotice(m.body_text || "");
                const noticeInHtml = hasRich && isHtmlOnlyNotice(m.body_html || "");
                const expanded = expandedIds.has(m.message_id);
                const snippet = (m.body_text || "").replace(/\s+/g, " ").trim().slice(0, 120);
                const attachments = m.attachments ?? [];
                const hasRemote = hasRich && hasRemoteResources(htmlSource);
                const remoteAllowed = remoteAllowedIds.has(m.message_id);

                return (
                    <article
                        key={m.message_id}
                        className={`email-gmail-message-item ${expanded ? "email-gmail-message-expanded" : "email-gmail-message-collapsed"}`}
                    >
                        <header
                            className="email-gmail-message-header"
                            onClick={() => multiMessage && !expanded && selectMessage(m.message_id)}
                            role={multiMessage && !expanded ? "button" : undefined}
                            tabIndex={multiMessage && !expanded ? 0 : undefined}
                            onKeyDown={(e) => {
                                if (
                                    multiMessage &&
                                    !expanded &&
                                    (e.key === "Enter" || e.key === " ")
                                ) {
                                    e.preventDefault();
                                    selectMessage(m.message_id);
                                }
                            }}
                        >
                            <div className="email-gmail-message-avatar" aria-hidden="true">
                                {senderInitial(m.from)}
                            </div>
                            <div className="email-gmail-message-meta min-w-0">
                                <div className="email-gmail-message-topline">
                                    <span className="email-gmail-message-from">
                                        {parseSenderName(m.from)}
                                    </span>
                                    <time className="email-gmail-message-date" dateTime={m.date}>
                                        {new Date(m.date).toLocaleString(loc, {
                                            dateStyle: expanded ? "medium" : "short",
                                            timeStyle: "short",
                                        })}
                                    </time>
                                </div>
                                {expanded && m.to && (
                                    <div className="email-gmail-message-to-line">to {m.to}</div>
                                )}
                                {!expanded && snippet && (
                                    <p className="email-gmail-message-snippet">{snippet}</p>
                                )}
                            </div>
                            <div className="email-gmail-message-toolbar">
                                {thread.messages.length > 1 && (
                                    <button
                                        type="button"
                                        className="email-gmail-action-btn"
                                        aria-label={expanded ? messages.collapse : messages.expand}
                                        aria-expanded={expanded}
                                        onClick={(e) => {
                                            e.stopPropagation();
                                            toggleExpanded(m.message_id);
                                        }}
                                    >
                                        <svg
                                            className={`h-4 w-4 transition-transform ${expanded ? "rotate-180" : ""}`}
                                            viewBox="0 0 24 24"
                                            fill="none"
                                            stroke="currentColor"
                                            strokeWidth="2"
                                        >
                                            <polyline points="6 9 12 15 18 9" />
                                        </svg>
                                    </button>
                                )}
                            </div>
                        </header>

                        {expanded && attachments.length > 0 && (
                            <div className="email-gmail-attachments" aria-label={messages.attachments}>
                                {attachments.map((att: InboxAttachment) => (
                                    <div
                                        key={att.attachment_id}
                                        className="email-gmail-attachment-chip"
                                        title={att.filename}
                                    >
                                        <svg
                                            className="h-4 w-4 shrink-0 text-[var(--color-muted)]"
                                            viewBox="0 0 24 24"
                                            fill="none"
                                            stroke="currentColor"
                                            strokeWidth="2"
                                            aria-hidden
                                        >
                                            <path d="M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48" />
                                        </svg>
                                        <span>{att.filename}</span>
                                        {att.size > 0 && (
                                            <span className="email-gmail-attachment-meta">
                                                {formatFileSize(att.size)}
                                            </span>
                                        )}
                                    </div>
                                ))}
                            </div>
                        )}

                        {expanded && (
                            <div
                                className={
                                    showRich
                                        ? "email-gmail-message-body email-gmail-message-body--rich"
                                        : "email-gmail-message-body"
                                }
                            >
                                {(noticeInPlain || noticeInHtml) && (
                                    <div className="email-gmail-html-notice">
                                        {messages.emailHtmlOnlyNotice}
                                    </div>
                                )}
                                {hasRemote && !remoteAllowed && (
                                    <div className="email-remote-content-bar">
                                        <svg
                                            className="email-remote-content-icon"
                                            viewBox="0 0 24 24"
                                            fill="none"
                                            stroke="currentColor"
                                            strokeWidth="2"
                                            aria-hidden
                                        >
                                            <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
                                            <path d="M7 11V7a5 5 0 0 1 10 0v4" />
                                        </svg>
                                        <span>{messages.emailRemoteBlocked}</span>
                                        <button
                                            type="button"
                                            onClick={() =>
                                                setRemoteAllowedIds(
                                                    (prev) => new Set([...prev, m.message_id]),
                                                )
                                            }
                                        >
                                            {messages.emailLoadRemote}
                                        </button>
                                    </div>
                                )}
                                {showRich ? (
                                    <div
                                        className="email-gmail-html-host"
                                        data-theme={isDark ? "dark" : "light"}
                                    >
                                        <EmailHtmlFrame
                                            title={`email-${m.message_id}`}
                                            srcDoc={buildEmailSrcDoc(
                                                htmlSource,
                                                isDark,
                                                remoteAllowed,
                                            )}
                                            fillViewport={!multiMessage || expanded}
                                        />
                                    </div>
                                ) : (
                                    <div className="email-gmail-message-body-plain">
                                        {formatPlainBody(m.body_text || m.subject)}
                                    </div>
                                )}
                            </div>
                        )}
                    </article>
                );
            })}
        </div>
    );
}
