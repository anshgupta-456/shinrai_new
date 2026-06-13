"use client";

/**
 * FileViewer — per-format original-document viewer (P9, task: "file displaying
 * as per the file format or a general display for all").
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * PDF/images → real rendered pages (sidecar /render via the BE, ns-gated) with
 * page navigation. Text-ish formats → inline text. Records (minutes/grade/
 * exam/transcript) → their payload from meta. Everything else → a general
 * facts card + "ask SHINRAI about it" deep link.
 */
import { Markdown } from "@/components/trace/Markdown";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import {
    getFileContent,
    getFilePage,
    getFileText,
    type FileRow,
    type PageImage,
} from "@/lib/coreClient";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

const RENDERABLE = /\.(pdf|png|jpe?g|gif|webp|tiff?)$/i;
const TEXTUAL = /\.(txt|md|csv|json|log)$/i;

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

export function FileViewer({ row, onClose }: { row: FileRow; onClose: () => void }) {
    const { session, product, messages } = useApp();
    const [page, setPage] = useState(1);
    const [img, setImg] = useState<PageImage | null>(null);
    const [text, setText] = useState<string | null>(null);
    const [extracted, setExtracted] = useState<string | null>(null);
    const [unavailable, setUnavailable] = useState(false);
    const urlRef = useRef<string | null>(null);
    const meta = metaOf(row);
    const hasBlob = typeof meta.blob_ext === "string";
    const renderable = hasBlob && RENDERABLE.test(String(meta.blob_ext));
    const textual = hasBlob && TEXTUAL.test(String(meta.blob_ext));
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
     * ingested → fall back to the GBrain-extracted text instead of showing blank. */
    const extractable =
        !renderable && !textual && !recordMd && (chunksIndexed > 0 || hasBlob);

    useEffect(() => {
        setPage(1);
        setImg(null);
        setText(null);
        setExtracted(null);
        setUnavailable(false);
    }, [row.file_id]);

    useEffect(() => {
        if (!session) return;
        const opts = { token: session.token, product };
        let cancelled = false;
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
        } else if (textual) {
            void getFileContent(opts, row.file_id).then(async (b) => {
                if (cancelled) return;
                if (!b) {
                    setUnavailable(true);
                    return;
                }
                setText((await b.text()).slice(0, 100_000));
            });
        } else if (extractable) {
            void getFileText(opts, row.file_id).then((t) => {
                if (cancelled) return;
                if (t === null || t === "") {
                    setUnavailable(true);
                    return;
                }
                setExtracted(t.slice(0, 100_000));
            });
        }
        return () => {
            cancelled = true;
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [row.file_id, page, renderable, textual, extractable, session?.token, product]);

    useEffect(
        () => () => {
            if (urlRef.current) URL.revokeObjectURL(urlRef.current);
        },
        [],
    );

    return (
        <div className="shinrai-card flex h-full min-h-0 flex-col">
            <header className="flex items-center justify-between gap-2 border-b border-[var(--line)] px-4 py-3">
                <h2 className="font-display min-w-0 truncate text-base font-semibold">
                    {displayName(row)}
                </h2>
                <div className="flex shrink-0 items-center gap-1">
                    {img && img.pageCount > 1 && (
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
                {renderable && img && (
                    /* eslint-disable-next-line @next/next/no-img-element */
                    <img
                        src={img.url}
                        alt={displayName(row)}
                        className="block w-full rounded border border-[var(--line)]"
                    />
                )}
                {renderable && !img && !unavailable && (
                    <div className="space-y-2" aria-hidden="true">
                        <div className="shinrai-skeleton h-4 w-32" />
                        <div className="shinrai-skeleton aspect-[4/3] w-full rounded-lg" />
                    </div>
                )}
                {textual && text !== null && (
                    <pre className="text-xs leading-relaxed whitespace-pre-wrap">{text}</pre>
                )}
                {recordMd && !renderable && !textual && (
                    <Markdown
                        content={recordMd}
                        citations={[]}
                        activeRef={null}
                        onCitationClick={() => undefined}
                    />
                )}
                {extractable && extracted !== null && (
                    <div className="space-y-2">
                        <p className="text-xs text-[var(--color-muted)]">
                            {messages.extractedTextNote}
                        </p>
                        <pre className="text-xs leading-relaxed whitespace-pre-wrap">
                            {extracted}
                        </pre>
                    </div>
                )}
                {extractable && extracted === null && !unavailable && (
                    <div className="space-y-2" aria-hidden="true">
                        <div className="shinrai-skeleton h-4 w-40" />
                        <div className="shinrai-skeleton h-3 w-full" />
                        <div className="shinrai-skeleton h-3 w-5/6" />
                        <div className="shinrai-skeleton h-3 w-4/6" />
                    </div>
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
