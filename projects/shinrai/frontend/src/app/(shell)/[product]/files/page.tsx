"use client";

/**
 * Files — the company's living document library.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Layout + visuals follow `Homepage Presets/src/routes/files.tsx` (the design
 * source of truth) — same PageHeader hero, 12-col grid, rounded-2xl slate/indigo
 * cards and serif accents. The differences: it renders inside the SHINRAI app
 * shell (so the preset's AppShell + in-content search header are dropped — the
 * shell supplies sidebar + top search + the global AssistantDock), and every
 * widget is wired to real backend data (the file library, upload → ingest,
 * per-format viewer, delete-confirm all live in FilesView/FileViewer; the aside
 * panels derive from the real file list, each fail-soft). Sections the mock had
 * with no backend equivalent (Spaces, safety) render honest empty/derived state
 * — nothing fabricated.
 */
import { AssistantDock } from "@/components/dock/AssistantDock";
import { CorporateFilesKB } from "@/components/files/CorporateFilesKB";
import { FilesView, FILES_INTERNAL_KINDS } from "@/components/files/FilesView";
import { FileViewer, displayName } from "@/components/files/FileViewer";
import { PageHeader } from "@/components/shell/PageHeader";
import { useApp } from "@/lib/app-context";
import { listFiles, type FileRow } from "@/lib/coreClient";
import { productPath } from "@/lib/product-routes";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
    Search, Sparkles, FolderOpen, ArrowUpRight, Clock, ShieldCheck,
    Quote, FileText, FileSpreadsheet, FileType2, Image as ImageIcon, Table,
} from "lucide-react";

const BG = "/bg-japan.jpg";

export default function FilesPage() {
    return (
        <Suspense>
            <FilesPageInner />
        </Suspense>
    );
}

/* ── helpers ────────────────────────────────────────────────────────────── */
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
function FileGlyph({ row }: { row: FileRow }) {
    const ext = extOf(row);
    if (ext === "pdf" || row.kind === "pdf") return <FileType2 className="h-4 w-4 text-[#EC1C24]" />;
    if (/^(png|jpe?g|gif|webp|tiff?)$/.test(ext) || row.kind === "image") return <ImageIcon className="h-4 w-4 text-[#0F9D58]" />;
    if (ext === "csv" || /^(xlsx?|ods)$/.test(ext)) return <FileSpreadsheet className="h-4 w-4 text-[#217346]" />;
    if (/^(docx?|odt)$/.test(ext)) return <FileText className="h-4 w-4 text-[#2B579A]" />;
    return <FileText className="h-4 w-4 text-slate-500" />;
}
function ago(iso?: string): string {
    if (!iso) return "";
    const t = new Date(iso).getTime();
    if (Number.isNaN(t)) return "";
    const mins = Math.round((Date.now() - t) / 60000);
    if (mins < 1) return "just now";
    if (mins < 60) return `${mins}m ago`;
    const hrs = Math.round(mins / 60);
    if (hrs < 24) return `${hrs}h ago`;
    return `${Math.round(hrs / 24)}d ago`;
}

function FilesPageInner() {
    const { messages, session, product, locale } = useApp();
    const router = useRouter();
    const params = useSearchParams();
    const fileParam = params.get("file");
    const caseParam = params.get("case");

    const [selected, setSelected] = useState<FileRow | null>(null);
    const [files, setFiles] = useState<FileRow[]>([]);
    const [loading, setLoading] = useState(true);
    const [ask, setAsk] = useState("");

    const education = product === "education";
    const factory = product === "factory";

    /** Real file library (the same list FilesView renders) — powers the count,
     *  the recent panel and the folder "spaces", each fail-soft to empty. */
    const refresh = useCallback(async () => {
        if (!session) return;
        setLoading(true);
        try {
            const rows = await listFiles({ token: session.token, product });
            setFiles(rows.filter((r) => !FILES_INTERNAL_KINDS.has(r.kind)));
        } catch {
            setFiles([]);
        } finally {
            setLoading(false);
        }
    }, [session, product]);

    useEffect(() => {
        void refresh();
    }, [refresh]);

    const fileCount = files.length;
    const recent = useMemo(
        () =>
            [...files]
                .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
                .slice(0, 5),
        [files],
    );
    /** Derive "spaces" from real folders — no fabricated collections. */
    const spaces = useMemo(() => {
        const counts = new Map<string, number>();
        for (const f of files) {
            const folder = (f.folder || "").replace(/^\/+|\/+$/g, "");
            if (!folder || folder === ".") continue;
            const top = folder.split("/").slice(-1)[0] || folder;
            counts.set(top, (counts.get(top) ?? 0) + 1);
        }
        const tones = [
            { tone: "from-rose-50 to-white", dot: "bg-rose-400" },
            { tone: "from-indigo-50 to-white", dot: "bg-indigo-400" },
            { tone: "from-sky-50 to-white", dot: "bg-sky-400" },
            { tone: "from-amber-50 to-white", dot: "bg-amber-400" },
        ];
        return Array.from(counts.entries())
            .sort((a, b) => b[1] - a[1])
            .slice(0, 4)
            .map(([name, count], i) => ({ name, count, ...tones[i % tones.length] }));
    }, [files]);

    const subtitle = factory
        ? messages.filesFactorySubtitle
        : education
          ? messages.filesEducationSubtitle
          : messages.filesCorporateSubtitle;

    const t = (en: string, ja: string) => (locale === "ja" ? ja : en);

    const goAssistant = (q?: string) => {
        const text = (q ?? ask).trim();
        if (text) {
            try {
                sessionStorage.setItem("shinrai.composer.prefill", text);
            } catch {
                /* ignore */
            }
        }
        router.push(productPath(product, "assistant"));
    };

    /* ── selected: full-height two-pane (preserves FileViewer h-full scroll) ── */
    if (selected) {
        return (
            <div className="flex h-full min-h-0 flex-col">
                <div className="shrink-0 px-6 pt-6 lg:px-10">
                    <PageHeader
                        eyebrow={`${messages.files} · 書類`}
                        title={messages.files}
                        subtitle={subtitle}
                    />
                </div>
                <div className="flex min-h-0 flex-1 gap-4 px-6 pb-6 lg:px-10">
                    <div className="hidden min-h-0 overflow-y-auto lg:block lg:w-1/2">
                        <FilesView
                            onSelect={setSelected}
                            initialFileId={fileParam}
                            viewerOpen
                            caseId={caseParam}
                        />
                    </div>
                    <div className="min-h-0 flex-1">
                        <FileViewer row={selected} onClose={() => setSelected(null)} />
                    </div>
                </div>
                <AssistantDock
                    page="files"
                    context={`Selected file: ${selected.name} (kind: ${selected.kind}, ${selected.size_bytes} bytes, uploaded ${selected.created_at})`}
                    suggestions={[
                        education
                            ? { label: messages.dockAskEducationFile, prompt: messages.dockAskEducationFilePrompt }
                            : { label: messages.dockAskFile, prompt: messages.dockAskFilePrompt },
                    ]}
                />
            </div>
        );
    }

    /* ── Corporate = the v2 Knowledge Base: fixed viewport, only the list scrolls ── */
    if (product === "corporate") {
        return (
            <div className="flex h-full min-h-0 flex-col overflow-hidden bg-[#f6f8fc] text-slate-800">
                <div className="shrink-0 px-4 pt-5 sm:px-6 lg:px-10">
                    <PageHeader
                        eyebrow={`${messages.files} · 書類`}
                        title={t("Knowledge Base", "ナレッジベース")}
                        subtitle={subtitle}
                        right={
                            <div className="hidden shrink-0 flex-col items-end gap-0.5 text-right md:flex">
                                <div className="text-[11px] uppercase tracking-[0.18em] text-slate-500">
                                    {t("Indexed", "索引済み")}
                                </div>
                                <div className="font-serif text-3xl text-slate-900 tabular-nums">
                                    {loading ? "—" : fileCount.toLocaleString()}
                                </div>
                                <div className="text-xs text-slate-500">{t("files", "ファイル")}</div>
                            </div>
                        }
                    />
                </div>
                <div className="flex min-h-0 flex-1 flex-col px-4 pb-5 sm:px-6 lg:px-10">
                    <CorporateFilesKB onSelect={setSelected} initialFileId={fileParam} />
                </div>
                <AssistantDock
                    page="files"
                    context={
                        fileCount > 0 ? `${fileCount} company files indexed and searchable.` : null
                    }
                    suggestions={[
                        { label: messages.agentFilesCorporateBrief, prompt: messages.agentFilesCorporateBriefPrompt },
                        { label: messages.dockSummarizeDoc, prompt: messages.dockSummarizeDocPrompt },
                        { label: messages.dockAskFile, prompt: messages.dockAskFilePrompt },
                    ]}
                />
            </div>
        );
    }

    /* ── overview: the mock's living-library design (real data) ─────────────── */
    return (
        <div className="relative h-full overflow-y-auto bg-[#f6f8fc] text-slate-800">
            <div className="pointer-events-none absolute inset-0 bg-cover bg-center bg-no-repeat opacity-[0.18]" style={{ backgroundImage: `url(${BG})` }} />
            <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-white/60 via-white/40 to-white" />
            <div className="pointer-events-none absolute -top-40 -left-32 h-96 w-96 rounded-full bg-sky-200/40 blur-3xl" />
            <div className="pointer-events-none absolute top-1/3 -right-40 h-96 w-96 rounded-full bg-rose-200/30 blur-3xl" />

            <div className="relative mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-10">
                <PageHeader
                    eyebrow={`${messages.files} · 書類`}
                    title={t("Your living library", "生きたナレッジ")}
                    subtitle={subtitle}
                    accent={
                        <div className="mt-5 flex max-w-2xl flex-wrap items-center gap-2">
                            <div className="flex flex-1 items-center gap-2 rounded-2xl border border-slate-200 bg-white/90 p-2 pl-4 shadow-sm">
                                <Search className="h-4 w-4 text-slate-500" />
                                <input
                                    value={ask}
                                    onChange={(e) => setAsk(e.target.value)}
                                    onKeyDown={(e) => {
                                        if (e.key === "Enter") goAssistant();
                                    }}
                                    className="flex-1 bg-transparent text-sm outline-none placeholder:text-slate-500"
                                    placeholder={t("Ask a file… e.g. 'renewal clause'", "ファイルに質問… 例：「更新条項」")}
                                />
                                <button
                                    onClick={() => goAssistant()}
                                    aria-label={t("Ask", "質問")}
                                    className="grid h-9 w-9 place-items-center rounded-xl bg-indigo-600 text-white shadow-md hover:bg-indigo-700"
                                >
                                    <Sparkles className="h-4 w-4" />
                                </button>
                            </div>
                        </div>
                    }
                    right={
                        <div className="hidden shrink-0 flex-col items-end gap-1 text-right md:flex">
                            <div className="text-[11px] uppercase tracking-[0.18em] text-slate-500">
                                {t("Indexed", "索引済み")}
                            </div>
                            <div className="font-serif text-3xl text-slate-900 tabular-nums">
                                {loading ? "—" : fileCount.toLocaleString()}
                            </div>
                            <div className="text-xs text-slate-500">{t("files", "ファイル")}</div>
                        </div>
                    }
                />

                <div className="grid grid-cols-12 gap-5">
                    {/* Main — the real file library (upload → ingest, delete-confirm, viewer) */}
                    <main className="col-span-12 space-y-4 lg:col-span-8">
                        <FilesView
                            onSelect={setSelected}
                            initialFileId={fileParam}
                            viewerOpen={false}
                            caseId={caseParam}
                        />

                        {/* Spaces — derived from real folders, fail-soft empty */}
                        <section className="rounded-2xl border border-slate-200/70 bg-white p-5 shadow-sm">
                            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">
                                <FolderOpen className="h-4 w-4 text-amber-500" /> {t("Spaces", "スペース")}
                            </div>
                            {spaces.length > 0 ? (
                                <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                                    {spaces.map((s) => (
                                        <div key={s.name} className={`rounded-xl border border-slate-200/70 bg-gradient-to-br ${s.tone} p-3`}>
                                            <div className="flex items-center gap-2">
                                                <span className={`h-2 w-2 rounded-full ${s.dot}`} />
                                                <div className="truncate text-sm font-medium text-slate-800">{s.name}</div>
                                            </div>
                                            <div className="mt-1 text-[11px] text-slate-500">
                                                {s.count} {t("files", "ファイル")}
                                            </div>
                                        </div>
                                    ))}
                                </div>
                            ) : (
                                <p className="text-sm text-slate-500">
                                    {t("Folders appear here as you organize files.", "ファイルを整理するとフォルダがここに表示されます。")}
                                </p>
                            )}
                        </section>
                    </main>

                    {/* Aside — real derived widgets, each fail-soft */}
                    <aside className="col-span-12 space-y-4 lg:col-span-4">
                        <div className="relative overflow-hidden rounded-2xl border border-indigo-100 bg-gradient-to-br from-indigo-50 via-white to-rose-50 p-5 shadow-sm">
                            <div className="mb-2 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-indigo-500">
                                <Sparkles className="h-3.5 w-3.5" /> {t("Suggested", "おすすめ")}
                            </div>
                            <p className="font-serif text-base leading-relaxed text-slate-800">
                                {fileCount > 0 ? (
                                    <>
                                        {t("You have", "現在")}{" "}
                                        <span className="rounded bg-amber-100/70 px-1">
                                            {fileCount} {t("files", "ファイル")}
                                        </span>{" "}
                                        {t("turned into cited knowledge.", "が引用可能なナレッジになっています。")}
                                    </>
                                ) : (
                                    t("Upload documents to give the assistant grounded knowledge.", "文書をアップロードしてアシスタントに根拠あるナレッジを与えましょう。")
                                )}
                            </p>
                            <button
                                onClick={() => router.push(productPath(product, "brain"))}
                                className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-indigo-600"
                            >
                                {t("Ask the Brain", "ブレインに質問")} <ArrowUpRight className="h-3.5 w-3.5" />
                            </button>
                        </div>

                        <Panel title={t("Recent files", "最近のファイル")} icon={<Clock className="h-4 w-4 text-slate-500" />}>
                            {recent.length > 0 ? (
                                recent.map((r) => (
                                    <button
                                        key={r.file_id}
                                        onClick={() => setSelected(r)}
                                        className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-slate-50"
                                    >
                                        <span className="grid h-7 w-7 shrink-0 place-items-center rounded-md bg-slate-50 ring-1 ring-slate-100">
                                            <FileGlyph row={r} />
                                        </span>
                                        <div className="min-w-0 flex-1">
                                            <div className="truncate text-sm text-slate-800">{displayName(r)}</div>
                                            <div className="text-[11px] text-slate-500">{ago(r.created_at)}</div>
                                        </div>
                                    </button>
                                ))
                            ) : (
                                <p className="text-sm text-slate-500">{t("No files yet.", "ファイルがありません。")}</p>
                            )}
                        </Panel>

                        <Panel title={t("Library", "ライブラリ")} icon={<Table className="h-4 w-4 text-slate-500" />}>
                            <Fact label={t("Indexed files", "索引済みファイル")} value={loading ? "—" : String(fileCount)} />
                            <Fact label={t("Folders", "フォルダ")} value={String(spaces.length)} />
                            <Fact
                                label={t("Scope", "範囲")}
                                value={factory ? "FACTORY" : education ? t("Education", "教育") : t("Corporate", "法人")}
                            />
                        </Panel>

                        <Panel title={t("Access & safety", "アクセスと安全")} icon={<ShieldCheck className="h-4 w-4 text-emerald-500" />}>
                            <div className="flex items-center justify-between rounded-lg bg-emerald-50/40 px-2 py-1.5">
                                <span className="text-xs font-medium text-emerald-700">{t("On-prem", "オンプレミス")}</span>
                                <span className="text-[11px] text-slate-500">{t("Tenant-scoped · never leaves site", "テナント限定・外部送信なし")}</span>
                            </div>
                            <div className="flex items-center justify-between rounded-lg bg-emerald-50/40 px-2 py-1.5">
                                <span className="text-xs font-medium text-emerald-700">{t("Separation", "分離")}</span>
                                <span className="text-[11px] text-slate-500">{t("Product-isolated knowledge", "製品ごとに分離")}</span>
                            </div>
                        </Panel>

                        <button
                            onClick={() => router.push(productPath(product, "brain"))}
                            className="block w-full rounded-2xl border border-slate-200 bg-white p-4 text-left text-sm text-slate-600 shadow-sm hover:border-indigo-200"
                        >
                            <div className="flex items-center gap-2 text-slate-800">
                                <Quote className="h-4 w-4 text-indigo-400" />
                                <span className="font-serif italic">{t("A well-kept file is a decision made twice.", "整理された一冊は、二度目の決断。")}</span>
                            </div>
                            <div className="mt-1 text-xs text-slate-500">{t("Ask the Brain to cite these files →", "ブレインにこれらのファイルを引用させる →")}</div>
                        </button>
                    </aside>
                </div>
            </div>

            <AssistantDock
                page="files"
                context={
                    fileCount > 0
                        ? `${fileCount} ${factory ? "factory files" : education ? "education files" : "company files"} indexed.`
                        : null
                }
                suggestions={
                    factory
                        ? []
                        : [
                              education
                                  ? { label: messages.agentFilesEducationBrief, prompt: messages.agentFilesEducationBriefPrompt }
                                  : { label: messages.agentFilesCorporateBrief, prompt: messages.agentFilesCorporateBriefPrompt },
                              { label: messages.dockSummarizeDoc, prompt: messages.dockSummarizeDocPrompt },
                              education
                                  ? { label: messages.dockAskEducationFile, prompt: messages.dockAskEducationFilePrompt }
                                  : { label: messages.dockAskFile, prompt: messages.dockAskFilePrompt },
                          ]
                }
            />
        </div>
    );
}

/* ── building blocks (verbatim classes from the Files preset) ───────────────── */
function Panel({ title, icon, children }: { title: string; icon?: ReactNode; children: ReactNode }) {
    return (
        <div className="rounded-2xl border border-slate-200/70 bg-white p-5 shadow-sm">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">
                {icon}
                {title}
            </div>
            <div className="space-y-2">{children}</div>
        </div>
    );
}

function Fact({ label, value }: { label: string; value: string }) {
    return (
        <div className="flex items-center justify-between text-sm">
            <span className="text-slate-600">{label}</span>
            <span className="font-medium tabular-nums text-slate-800">{value}</span>
        </div>
    );
}
