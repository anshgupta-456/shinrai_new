"use client";

import type { AnswerCitation, CitationVerification } from "@core-events";
import { useApp } from "@/lib/app-context";
import { CitationDocPanel } from "./CitationDocPanel";
import { TrustScoreBadge } from "@/components/chat/TrustScoreBadge";
import { EmptyState } from "@/components/ui/EmptyState";

interface SourcesPanelProps {
    citations: AnswerCitation[];
    verifications: Record<number, CitationVerification>;
    trustScores?: Record<number, number>;
    activeRef: number | null;
    onSelectRef: (ref: number) => void;
}

export function SourcesPanel({ citations, verifications, trustScores, activeRef, onSelectRef }: SourcesPanelProps) {
    const { messages } = useApp();

    if (citations.length === 0) {
        return (
            <aside className="shinrai-card flex h-full flex-col overflow-hidden">
                <div className="shinrai-pane-header px-4 py-3">
                    <h2 className="font-display text-base font-semibold">{messages.sources}</h2>
                </div>
                <EmptyState
                    className="flex-1 py-16"
                    title={messages.noSources}
                    description={messages.sourcesEmptyHint}
                />
            </aside>
        );
    }

    return (
        <aside className="shinrai-card flex h-full flex-col overflow-hidden">
            <div className="border-b border-[var(--line)] px-4 py-3">
                <h2 className="font-display text-base font-semibold">{messages.sources}</h2>
            </div>
            <ul className="flex-1 space-y-3 overflow-y-auto p-4">
                {citations.map((c) => {
                    const verdict = verifications[c.ref];
                    const active = activeRef === c.ref;
                    return (
                        <li key={`${c.document_id}-${c.ref}`}>
                            <button
                                type="button"
                                onClick={() => onSelectRef(c.ref)}
                                className={`w-full rounded-lg border p-3 text-left text-sm transition ${
                                    active
                                        ? "border-[var(--accent)] bg-[color-mix(in_srgb,var(--accent)_8%,transparent)]"
                                        : "border-[var(--line)] hover:border-[var(--accent)]"
                                }`}
                            >
                                <div className="mb-1 flex items-center gap-2">
                                    <span className="citation-ref">[{c.ref}]</span>
                                    <span className="truncate font-medium">{c.title}</span>
                                    {verdict && (
                                        <span className="ml-auto">
                                            <TrustScoreBadge verdict={verdict} score={trustScores?.[c.ref]} />
                                        </span>
                                    )}
                                </div>
                                <p className="text-xs text-[var(--color-muted)]">
                                    {messages.page} {c.page_start}
                                    {c.page_end !== c.page_start ? `–${c.page_end}` : ""}
                                    {" · "}
                                    {c.evidence_type}
                                </p>
                                {c.quote && (
                                    <p className="mt-2 line-clamp-4 text-[var(--fg)]">{c.quote}</p>
                                )}
                                {active && (
                                    <div className="mt-3">
                                        <CitationDocPanel citation={c} quoteFocusKey={c.ref} />
                                    </div>
                                )}
                            </button>
                        </li>
                    );
                })}
            </ul>
        </aside>
    );
}
