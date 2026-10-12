"use client";

import type { AnswerCitation, CitationVerification } from "@core-events";
import { TrustScoreBadge } from "@/components/chat/TrustScoreBadge";
import { useApp } from "@/lib/app-context";
import { citationWhereLabel } from "@/lib/transcriptCitation";

/** Compact horizontal source chips — one row, opens the fly-in on click. */
export function CitationSourceStrip({
    citations,
    activeRef,
    verifications,
    trustScores,
    onSelect,
}: {
    citations: AnswerCitation[];
    activeRef: number | null;
    verifications?: Record<number, CitationVerification>;
    trustScores?: Record<number, number>;
    onSelect: (ref: number) => void;
}) {
    const { messages } = useApp();
    if (citations.length === 0) return null;

    return (
        <div className="citation-source-strip">
            <p className="citation-source-strip__label">{messages.sources}</p>
            <div className="citation-source-strip__chips" role="list">
                {citations.map((c) => {
                    const active = activeRef === c.ref;
                    const verification = verifications?.[c.ref];
                    return (
                        <button
                            key={c.ref}
                            type="button"
                            role="listitem"
                            className={`citation-source-chip ${active ? "is-active" : ""}`}
                            aria-pressed={active}
                            aria-label={`${messages.citationN.replace("{n}", String(c.ref))}: ${c.title}`}
                            onClick={() => onSelect(c.ref)}
                        >
                            <span className="citation-ref">[{c.ref}]</span>
                            <span className="citation-source-chip__title">{c.title}</span>
                            <span className="citation-source-chip__page">
                                {citationWhereLabel(c, { page: messages.page, transcript: messages.citationTranscript, email: messages.citationEmail })}
                            </span>
                            {verification && (
                                <TrustScoreBadge
                                    verdict={verification}
                                    score={trustScores?.[c.ref]}
                                />
                            )}
                        </button>
                    );
                })}
            </div>
        </div>
    );
}
