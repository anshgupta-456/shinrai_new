"use client";

import type { AnswerCitation, CitationVerification } from "@core-events";
import { TrustScoreBadge } from "@/components/chat/TrustScoreBadge";
import { PageEvidence } from "@/components/sources/PageEvidence";
import { useApp } from "@/lib/app-context";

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

    return (
        <div className="shinrai-card stagger-in overflow-hidden border-[color-mix(in_srgb,var(--accent)_22%,var(--line))]">
            <div className="flex items-center gap-2 border-b border-[var(--line)] px-3 py-2.5">
                <span className="citation-ref shrink-0">[{citation.ref}]</span>
                <span className="min-w-0 truncate text-sm font-medium">{citation.title}</span>
                {verification && (
                    <span className="ml-auto shrink-0">
                        <TrustScoreBadge verdict={verification} score={trustScore} />
                    </span>
                )}
                {onClose && (
                    <button
                        type="button"
                        aria-label={messages.close}
                        className="ml-1 shrink-0 rounded px-1.5 py-0.5 text-sm text-[var(--color-muted)] hover:bg-[color-mix(in_srgb,var(--line)_45%,transparent)] hover:text-[var(--fg)]"
                        onClick={onClose}
                    >
                        ×
                    </button>
                )}
            </div>
            <div className="space-y-3 p-3">
                <p className="text-xs text-[var(--color-muted)]">
                    {messages.page} {citation.page_start}
                    {citation.page_end !== citation.page_start ? `–${citation.page_end}` : ""}
                    {" · "}
                    {citation.evidence_type}
                </p>
                <PageEvidence documentId={citation.document_id} page={citation.page_start} bbox={citation.bbox ?? null} />
            </div>
        </div>
    );
}
