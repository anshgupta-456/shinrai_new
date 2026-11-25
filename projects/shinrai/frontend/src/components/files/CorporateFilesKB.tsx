"use client";

/**
 * CorporateFilesKB — Corporate Knowledge Base (premium enterprise redesign).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Page scroll for hero/stats/upload; the file list lives in a bounded left panel
 * that scrolls internally (scroll-chains to the page at edges). Right rail sticks
 * on desktop and scrolls with the page. All stats derive from real file rows.
 */
import { displayName, FileViewer } from "@/components/files/FileViewer";
import {
    Sheet,
    SheetContent,
    SheetDescription,
    SheetHeader,
    SheetTitle,
} from "@/components/shadcn/sheet";
import { SkeletonFileList } from "@/components/ui/Skeleton";
import { useApp } from "@/lib/app-context";
import { deleteFile, ingestFileWithProgress, listFiles, listFilesWithCapabilities, pingHealth, rereadFile, unlockFile, type FileRow } from "@/lib/coreClient";
import { UnlockDialog } from "./UnlockDialog";
import { isBeingRead, parseFileQuality, qualityChip } from "@/lib/fileQuality";
import { uploadErrorMessage } from "@/lib/uploadError";
import { productPath } from "@/lib/product-routes";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import {
    Activity,
    AlertCircle,
    ArrowUpRight,
    Brain,
    CheckCircle2,
    Clock,
    Database,
    Download,
    Eye,
    FileSpreadsheet,
    FileText,
    FileType2,
    FolderOpen,
    Image as ImageIcon,
    KeyRound,
    Layers,
    Loader2,
    MoreHorizontal,
    Presentation,
    RefreshCw,
    Search,
    Sparkles,
    Trash2,
    Upload,
    UploadCloud,
    X,
    Zap,
} from "lucide-react";

const INTERNAL_KINDS = new Set(["recording", "transcript", "minutes", "submission"]);
const RECENT_SEARCH_KEY = "shinrai.corp-files.recent-searches";

const UPLOAD_STAGES_EN = ["Uploading", "Extracting", "OCR", "Chunking", "Embedding", "Indexed"] as const;
const UPLOAD_STAGES_JA = ["アップロード", "抽出", "OCR", "チャンク化", "埋め込み", "索引完了"] as const;
/** What the BE is actually doing, for the upload banner. */
function stageLabel(badge: BadgeKind, ja: boolean): string | undefined {
    switch (badge) {
        case "parsing":
            return ja ? "抽出中" : "Extracting text";
        case "embedding":
            return ja ? "索引中" : "Indexing";
        case "transcribing":
            return ja ? "文字起こし中" : "Transcribing";
        case "processing":
        case "queued":
            return ja ? "処理中" : "Processing";
        default:
            return undefined;
    }
}

const PROCESS_STAGES_EN = ["Extracting", "OCR", "Chunking", "Embedding", "Indexing"];
const PROCESS_STAGES_JA = ["抽出", "OCR", "チャンク化", "埋め込み", "索引中"];

// Curated ids, plus `ext:<extension>` for anything uploaded that none of them
// cover — the library should describe itself, not a fixed menu.
type CuratedCatId = "all" | "pdf" | "docx" | "txt" | "md" | "csv" | "image" | "ppt" | "xls";
type CatId = CuratedCatId | `ext:${string}`;
import { HeroJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
type SortId = "newest" | "oldest" | "az" | "za" | "largest" | "smallest";

type StatusFilter = "all" | "indexed" | "processing" | "failed" | "queued" | "unindexed";
type DateFilter = "all" | "today" | "week" | "month";
type BadgeKind =
    | "indexed"
    | "processing"
    | "parsing"
    | "chunking"
    | "embedding"
    | "transcribing"
    | "failed"
    | "protected"
    | "retrying"
    | "queued"
    | "unindexed";

// Badges that mean "work is still coming". The Processing filter matches these;
// `unindexed` is deliberately NOT one — its work is over.
const IN_FLIGHT_BADGES = new Set<BadgeKind>([
    "processing",
    "parsing",
    "chunking",
    "embedding",
    "transcribing",
    "queued",
]);

const CATS: Array<{ id: CuratedCatId; en: string; ja: string; test: (ext: string, row: FileRow) => boolean }> = [
    { id: "all", en: "All types", ja: "すべて", test: () => true },
    { id: "pdf", en: "PDF", ja: "PDF", test: (e, r) => e === "pdf" || r.kind === "pdf" },
    { id: "docx", en: "Word", ja: "Word", test: (e) => /^(docx?|odt)$/.test(e) },
    { id: "md", en: "Markdown", ja: "Markdown", test: (e) => /^(md|markdown)$/.test(e) },
    { id: "txt", en: "Text", ja: "テキスト", test: (e) => /^(txt|log|rtf)$/.test(e) },
    { id: "csv", en: "CSV", ja: "CSV", test: (e) => e === "csv" },
    { id: "xls", en: "Sheets", ja: "表計算", test: (e) => /^(xlsx?|ods|csv)$/.test(e) },
    { id: "ppt", en: "Slides", ja: "スライド", test: (e) => /^(pptx?|odp|key)$/.test(e) },
    { id: "image", en: "Images", ja: "画像", test: (e, r) => /^(png|jpe?g|gif|webp|tiff?|svg|bmp)$/.test(e) || r.kind === "image" },
];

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
// The sidecar has answered for this row: only a completed parse writes these.
// The sync ingest lane records no `status` at all (routes/ingest.ts writes just
// chunks_indexed/blob_ext/page_count/ocr_used/source_kind), so its finished rows
// are identifiable only by that evidence — without this, a sync upload that
// indexed nothing is indistinguishable from one whose job never ran.
function hasParseEvidence(row: FileRow): boolean {
    const m = metaOf(row);
    return m.source_kind !== undefined || m.page_count !== undefined || m.ocr_used !== undefined || m.quality !== undefined;
}
/** True while the vision re-read is still running (see routes/ingest.ts).
 *  Bounded so a stamp stranded by a restart cannot spin the UI forever. */
const ENRICHING_MAX_AGE_MS = 5 * 60_000;
function isEnrichingNow(row: FileRow): boolean {
    const since = metaOf(row).enriching_since;
    if (typeof since !== "string") return false;
    const t = Date.parse(since);
    return Number.isFinite(t) && Date.now() - t < ENRICHING_MAX_AGE_MS;
}

// BE-written file statuses (routes/ingest.ts): processing · transcribing · done
// · failed, plus null — either a metadata-only row no job picks up, or the sync
// lane, which never writes one.
function badgeOf(row: FileRow): BadgeKind {
    const s = statusOf(row);
    // A service was down (the parser, OCR on the GPU box, the Brain): the BE runs the job again by itself, so
    // this is not the operator's failure to act on (routes/ingest.ts failRetryable, lib/interruptedJobs.ts).
    if (s === "failed") {
        if (metaOf(row).retryable === true) return "retrying";
        // A locked PDF (bank and depository statements arrive as email attachments) is not a fault of the system: the
        // parser said so, and the only way out is the owner's — so it gets its own label, not a red "Failed".
        const why = metaOf(row).reason;
        return typeof why === "string" && /password-protected/i.test(why) ? "protected" : "failed";
    }
    if (s === "processing") return "processing";
    if (s === "parsing") return "parsing";
    if (s === "embedding") return "embedding";
    // The vision re-read happens after "done" and is reported as a timestamp,
    // not a status: a status would strand the row if the BE restarted mid-run.
    // Recent means still working; anything older is a leftover and ignored.
    if (isEnrichingNow(row)) return "embedding";
    if (s === "transcribing") return "transcribing";
    if ((chunksOf(row) ?? 0) > 0) return "indexed";
    // Terminal with nothing indexed — parse succeeded but no chunk reached the
    // brain (embed/GBrain down, or a document with no extractable text). This
    // used to fall through to "queued", so a finished job showed a clock and
    // the operator waited on work that was already over.
    if (s === "done" || hasParseEvidence(row)) return "unindexed";
    return "queued";
}
/** A folder's name as shown: the ones the system creates are named in both languages, a user's own are shown as they are. */
function folderTitle(name: string, ja: boolean): string {
    if (!ja) return name;
    const known: Record<string, string> = {
        "Email attachments": "メールの添付ファイル",
        transcripts: "文字起こし",
        recordings: "録音",
    };
    return known[name] ?? name;
}
function folderLabel(row: FileRow): string {
    const folder = (row.folder || "").replace(/^\/+|\/+$/g, "");
    if (!folder || folder === ".") return "—";
    return folder.split("/").slice(-1)[0] || folder;
}
function inDateRange(iso: string, filter: DateFilter): boolean {
    if (filter === "all") return true;
    const t = new Date(iso).getTime();
    if (Number.isNaN(t)) return false;
    const now = Date.now();
    const day = 86400000;
    if (filter === "today") return now - t < day;
    if (filter === "week") return now - t < day * 7;
    return now - t < day * 30;
}
function readRecentSearches(): string[] {
    try {
        const raw = localStorage.getItem(RECENT_SEARCH_KEY);
        if (!raw) return [];
        const parsed = JSON.parse(raw) as unknown;
        return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string").slice(0, 6) : [];
    } catch {
        return [];
    }
}
function pushRecentSearch(q: string) {
    const trimmed = q.trim();
    if (!trimmed) return;
    const next = [trimmed, ...readRecentSearches().filter((s) => s !== trimmed)].slice(0, 6);
    localStorage.setItem(RECENT_SEARCH_KEY, JSON.stringify(next));
}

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

function StatusBadge({ row, ja }: { row: FileRow; ja: boolean }) {
    const kind = badgeOf(row);
    const chunks = chunksOf(row);
    const map: Record<BadgeKind, { icon: ReactNode; label: string; cls: string }> = {
        indexed: {
            icon: <CheckCircle2 className="h-3 w-3" aria-hidden />,
            label: ja ? "索引済み" : "Indexed",
            cls: "kb-badge-indexed",
        },
        processing: {
            icon: <Loader2 className="h-3 w-3 animate-spin" aria-hidden />,
            label: ja ? "処理中" : "Processing",
            cls: "kb-badge-processing",
        },
        parsing: {
            icon: <Loader2 className="h-3 w-3 animate-spin" aria-hidden />,
            label: ja ? "解析中" : "Parsing",
            cls: "kb-badge-processing",
        },
        chunking: {
            icon: <Loader2 className="h-3 w-3 animate-spin" aria-hidden />,
            label: ja ? "チャンク化" : "Chunking",
            cls: "kb-badge-processing",
        },
        embedding: {
            icon: <Loader2 className="h-3 w-3 animate-spin" aria-hidden />,
            label: ja ? "埋め込み" : "Embedding",
            cls: "kb-badge-processing",
        },
        transcribing: {
            icon: <Loader2 className="h-3 w-3 animate-spin" aria-hidden />,
            label: ja ? "文字起こし中" : "Transcribing",
            cls: "kb-badge-processing",
        },
        failed: {
            icon: <AlertCircle className="h-3 w-3" aria-hidden />,
            label: ja ? "失敗" : "Failed",
            cls: "kb-badge-failed",
        },
        protected: {
            icon: <AlertCircle className="h-3 w-3" aria-hidden />,
            label: ja ? "パスワード保護" : "Password-protected",
            cls: "kb-badge-unindexed",
        },
        retrying: {
            icon: <Clock className="h-3 w-3" aria-hidden />,
            label: ja ? "再試行待ち" : "Will retry",
            cls: "kb-badge-queued",
        },
        queued: {
            icon: <Clock className="h-3 w-3" aria-hidden />,
            label: ja ? "待機中" : "Queued",
            cls: "kb-badge-queued",
        },
        unindexed: {
            icon: <AlertCircle className="h-3 w-3" aria-hidden />,
            label: ja ? "未索引" : "Not indexed",
            cls: "kb-badge-unindexed",
        },
    };
    const b = map[kind];
    // The empty terminal state is the one an operator cannot act on from the
    // label alone, so it earns a tooltip that names the likely cause.
    const reason = metaOf(row).reason;
    const title =
        kind === "indexed" && chunks
            ? // a finished document can still carry a note: longer than the Brain takes, or image pages OCR could not read yet
              typeof reason === "string" && reason
                ? `${chunks} chunks — ${reason}`
                : `${chunks} chunks`
            : kind === "unindexed"
              ? ja
                  ? "処理は完了しましたが、索引された内容がありません（検索対象外）"
                  : "Processing finished but nothing was indexed — this file is not searchable"
              : (kind === "failed" || kind === "retrying" || kind === "protected") && typeof reason === "string"
                ? reason
                : b.label;
    return (
        <span className={`kb-status-badge ${b.cls}`} title={title}>
            {b.icon}
            {b.label}
        </span>
    );
}

const FILE_ROW_HEIGHT = 88;
const FILE_LIST_VISIBLE_ROWS = 10.5;
const FILE_LIST_OVERSCAN = 6;

export function CorporateFilesKB({
    onSelect,
    initialFileId,
}: {
    onSelect?: (row: FileRow) => void;
    initialFileId?: string | null;
}) {
    const { session, product, locale, messages } = useApp();
    const router = useRouter();
    const ja = locale === "ja";
    const t = (en: string, jaStr: string) => (ja ? jaStr : en);

    const [files, setFiles] = useState<FileRow[]>([]);
    // The BE's vision lane re-reads weak pages: only then does "Read again" help a low-confidence document.
    const [weakPageVision, setWeakPageVision] = useState(false);
    const [loading, setLoading] = useState(true);
    const [query, setQuery] = useState("");
    const [searchFocused, setSearchFocused] = useState(false);
    const [recentSearches, setRecentSearches] = useState<string[]>([]);
    const [cat, setCat] = useState<CatId>("all");
    const [sort, setSort] = useState<SortId>("newest");
    const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
    const [dateFilter, setDateFilter] = useState<DateFilter>("all");
    const [folderFilter, setFolderFilter] = useState<string>("all");
    const [selected, setSelected] = useState<Set<string>>(new Set());
    const [preview, setPreview] = useState<FileRow | null>(null);
    const [pendingDelete, setPendingDelete] = useState<string | null>(null);
    const [dragOver, setDragOver] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [apiError, setApiError] = useState<string | null>(null);
    const [apiOk, setApiOk] = useState<boolean | null>(null);
    const [upload, setUpload] = useState<{
        name: string;
        pct: number;
        stage: "uploading" | "processing";
        /** The stage the BE is actually in (parsing / embedding / enriching). */
        label?: string;
    } | null>(null);
    const [stageIdx, setStageIdx] = useState(0);
    const [success, setSuccess] = useState<{ name: string; chunks: number } | null>(null);
    const fileInput = useRef<HTMLInputElement>(null);
    const listScrollRef = useRef<HTMLDivElement>(null);
    const [listScrollTop, setListScrollTop] = useState(0);
    const [listViewportHeight, setListViewportHeight] = useState(0);

    const opts = session ? { token: session.token, product } : null;

    const refresh = useCallback(async () => {
        if (!opts) return;
        setLoading(true);
        setApiError(null);
        try {
            const [healthy, listed] = await Promise.all([pingHealth(), listFilesWithCapabilities(opts)]);
            setApiOk(healthy);
            setWeakPageVision(listed.weakPageVision);
            setFiles(listed.files.filter((r) => !INTERNAL_KINDS.has(r.kind)));
        } catch (err) {
            setApiOk(false);
            setApiError(err instanceof Error ? err.message : t("Could not load files", "ファイルを読み込めませんでした"));
        } finally {
            setLoading(false);
        }
    }, [session?.token, product]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        void refresh();
        setRecentSearches(readRecentSearches());
    }, [refresh]);

    // "Read again" (a document that extracted poorly): the BE queues the job from the stored original and the row moves through
    // processing → done (~10 s a page), so watch the list until this row is out of the in-progress statuses, then show the new
    // reading in the open viewer. Stops if the page is closed.
    const [rereadingId, setRereadingId] = useState<string | null>(null);
    // Unlocking a password-protected PDF: the file whose dialog is open, whether a request is running, why the last one failed.
    const [unlockTarget, setUnlockTarget] = useState<FileRow | null>(null);
    const [unlockBusy, setUnlockBusy] = useState(false);
    const [unlockError, setUnlockError] = useState<string | null>(null);
    const [unlockNote, setUnlockNote] = useState<string | null>(null);
    const alive = useRef(true);
    useEffect(() => {
        alive.current = true;
        return () => {
            alive.current = false;
        };
    }, []);
    const openUnlock = (row: FileRow) => {
        setUnlockError(null);
        setUnlockTarget(row);
    };
    const closeUnlock = () => {
        if (unlockBusy) return;
        setUnlockTarget(null);
        setUnlockError(null);
    };

    const submitUnlock = useCallback(
        async (password: string, alsoOthers: boolean) => {
            if (!opts || !unlockTarget) return;
            setUnlockBusy(true);
            setUnlockError(null);
            try {
                const res = await unlockFile(opts, unlockTarget.file_id, password, alsoOthers);
                const name = unlockTarget.name;
                setUnlockTarget(null); // the dialog (and the password in it) is gone from here on
                const more = res.alsoUnlocked;
                setUnlockNote(
                    more > 0
                        ? t(`Unlocked ${name} and ${more} more — reading them now.`, `${name} ほか ${more} 件のロックを解除しました。読み取り中です。`)
                        : t(`Unlocked ${name} — reading it now.`, `${name} のロックを解除しました。読み取り中です。`),
                );
                // the rows move processing → done; watch the list until nothing is being read any more
                for (let i = 0; i < 60 && alive.current; i += 1) {
                    await new Promise((r) => setTimeout(r, 3000));
                    const rows = await listFiles(opts);
                    if (!alive.current) return;
                    setFiles(rows.filter((r) => !INTERNAL_KINDS.has(r.kind)));
                    if (!rows.some((r) => isBeingRead(r.meta))) {
                        setUnlockNote(null);
                        return;
                    }
                }
            } catch (err) {
                if (!alive.current) return;
                const why = err instanceof Error ? err.message : "";
                setUnlockError(
                    why === "wrong_password"
                        ? t("That password did not open this file. Check it and try again.", "このパスワードではファイルを開けませんでした。確認してもう一度お試しください。")
                        : why === "parser_unavailable"
                          ? t("The document reader is not reachable right now. Try again in a minute.", "文書リーダーに接続できません。しばらくしてからもう一度お試しください。")
                          : why === "processing"
                            ? t("This file is already being read.", "このファイルは既に処理中です。")
                            : why === "original_missing"
                              ? t("The stored original is gone — upload the file again.", "保存された原本がありません。もう一度アップロードしてください。")
                              : t("Could not unlock the file.", "ロックを解除できませんでした。"),
                );
            } finally {
                if (alive.current) setUnlockBusy(false);
            }
        },
        [session?.token, product, unlockTarget], // eslint-disable-line react-hooks/exhaustive-deps
    );

    const rereadRow = useCallback(
        async (row: FileRow) => {
            if (!opts) return;
            setRereadingId(row.file_id);
            setApiError(null);
            try {
                await rereadFile(opts, row.file_id);
                for (let i = 0; i < 300 && alive.current; i += 1) {
                    await new Promise((r) => setTimeout(r, 4000));
                    const rows = await listFiles(opts);
                    if (!alive.current) return;
                    setFiles(rows.filter((r) => !INTERNAL_KINDS.has(r.kind)));
                    const now = rows.find((r) => r.file_id === row.file_id);
                    if (!now) return;
                    if (!isBeingRead(now.meta)) {
                        setPreview((p) => (p && p.file_id === now.file_id ? now : p));
                        return;
                    }
                }
            } catch (err) {
                if (alive.current) {
                    const why = err instanceof Error ? err.message : "";
                    setApiError(
                        why === "original_missing"
                            ? t("The stored original is gone — upload the file again", "保存された原本がありません。もう一度アップロードしてください")
                            : why === "already_processing"
                              ? t("This file is already being read", "このファイルは既に処理中です")
                              : t("Could not read the file again", "再読み取りに失敗しました"),
                    );
                }
            } finally {
                if (alive.current) setRereadingId(null);
            }
        },
        [session?.token, product], // eslint-disable-line react-hooks/exhaustive-deps
    );

    useEffect(() => {
        if (!initialFileId || files.length === 0) return;
        const row = files.find((r) => r.file_id === initialFileId);
        if (row) openFile(row);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [initialFileId, files]);

    useEffect(() => {
        if (upload?.stage !== "processing") return;
        const stages = ja ? PROCESS_STAGES_JA : PROCESS_STAGES_EN;
        const id = window.setInterval(() => setStageIdx((i) => (i + 1) % stages.length), 1400);
        return () => window.clearInterval(id);
    }, [upload?.stage, ja]);

    useEffect(() => {
        if (!success) return;
        const id = window.setTimeout(() => setSuccess(null), 6000);
        return () => window.clearTimeout(id);
    }, [success]);

    const folders = useMemo(() => {
        const counts = new Map<string, number>();
        for (const f of files) {
            const label = folderLabel(f);
            if (label === "—") continue;
            counts.set(label, (counts.get(label) ?? 0) + 1);
        }
        return Array.from(counts.entries()).sort((a, b) => b[1] - a[1]).slice(0, 8);
    }, [files]);

    const catCounts = useMemo(() => {
        const m = new Map<CatId, number>();
        for (const c of CATS) m.set(c.id, 0);
        for (const f of files) {
            const e = extOf(f);
            let matched = false;
            for (const c of CATS) {
                if (c.id !== "all" && c.test(e, f)) {
                    m.set(c.id, (m.get(c.id) ?? 0) + 1);
                    matched = true;
                }
            }
            // An extension no curated chip covers still deserves one, so an
            // .epub or .zip is filterable the day it is uploaded.
            if (!matched && e) {
                const id: CatId = `ext:${e}`;
                m.set(id, (m.get(id) ?? 0) + 1);
            }
        }
        m.set("all", files.length);
        return m;
    }, [files]);

    /** The chips to show: every type actually present, commonest first. */
    const visibleCats = useMemo(() => {
        const label = (id: CatId): { en: string; ja: string } => {
            const curated = CATS.find((c) => c.id === id);
            if (curated) return { en: curated.en, ja: curated.ja };
            const e = String(id).slice(4);
            return { en: e.toUpperCase(), ja: e.toUpperCase() };
        };
        const present = [...catCounts.entries()]
            .filter(([id, n]) => id !== "all" && n > 0)
            .sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0])))
            .map(([id, n]) => ({ id, n, ...label(id) }));
        return [{ id: "all" as CatId, n: files.length, en: "All types", ja: "すべて" }, ...present];
    }, [catCounts, files.length]);

    const shown = useMemo(() => {
        const catDef =
            CATS.find((c) => c.id === cat) ??
            (String(cat).startsWith("ext:")
                ? { id: cat, en: "", ja: "", test: (e: string) => e === String(cat).slice(4) }
                : CATS[0]);
        const q = query.trim().toLowerCase();
        // The top level shows the files that live at the root; a folder's files (email attachments, transcripts, recordings)
        // show when that folder is opened. A search, or a status/date filter, looks across every folder.
        const atRoot = folderFilter === "all" && !q && statusFilter === "all" && dateFilter === "all";
        let out = files.filter((f) => {
            if (!catDef.test(extOf(f), f)) return false;
            if (atRoot && folderLabel(f) !== "—") return false;
            if (folderFilter !== "all" && folderLabel(f) !== folderFilter) return false;
            if (!inDateRange(f.created_at, dateFilter)) return false;
            if (statusFilter !== "all") {
                const badge = badgeOf(f);
                if (statusFilter === "processing") {
                    // work still coming, now or after a retry
                    if (!IN_FLIGHT_BADGES.has(badge) && badge !== "retrying") return false;
                } else if (badge !== statusFilter && !(statusFilter === "failed" && badge === "protected")) {
                    // a locked PDF is a file the system could not read, so the Failed filter still lists it
                    return false;
                }
            }
            if (!q) return true;
            return `${displayName(f)} ${extOf(f)} ${f.folder} ${f.meta}`.toLowerCase().includes(q);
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
    }, [files, cat, query, sort, statusFilter, dateFilter, folderFilter]);

    useEffect(() => {
        const element = listScrollRef.current;
        if (!element) return;
        const measure = () => setListViewportHeight(element.clientHeight);
        measure();
        const observer = new ResizeObserver(measure);
        observer.observe(element);
        return () => observer.disconnect();
    }, [loading, files.length, shown.length]);

    useEffect(() => {
        const element = listScrollRef.current;
        if (element) element.scrollTop = 0;
        setListScrollTop(0);
    }, [cat, query, sort, statusFilter, dateFilter, folderFilter]);

    const visibleRows = useMemo(() => {
        if (shown.length === 0) return { start: 0, rows: [] as FileRow[] };
        const viewportHeight = listViewportHeight || FILE_ROW_HEIGHT * Math.ceil(FILE_LIST_VISIBLE_ROWS);
        const start = Math.max(0, Math.floor(listScrollTop / FILE_ROW_HEIGHT) - FILE_LIST_OVERSCAN);
        const end = Math.min(
            shown.length,
            Math.ceil((listScrollTop + viewportHeight) / FILE_ROW_HEIGHT) + FILE_LIST_OVERSCAN,
        );
        return { start, rows: shown.slice(start, end) };
    }, [shown, listScrollTop, listViewportHeight]);

    const stats = useMemo(() => {
        let chunks = 0;
        let bytes = 0;
        let indexed = 0;
        let uploading = 0;
        for (const f of files) {
            chunks += chunksOf(f) ?? 0;
            bytes += f.size_bytes;
            const badge = badgeOf(f);
            if (badge === "indexed") indexed += 1;
            if (badge === "processing" || statusOf(f) === "processing" || badge === "queued" || badge === "retrying") uploading += 1;
        }
        const coverage = files.length ? Math.round((indexed / files.length) * 100) : 0;
        let searchHealth = t("—", "—");
        if (apiOk === false) searchHealth = t("Offline", "オフライン");
        else if (files.length > 0) {
            if (coverage >= 95) searchHealth = t("Excellent", "良好");
            else if (coverage >= 80) searchHealth = t("Good", "普通");
            else if (coverage >= 50) searchHealth = t("Fair", "要改善");
            else searchHealth = t("Building", "構築中");
        }
        return { chunks, bytes, indexed, uploading, coverage, searchHealth };
    }, [files, ja, apiOk]);

    const activity = useMemo(() => {
        const groups: { label: string; items: Array<{ text: string; time: string }> }[] = [];
        const now = new Date();
        const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
        const todayStart = startOfDay(now);
        const yesterdayStart = todayStart - 86400000;

        const describe = (f: FileRow) => {
            const name = displayName(f);
            const badge = badgeOf(f);
            if (badge === "indexed") return t(`${name} indexed`, `${name} を索引`);
            if (badge === "failed") return t(`${name} failed`, `${name} の処理に失敗`);
            if (badge === "retrying") return t(`${name} will be retried`, `${name} を再試行待ち`);
            if (statusOf(f) === "processing") return t(`${name} processing`, `${name} を処理中`);
            return t(`${name} uploaded`, `${name} をアップロード`);
        };

        const sorted = [...files].sort((a, b) => +new Date(b.created_at) - +new Date(a.created_at)).slice(0, 12);
        const today: typeof groups[0]["items"] = [];
        const yesterday: typeof groups[0]["items"] = [];
        const earlier: typeof groups[0]["items"] = [];

        for (const f of sorted) {
            const ts = new Date(f.created_at).getTime();
            const item = { text: describe(f), time: ago(f.created_at, ja) };
            if (ts >= todayStart) today.push(item);
            else if (ts >= yesterdayStart) yesterday.push(item);
            else if (earlier.length < 4) earlier.push(item);
        }
        if (today.length) groups.push({ label: t("Today", "今日"), items: today });
        if (yesterday.length) groups.push({ label: t("Yesterday", "昨日"), items: yesterday });
        if (earlier.length) groups.push({ label: t("Earlier", "それ以前"), items: earlier });
        return groups;
    }, [files, ja, t]);

    const popular = useMemo(
        () =>
            [...files]
                .filter((f) => badgeOf(f) === "indexed")
                .sort((a, b) => (chunksOf(b) ?? 0) - (chunksOf(a) ?? 0))
                .slice(0, 5),
        [files],
    );

    const openFile = (row: FileRow) => {
        if (onSelect) onSelect(row);
        else setPreview(row);
    };

    const resetFilters = () => {
        setQuery("");
        setCat("all");
        setSort("newest");
        setStatusFilter("all");
        setDateFilter("all");
        setFolderFilter("all");
    };

    const filtersActive =
        query.trim() !== "" ||
        cat !== "all" ||
        sort !== "newest" ||
        statusFilter !== "all" ||
        dateFilter !== "all" ||
        folderFilter !== "all";

    const runUpload = async (list: FileList | File[]) => {
        if (!opts) return;
        setError(null);
        setSuccess(null);
        for (const f of Array.from(list)) {
            setUpload({ name: f.name, pct: 0, stage: "uploading" });
            try {
                const r = await ingestFileWithProgress(opts, f, (pct) =>
                    setUpload({ name: f.name, pct, stage: "uploading" }),
                );
                if (r.processing || IN_FLIGHT_BADGES.has(badgeOf(r.file))) {
                    setUpload({ name: f.name, pct: 100, stage: "processing" });
                    const deadline = Date.now() + 180_000;
                    while (Date.now() < deadline) {
                        // 1s: the BE moves through parsing -> embedding -> enriching,
                        // and a 2s poll skipped straight past the short ones.
                        await new Promise((res) => window.setTimeout(res, 1000));
                        const all = await listFiles(opts);
                        setFiles(all.filter((x) => !INTERNAL_KINDS.has(x.kind)));
                        const row = all.find((x) => x.file_id === r.file.file_id);
                        if (!row) continue;
                        const badge = badgeOf(row);
                        if (!IN_FLIGHT_BADGES.has(badge)) {
                            // A finished job is not a success when it failed, or is waiting for a retry: say why.
                            if (badge === "failed" || badge === "retrying" || badge === "protected") {
                                const why = metaOf(row).reason;
                                setError(typeof why === "string" ? `${f.name}: ${why}` : messages.ingestFailed);
                            } else {
                                setSuccess({ name: f.name, chunks: chunksOf(row) ?? r.chunks_indexed });
                            }
                            break;
                        }
                        // name the stage the BE is really in
                        setUpload({
                            name: f.name,
                            pct: 100,
                            stage: "processing",
                            label: stageLabel(badge, ja),
                        });
                    }
                } else {
                    setSuccess({ name: f.name, chunks: chunksOf(r.file) ?? r.chunks_indexed });
                }
            } catch (err) {
                setError(uploadErrorMessage(err, ja, messages.ingestFailed));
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
            if (preview?.file_id === id) setPreview(null);
            void refresh();
        } catch {
            setError(messages.deleteFileFailed);
        }
    };

    const bulkDelete = async () => {
        if (!opts || selected.size === 0) return;
        for (const id of selected) {
            try {
                await deleteFile(opts, id);
            } catch {
                /* continue */
            }
        }
        setSelected(new Set());
        void refresh();
    };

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

    const commitSearch = (value: string) => {
        setQuery(value);
        pushRecentSearch(value);
        setRecentSearches(readRecentSearches());
    };

    const uploadStages = ja ? UPLOAD_STAGES_JA : UPLOAD_STAGES_EN;
    const activeStageIndex = upload
        ? upload.stage === "uploading"
            ? 0
            : Math.min(uploadStages.length - 1, 1 + (stageIdx % (uploadStages.length - 2)))
        : -1;

    return (
        <div className="kb-shell space-y-6">
            {/* Compact hero — bg-japan wash (PageHeader parity) */}
            <section className="kb-hero-compact relative overflow-hidden rounded-3xl border border-slate-200/70 bg-white/80 p-5 shadow-[0_20px_60px_-30px_rgba(30,41,90,0.35)] backdrop-blur sm:p-6">
                <HeroJapanBackdrop />
                <div className="relative flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
                    <div className="min-w-0">
                        <p className="text-[11px] font-medium uppercase tracking-[0.18em] text-slate-500">
                            {messages.files} · 書類
                        </p>
                        <h1 className="mt-1 font-serif text-2xl leading-tight text-slate-900 sm:text-[1.65rem]">
                            {t("Knowledge Base", "ナレッジベース")}
                        </h1>
                        <p className="mt-1 max-w-2xl text-sm text-slate-600">{messages.filesCorporateSubtitle}</p>
                        <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
                            <span>
                                <strong className="font-semibold text-slate-800 tabular-nums">
                                    {loading ? "—" : files.length.toLocaleString()}
                                </strong>{" "}
                                {t("indexed documents", "索引済み文書")}
                            </span>
                            <span aria-hidden>·</span>
                            <span>
                                <strong className="font-semibold text-slate-800">{loading ? "—" : fmtBytes(stats.bytes)}</strong>{" "}
                                {t("storage", "ストレージ")}
                            </span>
                            <span aria-hidden>·</span>
                            <span>
                                <strong className="font-semibold text-slate-800 tabular-nums">{stats.coverage}%</strong>{" "}
                                {t("search coverage", "検索カバレッジ")}
                            </span>
                        </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-primary inline-flex items-center gap-2 px-4 py-2 text-sm"
                            onClick={() => fileInput.current?.click()}
                            disabled={upload !== null}
                        >
                            <Upload className="h-4 w-4" />
                            {t("Quick upload", "クイックアップロード")}
                        </button>
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost inline-flex items-center gap-2 border border-slate-200 bg-white px-3 py-2 text-sm"
                            onClick={() => router.push(productPath(product, "brain"))}
                        >
                            <Brain className="h-4 w-4 text-indigo-500" />
                            {t("Brain", "ブレイン")}
                        </button>
                    </div>
                </div>
            </section>

            {/* Quick stats */}
            <section className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6" aria-label={t("Knowledge metrics", "ナレッジ指標")}>
                <MetricCard label={t("Files", "ファイル")} value={loading ? "—" : files.length.toLocaleString()} />
                <MetricCard label={t("Chunks", "チャンク")} value={loading ? "—" : stats.chunks.toLocaleString()} />
                <MetricCard label={t("Indexed", "索引済み")} value={loading ? "—" : `${stats.coverage}%`} />
                <MetricCard label={t("Uploading", "処理中")} value={loading ? "—" : String(stats.uploading)} />
                <MetricCard label={t("Storage", "ストレージ")} value={loading ? "—" : fmtBytes(stats.bytes)} />
                <MetricCard label={t("Search health", "検索状態")} value={loading ? "—" : stats.searchHealth} accent />
            </section>

            {/* Upload card — compact */}
            <section className="kb-upload-card rounded-2xl border border-slate-200/80 bg-white/90 p-3 shadow-sm backdrop-blur-sm sm:p-4">
                <div className="mb-2">
                    <h2 className="text-sm font-semibold text-slate-800">{t("Upload documents", "文書をアップロード")}</h2>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                        {t("PDF · Word · Markdown · Text · CSV · Spreadsheets · Images", "PDF · Word · Markdown · テキスト · CSV · 表計算 · 画像")}
                    </p>
                </div>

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
                    className={`kb-upload-zone rounded-xl border-2 border-dashed p-3 transition-all duration-200 sm:p-3.5 ${
                        dragOver ? "kb-upload-drag" : "border-slate-200 hover:border-indigo-300 hover:bg-slate-50/50"
                    }`}
                >
                    {upload ? (
                        <div className="space-y-3" role="status" aria-live="polite">
                            <div className="flex items-center gap-2 text-sm font-medium text-slate-700">
                                {upload.stage === "processing" ? (
                                    <Loader2 className="h-4 w-4 animate-spin text-indigo-500" />
                                ) : (
                                    <UploadCloud className="h-4 w-4 text-indigo-500" />
                                )}
                                <span className="min-w-0 truncate">
                                    {upload.stage === "processing"
                                        ? `${upload.label ?? (ja ? PROCESS_STAGES_JA : PROCESS_STAGES_EN)[stageIdx % PROCESS_STAGES_EN.length]} · ${upload.name}`
                                        : `${t("Uploading", "アップロード中")} ${upload.name} · ${upload.pct}%`}
                                </span>
                            </div>
                            <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
                                <span
                                    className={`block h-full rounded-full bg-gradient-to-r from-indigo-500 to-sky-500 transition-all duration-300 ${
                                        upload.stage === "processing" ? "kb-progress-indeterminate w-full" : ""
                                    }`}
                                    style={upload.stage === "uploading" ? { width: `${upload.pct}%` } : undefined}
                                />
                            </div>
                            <ol className="flex flex-wrap gap-2">
                                {uploadStages.map((label, i) => (
                                    <li
                                        key={label}
                                        className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors ${
                                            i <= activeStageIndex
                                                ? "bg-indigo-600 text-white"
                                                : i === activeStageIndex + 1
                                                  ? "bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200"
                                                  : "bg-slate-100 text-slate-500"
                                        }`}
                                    >
                                        {label}
                                    </li>
                                ))}
                            </ol>
                        </div>
                    ) : (
                        <div className="flex flex-col items-center gap-2 py-1 sm:flex-row sm:justify-between sm:py-0">
                            <div className="flex items-center gap-2.5">
                                <span className="grid h-9 w-9 place-items-center rounded-lg bg-indigo-50 text-indigo-600">
                                    <UploadCloud className="h-4 w-4" />
                                </span>
                                <div className="text-left">
                                    <p className="text-sm font-medium text-slate-800">
                                        {t("Drag & drop or choose files", "ドラッグ＆ドロップまたはファイルを選択")}
                                    </p>
                                    <p className="text-[11px] text-slate-500">{t("Secure on-prem ingest", "安全なオンプレ取り込み")}</p>
                                </div>
                            </div>
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-primary px-3 py-1.5 text-sm"
                                onClick={(e) => {
                                    e.stopPropagation();
                                    fileInput.current?.click();
                                }}
                            >
                                {t("Browse files", "ファイルを参照")}
                            </button>
                        </div>
                    )}
                </div>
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
            </section>

            {success && !upload && (
                <div className="cal-era-fade flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800" role="status">
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                    <span>
                        <strong>{t("Indexed", "索引完了")}</strong> — {success.name}
                        {success.chunks > 0 ? ` · ${success.chunks} ${messages.chunks}` : ""}
                    </span>
                </div>
            )}
            {apiError && (
                <div
                    className="cal-era-fade flex flex-wrap items-center gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900"
                    role="alert"
                >
                    <AlertCircle className="h-4 w-4 shrink-0" aria-hidden />
                    <span className="min-w-0 flex-1">
                        {t("Could not reach the SHINRAI API.", "SHINRAI API に接続できません。")} {apiError}
                    </span>
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost inline-flex items-center gap-1.5 border border-amber-300 bg-white px-3 py-1.5 text-xs"
                        onClick={() => void refresh()}
                    >
                        <RefreshCw className="h-3.5 w-3.5" />
                        {t("Retry", "再試行")}
                    </button>
                </div>
            )}
            {error && (
                <p className="cal-era-fade rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700" role="alert">
                    {error}
                </p>
            )}

            {/* Sticky search + filters */}
            <div className="kb-toolbar-sticky sticky top-0 z-30 -mx-1 space-y-3 rounded-2xl border border-slate-200/80 bg-white/95 p-4 shadow-sm backdrop-blur-sm">
                <div className="relative">
                    <div className="kb-spotlight flex items-center gap-3 rounded-xl border border-slate-200 bg-slate-50/80 px-4 py-3 focus-within:border-indigo-300 focus-within:bg-white focus-within:shadow-[0_0_0_3px_rgba(99,102,241,0.12)]">
                        <Search className="h-5 w-5 shrink-0 text-slate-400" />
                        <input
                            value={query}
                            onChange={(e) => setQuery(e.target.value)}
                            onFocus={() => setSearchFocused(true)}
                            onBlur={() => window.setTimeout(() => setSearchFocused(false), 150)}
                            onKeyDown={(e) => {
                                if (e.key === "Enter") commitSearch(query);
                            }}
                            placeholder={t("Search documents…", "文書を検索…")}
                            aria-label={t("Search documents", "文書を検索")}
                            className="min-w-0 flex-1 bg-transparent text-base text-slate-800 outline-none placeholder:text-slate-400"
                        />
                        <kbd className="hidden rounded-md border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-500 sm:inline">
                            /
                        </kbd>
                        {query && (
                            <button type="button" aria-label={t("Clear", "クリア")} onClick={() => setQuery("")} className="rounded-md p-1 text-slate-400 hover:bg-slate-100">
                                <X className="h-4 w-4" />
                            </button>
                        )}
                    </div>
                    {searchFocused && recentSearches.length > 0 && (
                        <div className="absolute left-0 right-0 top-full z-40 mt-2 rounded-xl border border-slate-200 bg-white p-2 shadow-lg">
                            <p className="px-2 py-1 text-[11px] font-medium uppercase tracking-wide text-slate-400">
                                {t("Recent searches", "最近の検索")}
                            </p>
                            {recentSearches.map((s) => (
                                <button
                                    key={s}
                                    type="button"
                                    className="flex w-full rounded-lg px-2 py-2 text-left text-sm text-slate-700 hover:bg-slate-50"
                                    onMouseDown={() => commitSearch(s)}
                                >
                                    {s}
                                </button>
                            ))}
                        </div>
                    )}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                    <FilterSelect
                        id="kb-sort"
                        label={t("Sort", "並び替え")}
                        value={sort}
                        onChange={(v) => setSort(v as SortId)}
                        options={[
                            ["newest", t("Newest", "新しい順")],
                            ["oldest", t("Oldest", "古い順")],
                            ["az", "A–Z"],
                            ["za", "Z–A"],
                            ["largest", t("Largest", "大きい順")],
                            ["smallest", t("Smallest", "小さい順")],
                        ]}
                    />
                    <FilterSelect
                        id="kb-status"
                        label={t("Status", "状態")}
                        value={statusFilter}
                        onChange={(v) => setStatusFilter(v as StatusFilter)}
                        options={[
                            ["all", t("All status", "すべて")],
                            ["indexed", t("Indexed", "索引済み")],
                            ["processing", t("Processing", "処理中")],
                            ["failed", t("Failed", "失敗")],
                            ["unindexed", t("Not indexed", "未索引")],
                            ["queued", t("Queued", "待機中")],
                        ]}
                    />
                    <FilterSelect
                        id="kb-date"
                        label={t("Date", "日付")}
                        value={dateFilter}
                        onChange={(v) => setDateFilter(v as DateFilter)}
                        options={[
                            ["all", t("Any time", "すべて")],
                            ["today", t("Today", "今日")],
                            ["week", t("This week", "今週")],
                            ["month", t("This month", "今月")],
                        ]}
                    />
                    {folders.length > 0 && (
                        <FilterSelect
                            id="kb-folder"
                            label={t("Folder", "フォルダ")}
                            value={folderFilter}
                            onChange={setFolderFilter}
                            options={[["all", t("All folders", "すべて")], ...folders.map(([name]) => [name, name] as [string, string])]}
                        />
                    )}
                    <div className="hidden flex-wrap gap-1.5 lg:flex" role="tablist" aria-label={t("File type", "ファイル種別")}>
                        {visibleCats.map((c) => {
                            const active = cat === c.id;
                            return (
                                <button
                                    key={c.id}
                                    type="button"
                                    role="tab"
                                    aria-selected={active}
                                    onClick={() => setCat(c.id)}
                                    className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
                                        active ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-200 bg-white text-slate-600 hover:border-indigo-200"
                                    }`}
                                >
                                    {ja ? c.ja : c.en}
                                </button>
                            );
                        })}
                    </div>
                    {filtersActive && (
                        <button type="button" onClick={resetFilters} className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-slate-500 hover:bg-slate-100">
                            <RefreshCw className="h-3.5 w-3.5" />
                            {t("Reset filters", "フィルターをリセット")}
                        </button>
                    )}
                    {selected.size > 0 && (
                        <span className="ml-auto text-xs font-medium text-indigo-700 tabular-nums">
                            {selected.size} {t("selected", "件選択")}
                        </span>
                    )}
                    {!loading && (
                        <span className="text-xs text-slate-500 tabular-nums">
                            {shown.length} / {files.length}
                        </span>
                    )}
                </div>
            </div>

            {/* Content grid — left list scrolls internally; right rail sticky on desktop */}
            <div className="kb-workspace grid grid-cols-12 items-start gap-6">
                <main className="col-span-12 flex min-h-0 flex-col gap-3 lg:col-span-8">
                    {unlockNote && (
                        <div role="status" className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-900">
                            <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                            {unlockNote}
                        </div>
                    )}
                    {!loading && files.length > 0 && folderFilter !== "all" && (
                        <div className="flex items-center gap-2 text-sm text-slate-600" role="navigation" aria-label={t("Folder", "フォルダ")}>
                            <button
                                type="button"
                                onClick={() => setFolderFilter("all")}
                                className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs font-medium text-slate-600 transition hover:border-indigo-200 hover:text-indigo-700"
                            >
                                ← {t("All files", "すべてのファイル")}
                            </button>
                            <span className="text-slate-300" aria-hidden>/</span>
                            <span className="inline-flex items-center gap-1.5 font-semibold text-slate-800">
                                <FolderOpen className="h-4 w-4 text-indigo-500" aria-hidden />
                                {folderTitle(folderFilter, ja)}
                            </span>
                            <span className="text-xs tabular-nums text-slate-400">
                                {folders.find(([n]) => n === folderFilter)?.[1] ?? 0} {t("files", "件")}
                            </span>
                        </div>
                    )}
                    {!loading &&
                        files.length > 0 &&
                        folderFilter === "all" &&
                        !query.trim() &&
                        statusFilter === "all" &&
                        dateFilter === "all" &&
                        folders.length > 0 && (
                            <div className="flex flex-wrap gap-2" role="list" aria-label={t("Folders", "フォルダ")}>
                                {folders.map(([name, count]) => (
                                    <button
                                        key={name}
                                        type="button"
                                        role="listitem"
                                        onClick={() => setFolderFilter(name)}
                                        className="flex min-w-[11rem] items-center gap-3 rounded-2xl border border-slate-200/80 bg-white px-4 py-3 text-left shadow-sm transition hover:border-indigo-200 hover:shadow-md"
                                    >
                                        <span className="grid h-9 w-9 place-items-center rounded-xl bg-indigo-50 text-indigo-600">
                                            <FolderOpen className="h-4 w-4" aria-hidden />
                                        </span>
                                        <span className="min-w-0">
                                            <span className="block truncate text-sm font-semibold text-slate-800">{folderTitle(name, ja)}</span>
                                            <span className="block text-xs tabular-nums text-slate-500">
                                                {count} {t("files", "件")}
                                            </span>
                                        </span>
                                    </button>
                                ))}
                            </div>
                        )}
                    {loading ? (
                        <SkeletonFileList />
                    ) : files.length === 0 ? (
                        <EmptyKB onBrowse={() => fileInput.current?.click()} t={t} />
                    ) : shown.length === 0 ? (
                        <div className="rounded-2xl border border-slate-200/80 bg-white px-6 py-16 text-center text-sm text-slate-500">
                            {folderFilter === "all" && !query.trim() && statusFilter === "all" && dateFilter === "all" && folders.length > 0
                                ? t("Everything is in the folders above — open one.", "ファイルはすべて上のフォルダにあります。開いてください。")
                                : t("No files match your filters.", "条件に一致するファイルがありません。")}
                        </div>
                    ) : (
                        <>
                            {/* Desktop — bounded panel with internal scroll + virtualization */}
                            <div
                                ref={listScrollRef}
                                className="kb-file-list-scroll hidden rounded-2xl border border-slate-200/80 bg-white shadow-sm lg:block"
                                style={
                                    {
                                        "--kb-file-row-h": `${FILE_ROW_HEIGHT}px`,
                                        "--kb-file-list-visible-rows": String(FILE_LIST_VISIBLE_ROWS),
                                    } as CSSProperties
                                }
                                onScroll={(event) => setListScrollTop(event.currentTarget.scrollTop)}
                                role="region"
                                aria-label={t("File list", "ファイル一覧")}
                                tabIndex={0}
                            >
                                <ul
                                    className="relative p-2"
                                    role="listbox"
                                    aria-label={messages.files}
                                    style={{ height: `${shown.length * FILE_ROW_HEIGHT}px` }}
                                >
                                    {visibleRows.rows.map((r, visibleIndex) => {
                                        const index = visibleRows.start + visibleIndex;
                                        return (
                                            <li
                                                key={r.file_id}
                                                className="absolute left-0 right-0 px-2"
                                                style={{
                                                    height: `${FILE_ROW_HEIGHT}px`,
                                                    transform: `translateY(${index * FILE_ROW_HEIGHT}px)`,
                                                }}
                                            >
                                                <FileExplorerRow
                                                    row={r}
                                                    ja={ja}
                                                    t={t}
                                                    selected={selected.has(r.file_id)}
                                                    confirming={pendingDelete === r.file_id}
                                                    onOpen={() => openFile(r)}
                                                    onToggleSelect={() => toggleSelect(r.file_id)}
                                                    onAsk={() => askAbout(r)}
                                                    onDelete={() => setPendingDelete(r.file_id)}
                                                    onConfirmDelete={() => void removeOne(r.file_id)}
                                                    onCancelDelete={() => setPendingDelete(null)}
                                                    onUnlock={badgeOf(r) === "protected" ? () => openUnlock(r) : undefined}
                                                    messages={messages}
                                                />
                                            </li>
                                        );
                                    })}
                                </ul>
                            </div>
                            {/* Mobile — full list scrolls with the page */}
                            <ul className="space-y-2 lg:hidden" role="listbox" aria-label={messages.files}>
                                {shown.map((r) => (
                                    <li key={r.file_id}>
                                        <FileExplorerRow
                                            row={r}
                                            ja={ja}
                                            t={t}
                                            selected={selected.has(r.file_id)}
                                            confirming={pendingDelete === r.file_id}
                                            onOpen={() => openFile(r)}
                                            onToggleSelect={() => toggleSelect(r.file_id)}
                                            onAsk={() => askAbout(r)}
                                            onDelete={() => setPendingDelete(r.file_id)}
                                            onConfirmDelete={() => void removeOne(r.file_id)}
                                            onCancelDelete={() => setPendingDelete(null)}
                                            onUnlock={badgeOf(r) === "protected" ? () => openUnlock(r) : undefined}
                                            messages={messages}
                                        />
                                    </li>
                                ))}
                            </ul>
                        </>
                    )}

                    {selected.size > 0 && (
                        <div className="cal-era-fade flex flex-wrap items-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-indigo-950 shadow-sm">
                            <span className="text-sm font-medium tabular-nums">
                                {selected.size} {t("selected", "件選択中")}
                            </span>
                            <div className="ml-auto flex flex-wrap gap-2">
                                <button
                                    type="button"
                                    onClick={exportMetadata}
                                    className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-white px-3 py-1.5 text-xs font-medium text-indigo-900 hover:bg-indigo-100/60"
                                >
                                    <Download className="h-3.5 w-3.5" /> {t("Export metadata", "メタデータ")}
                                </button>
                                <button
                                    type="button"
                                    onClick={() => void bulkDelete()}
                                    className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-rose-700"
                                >
                                    <Trash2 className="h-3.5 w-3.5" /> {t("Delete", "削除")}
                                </button>
                                <button
                                    type="button"
                                    onClick={() => setSelected(new Set())}
                                    aria-label={t("Clear selection", "選択解除")}
                                    className="rounded-lg p-1.5 text-indigo-700 hover:bg-indigo-100/60"
                                >
                                    <X className="h-4 w-4" />
                                </button>
                            </div>
                        </div>
                    )}
                </main>

                <aside className="kb-aside-rail col-span-12 space-y-4 lg:col-span-4 lg:sticky lg:top-[calc(var(--shell-topbar-h)+0.75rem)] lg:self-start">
                    <AsideWidget title={t("Knowledge base health", "ナレッジベース状態")} icon={<Activity className="h-4 w-4 text-emerald-600" />}>
                        <HealthRow label={t("Index coverage", "索引カバレッジ")} value={`${stats.coverage}%`} />
                        <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100">
                            <span className="block h-full rounded-full bg-gradient-to-r from-indigo-500 to-emerald-500 transition-all duration-500" style={{ width: `${stats.coverage}%` }} />
                        </div>
                        <HealthRow label={t("Search health", "検索状態")} value={stats.searchHealth} />
                        <HealthRow label={t("Embedding queue", "処理キュー")} value={String(stats.uploading)} />
                    </AsideWidget>

                    <AsideWidget title={t("Recent activity", "最近のアクティビティ")} icon={<Clock className="h-4 w-4 text-slate-500" />}>
                        {activity.length > 0 ? (
                            activity.map((group) => (
                                <div key={group.label} className="mb-3 last:mb-0">
                                    <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-400">{group.label}</p>
                                    <ul className="space-y-2">
                                        {group.items.map((item, i) => (
                                            <li key={`${group.label}-${i}`} className="flex items-start justify-between gap-2 text-sm">
                                                <span className="text-slate-700">{item.text}</span>
                                                <span className="shrink-0 text-[11px] text-slate-400 tabular-nums">{item.time}</span>
                                            </li>
                                        ))}
                                    </ul>
                                </div>
                            ))
                        ) : (
                            <p className="text-sm text-slate-500">{t("No activity yet.", "アクティビティはまだありません。")}</p>
                        )}
                    </AsideWidget>

                    <AsideWidget title={t("AI pipeline status", "AIパイプライン")} icon={<Zap className="h-4 w-4 text-amber-500" />}>
                        <PipelineRow label={t("Ingest", "取り込み")} ok />
                        <PipelineRow label={t("OCR / parse", "OCR / 解析")} ok />
                        <PipelineRow label={t("Chunk + embed", "チャンク + 埋め込み")} ok={stats.uploading === 0} busy={stats.uploading > 0} />
                        <PipelineRow label={t("Brain search", "ブレイン検索")} ok={stats.coverage > 0} />
                    </AsideWidget>

                    <AsideWidget title={t("Popular documents", "よく使う文書")} icon={<Database className="h-4 w-4 text-indigo-500" />}>
                        {popular.length > 0 ? (
                            popular.map((r) => (
                                <button
                                    key={r.file_id}
                                    type="button"
                                    onClick={() => openFile(r)}
                                    className="flex w-full items-center gap-2 rounded-lg px-1 py-1.5 text-left hover:bg-slate-50"
                                >
                                    <KindGlyph row={r} className="h-3.5 w-3.5" />
                                    <span className="min-w-0 flex-1 truncate text-sm text-slate-800">{displayName(r)}</span>
                                    <span className="text-[11px] text-slate-400 tabular-nums">{chunksOf(r)}</span>
                                </button>
                            ))
                        ) : (
                            <p className="text-sm text-slate-500">{t("Indexed files appear here.", "索引済みファイルがここに表示されます。")}</p>
                        )}
                    </AsideWidget>

                    <button
                        type="button"
                        onClick={() => router.push(productPath(product, "brain"))}
                        className="flex w-full items-center gap-2 rounded-2xl border border-slate-200/80 bg-white p-4 text-left shadow-sm transition-colors hover:border-indigo-200"
                    >
                        <Sparkles className="h-4 w-4 text-indigo-500" />
                        <span className="text-sm font-medium text-slate-800">{t("Ask the Brain to cite these files", "ブレインに引用させる")}</span>
                        <ArrowUpRight className="ml-auto h-4 w-4 text-slate-400" />
                    </button>
                </aside>
            </div>

            {unlockTarget && (
                <UnlockDialog
                    fileName={unlockTarget.name}
                    otherLockedCount={files.filter((f) => f.file_id !== unlockTarget.file_id && badgeOf(f) === "protected").length}
                    busy={unlockBusy}
                    error={unlockError}
                    ja={ja}
                    onSubmit={(pw, also) => void submitUnlock(pw, also)}
                    onClose={closeUnlock}
                />
            )}

            {/* Preview drawer */}
            <Sheet open={preview !== null} onOpenChange={(open) => !open && setPreview(null)}>
                <SheetContent
                    side="right"
                    hideClose
                    overlayClassName="bg-slate-900/15"
                    className="flex w-full flex-col gap-0 border-slate-200 bg-white p-0 sm:max-w-3xl lg:max-w-[min(960px,92vw)]"
                >
                    <SheetHeader className="sr-only">
                        <SheetTitle>{preview ? displayName(preview) : messages.files}</SheetTitle>
                        <SheetDescription>{t("Document preview and extracted content", "文書プレビューと抽出コンテンツ")}</SheetDescription>
                    </SheetHeader>
                    {preview && (
                        <div className="flex min-h-0 flex-1 flex-col pt-2">
                            <FileViewer
                                row={preview}
                                onClose={() => setPreview(null)}
                                onReread={() => void rereadRow(preview)}
                                rereading={rereadingId === preview.file_id}
                                weakPageVision={weakPageVision}
                            />
                        </div>
                    )}
                </SheetContent>
            </Sheet>
        </div>
    );
}

function MetricCard({ label, value, accent }: { label: string; value: string; accent?: boolean }) {
    return (
        <div className="kb-stat-card rounded-xl border border-slate-200/80 bg-white px-3 py-3 shadow-sm">
            <p className="text-[11px] font-medium text-slate-500">{label}</p>
            <p className={`mt-1 text-lg font-semibold tabular-nums leading-tight ${accent ? "text-emerald-700" : "text-slate-900"}`}>{value}</p>
        </div>
    );
}

function FilterSelect({
    id,
    label,
    value,
    onChange,
    options,
}: {
    id: string;
    label: string;
    value: string;
    onChange: (v: string) => void;
    options: [string, string][];
}) {
    return (
        <label className="inline-flex items-center gap-1.5 text-xs text-slate-500">
            <span className="sr-only">{label}</span>
            <select
                id={id}
                aria-label={label}
                value={value}
                onChange={(e) => onChange(e.target.value)}
                className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs font-medium text-slate-700 outline-none hover:border-slate-300 focus:border-indigo-300"
            >
                {options.map(([v, l]) => (
                    <option key={v} value={v}>
                        {l}
                    </option>
                ))}
            </select>
        </label>
    );
}

function AsideWidget({ title, icon, children }: { title: string; icon: ReactNode; children: ReactNode }) {
    return (
        <div className="kb-aside-panel rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-800">
                {icon}
                {title}
            </div>
            {children}
        </div>
    );
}

function HealthRow({ label, value }: { label: string; value: string }) {
    return (
        <div className="flex items-center justify-between py-1 text-sm">
            <span className="text-slate-600">{label}</span>
            <span className="font-medium tabular-nums text-slate-900">{value}</span>
        </div>
    );
}

function PipelineRow({ label, ok, busy }: { label: string; ok?: boolean; busy?: boolean }) {
    return (
        <div className="flex items-center justify-between py-1.5 text-sm">
            <span className="text-slate-600">{label}</span>
            {busy ? (
                <span className="inline-flex items-center gap-1 text-xs font-medium text-amber-700">
                    <Loader2 className="h-3 w-3 animate-spin" /> Active
                </span>
            ) : ok ? (
                <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700">
                    <CheckCircle2 className="h-3.5 w-3.5" /> OK
                </span>
            ) : (
                <span className="text-xs text-slate-400">—</span>
            )}
        </div>
    );
}

function FileExplorerRow({
    row,
    ja,
    t,
    selected,
    confirming,
    onOpen,
    onToggleSelect,
    onAsk,
    onDelete,
    onConfirmDelete,
    onCancelDelete,
    onUnlock,
    messages,
}: {
    row: FileRow;
    ja: boolean;
    t: (en: string, ja: string) => string;
    selected: boolean;
    confirming: boolean;
    /** Present only for a password-protected PDF: opens the password dialog. */
    onUnlock?: () => void;
    onOpen: () => void;
    onToggleSelect: () => void;
    onAsk: () => void;
    onDelete: () => void;
    onConfirmDelete: () => void;
    onCancelDelete: () => void;
    messages: { deleteFile: string; chunk: string; chunks: string };
}) {
    const chunks = chunksOf(row);
    const folder = folderLabel(row);
    const preview = extOf(row).toUpperCase() || row.kind;
    const hasSummary = (chunks ?? 0) > 0;

    return (
        <div
            className={`kb-file-row kb-list-enter group relative flex h-full max-h-[88px] items-stretch rounded-xl border bg-white px-3 py-2 sm:px-4 ${
                selected ? "border-indigo-300 bg-indigo-50/40 shadow-sm" : "border-slate-200/70 shadow-sm hover:border-slate-300"
            }`}
        >
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                <div className="flex min-w-0 flex-1 items-start gap-3">
                    <label className="mt-1 shrink-0" onClick={(e) => e.stopPropagation()}>
                        <input type="checkbox" checked={selected} onChange={onToggleSelect} aria-label={t("Select file", "ファイルを選択")} className="shinrai-checkbox" />
                    </label>
                    <button type="button" onClick={onOpen} className="flex min-w-0 flex-1 items-start gap-3 text-left">
                        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-slate-50 ring-1 ring-slate-100">
                            <KindGlyph row={row} className="h-5 w-5" />
                        </span>
                        <span className="min-w-0 flex-1">
                            <span className="flex flex-wrap items-center gap-2">
                                <span className="truncate text-sm font-semibold text-slate-900">{displayName(row)}</span>
                                <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-500">{preview}</span>
                                {hasSummary && (
                                    <span className="rounded-md bg-indigo-50 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700">
                                        {t("AI summary", "AI要約")}
                                    </span>
                                )}
                                {(() => {
                                    const chip = qualityChip(parseFileQuality(row.meta), ja);
                                    if (!chip) return null;
                                    return (
                                        <span
                                            className={`rounded-md px-1.5 py-0.5 text-[10px] font-medium ${
                                                chip.kind === "degraded"
                                                    ? "bg-amber-50 text-amber-800"
                                                    : "bg-slate-100 text-slate-600"
                                            }`}
                                            title={chip.label}
                                        >
                                            {chip.label}
                                        </span>
                                    );
                                })()}
                            </span>
                            <span className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-slate-500">
                                <span className="inline-flex items-center gap-1">
                                    <FolderOpen className="h-3 w-3" /> {folder}
                                </span>
                                <span>{ago(row.created_at, ja)}</span>
                                <span className="tabular-nums">{fmtBytes(row.size_bytes)}</span>
                                {chunks !== null && chunks > 0 && (
                                    <span className="inline-flex items-center gap-1 tabular-nums">
                                        <Layers className="h-3 w-3" /> {chunks} {chunks === 1 ? messages.chunk : messages.chunks}
                                    </span>
                                )}
                            </span>
                        </span>
                    </button>
                </div>

                <div className="flex items-center justify-between gap-2 sm:justify-end">
                    <StatusBadge row={row} ja={ja} />
                    {onUnlock && !confirming && (
                        <button
                            type="button"
                            onClick={onUnlock}
                            className="inline-flex shrink-0 items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-800 transition hover:bg-amber-100"
                        >
                            <KeyRound className="h-3 w-3" aria-hidden />
                            {t("Unlock", "ロック解除")}
                        </button>
                    )}
                    {!confirming ? (
                        <div className="flex items-center gap-1 opacity-100 sm:opacity-0 sm:transition-opacity sm:group-hover:opacity-100 sm:group-focus-within:opacity-100">
                            <RowBtn label={t("Preview", "プレビュー")} onClick={onOpen}>
                                <Eye className="h-3.5 w-3.5" />
                            </RowBtn>
                            <RowBtn label={t("Ask assistant", "アシスタント")} onClick={onAsk}>
                                <Sparkles className="h-3.5 w-3.5" />
                            </RowBtn>
                            <RowBtn label={messages.deleteFile} danger onClick={onDelete}>
                                <Trash2 className="h-3.5 w-3.5" />
                            </RowBtn>
                            <RowBtn label={t("More", "その他")} onClick={onOpen}>
                                <MoreHorizontal className="h-3.5 w-3.5" />
                            </RowBtn>
                        </div>
                    ) : (
                        <div className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-2 py-1">
                            <span className="text-[11px] text-slate-700">{t("Delete?", "削除しますか？")}</span>
                            <button type="button" className="text-[11px] font-medium text-slate-600" onClick={onCancelDelete}>
                                {t("Cancel", "キャンセル")}
                            </button>
                            <button type="button" className="text-[11px] font-medium text-rose-700" onClick={onConfirmDelete}>
                                {t("Delete", "削除")}
                            </button>
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
}

function RowBtn({ label, onClick, danger, children }: { label: string; onClick: () => void; danger?: boolean; children: ReactNode }) {
    return (
        <button
            type="button"
            title={label}
            aria-label={label}
            onClick={(e) => {
                e.stopPropagation();
                onClick();
            }}
            className={`grid h-8 w-8 place-items-center rounded-lg border bg-white transition-colors ${
                danger ? "border-slate-200 text-slate-500 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-600" : "border-slate-200 text-slate-500 hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-600"
            }`}
        >
            {children}
        </button>
    );
}

function EmptyKB({ onBrowse, t }: { onBrowse: () => void; t: (en: string, ja: string) => string }) {
    return (
        <div className="rounded-2xl border border-slate-200/80 bg-white px-6 py-16 text-center shadow-sm">
            <span className="mx-auto grid h-16 w-16 place-items-center rounded-2xl bg-gradient-to-br from-indigo-50 to-sky-50 text-indigo-500 ring-1 ring-indigo-100">
                <UploadCloud className="h-7 w-7" />
            </span>
            <h3 className="mt-4 font-serif text-xl text-slate-900">{t("Build your knowledge base", "ナレッジベースを構築")}</h3>
            <p className="mx-auto mt-2 max-w-md text-sm text-slate-500">
                {t("Upload contracts, policies, and research. Every document becomes searchable, citable company knowledge.", "契約書、ポリシー、調査資料をアップロード。すべてが検索可能で引用できる社内ナレッジになります。")}
            </p>
            <button type="button" onClick={onBrowse} className="shinrai-btn shinrai-btn-primary mt-6 inline-flex items-center gap-2 px-5 py-2.5 text-sm">
                <UploadCloud className="h-4 w-4" /> {t("Upload your first document", "最初の文書をアップロード")}
            </button>
        </div>
    );
}
