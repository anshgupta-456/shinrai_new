"use client";

/**
 * FilesView — FilesTable + UploadDropzone (P8·7 slice 2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * Upload → BE /agent/ingest (raw bytes; BE parses via the sidecar and indexes
 * GBrain itself) → "Ingested · N chunks" chip → row in the table.
 */
import { displayName } from "@/components/files/FileViewer";
import { EmptyState } from "@/components/ui/EmptyState";
import { NavIconFiles } from "@/components/ui/NavIcons";
import { SkeletonFileList } from "@/components/ui/Skeleton";
import { useApp } from "@/lib/app-context";
import {
    agentApiBase,
    deleteFile,
    linkFactoryCaseFile,
    listFiles,
    type FileRow,
} from "@/lib/coreClient";
import { qualityChip, parseFileQuality } from "@/lib/fileQuality";
import { uploadErrorMessage } from "@/lib/uploadError";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

const PRODUCT_HEADER = "x-shinrai-product";

/** Meeting/grading-internal artifacts — they live in their own cockpits, not the
 *  user's document library. Hidden from the general Files list (no kindFilter). */
/** Rows that are RECORDS or workflow inputs, not documents the user filed here.
 *  They own a cockpit (Grading, Exams, Meetings) and would otherwise appear in
 *  Files as 0-byte pseudo-files like `grade:sub-1`. */
export const FILES_INTERNAL_KINDS = new Set([
    "recording",
    "transcript",
    "minutes",
    "submission",
    "grade",
    "exam",
    "exam_source",
    "task",
    "vault",
]);

type FileKindKey = "pdf" | "image" | "office" | "csv" | "text" | "record" | "generic";

function metaOf(row: FileRow): Record<string, unknown> {
    try {
        return JSON.parse(row.meta || "{}") as Record<string, unknown>;
    } catch {
        return {};
    }
}

function fmtBytes(n: number): string {
    if (n >= 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
    if (n >= 1024) return `${(n / 1024).toFixed(0)} KB`;
    return `${n} B`;
}

function chunksOf(row: FileRow): number | null {
    const m = metaOf(row);
    if (typeof m.chunks_indexed === "number") return m.chunks_indexed;
    return null;
}

function statusOf(row: FileRow): string | null {
    const status = metaOf(row).status;
    return typeof status === "string" ? status : null;
}

function fileKindKey(row: FileRow): FileKindKey {
    const m = metaOf(row);
    const ext = String(m.blob_ext ?? row.name.split(".").pop() ?? "")
        .toLowerCase()
        .replace(/^\./, "");
    if (
        row.kind === "recording" ||
        row.kind === "minutes" ||
        typeof m.minutes_md === "string" ||
        typeof m.meeting_title === "string"
    ) {
        return "record";
    }
    if (row.kind === "submission") return "record";
    if (ext === "pdf" || row.kind === "pdf") return "pdf";
    if (/^(png|jpe?g|gif|webp|tiff?)$/.test(ext) || row.kind === "image") return "image";
    if (ext === "csv") return "csv";
    if (/^(docx?|xlsx?|pptx?|odt|ods|odp)$/.test(ext)) return "office";
    if (/^(txt|md|json|log)$/.test(ext)) return "text";
    return "generic";
}

function kindLabel(key: FileKindKey, locale: string): string {
    const labels: Record<FileKindKey, { en: string; ja: string }> = {
        pdf: { en: "PDF", ja: "PDF" },
        image: { en: "Image", ja: "画像" },
        office: { en: "Office", ja: "Office" },
        csv: { en: "CSV", ja: "CSV" },
        text: { en: "Text", ja: "テキスト" },
        record: { en: "Record", ja: "記録" },
        generic: { en: "File", ja: "ファイル" },
    };
    return locale === "ja" ? labels[key].ja : labels[key].en;
}

type FactoryFolderId = "all" | "inbox" | "drawings" | "specs" | "quotes" | "cad" | "benchmark";

const FACTORY_FOLDERS: Array<{
    id: FactoryFolderId;
    path: string;
    label: { en: string; ja: string };
}> = [
    {
        id: "all",
        path: "/Factory",
        label: { en: "All factory files", ja: "全Factoryファイル" },
    },
    {
        id: "inbox",
        path: "/Factory/01_RFQ_Inbox",
        label: { en: "RFQ inbox", ja: "RFQ受付" },
    },
    {
        id: "drawings",
        path: "/Factory/02_Drawings",
        label: { en: "Drawings", ja: "図面" },
    },
    {
        id: "specs",
        path: "/Factory/03_Specs",
        label: { en: "Specs", ja: "仕様" },
    },
    {
        id: "quotes",
        path: "/Factory/04_Quotes",
        label: { en: "Quote history", ja: "見積履歴" },
    },
    {
        id: "cad",
        path: "/Factory/05_CAD_Output",
        label: { en: "CAD output", ja: "CAD成果物" },
    },
    {
        id: "benchmark",
        path: "/Factory/99_AI_Test_Data",
        label: { en: "AI test corpus", ja: "AIテストデータ" },
    },
];

function factoryFolderLabel(locale: string, folder: (typeof FACTORY_FOLDERS)[number]): string {
    return locale === "ja" ? folder.label.ja : folder.label.en;
}

function factoryFoldersFor(row: FileRow): FactoryFolderId[] {
    const meta = metaOf(row);
    const text = `${row.name} ${row.kind} ${row.folder} ${row.meta}`.toLowerCase();
    const ext = String(meta.blob_ext ?? row.name.split(".").pop() ?? "")
        .toLowerCase()
        .replace(/^\./, "");
    const folders = new Set<FactoryFolderId>();

    if (/aiテスト|テストデータ|簡単|普通|複雑|benchmark|eval|corpus/.test(text)) folders.add("benchmark");
    if (/rfq|order|注文|依頼|inbox|mail|email/.test(text)) folders.add("inbox");
    if (/quote|mitsumori|見積|quotation|estimate/.test(text)) folders.add("quotes");
    if (/scad|openscad|step|stp|stl|glb|cad|model|mesh/.test(text) || /^(scad|step|stp|stl|glb)$/.test(ext)) {
        folders.add("cad");
    }
    if (
        row.kind === "pdf" ||
        row.kind === "image" ||
        /drawing|drawings|sketch|図面|製図|pdf|png|jpe?g|webp/.test(text) ||
        /^(pdf|png|jpe?g|webp|tiff?)$/.test(ext)
    ) {
        folders.add("drawings");
    }
    if (folders.size === 0 || /spec|仕様|material|材質|tolerance|公差|process|工程/.test(text)) {
        folders.add("specs");
    }
    return Array.from(folders);
}

function factoryFolderSlotFor(folder: FactoryFolderId, row: FileRow): string {
    if (folder === "inbox") return "01_inquiry";
    if (folder === "quotes") return "05_quote";
    if (folder === "cad") return "04_cad";
    if (folder === "benchmark") return "03_analysis";
    if (folder === "specs") return "02_documents";
    const primary = factoryFoldersFor(row)[0];
    if (primary && primary !== "all" && primary !== "drawings") return factoryFolderSlotFor(primary, row);
    return "02_drawings";
}

function FileKindIcon({ kind }: { kind: FileKindKey }) {
    const cls = "files-kind-icon";
    switch (kind) {
        case "pdf":
            return (
                <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                    <path d="M7 3h7l5 5v13a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1Z" />
                    <path d="M14 3v5h5M8 12h8M8 16h5" />
                </svg>
            );
        case "image":
            return (
                <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                    <rect x="3" y="5" width="18" height="14" rx="2" />
                    <circle cx="9" cy="10" r="1.5" />
                    <path d="m21 17-5.5-5.5L9 18" />
                </svg>
            );
        case "office":
            return (
                <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                    <path d="M4 4h10l6 6v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1Z" />
                    <path d="M14 4v6h6M8 13h8M8 17h5" />
                </svg>
            );
        case "csv":
            return (
                <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                    <rect x="3" y="5" width="18" height="14" rx="2" />
                    <path d="M3 10h18M3 14h18M9 5v14M15 5v14" />
                </svg>
            );
        case "record":
            return (
                <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                    <circle cx="12" cy="12" r="8" />
                    <circle cx="12" cy="12" r="2.5" fill="currentColor" stroke="none" />
                </svg>
            );
        case "text":
            return (
                <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                    <path d="M6 4h12M6 8h12M6 12h8M6 16h10" />
                </svg>
            );
        default:
            return (
                <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                    <path d="M8 4h8l4 4v12a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h3Z" />
                    <path d="M12 4v5h5" />
                </svg>
            );
    }
}

function isTypingTarget(el: Element | null): boolean {
    if (!el) return false;
    const tag = el.tagName;
    return (
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        tag === "SELECT" ||
        (el as HTMLElement).isContentEditable
    );
}

/** XHR upload with progress — same contract as ingestFile (raw body + ?filename=). */
function ingestFileWithProgress(
    token: string,
    product: string,
    file: File,
    onProgress: (pct: number) => void,
    kind?: string,
): Promise<{ file: FileRow; chunks_indexed: number; processing?: boolean; transcribing?: boolean }> {
    return new Promise((resolve, reject) => {
        const q = new URLSearchParams({ filename: file.name, async: "1" });
        if (kind) q.set("kind", kind);
        const xhr = new XMLHttpRequest();
        xhr.open("POST", `${agentApiBase()}/agent/ingest?${q}`);
        xhr.setRequestHeader("Authorization", `Bearer ${token}`);
        xhr.setRequestHeader(PRODUCT_HEADER, product);
        xhr.upload.addEventListener("progress", (e) => {
            if (e.lengthComputable && e.total > 0) {
                onProgress(Math.min(100, Math.round((e.loaded / e.total) * 100)));
            } else if (e.loaded > 0) {
                onProgress(50);
            }
        });
        xhr.addEventListener("load", () => {
            if (xhr.status >= 200 && xhr.status < 300) {
                try {
                    onProgress(100);
                    resolve(
                        JSON.parse(xhr.responseText) as {
                            file: FileRow;
                            chunks_indexed: number;
                            processing?: boolean;
                            transcribing?: boolean;
                        },
                    );
                } catch {
                    reject(new Error("ingest parse error"));
                }
                return;
            }
            reject(new Error(`ingest ${xhr.status}: ${String(xhr.responseText).slice(0, 160)}`));
        });
        xhr.addEventListener("error", () => reject(new Error("ingest network error")));
        xhr.addEventListener("abort", () => reject(new Error("ingest aborted")));
        xhr.send(file);
    });
}

export function FilesView({
    onSelect,
    kindFilter,
    initialFileId,
    viewerOpen = false,
    caseId,
}: {
    onSelect?: (row: FileRow | null) => void;
    kindFilter?: string[];
    initialFileId?: string | null;
    /** When the file viewer pane is open — suppress list keyboard shortcuts. */
    viewerOpen?: boolean;
    /** Factory RFQ case id. When present, uploads/rows can be linked into the case folder. */
    caseId?: string | null;
}) {
    const { session, product, locale, messages } = useApp();
    const factoryMode = product === "factory" && !kindFilter;
    const [rows, setRows] = useState<FileRow[]>([]);
    const [loading, setLoading] = useState(true);
    const [selectedId, setSelectedId] = useState<string | null>(null);
    const [focusIndex, setFocusIndex] = useState<number | null>(null);
    const [factoryFolder, setFactoryFolder] = useState<FactoryFolderId>("all");
    const [upload, setUpload] = useState<{
        name: string;
        progress: number;
        stage: "uploading" | "processing";
    } | null>(null);
    const [ingestSuccess, setIngestSuccess] = useState<{ name: string; chunks: number } | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [dragOver, setDragOver] = useState(false);
    const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null);
    const fileInput = useRef<HTMLInputElement>(null);
    const listRef = useRef<HTMLUListElement>(null);

    const opts = session ? { token: session.token, product } : null;

    const copy = useMemo(
        () => ({
            emptyTitle: locale === "ja" ? "ファイルがありません" : "No files yet",
            emptyBody:
                locale === "ja"
                    ? "この場所にファイルはありません。"
                    : "This location has no files.",
            uploading: (name: string, pct: number) =>
                locale === "ja" ? `取り込み中 ${name}… ${pct}%` : `Ingesting ${name}… ${pct}%`,
            processing: (name: string) =>
                locale === "ja" ? `解析・索引中 ${name}…` : `Parsing and indexing ${name}…`,
            processingBadge: locale === "ja" ? "解析中" : "Processing",
            failedBadge: locale === "ja" ? "失敗" : "Failed",
            retryingBadge: locale === "ja" ? "再試行待ち" : "Will retry",
            indexedBadge: (n: number) =>
                locale === "ja"
                    ? `${n}チャンク索引済み`
                    : `${n} chunk${n === 1 ? "" : "s"} indexed`,
            deleteConfirm: locale === "ja" ? "削除しますか？" : "Delete this file?",
            deleteWarn:
                locale === "ja"
                    ? "ナレッジベースからも削除されます。"
                    : "This also removes it from the knowledge base.",
            confirmDelete: locale === "ja" ? "削除" : "Delete",
            cancel: locale === "ja" ? "キャンセル" : "Cancel",
            openFile: locale === "ja" ? "ファイルを開く" : "Open file",
            linkToCase: locale === "ja" ? "案件へ追加" : "Add to case",
            linkedToCase: locale === "ja" ? "案件へ追加しました" : "Added to case",
            linkFailed: locale === "ja" ? "案件へ追加できませんでした。" : "Could not add file to case.",
            caseMode: (id: string) =>
                locale === "ja" ? `案件 ${id} に追加` : `Adding to case ${id}`,
        }),
        [locale],
    );

    const visibleRows = useCallback(
        (all: FileRow[]) =>
            kindFilter
                ? all.filter((r) => kindFilter.includes(r.kind))
                : all.filter((r) => !FILES_INTERNAL_KINDS.has(r.kind)),
        [kindFilter?.join(",")], // eslint-disable-line react-hooks/exhaustive-deps
    );

    const displayedRows = useMemo(
        () =>
            factoryMode && factoryFolder !== "all"
                ? rows.filter((row) => factoryFoldersFor(row).includes(factoryFolder))
                : rows,
        [factoryFolder, factoryMode, rows],
    );

    const factoryFolderCounts = useMemo(() => {
        const counts = new Map<FactoryFolderId, number>();
        for (const folder of FACTORY_FOLDERS) counts.set(folder.id, folder.id === "all" ? rows.length : 0);
        for (const row of rows) {
            for (const folderId of factoryFoldersFor(row)) {
                counts.set(folderId, (counts.get(folderId) ?? 0) + 1);
            }
        }
        return counts;
    }, [rows]);

    const activeFactoryFolder = useMemo(
        () => FACTORY_FOLDERS.find((folder) => folder.id === factoryFolder) ?? FACTORY_FOLDERS[0],
        [factoryFolder],
    );

    const refresh = useCallback(async () => {
        if (!opts) return;
        setLoading(true);
        try {
            const all = await listFiles(opts);
            setRows(visibleRows(all));
        } catch {
            setRows([]);
        } finally {
            setLoading(false);
        }
    }, [session, product, visibleRows]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        void refresh();
    }, [refresh]);

    useEffect(() => {
        if (!initialFileId || rows.length === 0) return;
        const idx = rows.findIndex((r) => r.file_id === initialFileId);
        if (idx >= 0) {
            const row = rows[idx];
            setSelectedId(row.file_id);
            setFocusIndex(idx);
            onSelect?.(row);
        }
    }, [initialFileId, rows, onSelect]);

    useEffect(() => {
        if (!ingestSuccess) return;
        const t = window.setTimeout(() => setIngestSuccess(null), 6000);
        return () => window.clearTimeout(t);
    }, [ingestSuccess]);

    useEffect(() => {
        setFocusIndex(null);
    }, [factoryFolder]);

    const selectRow = useCallback(
        (row: FileRow, index: number) => {
            setSelectedId(row.file_id);
            setFocusIndex(index);
            onSelect?.(row);
        },
        [onSelect],
    );

    const pollFileUntilReady = async (fileId: string, name: string): Promise<FileRow> => {
        if (!opts) throw new Error(messages.ingestFailed);
        const deadline = Date.now() + 180_000;
        let lastSeen: FileRow | null = null;
        while (Date.now() < deadline) {
            const all = await listFiles(opts);
            setRows(visibleRows(all));
            const row = all.find((r) => r.file_id === fileId) ?? null;
            if (row) {
                lastSeen = row;
                const status = statusOf(row);
                if (status === "done" || status === null) return row;
                if (status === "failed") {
                    const reason = metaOf(row).reason;
                    throw new Error(
                        typeof reason === "string"
                            ? reason
                            : locale === "ja"
                              ? `${name} の解析に失敗しました。`
                              : `Failed to process ${name}.`,
                    );
                }
            }
            await new Promise((resolve) => window.setTimeout(resolve, 2000));
        }
        return (
            lastSeen ?? {
                file_id: fileId,
                name,
                kind: "doc",
                folder: "/",
                size_bytes: 0,
                created_at: "",
                meta: "{}",
            }
        );
    };

    const runUpload = async (files: FileList | File[]) => {
        if (!opts) return;
        setError(null);
        setIngestSuccess(null);
        for (const f of Array.from(files)) {
            setUpload({ name: f.name, progress: 0, stage: "uploading" });
            try {
                const result = await ingestFileWithProgress(
                    opts.token,
                    opts.product,
                    f,
                    (pct) => setUpload({ name: f.name, progress: pct, stage: "uploading" }),
                    kindFilter?.[0],
                );
                let finalRow = result.file;
                if (result.processing || result.transcribing || statusOf(result.file) === "processing") {
                    setUpload({ name: f.name, progress: 100, stage: "processing" });
                    finalRow = await pollFileUntilReady(result.file.file_id, f.name);
                }
                if (factoryMode && caseId) {
                    await linkFactoryCaseFile(opts, caseId, {
                        file_id: finalRow.file_id,
                        name: finalRow.name,
                        kind: finalRow.kind,
                        folder_slot: factoryFolderSlotFor(factoryFolder, finalRow),
                    });
                }
                setIngestSuccess({ name: f.name, chunks: chunksOf(finalRow) ?? result.chunks_indexed });
            } catch (err) {
                setError(uploadErrorMessage(err, locale === "ja", messages.ingestFailed));
            }
        }
        setUpload(null);
        void refresh();
    };

    const linkExistingToCase = async (row: FileRow) => {
        if (!opts || !caseId) return;
        setError(null);
        try {
            await linkFactoryCaseFile(opts, caseId, {
                file_id: row.file_id,
                name: row.name,
                kind: row.kind,
                folder_slot: factoryFolderSlotFor(factoryFolder, row),
            });
            setIngestSuccess({ name: row.name, chunks: chunksOf(row) ?? 0 });
        } catch {
            setError(copy.linkFailed);
        }
    };

    const remove = async (fileId: string) => {
        if (!opts) return;
        setError(null);
        try {
            await deleteFile(opts, fileId);
            setPendingDeleteId(null);
            if (selectedId === fileId) {
                setSelectedId(null);
                onSelect?.(null);
            }
            void refresh();
        } catch {
            setError(messages.deleteFileFailed);
        }
    };

    const moveFocus = useCallback(
        (delta: number) => {
            if (displayedRows.length === 0) return;
            setFocusIndex((prev) => {
                const idx = prev ?? (delta > 0 ? -1 : displayedRows.length);
                const next = Math.max(0, Math.min(displayedRows.length - 1, idx + delta));
                document.getElementById(`files-row-${displayedRows[next].file_id}`)?.scrollIntoView({
                    block: "nearest",
                });
                return next;
            });
        },
        [displayedRows],
    );

    useEffect(() => {
        const onKeyDown = (e: KeyboardEvent) => {
            if (viewerOpen || pendingDeleteId || isTypingTarget(document.activeElement)) return;
            if (displayedRows.length === 0) return;

            if (e.key === "ArrowDown") {
                e.preventDefault();
                moveFocus(1);
                return;
            }
            if (e.key === "ArrowUp") {
                e.preventDefault();
                moveFocus(-1);
                return;
            }
            if (e.key === "Enter" && focusIndex !== null) {
                e.preventDefault();
                const row = displayedRows[focusIndex];
                if (row) selectRow(row, focusIndex);
            }
            if (e.key === "Escape" && selectedId) {
                e.preventDefault();
                setSelectedId(null);
                setFocusIndex(null);
                onSelect?.(null);
                listRef.current?.focus();
            }
        };
        window.addEventListener("keydown", onKeyDown);
        return () => window.removeEventListener("keydown", onKeyDown);
    }, [viewerOpen, pendingDeleteId, displayedRows, focusIndex, selectedId, moveFocus, selectRow, onSelect]);

    useEffect(() => {
        if (focusIndex === null || displayedRows.length === 0) return;
        const row = displayedRows[focusIndex];
        if (!row) return;
        document
            .getElementById(`files-row-${row.file_id}`)
            ?.querySelector<HTMLElement>('[role="option"]')
            ?.focus({ preventScroll: true });
    }, [focusIndex, displayedRows]);

    const focusedId = focusIndex !== null && displayedRows[focusIndex] ? displayedRows[focusIndex].file_id : null;
    const fileList = loading ? (
        <SkeletonFileList count={6} />
    ) : rows.length === 0 ? (
        <EmptyState
            icon={<NavIconFiles className="h-7 w-7" />}
            title={copy.emptyTitle}
            description={copy.emptyBody}
            className="files-empty"
        />
    ) : displayedRows.length === 0 ? (
        <div className="factory-folder-empty">
            <NavIconFiles className="h-7 w-7" />
            <h3>{locale === "ja" ? "このフォルダは空です" : "This folder is empty"}</h3>
        </div>
    ) : (
        <div className="files-table-wrap shinrai-card">
            <ul
                ref={listRef}
                className="files-file-list stagger-in"
                role="listbox"
                aria-label={messages.files}
                tabIndex={-1}
            >
                {displayedRows.map((r, index) => {
                    const chunks = chunksOf(r);
                    const status = statusOf(r);
                    const kind = fileKindKey(r);
                    const isSelected = selectedId === r.file_id;
                    const isFocused = focusedId === r.file_id;
                    const confirming = pendingDeleteId === r.file_id;

                    return (
                        <li key={r.file_id} id={`files-row-${r.file_id}`} role="presentation">
                            <div
                                role="option"
                                aria-selected={isSelected || isFocused}
                                className={`files-file-row ${isSelected ? "files-file-row-selected" : ""} ${
                                    isFocused ? "files-file-row-focused" : ""
                                }`}
                                onClick={() => selectRow(r, index)}
                                onKeyDown={(e) => {
                                    if (e.key === "Enter" || e.key === " ") {
                                        e.preventDefault();
                                        selectRow(r, index);
                                    }
                                }}
                                tabIndex={isFocused ? 0 : -1}
                            >
                                <span className="files-file-icon-wrap" aria-hidden="true">
                                    <FileKindIcon kind={kind} />
                                </span>
                                <div className="files-file-main">
                                    <span className="files-file-name">{displayName(r)}</span>
                                    <span className="files-file-meta">
                                        <span className="files-file-kind">{kindLabel(kind, locale)}</span>
                                        <span className="files-file-sep" aria-hidden="true">
                                            ·
                                        </span>
                                        <span className="files-file-size tabular">
                                            {fmtBytes(r.size_bytes)}
                                        </span>
                                        {factoryMode && (
                                            <>
                                                <span className="files-file-sep" aria-hidden="true">
                                                    ·
                                                </span>
                                                <span>{factoryFoldersFor(r).map((id) => FACTORY_FOLDERS.find((f) => f.id === id)?.path.split("/").pop()).filter(Boolean).join(", ")}</span>
                                            </>
                                        )}
                                    </span>
                                </div>
                                {chunks !== null && chunks > 0 && (
                                    <span
                                        className="files-chunks-badge"
                                        title={typeof metaOf(r).reason === "string" ? (metaOf(r).reason as string) : undefined}
                                    >
                                        {copy.indexedBadge(chunks)}
                                    </span>
                                )}
                                {(() => {
                                    const chip = qualityChip(parseFileQuality(metaOf(r)), locale === "ja");
                                    if (!chip) return null;
                                    return (
                                        <span
                                            className="files-chunks-badge"
                                            data-quality={chip.kind}
                                            title={chip.label}
                                        >
                                            {chip.label}
                                        </span>
                                    );
                                })()}
                                {status === "processing" && (
                                    <span className="files-chunks-badge">{copy.processingBadge}</span>
                                )}
                                {status === "failed" && (() => {
                                    // a service was down: the BE runs the job again by itself (routes/ingest.ts)
                                    const m = metaOf(r);
                                    return (
                                        <span
                                            className="files-chunks-badge"
                                            title={typeof m.reason === "string" ? m.reason : undefined}
                                        >
                                            {m.retryable === true ? copy.retryingBadge : copy.failedBadge}
                                        </span>
                                    );
                                })()}
                                <div className="files-file-actions">
                                    {factoryMode && caseId && !confirming && (
                                        <button
                                            type="button"
                                            className="shinrai-btn shinrai-btn-ghost factory-file-link-btn"
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                void linkExistingToCase(r);
                                            }}
                                        >
                                            {copy.linkToCase}
                                        </button>
                                    )}
                                    {confirming ? (
                                        <div className="files-delete-confirm" onClick={(e) => e.stopPropagation()}>
                                            <p className="files-delete-confirm-text">{copy.deleteConfirm}</p>
                                            <p className="files-delete-confirm-warn">{copy.deleteWarn}</p>
                                            <div className="files-delete-confirm-btns">
                                                <button
                                                    type="button"
                                                    className="shinrai-btn shinrai-btn-ghost files-delete-cancel"
                                                    onClick={() => setPendingDeleteId(null)}
                                                >
                                                    {copy.cancel}
                                                </button>
                                                <button
                                                    type="button"
                                                    className="shinrai-btn files-delete-confirm-btn"
                                                    onClick={() => void remove(r.file_id)}
                                                >
                                                    {copy.confirmDelete}
                                                </button>
                                            </div>
                                        </div>
                                    ) : (
                                        <button
                                            type="button"
                                            className="files-delete-btn"
                                            aria-label={messages.deleteFile}
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                setPendingDeleteId(r.file_id);
                                            }}
                                        >
                                            ✕
                                        </button>
                                    )}
                                </div>
                            </div>
                        </li>
                    );
                })}
            </ul>
        </div>
    );

    return (
        <div className={`files-view space-y-4 ${factoryMode ? "files-view-factory" : ""}`}>
            <div
                className={`files-upload-zone ${dragOver ? "files-upload-zone-active" : ""} ${
                    upload ? "files-upload-zone-busy" : ""
                }`}
                role="button"
                tabIndex={0}
                onClick={() => !upload && fileInput.current?.click()}
                onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        if (!upload) fileInput.current?.click();
                    }
                }}
                onDragOver={(e) => {
                    e.preventDefault();
                    setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                    e.preventDefault();
                    setDragOver(false);
                    if (!upload) void runUpload(e.dataTransfer.files);
                }}
                aria-label={messages.uploadFiles}
                aria-busy={upload !== null}
            >
                <span className="files-upload-icon" aria-hidden="true">
                    <NavIconFiles className="h-6 w-6" />
                </span>
                <p className="files-upload-title">
                    {factoryMode ? messages.uploadFiles : messages.dropFilesHint}
                </p>
                {upload && (
                    <div className="files-upload-progress-wrap" role="status" aria-live="polite">
                        <p className="files-upload-status">
                            {upload.stage === "processing"
                                ? copy.processing(upload.name)
                                : copy.uploading(upload.name, upload.progress)}
                        </p>
                        <div
                            className="files-upload-progress"
                            aria-valuenow={upload.progress}
                            aria-valuemin={0}
                            aria-valuemax={100}
                            role="progressbar"
                        >
                            <span style={{ width: `${upload.progress}%` }} />
                        </div>
                    </div>
                )}
                {ingestSuccess && !upload && (
                    <p className="files-ingest-chip" role="status">
                        {messages.ingested} · {ingestSuccess.chunks}{" "}
                        {ingestSuccess.chunks === 1 ? messages.chunk : messages.chunks}
                        <span className="files-ingest-chip-name"> — {ingestSuccess.name}</span>
                    </p>
                )}
                <input
                    ref={fileInput}
                    type="file"
                    multiple
                    hidden
                    aria-hidden="true"
                    onChange={(e) => {
                        if (e.target.files) void runUpload(e.target.files);
                        e.target.value = "";
                    }}
                />
            </div>

            {error && (
                <p className="files-error" role="alert">
                    {error}
                </p>
            )}

            {factoryMode ? (
                <div className="factory-files-explorer">
                    <aside className="factory-files-tree" aria-label={locale === "ja" ? "Factoryフォルダ" : "Factory folders"}>
                        <div className="factory-files-tree-heading">
                            <span className="factory-section-kicker">{locale === "ja" ? "フォルダ" : "Folders"}</span>
                            <strong>/Factory</strong>
                            {caseId && <small>{copy.caseMode(caseId)}</small>}
                        </div>
                        <div className="factory-files-tree-list">
                            {FACTORY_FOLDERS.map((folder) => (
                                <button
                                    key={folder.id}
                                    type="button"
                                    className={`factory-folder-node ${factoryFolder === folder.id ? "factory-folder-node-active" : ""}`}
                                    onClick={() => setFactoryFolder(folder.id)}
                                >
                                    <span className="factory-folder-glyph" aria-hidden="true" />
                                    <span className="factory-folder-copy">
                                        <span>{factoryFolderLabel(locale, folder)}</span>
                                    </span>
                                    <span className="factory-folder-count tabular">
                                        {factoryFolderCounts.get(folder.id) ?? 0}
                                    </span>
                                </button>
                            ))}
                        </div>
                    </aside>
                    <section className="factory-files-main">
                        <div className="factory-files-pathbar">
                            <span>{locale === "ja" ? "現在の場所" : "Current location"}</span>
                            <strong>{activeFactoryFolder.path}</strong>
                        </div>
                        {fileList}
                    </section>
                </div>
            ) : (
                fileList
            )}
        </div>
    );
}
