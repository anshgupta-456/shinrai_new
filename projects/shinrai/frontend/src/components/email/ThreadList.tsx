"use client";

import { useCallback, useEffect, useMemo, useRef } from "react";
import { EmptyState } from "@/components/ui/EmptyState";
import { NavIconEmail } from "@/components/ui/NavIcons";
import { SkeletonThreadList } from "@/components/ui/Skeleton";
import { useApp } from "@/lib/app-context";
import { formatInboxDate, parseSenderName, senderInitial } from "@/lib/emailFormat";
import type { InboxThreadSummary } from "@/lib/coreClient";
import {
    isDialogOpen,
    isTypingTarget,
    scrollThreadIntoView,
    threadMatchesQuery,
    triageUrgencyLabel,
    type TriageUrgency,
} from "./emailUtils";

type InboxThreadWithTriage = InboxThreadSummary & {
    triage?: { urgency: TriageUrgency; summary?: string };
};

export interface ThreadListProps {
    threads: InboxThreadSummary[];
    selectedId: string | null;
    onSelect: (id: string | null) => void;
    loading: boolean;
    composeOpen?: boolean;
    variant?: "compact" | "gmail";
    query: string;
    onQueryChange: (q: string) => void;
}

export function ThreadList({
    threads,
    selectedId,
    onSelect,
    loading,
    composeOpen = false,
    variant = "compact",
    query,
    onQueryChange,
}: ThreadListProps) {
    const { messages, locale } = useApp();
    const searchRef = useRef<HTMLInputElement>(null);
    const listRef = useRef<HTMLUListElement>(null);

    const searchPlaceholder = locale === "ja" ? "受信トレイを検索…" : "Search inbox…";
    const searchLabel = locale === "ja" ? "受信トレイを検索" : "Search inbox";

    const filtered = useMemo(
        () => threads.filter((t) => threadMatchesQuery(t, query, locale)),
        [threads, query, locale],
    );

    const activeDescendantId = selectedId ? `email-thread-${selectedId}` : undefined;

    const moveSelection = useCallback(
        (delta: number) => {
            if (filtered.length === 0) return;
            const idx = filtered.findIndex((t) => t.thread_id === selectedId);
            const nextIdx =
                idx < 0
                    ? delta > 0
                        ? 0
                        : filtered.length - 1
                    : Math.max(0, Math.min(filtered.length - 1, idx + delta));
            const nextId = filtered[nextIdx].thread_id;
            onSelect(nextId);
            scrollThreadIntoView(nextId);
        },
        [filtered, selectedId, onSelect],
    );

    useEffect(() => {
        if (selectedId) scrollThreadIntoView(selectedId);
    }, [selectedId]);

    useEffect(() => {
        const onKeyDown = (e: KeyboardEvent) => {
            if (composeOpen || isDialogOpen()) return;
            if (isTypingTarget(document.activeElement)) return;

            if (e.key === "/" && !e.metaKey && !e.ctrlKey && !e.altKey) {
                e.preventDefault();
                searchRef.current?.focus();
                return;
            }

            if (e.key === "Escape" && selectedId) {
                e.preventDefault();
                onSelect(null);
                listRef.current?.focus();
                return;
            }

            if (e.key === "j" || e.key === "ArrowDown") {
                e.preventDefault();
                moveSelection(1);
                return;
            }

            if (e.key === "k" || e.key === "ArrowUp") {
                e.preventDefault();
                moveSelection(-1);
                return;
            }

            if (e.key === "Enter" && !selectedId && filtered.length > 0) {
                e.preventDefault();
                const id = filtered[0].thread_id;
                onSelect(id);
                scrollThreadIntoView(id);
            }
        };

        window.addEventListener("keydown", onKeyDown);
        return () => window.removeEventListener("keydown", onKeyDown);
    }, [composeOpen, selectedId, filtered, onSelect, moveSelection]);

    if (loading) return <SkeletonThreadList />;
    if (threads.length === 0) {
        return (
            <EmptyState
                icon={<NavIconEmail className="h-7 w-7" />}
                title={messages.inboxFolder}
                description={messages.connectMailProviderCta}
            />
        );
    }

    return (
        <div className="flex min-h-0 flex-1 flex-col">
            <div className="email-inbox-search-row">
                <input
                    ref={searchRef}
                    type="search"
                    className="email-inbox-search"
                    placeholder={searchPlaceholder}
                    aria-label={searchLabel}
                    value={query}
                    onChange={(e) => onQueryChange(e.target.value)}
                    onKeyDown={(e) => {
                        if (e.key === "Escape") {
                            e.preventDefault();
                            onQueryChange("");
                            (e.target as HTMLInputElement).blur();
                        }
                        if (e.key === "ArrowDown" && filtered.length > 0) {
                            e.preventDefault();
                            const id = selectedId ?? filtered[0].thread_id;
                            if (!selectedId) onSelect(id);
                            scrollThreadIntoView(id);
                            listRef.current?.focus();
                        }
                    }}
                />
                {query.trim() && (
                    <span className="email-inbox-search-count" aria-live="polite">
                        {filtered.length}/{threads.length}
                    </span>
                )}
            </div>
            {filtered.length === 0 ? (
                <p className="email-inbox-search-empty" role="status">
                    {messages.searchNoResults}
                </p>
            ) : (
                <ul
                    ref={listRef}
                    className="email-thread-listbox"
                    role="listbox"
                    aria-label={messages.inboxFolder}
                    aria-activedescendant={activeDescendantId}
                    tabIndex={0}
                >
                    {filtered.map((t) => {
                        const row = t as InboxThreadWithTriage;
                        const selected = selectedId === t.thread_id;
                        const sender = parseSenderName(t.from);
                        const subject = t.subject?.trim() || "—";
                        const preview = t.snippet?.trim();
                        const urgency: TriageUrgency =
                            row.triage?.urgency === "urgent" || row.triage?.urgency === "low"
                                ? row.triage.urgency
                                : "normal";
                        const pillClass =
                            urgency === "urgent"
                                ? "email-triage-pill--urgent"
                                : urgency === "low"
                                  ? "email-triage-pill--low"
                                  : "email-triage-pill--normal";
                        return (
                            <li key={t.thread_id} role="presentation">
                                <button
                                    id={`email-thread-${t.thread_id}`}
                                    type="button"
                                    role="option"
                                    aria-selected={selected}
                                    tabIndex={selected ? 0 : -1}
                                    onClick={() => onSelect(t.thread_id)}
                                    className={`email-thread-row ${variant === "gmail" ? "email-thread-row-gmail" : ""} ${selected ? "email-thread-row-selected" : ""} ${t.unread ? "email-thread-row-unread" : ""}`}
                                >
                                    <span className="email-thread-avatar" aria-hidden="true">
                                        {senderInitial(t.from)}
                                    </span>
                                    {variant === "gmail" ? (
                                        <>
                                            <span className="email-thread-sender truncate">{sender}</span>
                                            <span className="email-thread-gmail-main truncate">
                                                <span className="email-thread-subject">{subject}</span>
                                                {preview && (
                                                    <span className="email-thread-preview">
                                                        {" "}
                                                        — {preview}
                                                    </span>
                                                )}
                                            </span>
                                            <span className="email-thread-trailing">
                                                {row.triage?.urgency === "urgent" && (
                                                    <span className="email-triage-pill email-triage-pill--urgent">
                                                        {triageUrgencyLabel("urgent", locale)}
                                                    </span>
                                                )}
                                                <time
                                                    className="email-thread-date"
                                                    dateTime={t.date}
                                                >
                                                    {formatInboxDate(t.date, locale)}
                                                </time>
                                                {t.unread && (
                                                    <span
                                                        className="email-thread-unread-dot"
                                                        aria-label={messages.needsYou}
                                                    />
                                                )}
                                            </span>
                                        </>
                                    ) : (
                                        <div className="min-w-0 flex-1">
                                            <div className="flex items-baseline justify-between gap-2">
                                                <span className="email-thread-sender truncate">{sender}</span>
                                                <time
                                                    className="email-thread-date shrink-0"
                                                    dateTime={t.date}
                                                >
                                                    {formatInboxDate(t.date, locale)}
                                                </time>
                                            </div>
                                            <p className="email-thread-subject truncate">{subject}</p>
                                            {preview && (
                                                <p className="email-thread-preview truncate">{preview}</p>
                                            )}
                                            {row.triage && (
                                                <div className="email-thread-triage">
                                                    <span className={`email-triage-pill ${pillClass}`}>
                                                        {triageUrgencyLabel(urgency, locale)}
                                                    </span>
                                                </div>
                                            )}
                                        </div>
                                    )}
                                    {variant !== "gmail" && t.unread && (
                                        <span
                                            className="email-thread-unread-dot"
                                            aria-label={messages.needsYou}
                                        />
                                    )}
                                </button>
                            </li>
                        );
                    })}
                </ul>
            )}
        </div>
    );
}
