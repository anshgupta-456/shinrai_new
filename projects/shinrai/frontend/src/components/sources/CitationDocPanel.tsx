"use client";

import type { AnswerCitation } from "@core-events";
import { useApp } from "@/lib/app-context";
import { emailThreadHref, emailThreadIdFromDocumentId } from "@/lib/emailCitation";
import { audioExtOf, citationWhereLabel, transcriptCitationKind, transcriptQuoteStart } from "@/lib/transcriptCitation";
import { RecordingPlayer } from "@/components/meetings/RecordingPlayer";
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
    const { messages, product } = useApp();
    const quote = formatCitationQuote(citation.quote?.trim() ?? "");
    const quoteId = `${citation.document_id}-${citation.ref}`;
    // Synced mail has no file to preview, so the "original" is the thread itself in the Inbox.
    const emailThreadId = emailThreadIdFromDocumentId(citation.document_id);
    const emailThreadLink = emailThreadId ? (
        <a className="citation-email-thread-link" href={emailThreadHref(product, emailThreadId)}>
            {messages.openEmailThread}
        </a>
    ) : null;
    // A transcript has no pages: the excerpt says who spoke and when, and the original is the recording or the
    // meeting, not a file preview (which cannot load for either).
    const transcriptKind = transcriptCitationKind(citation.document_id, citation.title ?? "");
    const spoken = transcriptKind ? transcriptQuoteStart(citation.quote ?? "") : null;
    const pageLabel = citationWhereLabel(citation, { page: messages.page, transcript: messages.citationTranscript, email: messages.citationEmail });
    const audioExt = transcriptKind === "audio" ? audioExtOf(citation.title ?? "") : null;
    const transcriptOriginal =
        transcriptKind === "meeting" ? (
            <a className="citation-email-thread-link" href={`/${product}/meetings`}>
                {messages.openMeetings}
            </a>
        ) : transcriptKind === "audio" && audioExt ? (
            <RecordingPlayer
                fileId={citation.document_id}
                name={citation.title}
                blobExt={audioExt}
                startAt={spoken?.seconds}
            />
        ) : null;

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
                    {emailThreadLink ?? transcriptOriginal ?? (
                        <CitationDocumentPreview
                            documentId={citation.document_id}
                            title={citation.title}
                            quotes={quote ? [{ page: citation.page_start, quote }] : undefined}
                            quoteFocusKey={quoteFocusKey ?? citation.ref}
                        />
                    )}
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
            {emailThreadLink ?? transcriptOriginal ?? (
                <DocView
                    documentId={citation.document_id}
                    quotes={quote ? [{ page: citation.page_start, quote }] : undefined}
                    quoteFocusKey={quoteFocusKey ?? citation.ref}
                />
            )}
        </div>
    );
}
