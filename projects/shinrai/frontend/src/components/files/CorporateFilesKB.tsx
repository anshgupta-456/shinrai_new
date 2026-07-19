"use client";

/**
 * CorporateFilesKB — the Corporate "Knowledge Base" Files experience (v2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A polished v2 of the document library that keeps the existing visual language
 * (solid rounded cards, indigo accents, clean type) while making the whole page
 * a FIXED viewport: the header, upload area, sticky toolbar and right rail stay
 * put — only the file list scrolls. Adds instant search, type filter chips with
 * live counts, sorting, semantic status badges, hover actions and multi-select
 * bulk actions.
 *
 * Honesty: every stat and badge derives from REAL file data (chunks_indexed,
 * status, size_bytes, created_at, extension). Fields the backend does not carry
 * (per-file language, retrieval score, most-queried) are intentionally NOT shown
 * rather than fabricated, and only working controls are rendered.
 */
import { displayName } from "@/components/files/FileViewer";
import { useApp } from "@/lib/app-context";
import { agentApiBase, deleteFile, listFiles, type FileRow } from "@/lib/coreClient";
import { productPath } from "@/lib/product-routes";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
    AlertCircle,
    ArrowUpRight,
    CheckCircle2,
    Clock,
    Database,
    Download,
    FileSpreadsheet,
    FileText,
    FileType2,
    Image as ImageIcon,
    Layers,
    Loader2,
    Presentation,
    Search,
    Sparkles,
    Trash2,
    UploadCloud,
    X,
} from "lucide-react";

const PRODUCT_HEADER = "x-shinrai-product";
const INTERNAL_KINDS = new Set(["recording", "transcript", "minutes", "submission"]);

/* ── data helpers (all derived from the real FileRow) ───────────────────────── */
function metaOf(row: FileRow): Record<string, unknown> {
    try {
        return JSON.parse(row.meta || "{}") as Record<string, unknown>;
    } catch {
        return {};
    }
}
function extOf(row: FileRow): string {
    const m = metaOf(row);
    return String(m.blob_ext ?? row.name.split(".").pop() ?? "").toLowerCase().replace(/^\./, "");
}
function chunksOf(row: FileRow): number | null {
    const c = metaOf(row).chunks_indexed;
    return typeof c === "number" ? c : null;
}
function statusOf(row: FileRow): string | null {
    const s = metaOf(row).status;
    return typeof s === "string" ? s : null;
}
function fmtBytes(n: number): string {
    if (n >= 1024 * 1024 * 1024) return `${(n / 1024 / 1024 / 1024).toFixed(1)} GB`;
    if (n >= 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
    if (n >= 1024) return `${(n / 1024).toFixed(0)} KB`;
    return `${n} B`;
}
function ago(iso?: string, ja = false): string {
    if (!iso) return "";
    const t = new Date(iso).getTime();
    if (Number.isNaN(t)) return "";
    const mins = Math.round((Date.now() - t) / 60000);
    if (mins < 1) return ja ? "たった今" : "just now";
    if (mins < 60) return ja ? `${mins}分前` : `${mins}m ago`;
    const hrs = Math.round(mins / 60);
    if (hrs < 24) return ja ? `${hrs}時間前` : `${hrs}h ago`;
    const days = Math.round(hrs / 24);
    if (days < 30) return ja ? `${days}日前` : `${days}d ago`;
    return new Date(iso).toLocaleDateString(ja ? "ja-JP" : "en-US", { month: "short", day: "numeric" });
}

/* ── type categories (filter chips) ─────────────────────────────────────────── */
type CatId = "all" | "pdf" | "docx" | "txt" | "md" | "csv" | "image" | "ppt" | "xls";
const CATS: Array<{ id: CatId; en: string; ja: string; test: (ext: string, row: FileRow) => boolean }> = [
    { id: "all", en: "All", ja: "すべて", test: () => true },
    { id: "pdf", en: "PDF", ja: "PDF", test: (e, r) => e === "pdf" || r.kind === "pdf" },
    { id: "docx", en: "Word", ja: "Word", test: (e) => /^(docx?|odt)$/.test(e) },
    { id: "md", en: "Markdown", ja: "Markdown", test: (e) => /^(md|markdown)$/.test(e) },
    { id: "txt", en: "Text", ja: "テキスト", test: (e) => /^(txt|log|rtf)$/.test(e) },
    { id: "csv", en: "CSV", ja: "CSV", test: (e) => e === "csv" },
    { id: "xls", en: "Spreadsheets", ja: "表計算", test: (e) => /^(xlsx?|ods)$/.test(e) },
    { id: "ppt", en: "Presentations", ja: "スライド", test: (e) => /^(pptx?|odp|key)$/.test(e) },
    { id: "image", en: "Images", ja: "画像", test: (e, r) => /^(png|jpe?g|gif|webp|tiff?|svg|bmp)$/.test(e) || r.kind === "image" },
];

function KindGlyph({ row, className = "h-4 w-4" }: { row: FileRow; className?: string }) {
    const ext = extOf(row);
    if (ext === "pdf" || row.kind === "pdf") return <FileType2 className={`${className} text-[#EC1C24]`} />;
    if (/^(png|jpe?g|gif|webp|tiff?|svg|bmp)$/.test(ext) || row.kind === "image")
        return <ImageIcon className={`${className} text-[#0F9D58]`} />;
    if (/^(xlsx?|ods|csv)$/.test(ext)) return <FileSpreadsheet className={`${className} text-[#217346]`} />;
    if (/^(pptx?|odp|key)$/.test(ext)) return <Presentation className={`${className} text-[#D24726]`} />;
    if (/^(docx?|odt)$/.test(ext)) return <FileText className={`${className} text-[#2B579A]`} />;
    return <FileText className={`${className} text-slate-500`} />;
}

/* ── semantic status badge ──────────────────────────────────────────────────── */
type BadgeKind = "indexed" | "processing" | "failed" | "queued";
function badgeOf(row: FileRow): BadgeKind {
    const s = statusOf(row);
    if (s === "failed") return "failed";
    if (s === "processing") return "processing";
    const c = chunksOf(row);
    if (c !== null && c > 0) return "indexed";
    return "queued";
}
function StatusBadge({ row, ja }: { row: FileRow; ja: boolean }) {
    const kind = badgeOf(row);
    const chunks = chunksOf(row);
    const map: Record<BadgeKind, { icon: React.ReactNode; label: string; cls: string }> = {
        indexed: {
            icon: <CheckCircle2 className="h-3 w-3" aria-hidden />,
            label: ja ? "索引済み" : "Indexed",
            cls: "border-emerald-200 bg-emerald-50 text-emerald-700",
        },
        processing: {
            icon: <Loader2 className="h-3 w-3 animate-spin" aria-hidden />,
            label: ja ? "処理中" : "Processing",
            cls: "border-amber-200 bg-amber-50 text-amber-700",
        },
        failed: {
            icon: <AlertCircle className="h-3 w-3" aria-hidden />,
            label: ja ? "失敗" : "Failed",
            cls: "border-rose-200 bg-rose-50 text-rose-700",
        },
        queued: {
            icon: <Clock className="h-3 w-3" aria-hidden />,
            label: ja ? "待機中" : "Queued",
            cls: "border-slate-200 bg-slate-50 text-slate-600",
        },
    };
    const b = map[kind];
    return (
        <span
            className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${b.cls}`}
            title={kind === "indexed" && chunks ? (ja ? `${chunks}チャンク` : `${chunks} chunks`) : b.label}
        >
            {b.icon}
            {b.label}
        </span>
    );
}

/* ── upload with progress (XHR; same contract as /agent/ingest) ─────────────── */
function ingestWithProgress(
    token: string,
    product: string,
    file: File,
    onProgress: (pct: number) => void,
): Promise<{ file: FileRow; chunks_indexed: number; processing?: boolean }> {
    return new Promise((resolve, reject) => {
        const q = new URLSearchParams({ filename: file.name, async: "1" });
        const xhr = new XMLHttpRequest();
        xhr.open("POST", `${agentApiBase()}/agent/ingest?${q}`);
        xhr.setRequestHeader("Authorization", `Bearer ${token}`);
        xhr.setRequestHeader(PRODUCT_HEADER, product);
        xhr.upload.addEventListener("progress", (e) => {
            if (e.lengthComputable && e.total > 0) onProgress(Math.min(100, Math.round((e.loaded / e.total) * 100)));
            else if (e.loaded > 0) onProgress(50);
        });
        xhr.addEventListener("load", () => {
            if (xhr.status >= 200 && xhr.status < 300) {
                try {
                    onProgress(100);
                    resolve(JSON.parse(xhr.responseText));
                } catch {
                    reject(new Error("ingest parse error"));
                }
                return;
            }
            reject(new Error(`ingest ${xhr.status}`));
        });
        xhr.addEventListener("error", () => reject(new Error("network error")));
        xhr.send(file);
    });
}

/* The conceptual pipeline stages a document moves through while it is processed
 * server-side — shown as a cycling label (represents the real parse→chunk→embed
 * →index flow; the backend reports a single "processing" state). */
const STAGES_EN = ["Parsing", "Chunking", "Embedding", "Indexing"];
const STAGES_JA = ["解析中", "チャンク化", "埋め込み", "索引中"];

type SortId = "newest" | "oldest" | "az" | "za" | "largest" | "smallest";

export function CorporateFilesKB({
    onSelect,
    initialFileId,
}: {
    onSelect: (row: FileRow) => void;
    initialFileId?: string | null;
}) {
    const { session, product, locale, messages } = useApp();
    const router = useRouter();
    const ja = locale === "ja";
    const t = (en: string, jaStr: string) => (ja ? jaStr : en);

    const [files, setFiles] = useState<FileRow[]>([]);
    const [loading, setLoading] = useState(true);
    const [query, setQuery] = useState("");
    const [cat, setCat] = useState<CatId>("all");
    const [sort, setSort] = useState<SortId>("newest");
    const [selected, setSelected] = useState<Set<string>>(new Set());
    const [pendingDelete, setPendingDelete] = useState<string | null>(null);
    const [dragOver, setDragOver] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [upload, setUpload] = useState<{ name: string; pct: number; stage: "uploading" | "processing" } | null>(null);
    const [stageIdx, setStageIdx] = useState(0);
    const [success, setSuccess] = useState<{ name: string; chunks: number } | null>(null);
    const fileInput = useRef<HTMLInputElement>(null);

    const opts = session ? { token: session.token, product } : null;

    const refresh = useCallback(async () => {
        if (!opts) return;
        try {
            const rows = await listFiles(opts);
            setFiles(rows.filter((r) => !INTERNAL_KINDS.has(r.kind)));
        } catch {
            setFiles([]);
        } finally {
            setLoading(false);
        }
    }, [session?.token, product]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        void refresh();
    }, [refresh]);

    // open a deep-linked file once loaded
    useEffect(() => {
        if (!initialFileId || files.length === 0) return;
        const row = files.find((r) => r.file_id === initialFileId);
        if (row) onSelect(row);
    }, [initialFileId, files, onSelect]);

    // cycle the pipeline stage label while a file is processing
    useEffect(() => {
        if (upload?.stage !== "processing") return;
        const id = window.setInterval(() => setStageIdx((i) => (i + 1) % STAGES_EN.length), 1400);
        return () => window.clearInterval(id);
    }, [upload?.stage]);

    useEffect(() => {
        if (!success) return;
        const id = window.setTimeout(() => setSuccess(null), 6000);
        return () => window.clearTimeout(id);
    }, [success]);

    /* ── counts per category (live) ─────────────────────────────────────────── */
    const catCounts = useMemo(() => {
        const m = new Map<CatId, number>();
        for (const c of CATS) m.set(c.id, 0);
        for (const f of files) {
            const e = extOf(f);
            for (const c of CATS) if (c.id !== "all" && c.test(e, f)) m.set(c.id, (m.get(c.id) ?? 0) + 1);
        }
        m.set("all", files.length);
        return m;
    }, [files]);

    /* ── search + filter + sort pipeline ────────────────────────────────────── */
    const shown = useMemo(() => {
        const catDef = CATS.find((c) => c.id === cat) ?? CATS[0];
        const q = query.trim().toLowerCase();
        let out = files.filter((f) => {
            if (!catDef.test(extOf(f), f)) return false;
            if (!q) return true;
            const hay = `${displayName(f)} ${extOf(f)} ${f.folder} ${f.meta}`.toLowerCase();
            return hay.includes(q);
        });
        out = [...out].sort((a, b) => {
            switch (sort) {
                case "oldest":
                    return +new Date(a.created_at) - +new Date(b.created_at);
                case "az":
                    return displayName(a).localeCompare(displayName(b));
                case "za":
                    return displayName(b).localeCompare(displayName(a));
                case "largest":
                    return b.size_bytes - a.size_bytes;
                case "smallest":
                    return a.size_bytes - b.size_bytes;
                default:
                    return +new Date(b.created_at) - +new Date(a.created_at);
            }
        });
        return out;
    }, [files, cat, query, sort]);

    /* ── knowledge stats (all real) ─────────────────────────────────────────── */
    const stats = useMemo(() => {
        let chunks = 0;
        let bytes = 0;
        let indexed = 0;
        let latest = 0;
        for (const f of files) {
            chunks += chunksOf(f) ?? 0;
            bytes += f.size_bytes;
            if (badgeOf(f) === "indexed") indexed += 1;
            const ts = new Date(f.created_at).getTime();
            if (!Number.isNaN(ts) && ts > latest) latest = ts;
        }
        return { chunks, bytes, indexed, latestISO: latest ? new Date(latest).toISOString() : undefined };
    }, [files]);

    const recent = useMemo(
        () => [...files].sort((a, b) => +new Date(b.created_at) - +new Date(a.created_at)).slice(0, 5),
        [files],
    );

    /* ── actions ────────────────────────────────────────────────────────────── */
    const runUpload = async (list: FileList | File[]) => {
        if (!opts) return;
        setError(null);
        setSuccess(null);
        for (const f of Array.from(list)) {
            setUpload({ name: f.name, pct: 0, stage: "uploading" });
            try {
                const r = await ingestWithProgress(opts.token, opts.product, f, (pct) =>
                    setUpload({ name: f.name, pct, stage: "uploading" }),
                );
                if (r.processing || statusOf(r.file) === "processing") {
                    setUpload({ name: f.name, pct: 100, stage: "processing" });
                    // let the poll below pick up the finished row
                    const deadline = Date.now() + 180_000;
                    while (Date.now() < deadline) {
                        await new Promise((res) => window.setTimeout(res, 2000));
                        const all = await listFiles(opts);
                        setFiles(all.filter((x) => !INTERNAL_KINDS.has(x.kind)));
                        const row = all.find((x) => x.file_id === r.file.file_id);
                        const st = row ? statusOf(row) : null;
                        if (row && st !== "processing") {
                            setSuccess({ name: f.name, chunks: chunksOf(row) ?? r.chunks_indexed });
                            break;
                        }
                    }
                } else {
                    setSuccess({ name: f.name, chunks: chunksOf(r.file) ?? r.chunks_indexed });
                }
            } catch (err) {
                setError(err instanceof Error ? err.message : messages.ingestFailed);
            }
        }
        setUpload(null);
        void refresh();
    };

    const removeOne = async (id: string) => {
        if (!opts) return;
        try {
            await deleteFile(opts, id);
            setPendingDelete(null);
            setSelected((s) => {
                const n = new Set(s);
                n.delete(id);
                return n;
            });
            void refresh();
        } catch {
            setError(messages.deleteFileFailed);
        }
    };

    const bulkDelete = async () => {
        if (!opts || selected.size === 0) return;
        const ids = Array.from(selected);
        setSelected(new Set());
        for (const id of ids) {
            try {
                await deleteFile(opts, id);
            } catch {
                /* keep going */
            }
        }
        void refresh();
    };

    /** Export the REAL metadata of the selected files as a JSON download. */
    const exportMetadata = () => {
        const rows = files.filter((f) => selected.has(f.file_id));
        const payload = rows.map((f) => ({
            file_id: f.file_id,
            name: displayName(f),
            extension: extOf(f),
            size_bytes: f.size_bytes,
            uploaded: f.created_at,
            chunks_indexed: chunksOf(f) ?? 0,
            status: badgeOf(f),
            folder: f.folder,
        }));
        const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `knowledge-base-metadata-${new Date().toISOString().slice(0, 10)}.json`;
        a.click();
        URL.revokeObjectURL(url);
    };

    const askAbout = (row: FileRow) => {
        try {
            sessionStorage.setItem(
                "shinrai.composer.prefill",
                t(`Summarize "${displayName(row)}" and cite the key points.`, `「${displayName(row)}」を要約し、要点を引用してください。`),
            );
        } catch {
            /* ignore */
        }
        router.push(productPath(product, "assistant"));
    };

    const toggleSelect = (id: string) =>
        setSelected((s) => {
            const n = new Set(s);
            n.has(id) ? n.delete(id) : n.add(id);
            return n;
        });

    const supported = "PDF · Word · Markdown · Text · CSV · Spreadsheets · Images";

    /* ── render ─────────────────────────────────────────────────────────────── */
    return (
        <div className="grid min-h-0 flex-1 grid-cols-12 gap-4">
            {/* MAIN — upload · sticky toolbar · scrolling list */}
            <main className="col-span-12 flex min-h-0 flex-col gap-3 lg:col-span-8">
                {/* Upload area */}
                <div
                    role="button"
                    tabIndex={0}
                    aria-label={t("Upload files", "ファイルをアップロード")}
                    aria-busy={upload !== null}
                    onClick={() => !upload && fileInput.current?.click()}
                    onKeyDown={(e) => {
                        if ((e.key === "Enter" || e.key === " ") && !upload) {
                            e.preventDefault();
                            fileInput.current?.click();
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
                    className={`group shrink-0 cursor-pointer rounded-2xl border-2 border-dashed p-4 text-center transition-all duration-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400 ${
                        dragOver
                            ? "border-indigo-400 bg-indigo-50/70 shadow-[0_0_0_4px_rgba(99,102,241,0.12)]"
                            : "border-slate-200 bg-white hover:border-indigo-300 hover:bg-slate-50/60"
                    }`}
                >
                    {upload ? (
                        <div className="flex flex-col items-center gap-2 py-1" role="status" aria-live="polite">
                            <div className="flex items-center gap-2 text-sm font-medium text-slate-700">
                                {upload.stage === "processing" ? (
                                    <Loader2 className="h-4 w-4 animate-spin text-indigo-500" />
                                ) : (
                                    <UploadCloud className="h-4 w-4 text-indigo-500" />
                                )}
                                <span className="tabular-nums">
                                    {upload.stage === "processing"
                                        ? `${(ja ? STAGES_JA : STAGES_EN)[stageIdx]} · ${upload.name}`
                                        : `${t("Uploading", "アップロード中")} ${upload.name} · ${upload.pct}%`}
                                </span>
                            </div>
                            <div className="h-1.5 w-full max-w-sm overflow-hidden rounded-full bg-slate-100">
                                <span
                                    className={`block h-full rounded-full bg-gradient-to-r from-indigo-500 to-sky-500 transition-all duration-300 ${
                                        upload.stage === "processing" ? "cal-era-fade w-full animate-pulse" : ""
                                    }`}
                                    style={upload.stage === "uploading" ? { width: `${upload.pct}%` } : undefined}
                                />
                            </div>
                        </div>
                    ) : (
                        <div className="flex flex-col items-center gap-1 py-1">
                            <span
                                className={`grid h-11 w-11 place-items-center rounded-full bg-indigo-50 text-indigo-500 transition-transform duration-200 ${
                                    dragOver ? "scale-110" : "group-hover:scale-105"
                                }`}
                            >
                                <UploadCloud className="h-5 w-5" />
                            </span>
                            <p className="text-sm font-medium text-slate-700">
                                {t("Drop files anywhere or click to upload", "どこにでもドロップ、またはクリックしてアップロード")}
                            </p>
                            <p className="text-[11px] text-slate-500">{supported}</p>
                        </div>
                    )}
                    <input
                        ref={fileInput}
                        type="file"
                        multiple
                        hidden
                        aria-hidden
                        onChange={(e) => {
                            if (e.target.files) void runUpload(e.target.files);
                            e.target.value = "";
                        }}
                    />
                </div>

                {success && !upload && (
                    <div className="cal-era-fade shrink-0 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
                        <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                        <span className="min-w-0">
                            <strong className="font-semibold">{t("Successfully indexed", "索引が完了しました")}</strong>{" "}
                            <span className="text-emerald-700">
                                — {success.name} {t("is now searchable", "は検索可能になりました")}
                                {success.chunks > 0 ? ` · ${success.chunks} ${success.chunks === 1 ? messages.chunk : messages.chunks}` : ""}
                            </span>
                        </span>
                    </div>
                )}
                {error && (
                    <p className="cal-era-fade shrink-0 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">
                        {error}
                    </p>
                )}

                {/* Sticky toolbar — search · chips · sort */}
                <div className="shrink-0 space-y-2.5 rounded-2xl border border-slate-200/70 bg-white p-3 shadow-sm">
                    <div className="flex items-center gap-2">
                        <div className="flex flex-1 items-center gap-2 rounded-xl border border-slate-200 bg-slate-50/60 px-3 py-2 focus-within:border-indigo-300 focus-within:bg-white">
                            <Search className="h-4 w-4 shrink-0 text-slate-400" />
                            <input
                                value={query}
                                onChange={(e) => setQuery(e.target.value)}
                                placeholder={t("Search files...", "ファイルを検索...")}
                                aria-label={t("Search files", "ファイルを検索")}
                                className="min-w-0 flex-1 bg-transparent text-sm text-slate-800 outline-none placeholder:text-slate-400"
                            />
                            {query && (
                                <button
                                    type="button"
                                    onClick={() => setQuery("")}
                                    aria-label={t("Clear search", "検索をクリア")}
                                    className="rounded-md p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
                                >
                                    <X className="h-3.5 w-3.5" />
                                </button>
                            )}
                        </div>
                        <label className="sr-only" htmlFor="kb-sort">
                            {t("Sort", "並び替え")}
                        </label>
                        <select
                            id="kb-sort"
                            value={sort}
                            onChange={(e) => setSort(e.target.value as SortId)}
                            className="shrink-0 rounded-xl border border-slate-200 bg-white px-2.5 py-2 text-xs font-medium text-slate-600 outline-none hover:border-slate-300 focus:border-indigo-300"
                        >
                            <option value="newest">{t("Newest", "新しい順")}</option>
                            <option value="oldest">{t("Oldest", "古い順")}</option>
                            <option value="az">{t("A–Z", "A–Z")}</option>
                            <option value="za">{t("Z–A", "Z–A")}</option>
                            <option value="largest">{t("Largest", "大きい順")}</option>
                            <option value="smallest">{t("Smallest", "小さい順")}</option>
                        </select>
                    </div>
                    <div className="flex flex-wrap gap-1.5" role="tablist" aria-label={t("Filter by type", "種類で絞り込み")}>
                        {CATS.map((c) => {
                            const n = catCounts.get(c.id) ?? 0;
                            if (c.id !== "all" && n === 0) return null;
                            const active = cat === c.id;
                            return (
                                <button
                                    key={c.id}
                                    type="button"
                                    role="tab"
                                    aria-selected={active}
                                    onClick={() => setCat(c.id)}
                                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
                                        active
                                            ? "border-indigo-600 bg-indigo-600 text-white shadow-sm"
                                            : "border-slate-200 bg-white text-slate-600 hover:border-indigo-200 hover:bg-indigo-50/50"
                                    }`}
                                >
                                    {ja ? c.ja : c.en}
                                    <span className={`tabular-nums ${active ? "text-indigo-100" : "text-slate-400"}`}>{n}</span>
                                </button>
                            );
                        })}
                    </div>
                </div>

                {/* Scrolling file list — the ONLY scroll region */}
                <div className="relative min-h-0 flex-1 overflow-hidden rounded-2xl border border-slate-200/70 bg-white shadow-sm">
                    {loading ? (
                        <div className="flex h-full items-center justify-center text-sm text-slate-400">
                            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> {t("Loading…", "読み込み中…")}
                        </div>
                    ) : files.length === 0 ? (
                        <EmptyKB onBrowse={() => fileInput.current?.click()} t={t} />
                    ) : shown.length === 0 ? (
                        <div className="flex h-full flex-col items-center justify-center gap-1 text-center text-sm text-slate-400">
                            <Search className="h-6 w-6 text-slate-300" />
                            {t("No files match your search.", "条件に一致するファイルがありません。")}
                        </div>
                    ) : (
                        <ul className="stagger-in h-full space-y-1 overflow-y-auto p-2" role="listbox" aria-label={messages.files}>
                            {shown.map((r) => {
                                const isSel = selected.has(r.file_id);
                                const confirming = pendingDelete === r.file_id;
                                return (
                                    <li key={r.file_id} role="presentation">
                                        <div
                                            role="option"
                                            aria-selected={isSel}
                                            tabIndex={0}
                                            onClick={() => onSelect(r)}
                                            onKeyDown={(e) => {
                                                if (e.key === "Enter") {
                                                    e.preventDefault();
                                                    onSelect(r);
                                                }
                                            }}
                                            className={`group/row relative flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2.5 transition-all duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400 ${
                                                isSel
                                                    ? "border-indigo-300 bg-indigo-50/60"
                                                    : "border-transparent hover:-translate-y-px hover:border-slate-200 hover:bg-slate-50/80 hover:shadow-sm"
                                            }`}
                                        >
                                            {/* select checkbox — appears on hover / when selecting */}
                                            <label
                                                className={`grid h-8 w-8 shrink-0 place-items-center transition-opacity ${
                                                    isSel || selected.size > 0 ? "opacity-100" : "opacity-0 group-hover/row:opacity-100"
                                                }`}
                                                onClick={(e) => e.stopPropagation()}
                                            >
                                                <input
                                                    type="checkbox"
                                                    checked={isSel}
                                                    onChange={() => toggleSelect(r.file_id)}
                                                    aria-label={t(`Select ${displayName(r)}`, `${displayName(r)} を選択`)}
                                                    className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-400"
                                                />
                                            </label>
                                            {/* icon — hidden when checkbox shows (same slot on hover) */}
                                            <span
                                                className={`-ml-11 grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-slate-50 ring-1 ring-slate-100 transition-opacity ${
                                                    isSel || selected.size > 0 ? "opacity-0" : "opacity-100 group-hover/row:opacity-0"
                                                }`}
                                                aria-hidden
                                            >
                                                <KindGlyph row={r} />
                                            </span>

                                            <div className="min-w-0 flex-1">
                                                <div className="flex items-center gap-2">
                                                    <span className="truncate text-sm font-medium text-slate-800">{displayName(r)}</span>
                                                    <span className="shrink-0 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                                                        {extOf(r) || r.kind}
                                                    </span>
                                                </div>
                                                <div className="mt-0.5 flex items-center gap-2 text-[11px] text-slate-500">
                                                    <span className="tabular-nums">{fmtBytes(r.size_bytes)}</span>
                                                    <span aria-hidden>·</span>
                                                    <span>{ago(r.created_at, ja) || t("uploaded", "アップロード済み")}</span>
                                                    {chunksOf(r) !== null && chunksOf(r)! > 0 && (
                                                        <>
                                                            <span aria-hidden>·</span>
                                                            <span className="inline-flex items-center gap-1">
                                                                <Layers className="h-3 w-3" />
                                                                {chunksOf(r)} {ja ? "チャンク" : chunksOf(r) === 1 ? "chunk" : "chunks"}
                                                            </span>
                                                        </>
                                                    )}
                                                </div>
                                            </div>

                                            {/* status badge (hides on hover to reveal actions) */}
                                            <div className="shrink-0 transition-opacity group-hover/row:opacity-0">
                                                <StatusBadge row={r} ja={ja} />
                                            </div>

                                            {/* hover actions */}
                                            {!confirming && (
                                                <div
                                                    className="absolute right-3 flex items-center gap-1 opacity-0 transition-opacity group-hover/row:opacity-100"
                                                    onClick={(e) => e.stopPropagation()}
                                                >
                                                    <RowBtn label={t("Open", "開く")} onClick={() => onSelect(r)}>
                                                        <ArrowUpRight className="h-3.5 w-3.5" />
                                                    </RowBtn>
                                                    <RowBtn label={t("Ask the assistant", "アシスタントに質問")} onClick={() => askAbout(r)}>
                                                        <Sparkles className="h-3.5 w-3.5" />
                                                    </RowBtn>
                                                    <RowBtn label={messages.deleteFile} danger onClick={() => setPendingDelete(r.file_id)}>
                                                        <Trash2 className="h-3.5 w-3.5" />
                                                    </RowBtn>
                                                </div>
                                            )}

                                            {confirming && (
                                                <div
                                                    className="absolute right-2 flex items-center gap-2 rounded-lg border border-rose-200 bg-white px-2 py-1 shadow-md"
                                                    onClick={(e) => e.stopPropagation()}
                                                >
                                                    <span className="text-[11px] text-slate-600">{t("Delete?", "削除しますか？")}</span>
                                                    <button
                                                        type="button"
                                                        className="rounded-md px-1.5 py-0.5 text-[11px] text-slate-500 hover:bg-slate-100"
                                                        onClick={() => setPendingDelete(null)}
                                                    >
                                                        {t("Cancel", "キャンセル")}
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className="rounded-md bg-rose-600 px-1.5 py-0.5 text-[11px] font-medium text-white hover:bg-rose-700"
                                                        onClick={() => void removeOne(r.file_id)}
                                                    >
                                                        {t("Delete", "削除")}
                                                    </button>
                                                </div>
                                            )}
                                        </div>
                                    </li>
                                );
                            })}
                        </ul>
                    )}

                    {/* bulk action bar */}
                    {selected.size > 0 && (
                        <div className="cal-era-fade absolute inset-x-3 bottom-3 flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-900 px-3 py-2 text-white shadow-lg">
                            <span className="text-sm font-medium">
                                {selected.size} {t("selected", "件選択中")}
                            </span>
                            <div className="ml-auto flex items-center gap-1.5">
                                <button
                                    type="button"
                                    onClick={exportMetadata}
                                    className="inline-flex items-center gap-1.5 rounded-lg bg-white/10 px-2.5 py-1 text-xs font-medium hover:bg-white/20"
                                >
                                    <Download className="h-3.5 w-3.5" /> {t("Export metadata", "メタデータを書き出し")}
                                </button>
                                <button
                                    type="button"
                                    onClick={() => void bulkDelete()}
                                    className="inline-flex items-center gap-1.5 rounded-lg bg-rose-500 px-2.5 py-1 text-xs font-medium hover:bg-rose-600"
                                >
                                    <Trash2 className="h-3.5 w-3.5" /> {t("Delete", "削除")}
                                </button>
                                <button
                                    type="button"
                                    onClick={() => setSelected(new Set())}
                                    aria-label={t("Clear selection", "選択を解除")}
                                    className="rounded-lg p-1 hover:bg-white/10"
                                >
                                    <X className="h-4 w-4" />
                                </button>
                            </div>
                        </div>
                    )}
                </div>
            </main>

            {/* ASIDE — knowledge insights · recent (fixed, own scroll if needed) */}
            <aside className="col-span-12 flex min-h-0 flex-col gap-4 overflow-y-auto lg:col-span-4">
                <div className="rounded-2xl border border-indigo-100 bg-gradient-to-br from-indigo-50 via-white to-rose-50 p-5 shadow-sm">
                    <div className="mb-3 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-indigo-500">
                        <Database className="h-3.5 w-3.5" /> {t("Knowledge Base", "ナレッジベース")}
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                        <Stat value={loading ? "—" : files.length.toLocaleString()} label={t("Files", "ファイル")} />
                        <Stat value={loading ? "—" : stats.chunks.toLocaleString()} label={t("Chunks", "チャンク")} />
                        <Stat value={loading ? "—" : fmtBytes(stats.bytes)} label={t("Storage", "ストレージ")} />
                        <Stat value={loading ? "—" : ago(stats.latestISO, ja) || "—"} label={t("Last indexed", "最終索引")} />
                    </div>
                    {files.length > 0 && (
                        <div className="mt-4">
                            <div className="mb-1 flex items-center justify-between text-[11px] text-slate-500">
                                <span>{t("Indexed & searchable", "索引・検索可能")}</span>
                                <span className="tabular-nums">
                                    {stats.indexed}/{files.length}
                                </span>
                            </div>
                            <div className="h-2 overflow-hidden rounded-full bg-white/70 ring-1 ring-indigo-100">
                                <span
                                    className="block h-full rounded-full bg-gradient-to-r from-indigo-500 to-emerald-500 transition-all duration-500"
                                    style={{ width: `${Math.round((stats.indexed / files.length) * 100)}%` }}
                                />
                            </div>
                        </div>
                    )}
                </div>

                <div className="rounded-2xl border border-slate-200/70 bg-white p-5 shadow-sm">
                    <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">
                        <Clock className="h-4 w-4 text-slate-500" /> {t("Recently indexed", "最近の索引")}
                    </div>
                    {recent.length > 0 ? (
                        <div className="space-y-1">
                            {recent.map((r) => (
                                <button
                                    key={r.file_id}
                                    onClick={() => onSelect(r)}
                                    className="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-slate-50"
                                >
                                    <span className="grid h-7 w-7 shrink-0 place-items-center rounded-md bg-slate-50 ring-1 ring-slate-100">
                                        <KindGlyph row={r} className="h-3.5 w-3.5" />
                                    </span>
                                    <span className="min-w-0 flex-1">
                                        <span className="block truncate text-sm text-slate-800">{displayName(r)}</span>
                                        <span className="block text-[11px] text-slate-500">{ago(r.created_at, ja)}</span>
                                    </span>
                                    <StatusBadge row={r} ja={ja} />
                                </button>
                            ))}
                        </div>
                    ) : (
                        <p className="text-sm text-slate-500">{t("No files yet.", "ファイルがありません。")}</p>
                    )}
                </div>

                <button
                    onClick={() => router.push(productPath(product, "brain"))}
                    className="block rounded-2xl border border-slate-200 bg-white p-4 text-left text-sm text-slate-600 shadow-sm transition-colors hover:border-indigo-200"
                >
                    <span className="flex items-center gap-2 font-medium text-slate-800">
                        <Sparkles className="h-4 w-4 text-indigo-400" />
                        {t("Ask the Brain to cite these files", "ブレインにこれらのファイルを引用させる")}
                        <ArrowUpRight className="ml-auto h-3.5 w-3.5 text-slate-400" />
                    </span>
                </button>
            </aside>
        </div>
    );
}

/* ── small building blocks ──────────────────────────────────────────────────── */
function RowBtn({
    label,
    onClick,
    danger,
    children,
}: {
    label: string;
    onClick: () => void;
    danger?: boolean;
    children: React.ReactNode;
}) {
    return (
        <button
            type="button"
            title={label}
            aria-label={label}
            onClick={onClick}
            className={`grid h-7 w-7 place-items-center rounded-lg border bg-white shadow-sm transition-colors ${
                danger
                    ? "border-slate-200 text-slate-500 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-600"
                    : "border-slate-200 text-slate-500 hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-600"
            }`}
        >
            {children}
        </button>
    );
}

function Stat({ value, label }: { value: string; label: string }) {
    return (
        <div className="rounded-xl border border-white/60 bg-white/70 px-3 py-2">
            <div className="font-serif text-xl leading-tight text-slate-900 tabular-nums">{value}</div>
            <div className="text-[11px] text-slate-500">{label}</div>
        </div>
    );
}

function EmptyKB({ onBrowse, t }: { onBrowse: () => void; t: (en: string, ja: string) => string }) {
    return (
        <div className="flex h-full flex-col items-center justify-center gap-3 p-8 text-center">
            <span className="grid h-16 w-16 place-items-center rounded-2xl bg-gradient-to-br from-indigo-50 to-sky-50 text-indigo-400 ring-1 ring-indigo-100">
                <UploadCloud className="h-7 w-7" />
            </span>
            <div>
                <p className="font-serif text-lg text-slate-800">{t("Upload your first document", "最初の文書をアップロード")}</p>
                <p className="mt-1 text-sm text-slate-500">
                    {t("Drag & drop a file, or browse — it becomes searchable knowledge.", "ファイルをドラッグ＆ドロップするか参照してください。検索可能なナレッジになります。")}
                </p>
            </div>
            <button
                type="button"
                onClick={onBrowse}
                className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-md transition-colors hover:bg-indigo-700"
            >
                <UploadCloud className="h-4 w-4" /> {t("Browse files", "ファイルを参照")}
            </button>
        </div>
    );
}
