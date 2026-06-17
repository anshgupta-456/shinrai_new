"use client";

import type { AnswerCitation } from "@core-events";
import { useApp } from "@/lib/app-context";
import { DocView } from "./DocView";
import { RelevantQuotes } from "./RelevantQuotes";

export function CitationDocPanel({
    citation,
    quoteFocusKey,
}: {
    citation: AnswerCitation;
    quoteFocusKey?: string | number;
}) {
    const { messages } = useApp();
    const quote = citation.quote?.trim() ?? "";
    const quoteId = `${citation.document_id}-${citation.ref}`;
    const pageLabel = `${messages.page} ${citation.page_start}${
        citation.page_end !== citation.page_start ? `–${citation.page_end}` : ""
    }`;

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
