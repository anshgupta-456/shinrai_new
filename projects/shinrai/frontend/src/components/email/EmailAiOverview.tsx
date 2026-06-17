"use client";

/**
 * Inline email overview (Gmail AI Overview pattern) — fast-lane summarize API,
 * NOT the Assistant dock. Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useMemo } from "react";
import { useApp } from "@/lib/app-context";
import type { InboxThreadOverview } from "@/lib/coreClient";

function SparkleIcon({ className = "h-4 w-4" }: { className?: string }) {
    return (
        <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
            <path
                d="M12 2l1.2 4.2L17 7l-4.2 1.2L12 12l-1.2-3.8L7 7l3.8-.8L12 2z"
                fill="currentColor"
                opacity="0.9"
            />
            <path
                d="M19 11l.7 2.3L22 12l-2.3-.7L19 9l-.7 2.3L16 12l2.3.7L19 11z"
                fill="currentColor"
                opacity="0.75"
            />
        </svg>
    );
}

/** One-line triage cache → Gmail-style bullet list for display. */
function splitIntoBulletPoints(text: string): string[] {
    const t = text.trim();
    if (!t) return [];

    const bySentence = t
        .split(/(?<=[.!?。])\s+/)
        .map((s) => s.trim())
        .filter((s) => s.length > 0);

    if (bySentence.length > 1) return bySentence.slice(0, 6);

    if (t.length > 100) {
        const byClause = t
            .split(/\s+(?=(?:The |It |Use |Join |This |You |We |They |A |An |To )|(?:この|それ|利用|参加|モデル))/i)
            .map((s) => s.trim())
            .filter((s) => s.length > 12);
        if (byClause.length > 1) return byClause.slice(0, 6);
    }

    return [t];
}

function normalizeOverviewBullets(bullets: string[]): string[] {
    if (bullets.length === 0) return [];
    const flat = bullets.flatMap((b) => {
        const t = b.trim();
        if (!t) return [];
        if (t.length > 140 || bullets.length === 1) return splitIntoBulletPoints(t);
        return [t];
    });
    const seen = new Set<string>();
    const out: string[] = [];
    for (const line of flat) {
        const key = line.toLowerCase();
        if (seen.has(key)) continue;
        seen.add(key);
        out.push(line);
        if (out.length >= 6) break;
    }
    return out;
}

export function EmailAiOverview({
    overview,
    loading,
    error,
    expanded,
    onToggleExpanded,
    onSummarize,
}: {
    overview: InboxThreadOverview | null;
    loading: boolean;
    error: string | null;
    expanded: boolean;
    onToggleExpanded: () => void;
    onSummarize: () => void;
}) {
    const { messages } = useApp();

    const bulletPoints = useMemo(
        () => normalizeOverviewBullets(overview?.bullets ?? []),
        [overview?.bullets],
    );

    if (!overview && !loading) {
        return (
            <div className="email-ai-overview-row">
                <button
                    type="button"
                    className="email-ai-overview-pill"
                    onClick={onSummarize}
                    disabled={loading}
                >
                    <SparkleIcon className="h-4 w-4 shrink-0 text-[var(--accent)]" />
                    <span>{messages.emailSummarizePill}</span>
                </button>
                {error && <p className="email-ai-overview-error">{error}</p>}
            </div>
        );
    }

    return (
        <div className="email-ai-overview-card" data-expanded={expanded ? "true" : "false"}>
            <button
                type="button"
                className="email-ai-overview-card-head"
                onClick={onToggleExpanded}
                aria-expanded={expanded}
                aria-controls="email-ai-overview-body"
            >
                <div className="email-ai-overview-card-title">
                    <SparkleIcon className="h-4 w-4 shrink-0 text-[var(--accent)]" />
                    <span>{messages.emailOverviewTitle}</span>
                    {overview?.urgency === "urgent" && (
                        <span className="email-ai-overview-urgent">{messages.needsYou}</span>
                    )}
                </div>
                <svg
                    className={`email-ai-overview-chevron h-4 w-4 shrink-0 ${expanded ? "rotate-180" : ""}`}
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    aria-hidden
                >
                    <polyline points="6 9 12 15 18 9" />
                </svg>
            </button>
            {expanded && (
                <div id="email-ai-overview-body" className="email-ai-overview-card-body">
                    {loading && bulletPoints.length === 0 ? (
                        <p className="email-ai-overview-loading">{messages.emailOverviewLoading}</p>
                    ) : (
                        <ul className="email-ai-overview-bullets">
                            {bulletPoints.map((b, i) => (
                                <li key={i}>{b}</li>
                            ))}
                        </ul>
                    )}
                    <p className="email-ai-overview-disclaimer">{messages.emailOverviewDisclaimer}</p>
                    {error && <p className="email-ai-overview-error">{error}</p>}
                </div>
            )}
        </div>
    );
}
