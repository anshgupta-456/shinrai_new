"use client";

import { useEffect, useState } from "react";
import type { AnswerCitation, CitationVerification } from "@core-events";
import { TrustScoreBadge } from "@/components/chat/TrustScoreBadge";
import { CitationDocPanel } from "@/components/sources/CitationDocPanel";
import { useApp } from "@/lib/app-context";

/** Right-edge fly-in drawer: the full document page with the citation's
 *  bounding-box highlight. Slides in from the right device edge on open.
 *  Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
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

    // mount, then animate in on the next frame
    useEffect(() => {
        const t = requestAnimationFrame(() => setShown(true));
        return () => cancelAnimationFrame(t);
    }, []);

    // escape to close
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
        // let the slide-out finish before unmounting
        setTimeout(onClose, 220);
    };

    const pageLabel = `${messages.page} ${citation.page_start}${
        citation.page_end !== citation.page_start ? `–${citation.page_end}` : ""
    }`;

    return (
        <div className="citation-flyin-root" role="dialog" aria-modal="true" aria-label={pageLabel}>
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
                <header className="flex items-center gap-2 border-b border-[var(--line)] px-4 py-3">
                    <span className="citation-ref shrink-0">[{citation.ref}]</span>
                    <span className="min-w-0 truncate text-sm font-medium">{citation.title}</span>
                    <span className="ml-auto shrink-0 text-xs text-[var(--color-muted)]">{pageLabel}</span>
                    {verification && (
                        <span className="shrink-0">
                            <TrustScoreBadge verdict={verification} score={trustScore} />
                        </span>
                    )}
                    <button
                        type="button"
                        aria-label={messages.close}
                        className="ml-1 shrink-0 rounded px-1.5 py-0.5 text-lg leading-none text-[var(--color-muted)] hover:bg-[color-mix(in_srgb,var(--line)_45%,transparent)] hover:text-[var(--fg)]"
                        onClick={close}
                    >
                        ×
                    </button>
                </header>
                <div className="citation-flyin-body min-h-0 flex-1 overflow-y-auto p-4">
                    <CitationDocPanel citation={citation} quoteFocusKey={citation.ref} />
                </div>
            </aside>
        </div>
    );
}
