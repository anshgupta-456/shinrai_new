/**
 * projectsClient.ts — the Projects API (BE routes/projects.ts; docs/PROJECTS-PLAN.md). Corporate only.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { coreApiFetch as apiFetch, coreHeaders as headers, type ApiOptions } from "./coreClient";
import type { ProjectItemKind } from "./projectLinks";

export type { ProjectItemKind };

export interface Project {
    project_id: string;
    name: string;
    description: string;
    people: string[];
    keywords: string[];
    status: "active" | "archived";
    auto_sort: boolean;
    summary_md: string;
    summary_at: string | null;
    created_at: string;
    updated_at: string;
}

export type ProjectCounts = Record<ProjectItemKind, number> & { suggested: number };

export interface ProjectListRow extends Project {
    counts: ProjectCounts;
    sorting: boolean;
}

export interface ProjectItemView {
    kind: ProjectItemKind;
    id: string;
    state: "in" | "suggested";
    source: "manual" | "follow" | "rule" | "brain" | "model";
    score: number;
    reasons: string[];
    added_at: string;
    exists: boolean;
    title: string;
    at: string;
    people: string[];
    detail: Record<string, string | number | boolean>;
    parent: { kind: ProjectItemKind; id: string; relation: string } | null;
}

export interface ProjectEvent {
    event_id: number;
    at: string;
    kind: string;
    item_kind: string;
    item_id: string;
    actor: string;
    note: string;
}

export interface ProjectDetail {
    project: Project;
    counts: ProjectCounts;
    sorting: boolean;
    items: ProjectItemView[];
    suggested: ProjectItemView[];
    events: ProjectEvent[];
}

export interface ProjectIdea {
    name: string;
    keywords: string[];
    threads: number;
    files: number;
    meetings: number;
}

export type ProjectInput = Partial<Pick<Project, "name" | "description" | "people" | "keywords" | "status" | "auto_sort">>;

/** A refused request, with the server's reason ("name_required", "bad_person", …) when it gave one. */
export class ProjectsApiError extends Error {
    readonly status: number;
    readonly code: string;
    constructor(status: number, code: string, message: string) {
        super(message);
        this.status = status;
        this.code = code;
    }
}

async function call<T>(opts: ApiOptions, path: string, init: RequestInit = {}): Promise<T> {
    const res = await apiFetch(`/agent${path}`, { cache: "no-store", ...init, headers: headers(opts), signal: opts.signal });
    if (!res.ok) {
        let code = "";
        let message = `${res.status}`;
        try {
            const body = (await res.json()) as { error?: string; message?: string };
            code = body.error ?? "";
            message = body.message ?? body.error ?? message;
        } catch {
            /* no body */
        }
        throw new ProjectsApiError(res.status, code, message);
    }
    return (await res.json()) as T;
}

const enc = encodeURIComponent;

export const listProjects = (opts: ApiOptions, archived = false) =>
    call<{ projects: ProjectListRow[] }>(opts, `/projects${archived ? "?archived=1" : ""}`).then((r) => r.projects);

export const createProject = (opts: ApiOptions, input: ProjectInput) =>
    call<{ project: Project; sorting: boolean }>(opts, "/projects", { method: "POST", body: JSON.stringify(input) });

export const getProject = (opts: ApiOptions, id: string) => call<ProjectDetail>(opts, `/projects/${enc(id)}`);

export const updateProject = (opts: ApiOptions, id: string, input: ProjectInput) =>
    call<{ project: Project; sorting: boolean }>(opts, `/projects/${enc(id)}`, { method: "PATCH", body: JSON.stringify(input) });

export const deleteProject = (opts: ApiOptions, id: string) => call<{ deleted: boolean }>(opts, `/projects/${enc(id)}`, { method: "DELETE" });

export const addProjectItem = (opts: ApiOptions, id: string, kind: ProjectItemKind, itemId: string) =>
    call<{ followed: number }>(opts, `/projects/${enc(id)}/items`, { method: "POST", body: JSON.stringify({ kind, id: itemId }) });

export const acceptProjectItem = (opts: ApiOptions, id: string, kind: ProjectItemKind, itemId: string) =>
    call<{ followed: number }>(opts, `/projects/${enc(id)}/items/${enc(kind)}/${enc(itemId)}/accept`, { method: "POST" });

export const removeProjectItem = (opts: ApiOptions, id: string, kind: ProjectItemKind, itemId: string) =>
    call<{ removed: boolean }>(opts, `/projects/${enc(id)}/items/${enc(kind)}/${enc(itemId)}`, { method: "DELETE" });

export const discoverProject = (opts: ApiOptions, id: string) =>
    call<{ looked_at: number; added: number; suggested: number; brain_used: boolean; model_checks: number }>(opts, `/projects/${enc(id)}/discover`, { method: "POST" });

export const summarizeProject = (opts: ApiOptions, id: string, locale: "en" | "ja") =>
    call<{ summary_md: string; used: number; total: number }>(opts, `/projects/${enc(id)}/summary`, { method: "POST", body: JSON.stringify({ locale }) });

export const projectsOfItem = (opts: ApiOptions, kind: ProjectItemKind, itemId: string) =>
    call<{ projects: { project_id: string; name: string; state: "in" | "suggested" }[] }>(opts, `/projects/of?kind=${enc(kind)}&id=${enc(itemId)}`).then((r) => r.projects);

export const projectIdeas = (opts: ApiOptions) => call<{ ideas: ProjectIdea[] }>(opts, "/projects/ideas").then((r) => r.ideas);

export { itemHref, splitList } from "./projectLinks";
