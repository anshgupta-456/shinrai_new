"use client";

/**
 * Projects — one folder per project across mail, files, meetings and chats (docs/PROJECTS-PLAN.md). Corporate only.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The list of projects (what each holds, what waits to be accepted), "New project", and project ideas drawn from the
 * topics that recur in the mailbox. A new project is sorted in the background: its card says "Sorting…" until done.
 * `?new=1&kind=&id=&name=` opens the form prefilled from an item ("New project from this" on an email, file or meeting)
 * and files that item in the project it creates.
 */
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { FolderKanban, Lightbulb, Loader2, Plus, RotateCw } from "lucide-react";
import { PageHeader } from "@/components/shell/PageHeader";
import { PageJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { EmptyState } from "@/components/ui/EmptyState";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { useApp } from "@/lib/app-context";
import { formatInboxDate } from "@/lib/emailFormat";
import { productPath } from "@/lib/product-routes";
import {
    addProjectItem,
    createProject,
    listProjects,
    projectIdeas,
    splitList,
    ProjectsApiError,
    type ProjectIdea,
    type ProjectItemKind,
    type ProjectListRow,
} from "@/lib/projectsClient";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";

const ITEM_KINDS: ProjectItemKind[] = ["email_thread", "file", "meeting", "chat"];

export default function ProjectsPage() {
    return (
        <Suspense fallback={null}>
            <ProjectsPageInner />
        </Suspense>
    );
}

function ProjectsPageInner() {
    const blocked = useProductSegmentGuard("corporate");
    const { session, locale } = useApp();
    const ja = locale === "ja";
    const t = (en: string, jp: string) => (ja ? jp : en);
    const router = useRouter();
    const params = useSearchParams();
    const apiOpts = useMemo(() => (session ? { token: session.token, product: "corporate" as const } : null), [session?.token]);

    const [projects, setProjects] = useState<ProjectListRow[] | null>(null);
    const [ideas, setIdeas] = useState<ProjectIdea[]>([]);
    const [failed, setFailed] = useState(false);
    const [archived, setArchived] = useState(false);
    const [formOpen, setFormOpen] = useState(false);
    const [form, setForm] = useState({ name: "", description: "", keywords: "", people: "", autoSort: true });
    const [saving, setSaving] = useState(false);
    const [formError, setFormError] = useState<string | null>(null);

    // From an item: "New project from this".
    const fromKind = params.get("kind");
    const fromId = params.get("id");
    const fromItem = fromKind && fromId && (ITEM_KINDS as string[]).includes(fromKind) ? { kind: fromKind as ProjectItemKind, id: fromId } : null;
    useEffect(() => {
        if (params.get("new") === "1") {
            setFormOpen(true);
            const name = params.get("name");
            if (name) setForm((f) => ({ ...f, name: name.slice(0, 120) }));
        }
    }, [params]);

    const load = useCallback(async () => {
        if (!apiOpts) return;
        try {
            setProjects(await listProjects(apiOpts, archived));
            setFailed(false);
        } catch {
            setFailed(true);
        }
    }, [apiOpts, archived]);

    useEffect(() => {
        void load();
    }, [load]);
    useEffect(() => {
        if (!apiOpts) return;
        projectIdeas(apiOpts)
            .then(setIdeas)
            .catch(() => setIdeas([]));
    }, [apiOpts]);
    // While a project is still being sorted, look again every few seconds.
    useEffect(() => {
        if (!projects?.some((p) => p.sorting)) return;
        const id = setTimeout(() => void load(), 4000);
        return () => clearTimeout(id);
    }, [projects, load]);

    const submit = async () => {
        if (!apiOpts) return;
        setSaving(true);
        setFormError(null);
        try {
            const { project } = await createProject(apiOpts, {
                name: form.name,
                description: form.description,
                keywords: splitList(form.keywords),
                people: splitList(form.people),
                auto_sort: form.autoSort,
            });
            if (fromItem) await addProjectItem(apiOpts, project.project_id, fromItem.kind, fromItem.id).catch(() => undefined);
            router.push(productPath("corporate", `projects/${project.project_id}`));
        } catch (err) {
            const code = err instanceof ProjectsApiError ? err.code : "";
            setFormError(
                code === "name_required"
                    ? t("Give the project a name.", "プロジェクト名を入力してください。")
                    : code === "bad_person"
                      ? t("People must be email addresses.", "関係者はメールアドレスで入力してください。")
                      : err instanceof Error
                        ? err.message
                        : t("The project could not be created.", "プロジェクトを作成できませんでした。"),
            );
        } finally {
            setSaving(false);
        }
    };

    if (blocked) return <FeatureUnavailablePage />;

    const kindCount = (p: ProjectListRow) => [
        { n: p.counts.email_thread, label: t("emails", "メール") },
        { n: p.counts.file, label: t("files", "ファイル") },
        { n: p.counts.meeting, label: t("meetings", "会議") },
        { n: p.counts.chat, label: t("chats", "チャット") },
    ];

    return (
        <div className="relative h-full overflow-y-auto text-slate-800">
            <PageJapanBackdrop />
            <div className="relative z-[1] mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-10">
                <PageHeader
                    eyebrow="Projects · プロジェクト"
                    title={t("Everything about each project, in one place", "プロジェクトごとに、すべてを一か所に")}
                    subtitle={t(
                        "Mail, files, meetings and chats are sorted into their project automatically, each with the reason it is there. You decide what stays.",
                        "メール・ファイル・会議・チャットが自動でプロジェクトに整理され、理由も表示されます。残すものはあなたが決めます。",
                    )}
                    right={
                        <button
                            type="button"
                            onClick={() => setFormOpen((o) => !o)}
                            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700"
                        >
                            <Plus className="h-4 w-4" aria-hidden /> {t("New project", "新規プロジェクト")}
                        </button>
                    }
                />

                {formOpen && (
                    <section className="mb-5 rounded-2xl border border-slate-200/70 bg-white/90 p-5 shadow-sm backdrop-blur" aria-label={t("New project", "新規プロジェクト")}>
                        <h2 className="mb-3 text-sm font-semibold text-slate-900">
                            {fromItem ? t("New project from this item", "この項目から新規プロジェクト") : t("New project", "新規プロジェクト")}
                        </h2>
                        <div className="grid gap-3 md:grid-cols-2">
                            <label className="text-xs font-medium text-slate-600">
                                {t("Name", "名前")}
                                <input
                                    value={form.name}
                                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                                    maxLength={120}
                                    placeholder={t("e.g. Orion launch", "例: Orion ローンチ")}
                                    className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 outline-none focus:border-indigo-400"
                                />
                            </label>
                            <label className="text-xs font-medium text-slate-600">
                                {t("Keywords (comma separated)", "キーワード（カンマ区切り）")}
                                <input
                                    value={form.keywords}
                                    onChange={(e) => setForm({ ...form, keywords: e.target.value })}
                                    placeholder={t("Project names, codes, client names", "プロジェクト名・コード・顧客名")}
                                    className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 outline-none focus:border-indigo-400"
                                />
                            </label>
                            <label className="text-xs font-medium text-slate-600 md:col-span-2">
                                {t("Description", "説明")}
                                <textarea
                                    value={form.description}
                                    onChange={(e) => setForm({ ...form, description: e.target.value })}
                                    rows={2}
                                    maxLength={2000}
                                    placeholder={t("What the project is about — this helps the Brain find related items", "プロジェクトの内容 — 関連項目を見つけるのに役立ちます")}
                                    className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 outline-none focus:border-indigo-400"
                                />
                            </label>
                            <label className="text-xs font-medium text-slate-600 md:col-span-2">
                                {t("People (email addresses, comma separated)", "関係者（メールアドレス、カンマ区切り）")}
                                <input
                                    value={form.people}
                                    onChange={(e) => setForm({ ...form, people: e.target.value })}
                                    placeholder="priya@acme.com, ops@acme.com"
                                    className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 outline-none focus:border-indigo-400"
                                />
                            </label>
                        </div>
                        <label className="mt-3 flex items-center gap-2 text-sm text-slate-700">
                            <input type="checkbox" checked={form.autoSort} onChange={(e) => setForm({ ...form, autoSort: e.target.checked })} />
                            {t("Sort new items in automatically (otherwise they are only suggested)", "新しい項目を自動で追加する（オフの場合は提案のみ）")}
                        </label>
                        {formError && (
                            <p className="mt-3 text-sm text-rose-600" role="alert">
                                {formError}
                            </p>
                        )}
                        <div className="mt-4 flex gap-2">
                            <button
                                type="button"
                                disabled={saving || !form.name.trim()}
                                onClick={() => void submit()}
                                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
                            >
                                {saving && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />} {t("Create and find everything", "作成して関連項目を探す")}
                            </button>
                            <button type="button" onClick={() => setFormOpen(false)} className="rounded-lg px-4 py-2 text-sm text-slate-600 hover:bg-slate-100">
                                {t("Cancel", "キャンセル")}
                            </button>
                        </div>
                    </section>
                )}

                {ideas.length > 0 && (
                    <section className="mb-5 rounded-2xl border border-amber-200/60 bg-amber-50/60 p-4" aria-label={t("Project ideas", "プロジェクトの候補")}>
                        <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-amber-800">
                            <Lightbulb className="h-4 w-4" aria-hidden /> {t("Topics that keep coming up", "繰り返し出てくる話題")}
                        </div>
                        <div className="flex flex-wrap gap-2">
                            {ideas.map((idea) => (
                                <button
                                    key={idea.name}
                                    type="button"
                                    onClick={() => {
                                        setForm({ name: idea.name, description: "", keywords: idea.keywords.join(", "), people: "", autoSort: true });
                                        setFormOpen(true);
                                    }}
                                    className="rounded-full border border-amber-200 bg-white px-3 py-1 text-sm text-slate-700 hover:border-amber-400"
                                    title={t("Create a project for this topic", "この話題でプロジェクトを作成")}
                                >
                                    {idea.name}
                                    <span className="ml-1.5 text-xs text-slate-500">
                                        {idea.threads} {t("emails", "通")}
                                        {idea.files ? ` · ${idea.files} ${t("files", "件")}` : ""}
                                        {idea.meetings ? ` · ${idea.meetings} ${t("meetings", "会議")}` : ""}
                                    </span>
                                </button>
                            ))}
                        </div>
                    </section>
                )}

                <div className="mb-3 flex items-center justify-between">
                    <h2 className="text-sm font-semibold text-slate-700">
                        {archived ? t("Archived projects", "アーカイブ済み") : t("Projects", "プロジェクト")}
                    </h2>
                    <button type="button" onClick={() => setArchived((a) => !a)} className="text-xs text-indigo-600 hover:underline">
                        {archived ? t("Show active projects", "進行中を表示") : t("Show archived", "アーカイブを表示")}
                    </button>
                </div>

                {failed ? (
                    <div className="rounded-xl border border-rose-200/70 bg-rose-50/70 p-5 text-sm text-rose-700" role="alert">
                        {t("Projects could not be loaded. The server did not answer, or your sign-in has expired.", "プロジェクトを読み込めませんでした。サーバーが応答しないか、ログインの有効期限が切れています。")}
                        <button type="button" onClick={() => void load()} className="ml-3 inline-flex items-center gap-1 underline">
                            <RotateCw className="h-3.5 w-3.5" aria-hidden /> {t("Try again", "再試行")}
                        </button>
                    </div>
                ) : projects === null ? (
                    <p className="text-sm text-slate-500" role="status">
                        {t("Loading projects…", "読み込み中…")}
                    </p>
                ) : projects.length === 0 ? (
                    <div className="rounded-2xl border border-slate-200/70 bg-white/85">
                        <EmptyState
                            icon={<FolderKanban className="h-7 w-7" />}
                            title={archived ? t("No archived projects", "アーカイブ済みのプロジェクトはありません") : t("No projects yet", "プロジェクトはまだありません")}
                            description={t(
                                "Create a project with its name and a few keywords: SHINRAI finds the related mail, files, meetings and chats and keeps sorting new ones in.",
                                "名前とキーワードでプロジェクトを作成すると、関連するメール・ファイル・会議・チャットを探し、今後も自動で整理します。",
                            )}
                        />
                    </div>
                ) : (
                    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                        {projects.map((p) => (
                            <Link
                                key={p.project_id}
                                href={productPath("corporate", `projects/${p.project_id}`)}
                                className="group rounded-2xl border border-slate-200/70 bg-white/90 p-5 shadow-sm transition hover:border-indigo-300 hover:shadow-md"
                            >
                                <div className="flex items-start justify-between gap-3">
                                    <h3 className="font-serif text-lg leading-snug text-slate-900 group-hover:text-indigo-700">{p.name}</h3>
                                    {p.sorting ? (
                                        <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-indigo-50 px-2 py-0.5 text-[11px] text-indigo-700">
                                            <Loader2 className="h-3 w-3 animate-spin" aria-hidden /> {t("Sorting…", "整理中…")}
                                        </span>
                                    ) : p.counts.suggested > 0 ? (
                                        <span className="shrink-0 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-800">
                                            {p.counts.suggested} {t("suggested", "件の提案")}
                                        </span>
                                    ) : null}
                                </div>
                                {p.description && <p className="mt-1 line-clamp-2 text-sm text-slate-600">{p.description}</p>}
                                <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm text-slate-700">
                                    {kindCount(p).map((k) => (
                                        <span key={k.label}>
                                            <span className="font-semibold tabular-nums">{k.n}</span> <span className="text-slate-500">{k.label}</span>
                                        </span>
                                    ))}
                                </div>
                                <div className="mt-3 text-[11px] text-slate-400">
                                    {t("Updated", "更新")} {formatInboxDate(p.updated_at, ja ? "ja" : "en")}
                                    {!p.auto_sort && ` · ${t("suggestions only", "提案のみ")}`}
                                </div>
                            </Link>
                        ))}
                    </div>
                )}
            </div>
        </div>
    );
}
