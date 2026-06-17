"use client";

/**
 * Inline email overview (Gmail AI Overview pattern) — fast-lane summarize API,
 * NOT the Assistant dock. Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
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
        <div className="email-ai-overview-card" data-expanded={expanded}>
            <div className="email-ai-overview-card-head">
                <div className="email-ai-overview-card-title">
                    <SparkleIcon className="h-4 w-4 shrink-0 text-[var(--accent)]" />
                    <span>{messages.emailOverviewTitle}</span>
                    {overview?.urgency === "urgent" && (
                        <span className="email-ai-overview-urgent">{messages.needsYou}</span>
                    )}
                </div>
                <button
                    type="button"
                    className="email-gmail-action-btn"
                    onClick={onToggleExpanded}
                    aria-expanded={expanded}
                    aria-label={expanded ? "Collapse overview" : "Expand overview"}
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
            </div>
            {expanded && (
                <div className="email-ai-overview-card-body">
                    {loading && !overview ? (
                        <p className="email-ai-overview-loading">{messages.emailOverviewLoading}</p>
                    ) : (
                        <ul className="email-ai-overview-bullets">
                            {(overview?.bullets ?? []).map((b, i) => (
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
