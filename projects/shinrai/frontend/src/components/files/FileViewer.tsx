"use client";

/**
 * FileViewer — per-format original-document viewer (P9, task: "file displaying
 * as per the file format or a general display for all").
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Two view modes (toggle in the header, default = Original):
 *  • Original — PDF/image → real rendered pages (sidecar /render via the BE,
 *    ns-gated) with page navigation; office/text → a FAITHFUL structured
 *    preview (paragraphs + real tables) via the sidecar /preview lane
 *    (python-docx/openpyxl/csv — NOT flat text).
 *  • Extracted text — the GBrain-extracted concatenated chunk text.
 * Records (minutes/grade/exam/transcript) → their payload from meta.
 * Everything else → a general facts card + "ask SHINRAI about it" deep link.
 */
import { Markdown } from "@/components/trace/Markdown";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import {
    getFileContent,
    getFilePage,
    getFilePreview,
    getFileText,
    type FilePreview,
    type FileRow,
    type PageImage,
} from "@/lib/coreClient";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

const RENDERABLE = /\.(pdf|png|jpe?g|gif|webp|tiff?)$/i;
const IMAGE = /\.(png|jpe?g|gif|webp|tiff?)$/i;
const TEXTUAL = /\.(txt|md|csv|json|log)$/i;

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
        <div className="space-y-3">
            {preview.blocks.map((block, i) => {
                if (block.kind === "sheet_heading") {
                    return (
                        <h3
                            key={i}
                            className="pt-2 text-xs font-semibold tracking-wide text-[var(--color-muted)] uppercase"
                        >
                            {block.text}
                        </h3>
                    );
                }
                if (block.kind === "table" && block.rows) {
                    return (
                        <div
                            key={i}
                            className="overflow-x-auto rounded-md border border-[var(--line)]"
                        >
                            <table className="min-w-full text-xs">
                                <thead>
                                    <tr className="bg-[var(--surface-2,var(--surface))] font-medium">
                                        {(block.rows[0] ?? []).map((cell, ci) => (
                                            <th
                                                key={ci}
                                                className="px-2 py-1.5 text-left break-words whitespace-pre-wrap"
                                            >
                                                {cell}
                                            </th>
                                        ))}
                                    </tr>
                                </thead>
                                <tbody>
                                    {block.rows.slice(1).map((r, ri) => (
                                        <tr key={ri} className="border-t border-[var(--line)]">
                                            {r.map((cell, ci) => (
                                                <td
                                                    key={ci}
                                                    className="px-2 py-1.5 text-left break-words whitespace-pre-wrap"
                                                >
                                                    {cell}
                                                </td>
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
                            <pre
                                key={i}
                                className="rounded-md border border-[var(--line)] p-3 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap"
                            >
                                {block.text}
                            </pre>
                        );
                    }
                    return (
                        <p key={i} className="text-sm leading-relaxed">
                            {block.text}
                        </p>
                    );
                }
                return null;
            })}
        </div>
    );
}

export function FileViewer({ row, onClose }: { row: FileRow; onClose: () => void }) {
    const { session, product, messages } = useApp();
    const [page, setPage] = useState(1);
    const [img, setImg] = useState<PageImage | null>(null);
    const [text, setText] = useState<string | null>(null);
    const [preview, setPreview] = useState<FilePreview | null>(null);
    const [extracted, setExtracted] = useState<string | null>(null);
    const [unavailable, setUnavailable] = useState(false);
    const [mode, setMode] = useState<ViewMode>("original");
    const urlRef = useRef<string | null>(null);
    const meta = metaOf(row);
    const hasBlob = typeof meta.blob_ext === "string";
    const blobExt = String(meta.blob_ext ?? "");
    const renderable = hasBlob && RENDERABLE.test(blobExt);
    const isImage = hasBlob && IMAGE.test(blobExt);
    const textual = hasBlob && TEXTUAL.test(blobExt);
    const recordMd =
        typeof meta.minutes_md === "string"
            ? meta.minutes_md
            : typeof meta.feedback === "string"
              ? meta.feedback
              : null;
    const chunksIndexed =
        typeof meta.chunks_indexed === "number" ? meta.chunks_indexed : 0;
    const pageCount = typeof meta.page_count === "number" ? meta.page_count : null;
    /* Non-rendered, non-textual, non-record docs (docx/xlsx/etc.) that WERE
     * ingested → faithful original preview (and extracted-text fallback). */
    const extractable =
        !renderable && !textual && !recordMd && (chunksIndexed > 0 || hasBlob);
    /* Office/text docs get a structured "original" preview via /preview. */
    const previewable = (textual || extractable) && !recordMd;
    /* Extracted-text view is plausible for anything ingested or with a blob
     * that's not a pure image (images have no meaningful text extraction). */
    const hasExtractedView = !recordMd && !isImage && (chunksIndexed > 0 || textual || extractable);
    /* The toggle shows only when BOTH an original AND an extracted view exist:
     * an ingested office/text doc, or a renderable PDF. Pure images → original only. */
    const showToggle = hasExtractedView && (renderable || previewable);

    useEffect(() => {
        setPage(1);
        setImg(null);
        setText(null);
        setPreview(null);
        setExtracted(null);
        setUnavailable(false);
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
                    return;
                }
                setExtracted(t.slice(0, 100_000));
            });
            return () => {
                cancelled = true;
            };
        }

        // Original mode.
        if (renderable) {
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
                    /* No structured original — fall back to the inline raw text for
                     * textual formats, else mark unavailable (extracted-text tab still works). */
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
    }, [row.file_id, page, mode, renderable, previewable, textual, session?.token, product]);

    useEffect(
        () => () => {
            if (urlRef.current) URL.revokeObjectURL(urlRef.current);
        },
        [],
    );

    const loadingOriginal =
        mode === "original" &&
        !unavailable &&
        ((renderable && !img) || (previewable && preview === null && text === null));
    const loadingExtracted = mode === "extracted" && extracted === null && !unavailable;

    return (
        <div className="shinrai-card flex h-full min-h-0 flex-col">
            <header className="flex items-center justify-between gap-2 border-b border-[var(--line)] px-4 py-3">
                <h2 className="font-display min-w-0 truncate text-base font-semibold">
                    {displayName(row)}
                </h2>
                <div className="flex shrink-0 items-center gap-1">
                    {showToggle && (
                        <div
                            role="tablist"
                            aria-label="view mode"
                            className="mr-1 flex items-center gap-0.5 rounded-md border border-[var(--line)] p-0.5"
                        >
                            <button
                                type="button"
                                role="tab"
                                aria-selected={mode === "original"}
                                className={`shinrai-btn px-2 text-xs ${mode === "original" ? "shinrai-btn-primary" : "shinrai-btn-ghost"}`}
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
                                className={`shinrai-btn px-2 text-xs ${mode === "extracted" ? "shinrai-btn-primary" : "shinrai-btn-ghost"}`}
                                onClick={() => {
                                    setUnavailable(false);
                                    setMode("extracted");
                                }}
                            >
                                {messages.viewExtracted}
                            </button>
                        </div>
                    )}
                    {mode === "original" && img && img.pageCount > 1 && (
                        <span className="mr-1 flex items-center gap-1 text-xs text-[var(--color-muted)]">
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-ghost px-2"
                                disabled={page <= 1}
                                aria-label="previous page"
                                onClick={() => setPage((p) => p - 1)}
                            >
                                ◀
                            </button>
                            <span className="tabular">
                                {page} / {pageCount ?? img.pageCount}
                            </span>
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-ghost px-2"
                                disabled={page >= img.pageCount}
                                aria-label="next page"
                                onClick={() => setPage((p) => p + 1)}
                            >
                                ▶
                            </button>
                        </span>
                    )}
                    <button
                        type="button"
                        aria-label={messages.close}
                        className="shinrai-btn shinrai-btn-ghost px-2 text-xs"
                        onClick={onClose}
                    >
                        ×
                    </button>
                </div>
            </header>
            <div className="min-h-0 flex-1 overflow-y-auto p-4">
                {mode === "original" && renderable && img && (
                    /* eslint-disable-next-line @next/next/no-img-element */
                    <img
                        src={img.url}
                        alt={displayName(row)}
                        className="block w-full rounded border border-[var(--line)]"
                    />
                )}
                {mode === "original" && previewable && preview && (
                    <OfficePreview preview={preview} />
                )}
                {mode === "original" && previewable && !preview && text !== null && (
                    <pre className="text-xs leading-relaxed whitespace-pre-wrap">{text}</pre>
                )}
                {loadingOriginal && (
                    <div className="space-y-2" aria-hidden="true">
                        <div className="shinrai-skeleton h-4 w-32" />
                        <div className="shinrai-skeleton aspect-[4/3] w-full rounded-lg" />
                    </div>
                )}
                {mode === "extracted" && extracted !== null && (
                    <div className="space-y-2">
                        <p className="text-xs text-[var(--color-muted)]">
                            {messages.extractedTextNote}
                        </p>
                        <pre className="text-xs leading-relaxed whitespace-pre-wrap">
                            {extracted}
                        </pre>
                    </div>
                )}
                {loadingExtracted && (
                    <div className="space-y-2" aria-hidden="true">
                        <div className="shinrai-skeleton h-4 w-40" />
                        <div className="shinrai-skeleton h-3 w-full" />
                        <div className="shinrai-skeleton h-3 w-5/6" />
                        <div className="shinrai-skeleton h-3 w-4/6" />
                    </div>
                )}
                {recordMd && !renderable && !textual && (
                    <Markdown
                        content={recordMd}
                        citations={[]}
                        activeRef={null}
                        onCitationClick={() => undefined}
                    />
                )}
                {((!hasBlob && !recordMd && !extractable) || unavailable) && (
                    <div className="space-y-3 text-sm">
                        <p className="text-[var(--color-muted)]">{messages.noPreview}</p>
                        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
                            <dt className="text-[var(--color-muted)]">{messages.fileKind}</dt>
                            <dd>{row.kind}</dd>
                            <dt className="text-[var(--color-muted)]">{messages.fileSize}</dt>
                            <dd className="tabular">{row.size_bytes} B</dd>
                            <dt className="text-[var(--color-muted)]">{messages.fileDate}</dt>
                            <dd className="tabular">{row.created_at}</dd>
                        </dl>
                        <Link
                            className="shinrai-btn shinrai-btn-ghost text-xs"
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
