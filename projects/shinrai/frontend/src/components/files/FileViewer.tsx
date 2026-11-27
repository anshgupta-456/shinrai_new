"use client";

/**
 * FileViewer — per-format original-document viewer (P9, task: "file displaying
 * as per the file format or a general display for all").
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Two view modes (toggle in the header, default = Original):
 *  • Original — PDF → stored bytes in the browser PDF viewer; images → sidecar
 *    /render pages (ns-gated) with page navigation; office/text → a FAITHFUL
 *    structured preview (paragraphs + real tables) via the sidecar /preview lane
 *    (python-docx/openpyxl/csv — NOT flat text).
 *  • Extracted text — the GBrain-extracted concatenated chunk text.
 * Records (minutes/grade/exam/transcript) → their payload from meta.
 * Everything else → a general facts card + "ask SHINRAI about it" deep link.
 */
import { Markdown } from "@/components/trace/Markdown";
import { transcriptDocName } from "@/lib/filesShown";
import { SkeletonFilePage } from "@/components/ui/Skeleton";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import { canReread, failedChip, isBeingRead, parseFileQuality, qualityChip } from "@/lib/fileQuality";
import { fileHasExtractedView } from "@/lib/fileExtractedView";
import {
    getFileContent,
    getFilePage,
    getFilePdf,
    getFilePreview,
    getFileText,
    type FilePreview,
    type FileRow,
    type PageImage,
} from "@/lib/coreClient";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { FileDocViewer } from "@/components/files/FileDocViewer";
import { AddToProject } from "@/components/projects/AddToProject";

const RENDERABLE = /\.(pdf|png|jpe?g|gif|webp|tiff?)$/i;
const IMAGE = /\.(png|jpe?g|gif|webp|tiff?)$/i;
const TEXTUAL = /\.(txt|md|csv|json|log)$/i;
// Formats the ingest sidecar can render to PDF for a faithful preview. Mirrors
// ingest/shinrai_ingest/office_pdf.py and routes/files.ts OFFICE_CONVERTIBLE.
const OFFICE = /\.(pptx?|odp|docx?|odt|rtf|xlsx?|ods|csv|tsv)$/i;

/** `blob_ext` is stored with a leading dot; filename fallback has one too. */
function originalExt(row: FileRow, meta: Record<string, unknown>): string {
    const fromMeta = typeof meta.blob_ext === "string" ? meta.blob_ext.trim() : "";
    const fromName = row.name.includes(".") ? row.name.slice(row.name.lastIndexOf(".")) : "";
    const raw = (fromMeta || fromName).toLowerCase();
    if (!raw) return "";
    return raw.startsWith(".") ? raw : `.${raw}`;
}

type ViewMode = "original" | "extracted";

function metaOf(row: FileRow): Record<string, unknown> {
    try {
        return JSON.parse(row.meta || "{}") as Record<string, unknown>;
    } catch {
        return {};
    }
}

/** Records store their human title inside meta — never show raw record keys. */
export function displayName(row: FileRow): string {
    const doc = transcriptDocName(row);
    if (doc !== null) return doc;
    const m = metaOf(row);
    if (typeof m.title === "string" && m.title) return m.title;
    if (typeof m.meeting_title === "string" && m.meeting_title) return m.meeting_title;
    return row.name;
}

/** The structured office/text block renderer — modeled on internal-rag's
 *  OriginalFilePreview. paragraph → <p> (or <pre> for plain-text kind),
 *  table → <table> with a header row, sheet_heading → a bold sheet label. */
function OfficePreview({ preview }: { preview: FilePreview }) {
    return (
        <div className="files-office-preview">
            {preview.blocks.map((block, i) => {
                if (block.kind === "sheet_heading") {
                    return (
                        <h3 key={i} className="files-sheet-heading">
                            {block.text}
                        </h3>
                    );
                }
                if (block.kind === "table" && block.rows) {
                    return (
                        <div key={i} className="files-preview-table-wrap">
                            <table className="files-preview-table">
                                <thead>
                                    <tr>
                                        {(block.rows[0] ?? []).map((cell, ci) => (
                                            <th key={ci}>{cell}</th>
                                        ))}
                                    </tr>
                                </thead>
                                <tbody>
                                    {block.rows.slice(1).map((r, ri) => (
                                        <tr key={ri}>
                                            {r.map((cell, ci) => (
                                                <td key={ci}>{cell}</td>
                                            ))}
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    );
                }
                if (block.kind === "paragraph" && block.text) {
                    if (preview.preview_kind === "text") {
                        return (
                            <pre key={i} className="files-text-block">
                                {block.text}
                            </pre>
                        );
                    }
                    return (
                        <p key={i} className="files-paragraph">
                            {block.text}
                        </p>
                    );
                }
                return null;
            })}
        </div>
    );
}

export function FileViewer({
    row,
    onClose,
    onReread,
    rereading = false,
    weakPageVision = false,
}: {
    row: FileRow;
    onClose: () => void;
    /** "Read again" — offered only for a document that extracted poorly (lib/fileQuality.ts canReread). */
    onReread?: () => void;
    rereading?: boolean;
    /** The BE's vision lane is on: weak (low-confidence) pages can be re-read by the vision model, so Read again can help them. */
    weakPageVision?: boolean;
}) {
    const { session, product, messages, locale } = useApp();
    const [page, setPage] = useState(1);
    const [img, setImg] = useState<PageImage | null>(null);
    const [text, setText] = useState<string | null>(null);
    const [preview, setPreview] = useState<FilePreview | null>(null);
    const [extracted, setExtracted] = useState<string | null>(null);
    const [pdfUrl, setPdfUrl] = useState<string | null>(null);
    const [unavailable, setUnavailable] = useState(false);
    // Set when the converted-PDF fetch fails (no LibreOffice on the host, or a
    // document it cannot read) so the viewer degrades to the parsed preview.
    const [officeFailed, setOfficeFailed] = useState(false);
    const [mode, setMode] = useState<ViewMode>("original");
    const [extractedGen, setExtractedGen] = useState(0);
    const urlRef = useRef<string | null>(null);
    const meta = metaOf(row);
    const blobExt = originalExt(row, meta);
    const hasBlob = typeof meta.blob_ext === "string" && meta.blob_ext.length > 0;
    const renderable = RENDERABLE.test(blobExt);
    const isPdf = blobExt === ".pdf";
    const isImage = IMAGE.test(blobExt);
    // An office document is SHOWN as its LibreOffice render (same pdf.js viewer
    // as PDFs). If the host has no converter the BE answers 503 and we fall
    // back to the reconstructed preview rather than an empty frame.
    const isOffice = hasBlob && !isPdf && OFFICE.test(blobExt);
    const textual = hasBlob && TEXTUAL.test(blobExt);
    const recordMd =
        typeof meta.minutes_md === "string"
            ? meta.minutes_md
            : typeof meta.feedback === "string"
              ? meta.feedback
              : null;
    const chunksIndexed =
        typeof meta.chunks_indexed === "number"
            ? meta.chunks_indexed
            : Number(meta.chunks_indexed) || 0;
    const pageCount = typeof meta.page_count === "number" ? meta.page_count : null;
    const quality = qualityChip(parseFileQuality(meta), locale === "ja") ?? failedChip(meta, locale === "ja");
    const extractable =
        !renderable && !textual && !recordMd && (chunksIndexed > 0 || hasBlob);
    const previewable = (textual || extractable) && !recordMd;
    const hasExtractedView = fileHasExtractedView(row);
    const showToggle = hasExtractedView && (renderable || previewable);

    const copy = useMemo(
        () => ({
            viewMode: locale === "ja" ? "表示モード" : "View mode",
            prevPage: locale === "ja" ? "前のページ" : "Previous page",
            nextPage: locale === "ja" ? "次のページ" : "Next page",
            pageOf: (p: number, total: number) =>
                locale === "ja" ? `${p} / ${total} ページ` : `Page ${p} of ${total}`,
            loadingOriginal: locale === "ja" ? "原本を読み込み中…" : "Loading original…",
            loadingExtracted: locale === "ja" ? "抽出テキストを読み込み中…" : "Loading extracted text…",
            noExtracted:
                locale === "ja"
                    ? "抽出テキストはまだありません。"
                    : "No extracted text is available yet.",
            noPreview:
                locale === "ja"
                    ? "このファイルのプレビューは利用できません。"
                    : "Preview is not available for this file.",
            reread: locale === "ja" ? "もう一度読み取る" : "Read again",
            rereading: locale === "ja" ? "再読み取り中…" : "Reading again…",
            indexedNote: (n: number) =>
                locale === "ja"
                    ? `${n}チャンクがナレッジベースに索引されています。`
                    : `${n} chunk${n === 1 ? "" : "s"} indexed in the knowledge base.`,
        }),
        [locale],
    );

    useEffect(() => {
        setPage(1);
        setImg(null);
        setText(null);
        setPreview(null);
        setExtracted(null);
        setPdfUrl(null);
        setUnavailable(false);
        setOfficeFailed(false);
        setExtractedGen(0);
        setMode("original");
    }, [row.file_id]);

    useEffect(() => {
        if (!session) return;
        const opts = { token: session.token, product };
        let cancelled = false;

        if (mode === "extracted") {
            void getFileText(opts, row.file_id).then((t) => {
                if (cancelled) return;
                if (t === null || t === "") {
                    setUnavailable(true);
                    setExtracted(null);
                    return;
                }
                setUnavailable(false);
                setExtracted(t.slice(0, 100_000));
            });
            return () => {
                cancelled = true;
            };
        }

        if (mode === "original" && (isPdf || isOffice)) {
            // Both land in the browser's own PDF viewer: PDFs as stored, office
            // documents as their LibreOffice render. One viewer, one set of
            // controls (thumbnails, page nav, download, print).
            const loadPdf = isPdf ? getFileContent : getFilePdf;
            void loadPdf(opts, row.file_id).then((b) => {
                if (cancelled) return;
                if (!b) {
                    // No converter on the host (503) → fall back to the parsed
                    // preview; a missing PDF is simply unavailable.
                    if (isOffice) setOfficeFailed(true);
                    else setUnavailable(true);
                    return;
                }
                const typed =
                    b.type && b.type !== "application/octet-stream"
                        ? b
                        : new Blob([b], { type: "application/pdf" });
                if (urlRef.current) URL.revokeObjectURL(urlRef.current);
                const url = URL.createObjectURL(typed);
                urlRef.current = url;
                setPdfUrl(url);
            });
        } else if (renderable) {
            void getFilePage(opts, row.file_id, page).then((r) => {
                if (cancelled || !r) {
                    if (r) URL.revokeObjectURL(r.url);
                    if (!cancelled && !r) setUnavailable(true);
                    return;
                }
                if (urlRef.current) URL.revokeObjectURL(urlRef.current);
                urlRef.current = r.url;
                setImg(r);
            });
        } else if (previewable) {
            void getFilePreview(opts, row.file_id).then((p) => {
                if (cancelled) return;
                if (!p || p.preview_kind === "unsupported" || p.blocks.length === 0) {
                    if (textual) {
                        void getFileContent(opts, row.file_id).then(async (b) => {
                            if (cancelled) return;
                            if (!b) {
                                setUnavailable(true);
                                return;
                            }
                            setText((await b.text()).slice(0, 100_000));
                        });
                    } else {
                        setUnavailable(true);
                    }
                    return;
                }
                setPreview(p);
            });
        }
        return () => {
            cancelled = true;
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [row.file_id, row.meta, page, mode, extractedGen, renderable, previewable, textual, isPdf, hasBlob, session?.token, product]);

    useEffect(
        () => () => {
            if (urlRef.current) URL.revokeObjectURL(urlRef.current);
        },
        [],
    );

    const loadingOriginal =
        mode === "original" &&
        !unavailable &&
        !recordMd &&
        (((isPdf || (isOffice && !officeFailed)) && !pdfUrl) ||
            (renderable && !isPdf && !img) ||
            (previewable && preview === null && text === null));
    const loadingExtracted = mode === "extracted" && extracted === null && !unavailable;
    const totalPages = pageCount ?? img?.pageCount ?? 1;

    return (
        <div className="files-viewer shinrai-card flex h-full min-h-0 flex-col">
            <header className="files-viewer-header">
                <div className="files-viewer-title-wrap">
                    <h2 className="files-viewer-title">{displayName(row)}</h2>
                    {chunksIndexed > 0 && (
                        <p className="files-viewer-indexed">{copy.indexedNote(chunksIndexed)}</p>
                    )}
                    {quality && (
                        <p
                            className="files-viewer-indexed"
                            data-quality={quality.kind}
                            title={quality.label}
                        >
                            {quality.label}
                            {onReread && (canReread(meta, { weakPageVision }) || rereading) && (
                                <>
                                    {" · "}
                                    <button
                                        type="button"
                                        className="underline underline-offset-2 disabled:opacity-60"
                                        onClick={onReread}
                                        disabled={rereading || isBeingRead(meta)}
                                        data-testid="reread-file"
                                    >
                                        {rereading || isBeingRead(meta) ? copy.rereading : copy.reread}
                                    </button>
                                </>
                            )}
                        </p>
                    )}
                </div>
                <div className="files-viewer-controls">
                    {showToggle && (
                        <div
                            role="tablist"
                            aria-label={copy.viewMode}
                            className="files-view-toggle"
                        >
                            <button
                                type="button"
                                role="tab"
                                aria-selected={mode === "original"}
                                className={`files-view-tab ${mode === "original" ? "files-view-tab-active" : ""}`}
                                onClick={() => {
                                    setUnavailable(false);
                                    setMode("original");
                                }}
                            >
                                {messages.viewOriginal}
                            </button>
                            <button
                                type="button"
                                role="tab"
                                aria-selected={mode === "extracted"}
                                className={`files-view-tab ${mode === "extracted" ? "files-view-tab-active" : ""}`}
                                onClick={() => {
                                    setUnavailable(false);
                                    setExtracted(null);
                                    setExtractedGen((n) => n + 1);
                                    setMode("extracted");
                                }}
                            >
                                {messages.viewExtracted}
                            </button>
                        </div>
                    )}
                    {mode === "original" && img && totalPages > 1 && (
                        <nav className="files-page-nav" aria-label={copy.viewMode}>
                            <button
                                type="button"
                                className="files-page-nav-btn"
                                disabled={page <= 1}
                                aria-label={copy.prevPage}
                                onClick={() => setPage((p) => p - 1)}
                            >
                                ‹
                            </button>
                            <span className="files-page-nav-label tabular">
                                {copy.pageOf(page, totalPages)}
                            </span>
                            <button
                                type="button"
                                className="files-page-nav-btn"
                                disabled={page >= totalPages}
                                aria-label={copy.nextPage}
                                onClick={() => setPage((p) => p + 1)}
                            >
                                ›
                            </button>
                        </nav>
                    )}
                    {product === "corporate" && <AddToProject kind="file" id={row.file_id} title={row.name} />}
                    <button
                        type="button"
                        aria-label={messages.close}
                        className="files-viewer-close shinrai-btn shinrai-btn-ghost"
                        onClick={onClose}
                    >
                        ×
                    </button>
                </div>
            </header>
            <div className="files-viewer-body min-h-0 flex-1 overflow-y-auto">
                {mode === "original" && (isPdf || (isOffice && !officeFailed)) && pdfUrl && (
                    /* No browser PDF plugin: its chrome lives inside the iframe
                       where our CSS cannot reach, so the app ended in Chrome
                       grey. We draw the pages and keep the same controls —
                       thumbnails, page box, zoom, rotate, download, print. */
                    <FileDocViewer url={pdfUrl} name={displayName(row)} />
                )}
                {mode === "original" && renderable && !isPdf && img && (
                    /* eslint-disable-next-line @next/next/no-img-element */
                    <img
                        src={img.url}
                        alt={displayName(row)}
                        className="files-page-image"
                    />
                )}
                {mode === "original" && previewable && preview && (!isOffice || officeFailed) && (
                    <OfficePreview preview={preview} />
                )}
                {mode === "original" && previewable && !preview && text !== null && (
                    <pre className="files-text-block">{text}</pre>
                )}
                {loadingOriginal && (
                    <div role="status" aria-live="polite" aria-label={copy.loadingOriginal}>
                        <SkeletonFilePage pdf={(renderable || isPdf) && !isImage} />
                    </div>
                )}
                {mode === "extracted" && extracted !== null && (
                    <div className="files-extracted-wrap">
                        <p className="files-extracted-note">{messages.extractedTextNote}</p>
                        <pre className="files-extracted-text">{extracted}</pre>
                    </div>
                )}
                {loadingExtracted && (
                    <div role="status" aria-live="polite" aria-label={copy.loadingExtracted}>
                        <SkeletonFilePage pdf={false} />
                    </div>
                )}
                {recordMd && !renderable && !textual && (
                    <div className="files-record-md">
                        <Markdown
                            content={recordMd}
                            citations={[]}
                            activeRef={null}
                            onCitationClick={() => undefined}
                        />
                    </div>
                )}
                {mode === "extracted" && unavailable && (
                    <div className="files-viewer-empty">
                        <p>{copy.noExtracted}</p>
                    </div>
                )}
                {mode === "original" &&
                    ((!hasBlob && !recordMd && !extractable) || unavailable) &&
                    !loadingOriginal &&
                    !recordMd && (
                        <div className="files-viewer-empty">
                            <p>{copy.noPreview}</p>
                            <dl className="files-viewer-facts">
                                <dt>{messages.fileKind}</dt>
                                <dd>{row.kind}</dd>
                                <dt>{messages.fileSize}</dt>
                                <dd className="tabular">{row.size_bytes} B</dd>
                                <dt>{messages.fileDate}</dt>
                                <dd className="tabular">
                                    {new Date(row.created_at).toLocaleDateString(
                                        locale === "ja" ? "ja-JP" : "en-US",
                                    )}
                                </dd>
                            </dl>
                            <Link
                                className="shinrai-btn shinrai-btn-ghost files-ask-link"
                                href={`${productPath(product, "assistant")}?prefill=${encodeURIComponent(`${displayName(row)}: `)}`}
                            >
                                {messages.askAboutFile}
                            </Link>
                        </div>
                    )}
            </div>
        </div>
    );
}
