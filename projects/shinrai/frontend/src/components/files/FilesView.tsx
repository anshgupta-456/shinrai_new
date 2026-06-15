"use client";

/**
 * FilesView — FilesTable + UploadDropzone (P8·7 slice 2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * Upload → BE /agent/ingest (raw bytes; BE parses via the sidecar and indexes
 * GBrain itself) → "Ingested · N chunks" chip → row in the table.
 */
import { displayName } from "@/components/files/FileViewer";
import { useApp } from "@/lib/app-context";
import {
    deleteFile,
    ingestFile,
    listFiles,
    type FileRow,
} from "@/lib/coreClient";
import { SkeletonThreadList } from "@/components/ui/Skeleton";
import { useCallback, useEffect, useRef, useState } from "react";

function fmtBytes(n: number): string {
    if (n >= 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
    if (n >= 1024) return `${(n / 1024).toFixed(0)} KB`;
    return `${n} B`;
}

function chunksOf(row: FileRow): number | null {
    if (!row.meta) return null;
    try {
        const m = JSON.parse(row.meta) as { chunks_indexed?: number };
        return typeof m.chunks_indexed === "number" ? m.chunks_indexed : null;
    } catch {
        return null;
    }
}

export function FilesView({
    onSelect,
    kindFilter,
    initialFileId,
}: {
    onSelect?: (row: FileRow | null) => void;
    kindFilter?: string[];
    initialFileId?: string | null;
}) {
    const { session, product, locale, messages } = useApp();
    const [rows, setRows] = useState<FileRow[]>([]);
    const [loading, setLoading] = useState(true);
    const [selectedId, setSelectedId] = useState<string | null>(null);
    const [uploading, setUploading] = useState<string | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [dragOver, setDragOver] = useState(false);
    const fileInput = useRef<HTMLInputElement>(null);

    const opts = session ? { token: session.token, product } : null;

    const refresh = useCallback(async () => {
        if (!opts) return;
        setLoading(true);
        try {
            const all = await listFiles(opts);
            setRows(kindFilter ? all.filter((r) => kindFilter.includes(r.kind)) : all);
        } catch {
            setRows([]);
        } finally {
            setLoading(false);
        }
    }, [session, product, kindFilter?.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        void refresh();
    }, [refresh]);

    useEffect(() => {
        if (!initialFileId || rows.length === 0) return;
        const row = rows.find((r) => r.file_id === initialFileId);
        if (row) {
            setSelectedId(row.file_id);
            onSelect?.(row);
        }
    }, [initialFileId, rows, onSelect]);

    const upload = async (files: FileList | File[]) => {
        if (!opts) return;
        setError(null);
        for (const f of Array.from(files)) {
            setUploading(f.name);
            try {
                await ingestFile(opts, f, kindFilter?.[0]);
            } catch (err) {
                setError(err instanceof Error ? err.message : messages.ingestFailed);
            }
        }
        setUploading(null);
        void refresh();
    };

    const remove = async (fileId: string) => {
        if (!opts) return;
        await deleteFile(opts, fileId).catch(() => undefined);
        if (selectedId === fileId) {
            setSelectedId(null);
            onSelect?.(null);
        }
        void refresh();
    };

    return (
        <div className="space-y-4">
            <button
                type="button"
                className={`shinrai-card w-full border-2 border-dashed p-6 text-center text-sm transition ${
                    dragOver
                        ? "border-[var(--accent)] bg-[color-mix(in_srgb,var(--accent)_6%,transparent)]"
                        : "border-[var(--line)] text-[var(--color-muted)]"
                }`}
                onClick={() => fileInput.current?.click()}
                onDragOver={(e) => {
                    e.preventDefault();
                    setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                    e.preventDefault();
                    setDragOver(false);
                    void upload(e.dataTransfer.files);
                }}
            >
                {uploading ? `${messages.ingesting} ${uploading}…` : messages.dropFilesHint}
                <input
                    ref={fileInput}
                    type="file"
                    multiple
                    hidden
                    aria-label={messages.uploadFiles}
                    onChange={(e) => {
                        if (e.target.files) void upload(e.target.files);
                        e.target.value = "";
                    }}
                />
            </button>
            {error && <p className="text-sm text-[var(--color-danger)]">{error}</p>}
            {loading ? (
                <SkeletonThreadList count={5} />
            ) : rows.length === 0 ? (
                <p className="py-8 text-center text-sm text-[var(--color-muted)]">
                    {messages.noFiles}
                </p>
            ) : (
                <div className="shinrai-card overflow-x-auto">
                    <table className="w-full text-sm">
                        <thead>
                            <tr className="border-b border-[var(--line)] text-left text-xs text-[var(--color-muted)]">
                                <th className="px-4 py-2 font-medium">{messages.fileName}</th>
                                <th className="hidden px-4 py-2 font-medium sm:table-cell">
                                    {messages.fileKind}
                                </th>
                                <th className="hidden px-4 py-2 font-medium md:table-cell">
                                    {messages.fileSize}
                                </th>
                                <th className="hidden px-4 py-2 font-medium md:table-cell">
                                    {messages.fileDate}
                                </th>
                                <th className="px-4 py-2" />
                            </tr>
                        </thead>
                        <tbody className="stagger-in">
                            {rows.map((r) => {
                                const chunks = chunksOf(r);
                                return (
                                    <tr
                                        key={r.file_id}
                                        className={`cursor-pointer border-b border-[var(--line)] last:border-0 ${
                                            selectedId === r.file_id
                                                ? "bg-[color-mix(in_srgb,var(--accent)_8%,transparent)]"
                                                : "hover:bg-[color-mix(in_srgb,var(--line)_30%,transparent)]"
                                        }`}
                                        onClick={() => {
                                            setSelectedId(r.file_id);
                                            onSelect?.(r);
                                        }}
                                    >
                                        <td className="px-4 py-2.5">
                                            <span className="font-medium">{displayName(r)}</span>
                                            {chunks !== null && (
                                                <span className="ml-2 rounded-full bg-[color-mix(in_srgb,var(--color-success)_12%,transparent)] px-2 py-0.5 text-xs text-[var(--color-success)]">
                                                    {messages.ingested} · {chunks}{" "}
                                                    {chunks === 1 ? messages.chunk : messages.chunks}
                                                </span>
                                            )}
                                        </td>
                                        <td className="hidden px-4 py-2.5 text-[var(--color-muted)] sm:table-cell">
                                            {r.kind}
                                        </td>
                                        <td className="tabular hidden px-4 py-2.5 text-[var(--color-muted)] md:table-cell">
                                            {fmtBytes(r.size_bytes)}
                                        </td>
                                        <td className="tabular hidden px-4 py-2.5 text-[var(--color-muted)] md:table-cell">
                                            {new Date(r.created_at).toLocaleDateString(
                                                locale === "ja" ? "ja-JP" : "en-US",
                                            )}
                                        </td>
                                        <td className="px-4 py-2.5 text-right">
                                            <button
                                                type="button"
                                                aria-label={messages.deleteFile}
                                                className="text-xs text-[var(--color-muted)] hover:text-[var(--color-danger)]"
                                                onClick={(e) => {
                                                    e.stopPropagation();
                                                    void remove(r.file_id);
                                                }}
                                            >
                                                ✕
                                            </button>
                                        </td>
                                    </tr>
                                );
                            })}
                        </tbody>
                    </table>
                </div>
            )}
        </div>
    );
}
