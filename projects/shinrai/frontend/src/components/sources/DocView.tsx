"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useApp } from "@/lib/app-context";
import { getFileContent, getFilePdf } from "@/lib/coreClient";
import {
    clearHighlights,
    getPdfJs,
    highlightQuote,
} from "@/lib/citations/highlightQuote";

export type CitationQuote = { page?: number; quote: string };

interface DocViewProps {
    documentId: string;
    quotes?: CitationQuote[];
    quoteFocusKey?: string | number;
    quote?: string;
    fallbackPage?: number;
    className?: string;
    /** "original" reads the stored bytes (PDFs). "converted" asks the BE for a
     *  LibreOffice render, so an office document can use this same viewer. */
    source?: "original" | "converted";
    /** Called when the document cannot be loaded, so a caller can fall back to
     *  another representation (Files degrades to the parsed preview). */
    onLoadError?: () => void;
}

type QuoteEntry = { page?: number; quote: string };

const SIDE_PADDING = 20;
const ZOOM_MIN = 0.5;
const ZOOM_MAX = 3.0;
const ZOOM_STEP = 0.25;

type RenderedPage = {
    page: import("pdfjs-dist").PDFPageProxy;
    viewport: import("pdfjs-dist").PageViewport;
    wrapper: HTMLDivElement;
    canvas: HTMLCanvasElement;
    textDivs: HTMLElement[];
};

export function DocView({
    documentId,
    quotes,
    quoteFocusKey,
    quote,
    fallbackPage,
    className,
    source = "original",
    onLoadError,
}: DocViewProps) {
    const { session, product, messages } = useApp();
    const containerRef = useRef<HTMLDivElement>(null);
    const scrollContainerRef = useRef<HTMLDivElement>(null);
    const pdfDocRef = useRef<import("pdfjs-dist").PDFDocumentProxy | null>(null);
    const renderedPagesRef = useRef<RenderedPage[]>([]);
    const quoteListRef = useRef<QuoteEntry[]>([]);
    const zoomRef = useRef(1.0);
    const currentPageRef = useRef(1);

    const quoteList: QuoteEntry[] = useMemo(() => {
        if (quotes?.length) return quotes.map((q) => ({ page: q.page, quote: q.quote }));
        if (quote) return [{ page: fallbackPage, quote }];
        return [];
    }, [quotes, quote, fallbackPage]);

    const quoteKey = quoteList.map((q) => `${q.page ?? ""}:${q.quote}`).join("|");

    const [containerWidth, setContainerWidth] = useState(0);
    const [zoom, setZoom] = useState(1.0);
    const [currentPage, setCurrentPage] = useState(1);
    const [numPages, setNumPages] = useState(0);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        const el = scrollContainerRef.current;
        if (!el) return;
        const ro = new ResizeObserver((entries) => {
            setContainerWidth(entries[0]?.contentRect.width ?? 0);
        });
        ro.observe(el);
        return () => ro.disconnect();
    }, []);

    useEffect(() => {
        const scrollEl = scrollContainerRef.current;
        if (!scrollEl) return;

        const handleScroll = () => {
            const pages = renderedPagesRef.current;
            if (!pages.length) return;
            const scrollCenter = scrollEl.scrollTop + scrollEl.clientHeight / 2;
            let closest = 0;
            let closestDist = Infinity;
            pages.forEach((p, i) => {
                const pageCenter = p.wrapper.offsetTop + p.wrapper.clientHeight / 2;
                const dist = Math.abs(pageCenter - scrollCenter);
                if (dist < closestDist) {
                    closestDist = dist;
                    closest = i;
                }
            });
            currentPageRef.current = closest + 1;
            setCurrentPage(closest + 1);
        };

        scrollEl.addEventListener("scroll", handleScroll, { passive: true });
        return () => scrollEl.removeEventListener("scroll", handleScroll);
    }, []);

    const applyHighlights = useCallback(async (list: QuoteEntry[]): Promise<number | null> => {
        for (const p of renderedPagesRef.current) clearHighlights(p.textDivs);

        let firstHitPage: number | null = null;
        for (const entry of list) {
            let hitPage: number | null = null;

            if (entry.page) {
                const target = renderedPagesRef.current[entry.page - 1];
                if (target) {
                    const found = await highlightQuote(target.textDivs, entry.quote);
                    if (found) hitPage = entry.page;
                }
            }

            if (hitPage === null) {
                for (let i = 0; i < renderedPagesRef.current.length; i++) {
                    const p = renderedPagesRef.current[i];
                    const found = await highlightQuote(p.textDivs, entry.quote);
                    if (found) {
                        hitPage = i + 1;
                        break;
                    }
                }
            }

            if (hitPage !== null && firstHitPage === null) firstHitPage = hitPage;
        }
        return firstHitPage;
    }, []);

    function scrollToHighlightOnPage(pageNum: number) {
        const pageEntry = renderedPagesRef.current[pageNum - 1];
        const scrollEl = scrollContainerRef.current;
        if (!pageEntry || !scrollEl) return;

        const highlightEl = pageEntry.wrapper.querySelector<HTMLElement>(".pdf-text-highlight");
        if (highlightEl) {
            const containerRect = scrollEl.getBoundingClientRect();
            const highlightRect = highlightEl.getBoundingClientRect();
            const offsetWithinContainer = highlightRect.top - containerRect.top;
            const targetTop =
                scrollEl.scrollTop +
                offsetWithinContainer -
                scrollEl.clientHeight / 2 +
                highlightRect.height / 2;
            scrollEl.scrollTo({ top: Math.max(0, targetTop), behavior: "instant" as ScrollBehavior });
        } else {
            const wrapperRect = pageEntry.wrapper.getBoundingClientRect();
            const containerRect = scrollEl.getBoundingClientRect();
            const targetTop = scrollEl.scrollTop + (wrapperRect.top - containerRect.top);
            scrollEl.scrollTo({ top: Math.max(0, targetTop), behavior: "instant" as ScrollBehavior });
        }
    }

    const renderPDF = useCallback(
        async (
            doc: import("pdfjs-dist").PDFDocumentProxy,
            list: QuoteEntry[],
            scrollToPage?: number,
        ) => {
            if (!containerRef.current) return;
            containerRef.current.innerHTML = "";
            renderedPagesRef.current = [];
            const lib = await getPdfJs();
            lib.TextLayer.cleanup();

            setNumPages(doc.numPages);
            setCurrentPage(1);
            currentPageRef.current = 1;

            const hasCitation = list.length > 0;
            if (hasCitation && scrollContainerRef.current) {
                scrollContainerRef.current.style.opacity = "0";
            }

            const reveal = () => {
                if (scrollContainerRef.current) scrollContainerRef.current.style.opacity = "1";
            };

            const panelW = containerRef.current.clientWidth;
            const firstPage = await doc.getPage(1);
            const naturalWidth = firstPage.getViewport({ scale: 1 }).width;
            const baseScale = Math.max(0.5, (panelW - SIDE_PADDING) / naturalWidth);
            const scale = baseScale * zoomRef.current;

            for (let pageNum = 1; pageNum <= doc.numPages; pageNum++) {
                const page = await doc.getPage(pageNum);
                const viewport = page.getViewport({ scale });

                const wrapper = document.createElement("div");
                wrapper.style.position = "relative";
                wrapper.style.margin = "0 auto 8px";
                wrapper.style.width = "fit-content";
                wrapper.className = "doc-view-page";

                const canvas = document.createElement("canvas");
                canvas.width = viewport.width;
                canvas.height = viewport.height;
                canvas.style.display = "block";
                wrapper.appendChild(canvas);
                containerRef.current?.appendChild(wrapper);

                const ctx = canvas.getContext("2d");
                if (!ctx) continue;

                const task = page.render({ canvasContext: ctx, viewport });
                try {
                    await task.promise;
                } catch (e: unknown) {
                    if ((e as { name?: string })?.name !== "RenderingCancelledException") {
                        console.error("PDF render error", e);
                    }
                    continue;
                }

                const textLayerDiv = document.createElement("div");
                textLayerDiv.className = "pdf-text-layer";
                textLayerDiv.style.position = "absolute";
                textLayerDiv.style.left = "0";
                textLayerDiv.style.top = "0";
                textLayerDiv.style.width = `${viewport.width}px`;
                textLayerDiv.style.height = `${viewport.height}px`;
                textLayerDiv.style.setProperty("--scale-factor", String(scale));
                wrapper.appendChild(textLayerDiv);

                const textLayer = new lib.TextLayer({
                    textContentSource: page.streamTextContent(),
                    container: textLayerDiv,
                    viewport,
                });
                await textLayer.render();

                renderedPagesRef.current.push({
                    page,
                    viewport,
                    wrapper,
                    canvas,
                    textDivs: textLayer.textDivs,
                });
            }

            let targetPage: number | null = null;
            if (list.length) {
                targetPage = await applyHighlights(list);
                if (targetPage === null) {
                    targetPage = list.find((e) => e.page)?.page ?? null;
                }
            }
            if (targetPage && targetPage >= 1) {
                scrollToHighlightOnPage(targetPage);
            } else if (!hasCitation && scrollToPage && scrollToPage > 1) {
                const pageEntry = renderedPagesRef.current[scrollToPage - 1];
                if (pageEntry) {
                    pageEntry.wrapper.scrollIntoView({
                        behavior: "instant" as ScrollBehavior,
                        block: "start",
                    });
                }
            }

            reveal();
        },
        [applyHighlights],
    );

    const rehighlightQuotes = useCallback(
        async (list: QuoteEntry[]) => {
            const targetPage = await applyHighlights(list);
            const scrollPage = targetPage ?? list.find((e) => e.page)?.page ?? null;
            if (scrollPage && scrollPage >= 1) scrollToHighlightOnPage(scrollPage);
        },
        [applyHighlights],
    );

    useEffect(() => {
        const el = scrollContainerRef.current;
        if (!el) return;
        let debounceTimer: ReturnType<typeof setTimeout> | null = null;

        const handleWheel = (e: WheelEvent) => {
            if (!e.ctrlKey) return;
            e.preventDefault();
            const delta = e.deltaMode === 0 ? e.deltaY / 300 : e.deltaY * 0.1;
            const next = Math.min(
                ZOOM_MAX,
                Math.max(ZOOM_MIN, Math.round(zoomRef.current * Math.exp(-delta) * 100) / 100),
            );
            if (next === zoomRef.current) return;
            zoomRef.current = next;
            setZoom(next);
            if (debounceTimer) clearTimeout(debounceTimer);
            debounceTimer = setTimeout(() => {
                if (pdfDocRef.current) {
                    renderPDF(pdfDocRef.current, quoteListRef.current, currentPageRef.current);
                }
            }, 150);
        };

        el.addEventListener("wheel", handleWheel, { passive: false });
        return () => {
            el.removeEventListener("wheel", handleWheel);
            if (debounceTimer) clearTimeout(debounceTimer);
        };
    }, [renderPDF]);

    useEffect(() => {
        return () => {
            getPdfJs().then((lib) => lib.TextLayer.cleanup());
        };
    }, []);

    useEffect(() => {
        if (!session?.token || !documentId) return;

        let cancelled = false;
        setLoading(true);
        setError(null);
        pdfDocRef.current = null;
        renderedPagesRef.current = [];
        quoteListRef.current = quoteList;
        zoomRef.current = 1.0;
        setZoom(1.0);
        setNumPages(0);

        const load = source === "converted" ? getFilePdf : getFileContent;
        void load({ token: session.token, product }, documentId).then(async (blob) => {
            if (cancelled) return;
            if (!blob) {
                setError(messages.documentNotFound);
                setLoading(false);
                onLoadError?.();
                return;
            }

            const buf = await blob.arrayBuffer();
            const isPdf =
                blob.type === "application/pdf" ||
                (buf.byteLength >= 4 && String.fromCharCode(...new Uint8Array(buf).slice(0, 4)) === "%PDF");

            if (!isPdf) {
                setError(messages.pdfPreviewOnly);
                setLoading(false);
                return;
            }

            try {
                const lib = await getPdfJs();
                if (cancelled) return;
                const pdfDoc = await lib.getDocument({
                    data: new Uint8Array(buf),
                    useSystemFonts: true,
                    // CJK PDFs need these DATA files or the page renders blank:
                    // the glyphs cannot be mapped without the character maps,
                    // and non-embedded standard faces have nothing to draw with.
                    // Served by scripts/sync-pdf-worker.mjs.
                    cMapUrl: "/pdfjs/cmaps/",
                    cMapPacked: true,
                    standardFontDataUrl: "/pdfjs/standard_fonts/",
                }).promise;
                if (cancelled) return;
                pdfDocRef.current = pdfDoc;
                setLoading(false);
                await renderPDF(pdfDoc, quoteList);
            } catch (e) {
                if (!cancelled) {
                    setError(e instanceof Error ? e.message : messages.pdfLoadFailed);
                    setLoading(false);
                }
            }
        });

        return () => {
            cancelled = true;
        };
    }, [
        documentId,
        source,
        onLoadError,
        session?.token,
        product,
        renderPDF,
        messages.documentNotFound,
        messages.pdfPreviewOnly,
        messages.pdfLoadFailed,
    ]); // quoteList applied in separate effect

    useEffect(() => {
        if (!pdfDocRef.current) return;
        const timer = setTimeout(() => {
            if (pdfDocRef.current) renderPDF(pdfDocRef.current, quoteListRef.current);
        }, 150);
        return () => clearTimeout(timer);
    }, [containerWidth, renderPDF]);

    useEffect(() => {
        if (!pdfDocRef.current) return;
        quoteListRef.current = quoteList;
        rehighlightQuotes(quoteList);
    }, [quoteKey, quoteFocusKey, rehighlightQuotes]);

    function handleZoomIn() {
        const next = Math.min(ZOOM_MAX, Math.round((zoomRef.current + ZOOM_STEP) * 100) / 100);
        zoomRef.current = next;
        setZoom(next);
        if (pdfDocRef.current) {
            renderPDF(pdfDocRef.current, quoteListRef.current, currentPageRef.current);
        }
    }

    function handleZoomOut() {
        const next = Math.max(ZOOM_MIN, Math.round((zoomRef.current - ZOOM_STEP) * 100) / 100);
        zoomRef.current = next;
        setZoom(next);
        if (pdfDocRef.current) {
            renderPDF(pdfDocRef.current, quoteListRef.current, currentPageRef.current);
        }
    }

    return (
        <div className={`doc-view ${className ?? ""}`}>
            <div ref={scrollContainerRef} className="doc-view-scroll">
                {loading && (
                    <div className="doc-view-status">
                        <span className="doc-view-spinner" aria-hidden="true" />
                    </div>
                )}
                {error && !loading && (
                    <div className="doc-view-status">
                        <p className="doc-view-error">{error}</p>
                    </div>
                )}
                <div ref={containerRef} />
            </div>
            {numPages > 0 && (
                <>
                    <div className="doc-view-page-badge" aria-live="polite">
                        {currentPage}/{numPages}
                    </div>
                    <div className="doc-view-zoom">
                        <button
                            type="button"
                            onClick={handleZoomOut}
                            disabled={zoom <= ZOOM_MIN}
                            className="doc-view-zoom-btn"
                            aria-label={messages.zoomOut}
                        >
                            −
                        </button>
                        <span className="doc-view-zoom-label">{Math.round(zoom * 100)}%</span>
                        <button
                            type="button"
                            onClick={handleZoomIn}
                            disabled={zoom >= ZOOM_MAX}
                            className="doc-view-zoom-btn"
                            aria-label={messages.zoomIn}
                        >
                            +
                        </button>
                    </div>
                </>
            )}
        </div>
    );
}
