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
// Target page width in device px for the print copy (~150dpi on A4).
const PRINT_TARGET_WIDTH = 1240;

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
    const [printing, setPrinting] = useState(false);
    // "width" is the default because it is what a reader wants on open, and it
    // is what the browser viewer gave for free. A manual zoom clears it.
    const [fit, setFit] = useState<"width" | "page" | null>("width");

    /** Zoom that makes page 1 fit the scroll box, by width or entirely. */
    const applyFit = useCallback(
        async (mode: "width" | "page") => {
            const doc = docRef.current;
            const box = scrollRef.current;
            if (!doc || !box) return;
            const p = await doc.getPage(1);
            const base = p.getViewport({ scale: 1, rotation });
            const styles = getComputedStyle(box);
            const padX = parseFloat(styles.paddingLeft) + parseFloat(styles.paddingRight);
            const padY = parseFloat(styles.paddingTop) + parseFloat(styles.paddingBottom);
            const availW = box.clientWidth - padX;
            const availH = box.clientHeight - padY;
            const next =
                mode === "width"
                    ? availW / base.width
                    : Math.min(availW / base.width, availH / base.height);
            if (Number.isFinite(next) && next > 0) {
                setZoom(Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, next)));
            }
        },
        [rotation],
    );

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
                // Read the bytes HERE and hand pdf.js `data`, never `url`.
                // pdf.js fetches a `url` from inside its Web Worker, and a
                // blob: URL minted on the main thread is not retrievable there —
                // it fails with "Unexpected server response (0)", which is what
                // reached the user as "Failed to load PDF". The bytes are
                // already local anyway, so this also avoids a second fetch.
                const buf = await (await fetch(url)).arrayBuffer();
                const doc = await pdfjs.getDocument({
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

    // hold the fit as the pane resizes (sidebar toggle, window, drawer)
    useEffect(() => {
        if (!fit) return;
        const box = scrollRef.current;
        if (!box) return;
        void applyFit(fit);
        const ro = new ResizeObserver(() => void applyFit(fit));
        ro.observe(box);
        return () => ro.disconnect();
    }, [fit, applyFit, numPages, sidebar]);

    // keyboard: the viewer should work without touching the toolbar
    useEffect(() => {
        const el = scrollRef.current;
        if (!el) return;
        const onKey = (e: KeyboardEvent) => {
            if (e.target instanceof HTMLInputElement) return;
            const step = () => el.clientHeight * 0.9;
            switch (e.key) {
                case "ArrowRight":
                case "PageDown":
                    e.preventDefault();
                    el.scrollBy({ top: step(), behavior: "smooth" });
                    break;
                case "ArrowLeft":
                case "PageUp":
                    e.preventDefault();
                    el.scrollBy({ top: -step(), behavior: "smooth" });
                    break;
                case "Home":
                    e.preventDefault();
                    el.scrollTo({ top: 0, behavior: "smooth" });
                    break;
                case "End":
                    e.preventDefault();
                    el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
                    break;
                case "+":
                case "=":
                    e.preventDefault();
                    stepZoom(1);
                    break;
                case "-":
                    e.preventDefault();
                    stepZoom(-1);
                    break;
                default:
                    break;
            }
        };
        el.addEventListener("keydown", onKey);
        return () => el.removeEventListener("keydown", onKey);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [numPages]);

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
        setFit(null); // an explicit zoom wins until a fit is chosen again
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

    /** Print WITHOUT handing the file to a browser PDF plugin.
     *
     *  Re-renders every page at print resolution into a hidden container that
     *  only @media print reveals, then asks the browser to print this document.
     *  Nothing external is involved: no plugin, no viewer, no new tab. The
     *  re-render matters — the on-screen canvases are sized for the viewport,
     *  and printing those would look soft on paper.
     */
    async function print() {
        const doc = docRef.current;
        if (!doc || printing) return;
        setPrinting(true);
        const host = document.createElement("div");
        host.className = "fdv-print";
        try {
            for (let n = 1; n <= doc.numPages; n += 1) {
                const p = await doc.getPage(n);
                const base = p.getViewport({ scale: 1, rotation });
                // ~150dpi against a nominal 96dpi CSS page, capped so a large
                // document cannot exhaust memory building the print copy.
                const scale = Math.min(2.5, Math.max(1.5, PRINT_TARGET_WIDTH / base.width));
                const viewport = p.getViewport({ scale, rotation });
                const canvas = document.createElement("canvas");
                canvas.width = Math.floor(viewport.width);
                canvas.height = Math.floor(viewport.height);
                const ctx = canvas.getContext("2d");
                if (!ctx) continue;
                await p.render({ canvasContext: ctx, viewport }).promise;
                const img = document.createElement("img");
                img.className = "fdv-print-page";
                img.src = canvas.toDataURL("image/png");
                host.appendChild(img);
            }
            document.body.appendChild(host);
            // Let the images lay out before the print dialog snapshots the page.
            await new Promise((r) => window.setTimeout(r, 50));
            window.print();
        } catch {
            /* nothing to print; the download button still works */
        } finally {
            host.remove();
            setPrinting(false);
        }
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
                    <button
                        type="button"
                        className="fdv-btn fdv-btn--text"
                        onClick={() => setFit("width")}
                        aria-pressed={fit === "width"}
                        aria-label={messages.fitWidth}
                        title={messages.fitWidth}
                    >
                        ↔
                    </button>
                    <button
                        type="button"
                        className="fdv-btn fdv-btn--text"
                        onClick={() => setFit("page")}
                        aria-pressed={fit === "page"}
                        aria-label={messages.fitPage}
                        title={messages.fitPage}
                    >
                        ⤢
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
                <button
                    type="button"
                    className="fdv-btn"
                    onClick={() => void print()}
                    disabled={printing || !numPages}
                    aria-label={messages.print}
                >
                    ⎙
                </button>
            </div>

            <div className="fdv-body">
                <aside className="fdv-sidebar" ref={thumbsRef} aria-label={messages.thumbnails} />
                <div className="fdv-scroll" ref={scrollRef} tabIndex={0} role="document" aria-label={name}>
                    {loading && <div className="fdv-status"><span className="doc-view-spinner" aria-hidden="true" /></div>}
                    {error && !loading && <div className="fdv-status"><p className="doc-view-error">{error}</p></div>}
                    <div className="fdv-pages" ref={pagesRef} />
                </div>
            </div>
        </div>
    );
}
