"use client";

/**
 * FileDocViewer — the document surface in Files, rendered by us.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * WHY THIS EXISTS. The browser's built-in PDF viewer has the controls people
 * expect (thumbnails, page box, zoom, rotate, download, print) but its chrome is
 * Chrome's own, painted inside the iframe: no CSS on this page can reach it, so
 * the app ended in a grey toolbar no matter what the theme said. Rendering the
 * pages ourselves with pdf.js is the only way to have BOTH the controls and the
 * brand — which is what this is: the same control set, in SHINRAI blue.
 *
 * Distinct from components/sources/DocView, which serves the citation panel:
 * that one exists to scroll to a quote and paint a bbox, and is deliberately
 * chrome-light. Sharing one component would make each surface fight the other's
 * purpose; they share the pdf.js loader instead.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useApp } from "@/lib/app-context";
import { getPdfJs } from "@/lib/citations/highlightQuote";

const ZOOM_MIN = 0.25;
const ZOOM_MAX = 4;
const ZOOM_STEPS = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4];
const THUMB_WIDTH = 132;

type Props = {
    /** Object URL for the PDF bytes (original, or a LibreOffice render). */
    url: string;
    /** Shown in the toolbar and used as the download filename. */
    name: string;
};

export function FileDocViewer({ url, name }: Props) {
    const { messages } = useApp();
    const scrollRef = useRef<HTMLDivElement>(null);
    const pagesRef = useRef<HTMLDivElement>(null);
    const thumbsRef = useRef<HTMLDivElement>(null);
    const docRef = useRef<import("pdfjs-dist").PDFDocumentProxy | null>(null);
    const renderSeqRef = useRef(0);

    const [numPages, setNumPages] = useState(0);
    const [page, setPage] = useState(1);
    const [pageInput, setPageInput] = useState("1");
    const [zoom, setZoom] = useState(1);
    const [rotation, setRotation] = useState(0);
    const [sidebar, setSidebar] = useState(true);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    /** Draw every page at the current zoom/rotation into the scroll column. */
    const renderPages = useCallback(async () => {
        const doc = docRef.current;
        const host = pagesRef.current;
        if (!doc || !host) return;
        // A zoom change mid-render must not interleave two passes into the DOM.
        const seq = ++renderSeqRef.current;
        host.replaceChildren();
        const dpr = Math.min(window.devicePixelRatio || 1, 2);

        for (let n = 1; n <= doc.numPages; n += 1) {
            const p = await doc.getPage(n);
            if (seq !== renderSeqRef.current) return;
            const viewport = p.getViewport({ scale: zoom, rotation });
            const wrap = document.createElement("div");
            wrap.className = "fdv-page";
            wrap.dataset.page = String(n);
            const canvas = document.createElement("canvas");
            canvas.width = Math.floor(viewport.width * dpr);
            canvas.height = Math.floor(viewport.height * dpr);
            canvas.style.width = `${Math.floor(viewport.width)}px`;
            canvas.style.height = `${Math.floor(viewport.height)}px`;
            wrap.appendChild(canvas);
            host.appendChild(wrap);
            const ctx = canvas.getContext("2d");
            if (!ctx) continue;
            ctx.scale(dpr, dpr);
            await p.render({ canvasContext: ctx, viewport }).promise;
            if (seq !== renderSeqRef.current) return;
        }
    }, [zoom, rotation]);

    /** Small previews for the sidebar — rendered once, independent of zoom. */
    const renderThumbs = useCallback(async () => {
        const doc = docRef.current;
        const host = thumbsRef.current;
        if (!doc || !host || host.childElementCount > 0) return;
        for (let n = 1; n <= doc.numPages; n += 1) {
            const p = await doc.getPage(n);
            const base = p.getViewport({ scale: 1 });
            const viewport = p.getViewport({ scale: THUMB_WIDTH / base.width });
            const item = document.createElement("button");
            item.type = "button";
            item.className = "fdv-thumb";
            item.dataset.page = String(n);
            const canvas = document.createElement("canvas");
            canvas.width = viewport.width;
            canvas.height = viewport.height;
            const label = document.createElement("span");
            label.className = "fdv-thumb-label";
            label.textContent = String(n);
            item.append(canvas, label);
            item.addEventListener("click", () => goToPage(n));
            host.appendChild(item);
            const ctx = canvas.getContext("2d");
            if (ctx) await p.render({ canvasContext: ctx, viewport }).promise;
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    // load
    useEffect(() => {
        let cancelled = false;
        setLoading(true);
        setError(null);
        setNumPages(0);
        void (async () => {
            try {
                const pdfjs = await getPdfJs();
                const doc = await pdfjs.getDocument({ url }).promise;
                if (cancelled) return;
                docRef.current = doc;
                setNumPages(doc.numPages);
                setLoading(false);
                await renderPages();
                await renderThumbs();
            } catch {
                if (!cancelled) {
                    setError(messages.pdfLoadFailed);
                    setLoading(false);
                }
            }
        })();
        return () => {
            cancelled = true;
            renderSeqRef.current += 1;
            if (thumbsRef.current) thumbsRef.current.replaceChildren();
            docRef.current?.destroy().catch(() => undefined);
            docRef.current = null;
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [url]);

    // re-draw on zoom / rotate
    useEffect(() => {
        if (docRef.current) void renderPages();
    }, [zoom, rotation, renderPages]);

    // which page is in view
    useEffect(() => {
        const el = scrollRef.current;
        if (!el) return;
        const onScroll = () => {
            const wraps = Array.from(el.querySelectorAll<HTMLElement>(".fdv-page"));
            const mid = el.scrollTop + el.clientHeight / 2;
            let current = 1;
            for (const w of wraps) {
                if (w.offsetTop <= mid) current = Number(w.dataset.page || 1);
            }
            setPage(current);
            setPageInput(String(current));
        };
        el.addEventListener("scroll", onScroll, { passive: true });
        return () => el.removeEventListener("scroll", onScroll);
    }, [numPages]);

    // sync the thumbnail highlight
    useEffect(() => {
        const host = thumbsRef.current;
        if (!host) return;
        for (const el of Array.from(host.children)) {
            el.classList.toggle("fdv-thumb--active", Number((el as HTMLElement).dataset.page) === page);
        }
    }, [page]);

    function goToPage(n: number) {
        const el = scrollRef.current;
        if (!el) return;
        const target = el.querySelector<HTMLElement>(`.fdv-page[data-page="${n}"]`);
        if (target) el.scrollTo({ top: target.offsetTop - 12, behavior: "smooth" });
    }

    function stepZoom(dir: 1 | -1) {
        const i = ZOOM_STEPS.findIndex((z) => z >= zoom - 0.001);
        const next = ZOOM_STEPS[Math.min(ZOOM_STEPS.length - 1, Math.max(0, i + dir))];
        setZoom(Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, next ?? 1)));
    }

    function download() {
        const a = document.createElement("a");
        a.href = url;
        a.download = name.toLowerCase().endsWith(".pdf") ? name : `${name}.pdf`;
        document.body.appendChild(a);
        a.click();
        a.remove();
    }

    function print() {
        // A hidden same-origin frame keeps the blob out of a new tab.
        const frame = document.createElement("iframe");
        frame.style.position = "fixed";
        frame.style.right = "0";
        frame.style.bottom = "0";
        frame.style.width = "0";
        frame.style.height = "0";
        frame.style.border = "0";
        frame.src = url;
        frame.onload = () => {
            try {
                frame.contentWindow?.focus();
                frame.contentWindow?.print();
            } catch {
                /* the browser refused; the download button still works */
            }
            window.setTimeout(() => frame.remove(), 60_000);
        };
        document.body.appendChild(frame);
    }

    function commitPageInput() {
        const n = Number(pageInput);
        if (Number.isInteger(n) && n >= 1 && n <= numPages) goToPage(n);
        else setPageInput(String(page));
    }

    return (
        <div className={`fdv ${sidebar ? "fdv--sidebar" : ""}`}>
            <div className="fdv-toolbar">
                <button
                    type="button"
                    className="fdv-btn"
                    onClick={() => setSidebar((v) => !v)}
                    aria-label={messages.thumbnails}
                    aria-pressed={sidebar}
                >
                    ☰
                </button>
                <span className="fdv-title" title={name}>
                    {name}
                </span>
                <div className="fdv-group">
                    <input
                        className="fdv-page-input"
                        value={pageInput}
                        onChange={(e) => setPageInput(e.target.value.replace(/[^0-9]/g, ""))}
                        onBlur={commitPageInput}
                        onKeyDown={(e) => e.key === "Enter" && commitPageInput()}
                        aria-label={messages.page}
                        inputMode="numeric"
                    />
                    <span className="fdv-page-total">/ {numPages || "–"}</span>
                </div>
                <div className="fdv-group">
                    <button
                        type="button"
                        className="fdv-btn"
                        onClick={() => stepZoom(-1)}
                        disabled={zoom <= ZOOM_MIN}
                        aria-label={messages.zoomOut}
                    >
                        −
                    </button>
                    <span className="fdv-zoom-label">{Math.round(zoom * 100)}%</span>
                    <button
                        type="button"
                        className="fdv-btn"
                        onClick={() => stepZoom(1)}
                        disabled={zoom >= ZOOM_MAX}
                        aria-label={messages.zoomIn}
                    >
                        +
                    </button>
                </div>
                <button
                    type="button"
                    className="fdv-btn"
                    onClick={() => setRotation((r) => (r + 90) % 360)}
                    aria-label={messages.rotate}
                >
                    ⟳
                </button>
                <button type="button" className="fdv-btn" onClick={download} aria-label={messages.download}>
                    ↓
                </button>
                <button type="button" className="fdv-btn" onClick={print} aria-label={messages.print}>
                    ⎙
                </button>
            </div>

            <div className="fdv-body">
                <aside className="fdv-sidebar" ref={thumbsRef} aria-label={messages.thumbnails} />
                <div className="fdv-scroll" ref={scrollRef}>
                    {loading && <div className="fdv-status"><span className="doc-view-spinner" aria-hidden="true" /></div>}
                    {error && !loading && <div className="fdv-status"><p className="doc-view-error">{error}</p></div>}
                    <div className="fdv-pages" ref={pagesRef} />
                </div>
            </div>
        </div>
    );
}
