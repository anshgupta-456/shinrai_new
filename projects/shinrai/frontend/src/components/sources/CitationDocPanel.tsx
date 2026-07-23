"use client";

import type { AnswerCitation } from "@core-events";
import { useApp } from "@/lib/app-context";
import { CitationDocumentPreview, formatCitationQuote } from "./CitationDocumentPreview";
import { DocView } from "./DocView";
import { RelevantQuotes } from "./RelevantQuotes";

export function CitationDocPanel({
    citation,
    quoteFocusKey,
    compact = false,
}: {
    citation: AnswerCitation;
    quoteFocusKey?: string | number;
    /** Fly-in drawer: extracted excerpt + original preview below. */
    compact?: boolean;
}) {
    const { messages } = useApp();
    const quote = formatCitationQuote(citation.quote?.trim() ?? "");
    const quoteId = `${citation.document_id}-${citation.ref}`;
    const pageLabel = `${messages.page} ${citation.page_start}${
        citation.page_end !== citation.page_start ? `–${citation.page_end}` : ""
    }`;

    if (compact) {
        const relevantItems = quote
            ? [
                  {
                      id: quoteId,
                      quote,
                      eyebrow: pageLabel,
                      detail: citation.title,
                  },
              ]
            : [];

        return (
            <div className="citation-doc-panel citation-doc-panel--compact">
                {relevantItems.length > 0 ? (
                    <section className="citation-excerpt-section" aria-label={messages.viewExtracted}>
                        <h3 className="citation-preview-section__label">{messages.viewExtracted}</h3>
                        <RelevantQuotes
                            quotes={relevantItems}
                            citationRef={citation.ref}
                            activeQuoteId={quoteId}
                            excerptOnly
                        />
                    </section>
                ) : null}
                <section className="citation-preview-section" aria-label={messages.viewOriginal}>
                    <h3 className="citation-preview-section__label">{messages.viewOriginal}</h3>
                    <CitationDocumentPreview
                        documentId={citation.document_id}
                        title={citation.title}
                        quotes={quote ? [{ page: citation.page_start, quote }] : undefined}
                        quoteFocusKey={quoteFocusKey ?? citation.ref}
                    />
                </section>
            </div>
        );
    }

    const relevantItems = quote
        ? [
              {
                  id: quoteId,
                  quote,
                  eyebrow: pageLabel,
                  detail: citation.title,
              },
          ]
        : [];

    return (
        <div className="citation-doc-panel">
            {relevantItems.length > 0 && (
                <RelevantQuotes quotes={relevantItems} citationRef={citation.ref} activeQuoteId={quoteId} />
            )}
            <DocView
                documentId={citation.document_id}
                quotes={quote ? [{ page: citation.page_start, quote }] : undefined}
                quoteFocusKey={quoteFocusKey ?? citation.ref}
            />
        </div>
    );
}
