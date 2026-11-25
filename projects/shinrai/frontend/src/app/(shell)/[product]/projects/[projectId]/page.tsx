"use client";

/**
 * A project — everything about it on one page (docs/PROJECTS-PLAN.md). Corporate only.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * One timeline of the project's mail, files, meetings and chats (newest first), a tab per kind, Suggested (accept or
 * dismiss, with the reason each was suggested), Find everything, a written status note, and the Assistant dock answering
 * from this project's documents only. Every row says why it is in the project and opens the item where it lives.
 * Removing or dismissing is remembered: automatic sorting never brings that item back.
 */
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { Archive, ArrowLeft, Check, FileText, Loader2, Mail, MessageSquare, Pencil, RotateCw, Search, Sparkles, Trash2, Users, Video, X } from "lucide-react";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { PageJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { Markdown } from "@/components/trace/Markdown";
import { useApp } from "@/lib/app-context";
import { formatLocalDateTime } from "@/lib/emailFormat";
import { productPath } from "@/lib/product-routes";
import {
    acceptProjectItem,
    deleteProject,
    discoverProject,
    getProject,
    itemHref,
    removeProjectItem,
    splitList,
    summarizeProject,
    updateProject,
    ProjectsApiError,
    type ProjectDetail,
    type ProjectItemKind,
    type ProjectItemView,
} from "@/lib/projectsClient";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";

type Tab = "overview" | ProjectItemKind | "suggested";
const SUGGESTED_PAGE = 50;

const KIND_ICON: Record<ProjectItemKind, ReactNode> = {
    email_thread: <Mail className="h-4 w-4" aria-hidden />,
    file: <FileText className="h-4 w-4" aria-hidden />,
    meeting: <Video className="h-4 w-4" aria-hidden />,
    chat: <MessageSquare className="h-4 w-4" aria-hidden />,
};

export default function ProjectPage() {
    const blocked = useProductSegmentGuard("corporate");
    const { session, locale } = useApp();
    const ja = locale === "ja";
    const t = useCallback((en: string, jp: string) => (ja ? jp : en), [ja]);
    const router = useRouter();
    const params = useParams();
    const projectId = String(params.projectId ?? "");
    const apiOpts = useMemo(() => (session ? { token: session.token, product: "corporate" as const } : null), [session?.token]);

    const [data, setData] = useState<ProjectDetail | null>(null);
    const [error, setError] = useState<"not_found" | "failed" | null>(null);
    const [tab, setTab] = useState<Tab>("overview");
    const [busy, setBusy] = useState<string | null>(null);
    const [notice, setNotice] = useState<string | null>(null);
    const [editing, setEditing] = useState(false);
    const [form, setForm] = useState({ name: "", description: "", keywords: "", people: "" });
    const [shownSuggested, setShownSuggested] = useState(SUGGESTED_PAGE);

    const load = useCallback(async () => {
        if (!apiOpts || !projectId) return;
        try {
            setData(await getProject(apiOpts, projectId));
            setError(null);
        } catch (err) {
            setError(err instanceof ProjectsApiError && err.status === 404 ? "not_found" : "failed");
        }
    }, [apiOpts, projectId]);

    useEffect(() => {
        void load();
    }, [load]);
    // Still sorting (just created, or edited): look again every few seconds.
    useEffect(() => {
        if (!data?.sorting) return;
        const id = setTimeout(() => void load(), 3000);
        return () => clearTimeout(id);
    }, [data, load]);

    const run = async (key: string, fn: () => Promise<unknown>, done?: string) => {
        setBusy(key);
        setNotice(null);
        try {
            await fn();
            if (done) setNotice(done);
        } catch (err) {
            setNotice(err instanceof Error ? `${t("That did not work:", "失敗しました:")} ${err.message}` : t("That did not work.", "失敗しました。"));
        } finally {
            setBusy(null);
            await load();
        }
    };

    if (blocked) return <FeatureUnavailablePage />;
    if (error === "not_found") {
        return (
            <Shell>
                <BackLink t={t} />
                <p className="mt-6 text-sm text-slate-600">{t("This project does not exist (it may have been deleted).", "このプロジェクトは存在しません（削除された可能性があります）。")}</p>
            </Shell>
        );
    }
    if (error === "failed" && !data) {
        return (
            <Shell>
                <BackLink t={t} />
                <div className="mt-6 rounded-xl border border-rose-200/70 bg-rose-50/70 p-5 text-sm text-rose-700" role="alert">
                    {t("The project could not be loaded.", "プロジェクトを読み込めませんでした。")}
                    <button type="button" onClick={() => void load()} className="ml-3 inline-flex items-center gap-1 underline">
                        <RotateCw className="h-3.5 w-3.5" aria-hidden /> {t("Try again", "再試行")}
                    </button>
                </div>
            </Shell>
        );
    }
    if (!data || !apiOpts) {
        return (
            <Shell>
                <p className="text-sm text-slate-500" role="status">
                    {t("Loading…", "読み込み中…")}
                </p>
            </Shell>
        );
    }

    const { project, counts, items, suggested } = data;
    const byKind = (k: ProjectItemKind) => items.filter((i) => i.kind === k);
    const tabs: { key: Tab; label: string; n?: number }[] = [
        { key: "overview", label: t("Overview", "概要") },
        { key: "email_thread", label: t("Emails", "メール"), n: counts.email_thread },
        { key: "file", label: t("Files", "ファイル"), n: counts.file },
        { key: "meeting", label: t("Meetings", "会議"), n: counts.meeting },
        { key: "chat", label: t("Chats", "チャット"), n: counts.chat },
        { key: "suggested", label: t("Suggested", "提案"), n: counts.suggested },
    ];
    const total = counts.email_thread + counts.file + counts.meeting + counts.chat;

    const startEdit = () => {
        setForm({ name: project.name, description: project.description, keywords: project.keywords.join(", "), people: project.people.join(", ") });
        setEditing(true);
    };
    const saveEdit = () =>
        run(
            "edit",
            async () => {
                await updateProject(apiOpts, project.project_id, {
                    name: form.name,
                    description: form.description,
                    keywords: splitList(form.keywords),
                    people: splitList(form.people),
                });
                setEditing(false);
            },
            t("Saved. Looking for items again with the new words…", "保存しました。新しいキーワードで再検索しています…"),
        );

    const dockContext = `Project page: ${project.name}. ${total} items (${counts.email_thread} emails, ${counts.file} files, ${counts.meeting} meetings, ${counts.chat} chats).`;

    return (
        <Shell>
            <BackLink t={t} />

            {/* header */}
            <section className="mb-5 mt-3 rounded-3xl border border-slate-200/70 bg-white/85 p-6 shadow-sm backdrop-blur">
                {editing ? (
                    <div className="grid gap-3 md:grid-cols-2">
                        <Field label={t("Name", "名前")} value={form.name} onChange={(v) => setForm({ ...form, name: v })} />
                        <Field label={t("Keywords (comma separated)", "キーワード（カンマ区切り）")} value={form.keywords} onChange={(v) => setForm({ ...form, keywords: v })} />
                        <Field label={t("Description", "説明")} value={form.description} onChange={(v) => setForm({ ...form, description: v })} wide />
                        <Field label={t("People (email addresses)", "関係者（メールアドレス）")} value={form.people} onChange={(v) => setForm({ ...form, people: v })} wide />
                        <div className="flex gap-2 md:col-span-2">
                            <button type="button" disabled={busy !== null || !form.name.trim()} onClick={() => void saveEdit()} className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
                                {t("Save", "保存")}
                            </button>
                            <button type="button" onClick={() => setEditing(false)} className="rounded-lg px-4 py-2 text-sm text-slate-600 hover:bg-slate-100">
                                {t("Cancel", "キャンセル")}
                            </button>
                        </div>
                    </div>
                ) : (
                    <div className="flex flex-wrap items-start justify-between gap-4">
                        <div className="min-w-0">
                            <div className="mb-1 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-500">
                                {t("Project", "プロジェクト")}
                                {project.status === "archived" && ` · ${t("archived", "アーカイブ済み")}`}
                            </div>
                            <h1 className="font-serif text-3xl leading-tight text-slate-900">{project.name}</h1>
                            {project.description && <p className="mt-1.5 max-w-2xl text-sm text-slate-600">{project.description}</p>}
                            <div className="mt-3 flex flex-wrap gap-1.5">
                                {project.keywords.map((k) => (
                                    <span key={k} className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs text-indigo-700">
                                        {k}
                                    </span>
                                ))}
                                {project.people.map((p) => (
                                    <span key={p} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-0.5 text-xs text-slate-700">
                                        <Users className="h-3 w-3" aria-hidden /> {p}
                                    </span>
                                ))}
                            </div>
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                            <button
                                type="button"
                                disabled={busy !== null || data.sorting}
                                onClick={() =>
                                    void run("discover", async () => {
                                        const r = await discoverProject(apiOpts, project.project_id);
                                        setNotice(
                                            t(
                                                `Looked at ${r.looked_at} items: ${r.added} added, ${r.suggested} suggested.`,
                                                `${r.looked_at} 件を確認: ${r.added} 件追加、${r.suggested} 件提案。`,
                                            ),
                                        );
                                    })
                                }
                                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-sm font-semibold text-white disabled:opacity-60"
                            >
                                {busy === "discover" || data.sorting ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Search className="h-4 w-4" aria-hidden />}
                                {data.sorting || busy === "discover" ? t("Finding everything…", "関連項目を検索中…") : t("Find everything", "関連項目を探す")}
                            </button>
                            <button type="button" onClick={startEdit} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 hover:bg-slate-50">
                                <Pencil className="h-4 w-4" aria-hidden /> {t("Edit", "編集")}
                            </button>
                            <label className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700" title={t("When off, new items are only suggested", "オフの場合、新しい項目は提案のみ")}>
                                <input
                                    type="checkbox"
                                    checked={project.auto_sort}
                                    disabled={busy !== null}
                                    onChange={(e) => void run("auto", () => updateProject(apiOpts, project.project_id, { auto_sort: e.target.checked }))}
                                />
                                {t("Auto-sort", "自動整理")}
                            </label>
                            <button
                                type="button"
                                disabled={busy !== null}
                                onClick={() => void run("archive", () => updateProject(apiOpts, project.project_id, { status: project.status === "archived" ? "active" : "archived" }))}
                                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
                            >
                                <Archive className="h-4 w-4" aria-hidden /> {project.status === "archived" ? t("Restore", "元に戻す") : t("Archive", "アーカイブ")}
                            </button>
                            <button
                                type="button"
                                disabled={busy !== null}
                                onClick={() => {
                                    const ok = window.confirm(
                                        t(
                                            `Delete the project “${project.name}”? Only the folder is deleted: no email, file, meeting or chat is touched.`,
                                            `プロジェクト「${project.name}」を削除しますか？フォルダーのみ削除され、メール・ファイル・会議・チャットはそのまま残ります。`,
                                        ),
                                    );
                                    if (ok) void deleteProject(apiOpts, project.project_id).then(() => router.push(productPath("corporate", "projects")));
                                }}
                                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-white px-3 py-2 text-sm text-rose-700 hover:bg-rose-50"
                            >
                                <Trash2 className="h-4 w-4" aria-hidden /> {t("Delete", "削除")}
                            </button>
                        </div>
                    </div>
                )}
                {notice && (
                    <p className="mt-3 text-sm text-slate-600" role="status">
                        {notice}
                    </p>
                )}
            </section>

            {/* tabs */}
            <nav className="mb-4 flex flex-wrap gap-1 rounded-xl border border-slate-200/70 bg-white/80 p-1" role="tablist" aria-label={t("Project sections", "プロジェクトの項目")}>
                {tabs.map((tb) => (
                    <button
                        key={tb.key}
                        type="button"
                        role="tab"
                        aria-selected={tab === tb.key}
                        onClick={() => setTab(tb.key)}
                        className={`rounded-lg px-3 py-1.5 text-sm ${tab === tb.key ? "bg-indigo-600 text-white" : "text-slate-600 hover:bg-slate-100"}`}
                    >
                        {tb.label}
                        {tb.n !== undefined && <span className={`ml-1.5 tabular-nums ${tab === tb.key ? "text-indigo-100" : "text-slate-400"}`}>{tb.n}</span>}
                    </button>
                ))}
            </nav>

            {tab === "overview" && (
                <div className="grid grid-cols-12 gap-5">
                    <section className="col-span-12 rounded-2xl border border-slate-200/70 bg-white/90 p-5 lg:col-span-5">
                        <div className="mb-2 flex items-center justify-between">
                            <h2 className="text-sm font-semibold text-slate-900">{t("Where it stands", "現状")}</h2>
                            <button
                                type="button"
                                disabled={busy !== null || total === 0}
                                onClick={() => void run("summary", () => summarizeProject(apiOpts, project.project_id, ja ? "ja" : "en"))}
                                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                            >
                                {busy === "summary" ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : <Sparkles className="h-3.5 w-3.5" aria-hidden />}
                                {project.summary_md ? t("Write again", "再作成") : t("Write a status note", "状況メモを作成")}
                            </button>
                        </div>
                        {project.summary_md ? (
                            <>
                                <div className="text-sm text-slate-700">
                                    <Markdown content={project.summary_md} citations={[]} activeRef={null} onCitationClick={() => undefined} />
                                </div>
                                {project.summary_at && <p className="mt-2 text-[11px] text-slate-400">{formatLocalDateTime(project.summary_at, ja ? "ja" : "en")}</p>}
                            </>
                        ) : (
                            <p className="text-sm text-slate-500">
                                {total === 0
                                    ? t("Nothing in the project yet.", "まだ項目がありません。")
                                    : t("A short status note written from the project's latest items, on this server.", "最新の項目から、このサーバー上で短い状況メモを作成します。")}
                            </p>
                        )}
                    </section>
                    <section className="col-span-12 rounded-2xl border border-slate-200/70 bg-white/90 lg:col-span-7">
                        <h2 className="border-b border-slate-100 px-5 py-3 text-sm font-semibold text-slate-900">
                            {t("Everything, newest first", "すべての項目（新しい順）")}
                        </h2>
                        <ItemList items={items.slice(0, 60)} t={t} ja={ja} onRemove={(i) => void run(`rm-${i.id}`, () => removeProjectItem(apiOpts, project.project_id, i.kind, i.id))} busy={busy} empty={t("Nothing in the project yet. Use Find everything, or add items from Email, Files and Meetings.", "まだ項目がありません。「関連項目を探す」を使うか、メール・ファイル・会議から追加してください。")} />
                        {items.length > 60 && <p className="px-5 pb-4 text-xs text-slate-500">{t(`Showing 60 of ${items.length}. Open a tab to see each kind.`, `${items.length} 件中 60 件を表示。種類ごとのタブで全件を表示できます。`)}</p>}
                    </section>
                </div>
            )}

            {(tab === "email_thread" || tab === "file" || tab === "meeting" || tab === "chat") && (
                <section className="rounded-2xl border border-slate-200/70 bg-white/90">
                    <ItemList items={byKind(tab)} t={t} ja={ja} onRemove={(i) => void run(`rm-${i.id}`, () => removeProjectItem(apiOpts, project.project_id, i.kind, i.id))} busy={busy} empty={t("None in this project.", "このプロジェクトにはありません。")} />
                </section>
            )}

            {tab === "suggested" && (
                <section className="rounded-2xl border border-slate-200/70 bg-white/90">
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-5 py-3">
                        <p className="text-sm text-slate-600">
                            {t("Possibly related — accept what belongs; dismissed items are not suggested again.", "関連の可能性がある項目です。該当するものを承認してください。却下した項目は再提案されません。")}
                        </p>
                        {suggested.length > 0 && (
                            <button
                                type="button"
                                disabled={busy !== null}
                                onClick={() =>
                                    void run(
                                        "accept-all",
                                        async () => {
                                            for (const s of suggested.slice(0, shownSuggested)) await acceptProjectItem(apiOpts, project.project_id, s.kind, s.id);
                                        },
                                        t("Accepted.", "承認しました。"),
                                    )
                                }
                                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50"
                            >
                                {busy === "accept-all" ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Check className="h-4 w-4" aria-hidden />}
                                {t(`Accept all ${Math.min(shownSuggested, suggested.length)} shown`, `表示中の ${Math.min(shownSuggested, suggested.length)} 件をすべて承認`)}
                            </button>
                        )}
                    </div>
                    <ItemList
                        items={suggested.slice(0, shownSuggested)}
                        t={t}
                        ja={ja}
                        busy={busy}
                        suggestion
                        onAccept={(i) => void run(`ok-${i.id}`, () => acceptProjectItem(apiOpts, project.project_id, i.kind, i.id))}
                        onRemove={(i) => void run(`rm-${i.id}`, () => removeProjectItem(apiOpts, project.project_id, i.kind, i.id))}
                        empty={t("No suggestions waiting.", "提案はありません。")}
                    />
                    {suggested.length > shownSuggested && (
                        <button type="button" onClick={() => setShownSuggested((n) => n + SUGGESTED_PAGE)} className="w-full border-t border-slate-100 py-3 text-sm text-indigo-600 hover:bg-slate-50">
                            {t(`Show ${Math.min(SUGGESTED_PAGE, suggested.length - shownSuggested)} more of ${suggested.length - shownSuggested}`, `さらに表示（残り ${suggested.length - shownSuggested} 件）`)}
                        </button>
                    )}
                </section>
            )}

            <AssistantDock
                page={`project-${project.project_id}`}
                context={dockContext}
                projectId={project.project_id}
                suggestions={[
                    { label: t("Where does this project stand?", "このプロジェクトの現状は？"), prompt: t("Where does this project stand? Cite the emails and files.", "このプロジェクトの現状を、メールとファイルを引用して教えてください。") },
                    { label: t("Open questions", "未解決の点"), prompt: t("What questions in this project are still open, and who owes an answer?", "このプロジェクトで未解決の質問と、回答すべき人を挙げてください。") },
                    { label: t("Decisions so far", "これまでの決定事項"), prompt: t("List the decisions made in this project so far, with dates.", "このプロジェクトでこれまでに決まったことを日付付きで挙げてください。") },
                ]}
            />
        </Shell>
    );
}

function Shell({ children }: { children: ReactNode }) {
    return (
        <div className="relative h-full overflow-y-auto text-slate-800">
            <PageJapanBackdrop />
            <div className="relative z-[1] mx-auto w-full max-w-[1600px] px-4 py-6 pb-24 sm:px-6 lg:px-10">{children}</div>
        </div>
    );
}

function BackLink({ t }: { t: (en: string, ja: string) => string }) {
    return (
        <Link href={productPath("corporate", "projects")} className="inline-flex items-center gap-1 text-sm text-slate-600 hover:text-indigo-700">
            <ArrowLeft className="h-4 w-4" aria-hidden /> {t("All projects", "プロジェクト一覧")}
        </Link>
    );
}

function Field({ label, value, onChange, wide }: { label: string; value: string; onChange: (v: string) => void; wide?: boolean }) {
    return (
        <label className={`text-xs font-medium text-slate-600 ${wide ? "md:col-span-2" : ""}`}>
            {label}
            <input value={value} onChange={(e) => onChange(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 outline-none focus:border-indigo-400" />
        </label>
    );
}

function sourceLabel(i: ProjectItemView, t: (en: string, ja: string) => string): string {
    if (i.source === "manual") return t("added by you", "手動で追加");
    if (i.source === "follow") return t("follows its parent", "親項目に連動");
    if (i.source === "brain") return t("Brain match", "Brain の一致");
    if (i.source === "model") return t("checked by the model", "モデルが確認");
    return t("matched", "一致");
}

function ItemList({
    items,
    t,
    ja,
    busy,
    onRemove,
    onAccept,
    suggestion,
    empty,
}: {
    items: ProjectItemView[];
    t: (en: string, ja: string) => string;
    ja: boolean;
    busy: string | null;
    onRemove: (i: ProjectItemView) => void;
    onAccept?: (i: ProjectItemView) => void;
    suggestion?: boolean;
    empty: string;
}) {
    const { product } = useApp();
    if (items.length === 0) return <p className="px-5 py-6 text-sm text-slate-500">{empty}</p>;
    return (
        <ul className="divide-y divide-slate-100">
            {items.map((i) => {
                const who = typeof i.detail.from === "string" && i.detail.from ? i.detail.from : typeof i.detail.folder === "string" ? i.detail.folder : "";
                return (
                    <li key={`${i.kind}:${i.id}`} className="flex items-start gap-3 px-5 py-3">
                        <span className="mt-0.5 text-slate-400">{KIND_ICON[i.kind]}</span>
                        <div className="min-w-0 flex-1">
                            {i.exists ? (
                                <Link href={itemHref(product, i.kind, i.id)} className="block truncate text-sm font-medium text-slate-800 hover:text-indigo-700">
                                    {i.title}
                                </Link>
                            ) : (
                                <span className="block truncate text-sm text-slate-400 line-through" title={t("No longer in SHINRAI", "SHINRAI に存在しません")}>
                                    {i.title}
                                </span>
                            )}
                            <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-slate-500">
                                <span>{formatLocalDateTime(i.at, ja ? "ja" : "en")}</span>
                                {who && <span className="truncate">· {who}</span>}
                                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600">{sourceLabel(i, t)}</span>
                                {i.reasons.slice(0, 3).map((r) => (
                                    <span key={r} className="rounded bg-indigo-50 px-1.5 py-0.5 text-indigo-700">
                                        {r}
                                    </span>
                                ))}
                            </div>
                        </div>
                        <div className="flex shrink-0 items-center gap-1">
                            {suggestion && onAccept && (
                                <button type="button" disabled={busy !== null} onClick={() => onAccept(i)} className="rounded-lg p-1.5 text-emerald-700 hover:bg-emerald-50 disabled:opacity-40" aria-label={t(`Accept ${i.title}`, `${i.title} を承認`)} title={t("Accept", "承認")}>
                                    <Check className="h-4 w-4" />
                                </button>
                            )}
                            <button type="button" disabled={busy !== null} onClick={() => onRemove(i)} className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-40" aria-label={suggestion ? t(`Dismiss ${i.title}`, `${i.title} を却下`) : t(`Remove ${i.title} from the project`, `${i.title} をプロジェクトから外す`)} title={suggestion ? t("Dismiss", "却下") : t("Remove from the project", "プロジェクトから外す")}>
                                <X className="h-4 w-4" />
                            </button>
                        </div>
                    </li>
                );
            })}
        </ul>
    );
}
