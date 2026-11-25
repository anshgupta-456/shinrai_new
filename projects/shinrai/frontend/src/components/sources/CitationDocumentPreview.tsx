"use client";

import { useEffect, useState } from "react";
import { useApp } from "@/lib/app-context";
import { citationPreviewMode, type CitationPreviewMode } from "@/lib/citations/previewMode";
import { getFileContent } from "@/lib/coreClient";
import { stripEmailStamp } from "@/lib/emailCitation";
import { DocView, type CitationQuote } from "./DocView";

function isPdfBuffer(buf: ArrayBuffer): boolean {
    return buf.byteLength >= 4 && String.fromCharCode(...new Uint8Array(buf).slice(0, 4)) === "%PDF";
}

export function formatCitationQuote(raw: string): string {
    return stripEmailStamp(raw)
        .replace(/\^+/g, "")
        .replace(/\r\n/g, "\n")
        .trim();
}

/** PDF page preview or plain-text original below the extracted excerpt. */
export function CitationDocumentPreview({
    documentId,
    title,
    quotes,
    quoteFocusKey,
    className,
}: {
    documentId: string;
    title?: string;
    quotes?: CitationQuote[];
    quoteFocusKey?: string | number;
    className?: string;
}) {
    const { session, product, messages } = useApp();
    const [mode, setMode] = useState<"loading" | CitationPreviewMode>("loading");
    const [textContent, setTextContent] = useState("");

    useEffect(() => {
        if (!session?.token || !documentId) {
            setMode("unavailable");
            return;
        }

        let cancelled = false;
        setMode("loading");
        setTextContent("");

        void getFileContent({ token: session.token, product }, documentId).then(async (blob) => {
            if (cancelled) return;
            const next = blob ? citationPreviewMode({ type: blob.type, pdfMagic: isPdfBuffer(await blob.arrayBuffer()) }, title) : "missing";
            if (cancelled) return;
            if (next === "text" && blob) {
                try {
                    const text = formatCitationQuote(await blob.text());
                    if (!cancelled) {
                        setTextContent(text);
                        setMode("text");
                    }
                } catch {
                    if (!cancelled) setMode("unavailable");
                }
                return;
            }
            setMode(next);
        });

        return () => {
            cancelled = true;
        };
    }, [documentId, session?.token, product, title]);

    if (mode === "loading") {
        return (
            <div className={`citation-doc-preview citation-doc-preview--loading ${className ?? ""}`}>
                <span className="doc-view-spinner" aria-hidden="true" />
            </div>
        );
    }

    if (mode === "pdf") {
        return (
            <DocView
                documentId={documentId}
                quotes={quotes}
                quoteFocusKey={quoteFocusKey}
                className={className}
            />
        );
    }

    if (mode === "text" && textContent) {
        return (
            <div className={`citation-text-doc ${className ?? ""}`}>
                <pre className="citation-text-doc__body">{textContent}</pre>
            </div>
        );
    }

    return (
        <p className="citation-doc-preview-unavailable text-xs text-[var(--color-muted)]">
            {mode === "missing" ? messages.documentNotFound : messages.pdfPreviewOnly}
        </p>
    );
}
