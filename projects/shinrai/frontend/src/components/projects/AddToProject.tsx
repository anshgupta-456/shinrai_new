"use client";

/**
 * AddToProject — "Add to project" on an email thread, a file or a meeting (docs/PROJECTS-PLAN.md). Corporate only.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Lists the projects with a tick on those the item is already in; a click files it (its attachments follow) or takes it
 * out again (remembered: automatic sorting will not put it back). "New project from this…" opens the Projects page with
 * the form prefilled; the new project receives this item.
 */
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Check, FolderPlus, Loader2, Plus } from "lucide-react";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import { addProjectItem, listProjects, projectsOfItem, removeProjectItem, type ProjectItemKind, type ProjectListRow } from "@/lib/projectsClient";

export function AddToProject({ kind, id, title, className = "" }: { kind: ProjectItemKind; id: string; title?: string; className?: string }) {
    const { session, product, locale } = useApp();
    const ja = locale === "ja";
    const t = (en: string, jp: string) => (ja ? jp : en);
    const apiOpts = useMemo(() => (session ? { token: session.token, product: "corporate" as const } : null), [session?.token]);
    const [open, setOpen] = useState(false);
    const [projects, setProjects] = useState<ProjectListRow[] | null>(null);
    const [member, setMember] = useState<Set<string>>(new Set());
    const [busy, setBusy] = useState<string | null>(null);
    const [failed, setFailed] = useState(false);
    const box = useRef<HTMLDivElement | null>(null);

    const load = useCallback(async () => {
        if (!apiOpts) return;
        try {
            const [all, mine] = await Promise.all([listProjects(apiOpts), projectsOfItem(apiOpts, kind, id)]);
            setProjects(all);
            setMember(new Set(mine.filter((m) => m.state === "in").map((m) => m.project_id)));
            setFailed(false);
        } catch {
            setFailed(true);
        }
    }, [apiOpts, kind, id]);

    useEffect(() => {
        if (open) void load();
    }, [open, load]);
    useEffect(() => {
        if (!open) return;
        const close = (e: MouseEvent) => {
            if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
        };
        document.addEventListener("mousedown", close);
        return () => document.removeEventListener("mousedown", close);
    }, [open]);

    if (product !== "corporate" || !apiOpts) return null;

    const toggle = async (p: ProjectListRow) => {
        setBusy(p.project_id);
        try {
            if (member.has(p.project_id)) await removeProjectItem(apiOpts, p.project_id, kind, id);
            else await addProjectItem(apiOpts, p.project_id, kind, id);
            await load();
        } catch {
            setFailed(true);
        } finally {
            setBusy(null);
        }
    };

    const newHref = `${productPath("corporate", "projects")}?new=1&kind=${encodeURIComponent(kind)}&id=${encodeURIComponent(id)}${title ? `&name=${encodeURIComponent(title.slice(0, 80))}` : ""}`;

    return (
        <div ref={box} className={`relative inline-block ${className}`.trim()}>
            <button
                type="button"
                onClick={() => setOpen((o) => !o)}
                aria-expanded={open}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
                <FolderPlus className="h-3.5 w-3.5" aria-hidden />
                {member.size > 0 ? t(`In ${member.size} project${member.size > 1 ? "s" : ""}`, `${member.size} 件のプロジェクト`) : t("Add to project", "プロジェクトに追加")}
            </button>
            {open && (
                <div role="menu" className="absolute right-0 z-50 mt-1 w-72 rounded-xl border border-slate-200 bg-white p-1.5 text-sm shadow-lg">
                    {failed && <p className="px-2 py-1.5 text-xs text-rose-600">{t("Projects could not be loaded.", "プロジェクトを読み込めませんでした。")}</p>}
                    {projects === null && !failed && <p className="px-2 py-1.5 text-xs text-slate-500">{t("Loading…", "読み込み中…")}</p>}
                    {projects?.length === 0 && <p className="px-2 py-1.5 text-xs text-slate-500">{t("No projects yet.", "プロジェクトはまだありません。")}</p>}
                    <div className="max-h-64 overflow-y-auto">
                        {projects?.map((p) => (
                            <button
                                key={p.project_id}
                                type="button"
                                role="menuitemcheckbox"
                                aria-checked={member.has(p.project_id)}
                                disabled={busy !== null}
                                onClick={() => void toggle(p)}
                                className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                            >
                                <span className="flex h-4 w-4 items-center justify-center">
                                    {busy === p.project_id ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : member.has(p.project_id) ? <Check className="h-3.5 w-3.5 text-emerald-600" aria-hidden /> : null}
                                </span>
                                <span className="truncate">{p.name}</span>
                            </button>
                        ))}
                    </div>
                    <Link href={newHref} className="mt-1 flex items-center gap-2 rounded-lg border-t border-slate-100 px-2 py-1.5 text-indigo-700 hover:bg-indigo-50">
                        <Plus className="h-3.5 w-3.5" aria-hidden /> {t("New project from this…", "これから新規プロジェクト…")}
                    </Link>
                </div>
            )}
        </div>
    );
}
