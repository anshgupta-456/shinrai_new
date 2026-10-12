"use client";

import { useEffect, useState } from "react";
import type { AnswerCitation, CitationVerification } from "@core-events";
import { TrustScoreBadge } from "@/components/chat/TrustScoreBadge";
import { CitationDocPanel } from "@/components/sources/CitationDocPanel";
import { useApp } from "@/lib/app-context";
import { citationWhereLabel } from "@/lib/transcriptCitation";

/** Right-edge fly-in drawer: extracted excerpt + original document preview. */
export function CitationFlyIn({
    citation,
    verification,
    trustScore,
    onClose,
}: {
    citation: AnswerCitation;
    verification?: CitationVerification;
    trustScore?: number;
    onClose: () => void;
}) {
    const { messages } = useApp();
    const [shown, setShown] = useState(false);

    useEffect(() => {
        const t = requestAnimationFrame(() => setShown(true));
        return () => cancelAnimationFrame(t);
    }, []);

    useEffect(() => {
        const onKey = (e: KeyboardEvent) => {
            if (e.key === "Escape") close();
        };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const close = () => {
        setShown(false);
        setTimeout(onClose, 220);
    };

    const pageLabel = citationWhereLabel(citation, { page: messages.page, transcript: messages.citationTranscript, email: messages.citationEmail });

    return (
        <div
            className="citation-flyin-root"
            role="dialog"
            aria-modal="true"
            aria-label={`${messages.citationN.replace("{n}", String(citation.ref))}: ${citation.title}`}
        >
            <button
                type="button"
                aria-label={messages.close}
                className={`citation-flyin-backdrop ${shown ? "is-shown" : ""}`}
                onClick={close}
                tabIndex={-1}
            />
            <aside
                className={`citation-flyin-panel shinrai-card ${shown ? "is-shown" : ""}`}
                aria-hidden={!shown}
            >
                <header className="citation-flyin-header">
                    <div className="citation-flyin-header__text">
                        <p className="citation-flyin-header__title">
                            <span className="citation-ref">[{citation.ref}]</span>
                            <span className="citation-flyin-header__filename">{citation.title}</span>
                        </p>
                        <p className="citation-flyin-header__meta">
                            <span>{pageLabel}</span>
                            {verification && (
                                <TrustScoreBadge verdict={verification} score={trustScore} />
                            )}
                        </p>
                    </div>
                    <button
                        type="button"
                        aria-label={messages.close}
                        className="citation-flyin-header__close"
                        onClick={close}
                    >
                        ×
                    </button>
                </header>
                <div className="citation-flyin-body min-h-0 flex-1 overflow-y-auto">
                    <CitationDocPanel citation={citation} quoteFocusKey={citation.ref} compact />
                </div>
            </aside>
        </div>
    );
}
