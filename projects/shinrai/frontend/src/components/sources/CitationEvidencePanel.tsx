"use client";

import { useState } from "react";
import type { AnswerCitation, CitationVerification } from "@core-events";
import { TrustScoreBadge } from "@/components/chat/TrustScoreBadge";
import { CitationFlyIn } from "@/components/sources/CitationFlyIn";
import { useApp } from "@/lib/app-context";
import { citationWhereLabel } from "@/lib/transcriptCitation";

/** Compact citation chip — filename + page number only (less dramatic).
 *  Clicking the page number flies the full page + bounding box in from the
 *  right edge of the screen. Producer: SHRISTYVERSE G.K (JAPAN) /
 *  スリスティバース合同会社 */
export function CitationEvidencePanel({
    citation,
    verification,
    trustScore,
    onClose,
}: {
    citation: AnswerCitation;
    verification?: CitationVerification;
    trustScore?: number;
    onClose?: () => void;
}) {
    const { messages } = useApp();
    const [flyInOpen, setFlyInOpen] = useState(false);

    const pageLabel = citationWhereLabel(citation, { page: messages.page, transcript: messages.citationTranscript, email: messages.citationEmail });

    return (
        <>
            <div className="citation-chip shinrai-card flex items-center gap-2 overflow-hidden border-[color-mix(in_srgb,var(--accent)_22%,var(--line))] px-3 py-2 text-sm">
                <span className="citation-ref shrink-0">[{citation.ref}]</span>
                <span className="min-w-0 truncate font-medium">{citation.title}</span>
                <button
                    type="button"
                    onClick={() => setFlyInOpen(true)}
                    className="citation-chip-page ml-auto shrink-0 rounded-md border border-[var(--line)] px-2 py-1 text-xs font-medium text-[var(--accent)] transition hover:border-[var(--accent)] hover:bg-[color-mix(in_srgb,var(--accent)_10%,transparent)]"
                    aria-label={pageLabel}
                >
                    {pageLabel}
                    <span aria-hidden className="ml-1">↗</span>
                </button>
                {verification && (
                    <span className="shrink-0">
                        <TrustScoreBadge verdict={verification} score={trustScore} />
                    </span>
                )}
                {onClose && (
                    <button
                        type="button"
                        aria-label={messages.close}
                        className="ml-1 shrink-0 rounded px-1.5 py-0.5 text-[var(--color-muted)] hover:bg-[color-mix(in_srgb,var(--line)_45%,transparent)] hover:text-[var(--fg)]"
                        onClick={onClose}
                    >
                        ×
                    </button>
                )}
            </div>
            {flyInOpen && (
                <CitationFlyIn
                    citation={citation}
                    verification={verification}
                    trustScore={trustScore}
                    onClose={() => setFlyInOpen(false)}
                />
            )}
        </>
    );
}
