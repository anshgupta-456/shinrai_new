/**
 * projects/store.ts — reading and writing projects, their items and their audit trail.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Every function takes the database and the namespace (tenant, product) explicitly: no function can read or write
 * another namespace's rows, and tests run on a throwaway database. The rules for who wins live here, once:
 *   - a person's add or remove always applies;
 *   - automatic sorting never touches an item a person added, and never brings back an item that was removed;
 *   - automatic sorting may promote its own suggestion to "in", never demote anything.
 */
import { randomBytes } from "node:crypto";
import type Database from "better-sqlite3";
import { getDb } from "../../db/shinraiDb.ts";
import { ensureProjectSchema } from "./schema.ts";

export type ItemKind = "email_thread" | "file" | "meeting" | "chat";
export const ITEM_KINDS: readonly ItemKind[] = ["email_thread", "file", "meeting", "chat"];
export type ItemState = "in" | "suggested" | "removed";
export type ItemSource = "manual" | "follow" | "rule" | "brain" | "model";

export type Ns = { tenant: string; product: string };

export type Project = {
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
};

export type ProjectItem = {
    project_id: string;
    item_kind: ItemKind;
    item_id: string;
    state: ItemState;
    source: ItemSource;
    score: number;
    reasons: string[];
    added_at: string;
    updated_at: string;
};

export type ProjectEvent = {
    event_id: number;
    at: string;
    kind: string;
    item_kind: string;
    item_id: string;
    actor: string;
    note: string;
};

export type ProjectInput = {
    name?: unknown;
    description?: unknown;
    people?: unknown;
    keywords?: unknown;
    status?: unknown;
    auto_sort?: unknown;
};

export class ProjectInputError extends Error {
    readonly code: string;
    constructor(code: string, message: string) {
        super(message);
        this.code = code;
    }
}

/** The Core database, with the project tables in place. */
export function coreProjectsDb(): Database.Database {
    const raw = (getDb() as unknown as { db: Database.Database }).db;
    ensureProjectSchema(raw);
    return raw;
}

const now = (): string => new Date().toISOString();
const newProjectId = (): string => `prj_${randomBytes(8).toString("hex")}`;

function jsonList(raw: string): string[] {
    try {
        const v = JSON.parse(raw) as unknown;
        return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
    } catch {
        return [];
    }
}

/* ── validation ─────────────────────────────────────────────────────────────────────────────────────────────────── */

const EMAIL = /^[^\s@<>()",;]+@[^\s@<>()",;]+\.[^\s@<>()",;]+$/;
const MAX_PEOPLE = 50;
const MAX_KEYWORDS = 30;

function cleanName(raw: unknown): string {
    const s = typeof raw === "string" ? raw.replace(/\s+/g, " ").trim() : "";
    if (s.length === 0) throw new ProjectInputError("name_required", "a project needs a name");
    if (s.length > 120) throw new ProjectInputError("name_too_long", "a project name is at most 120 characters");
    return s;
}

function cleanDescription(raw: unknown): string {
    const s = typeof raw === "string" ? raw.trim() : "";
    if (s.length > 2000) throw new ProjectInputError("description_too_long", "a description is at most 2000 characters");
    return s;
}

/** Email addresses, lower-cased, deduplicated. "Name <a@b.c>" is accepted and reduced to the address. */
export function cleanPeople(raw: unknown): string[] {
    const list = Array.isArray(raw) ? raw : typeof raw === "string" ? raw.split(/[,;\n]/) : [];
    const out: string[] = [];
    for (const item of list) {
        if (typeof item !== "string") continue;
        const m = /<([^>]+)>/.exec(item);
        const addr = (m ? m[1] : item).trim().toLowerCase();
        if (!addr) continue;
        if (!EMAIL.test(addr)) throw new ProjectInputError("bad_person", `not an email address: ${addr.slice(0, 80)}`);
        if (!out.includes(addr)) out.push(addr);
    }
    if (out.length > MAX_PEOPLE) throw new ProjectInputError("too_many_people", `at most ${MAX_PEOPLE} people`);
    return out;
}

/** Keywords: trimmed, 2–60 characters, case-insensitively deduplicated, order kept. */
export function cleanKeywords(raw: unknown): string[] {
    const list = Array.isArray(raw) ? raw : typeof raw === "string" ? raw.split(/[,;\n、，]/) : [];
    const out: string[] = [];
    const seen = new Set<string>();
    for (const item of list) {
        if (typeof item !== "string") continue;
        const k = item.replace(/\s+/g, " ").trim();
        if (k.length < 2) continue;
        if (k.length > 60) throw new ProjectInputError("keyword_too_long", "a keyword is at most 60 characters");
        const key = k.toLowerCase();
        if (seen.has(key)) continue;
        seen.add(key);
        out.push(k);
    }
    if (out.length > MAX_KEYWORDS) throw new ProjectInputError("too_many_keywords", `at most ${MAX_KEYWORDS} keywords`);
    return out;
}

export function isItemKind(v: unknown): v is ItemKind {
    return typeof v === "string" && (ITEM_KINDS as readonly string[]).includes(v);
}

export function cleanItemId(raw: unknown): string {
    const s = typeof raw === "string" ? raw.trim() : "";
    if (s.length === 0 || s.length > 256 || /[\u0000-\u001f]/.test(s)) {
        throw new ProjectInputError("bad_item", "an item id is 1–256 printable characters");
    }
    return s;
}

/* ── rows ───────────────────────────────────────────────────────────────────────────────────────────────────────── */

type ProjectRow = {
    project_id: string;
    name: string;
    description: string;
    people: string;
    keywords: string;
    status: string;
    auto_sort: number;
    summary_md: string;
    summary_at: string | null;
    created_at: string;
    updated_at: string;
};

function toProject(r: ProjectRow): Project {
    return {
        project_id: r.project_id,
        name: r.name,
        description: r.description,
        people: jsonList(r.people),
        keywords: jsonList(r.keywords),
        status: r.status === "archived" ? "archived" : "active",
        auto_sort: r.auto_sort === 1,
        summary_md: r.summary_md,
        summary_at: r.summary_at,
        created_at: r.created_at,
        updated_at: r.updated_at,
    };
}

type ItemRow = Omit<ProjectItem, "reasons"> & { reasons: string };

function toItem(r: ItemRow): ProjectItem {
    return { ...r, reasons: jsonList(r.reasons) };
}

export function recordEvent(
    db: Database.Database,
    ns: Ns,
    projectId: string,
    kind: string,
    extra: { item_kind?: string; item_id?: string; actor?: string; note?: string } = {},
): void {
    db.prepare(
        `INSERT INTO project_events (tenant_id, product, project_id, at, kind, item_kind, item_id, actor, note)
         VALUES (?,?,?,?,?,?,?,?,?)`,
    ).run(ns.tenant, ns.product, projectId, now(), kind, extra.item_kind ?? "", extra.item_id ?? "", extra.actor ?? "", (extra.note ?? "").slice(0, 500));
}

/* ── projects ───────────────────────────────────────────────────────────────────────────────────────────────────── */

export function createProject(db: Database.Database, ns: Ns, input: ProjectInput, actor: string): Project {
    const t = now();
    const row = {
        project_id: newProjectId(),
        name: cleanName(input.name),
        description: cleanDescription(input.description),
        people: cleanPeople(input.people),
        keywords: cleanKeywords(input.keywords),
        auto_sort: input.auto_sort === false ? 0 : 1,
    };
    db.prepare(
        `INSERT INTO projects (tenant_id, product, project_id, name, description, people, keywords, status, auto_sort,
                               created_at, updated_at)
         VALUES (?,?,?,?,?,?,?,'active',?,?,?)`,
    ).run(ns.tenant, ns.product, row.project_id, row.name, row.description, JSON.stringify(row.people), JSON.stringify(row.keywords), row.auto_sort, t, t);
    recordEvent(db, ns, row.project_id, "created", { actor, note: row.name });
    return getProject(db, ns, row.project_id) as Project;
}

export function getProject(db: Database.Database, ns: Ns, projectId: string): Project | null {
    const r = db
        .prepare(`SELECT * FROM projects WHERE tenant_id = ? AND product = ? AND project_id = ?`)
        .get(ns.tenant, ns.product, projectId) as ProjectRow | undefined;
    return r ? toProject(r) : null;
}

export function listProjects(db: Database.Database, ns: Ns, opts: { includeArchived?: boolean } = {}): Project[] {
    const rows = db
        .prepare(`SELECT * FROM projects WHERE tenant_id = ? AND product = ? ORDER BY updated_at DESC LIMIT 500`)
        .all(ns.tenant, ns.product) as ProjectRow[];
    return rows.map(toProject).filter((p) => opts.includeArchived || p.status === "active");
}

export function updateProject(db: Database.Database, ns: Ns, projectId: string, input: ProjectInput, actor: string): Project | null {
    const cur = getProject(db, ns, projectId);
    if (!cur) return null;
    const next = {
        name: input.name !== undefined ? cleanName(input.name) : cur.name,
        description: input.description !== undefined ? cleanDescription(input.description) : cur.description,
        people: input.people !== undefined ? cleanPeople(input.people) : cur.people,
        keywords: input.keywords !== undefined ? cleanKeywords(input.keywords) : cur.keywords,
        status:
            input.status === undefined
                ? cur.status
                : input.status === "archived" || input.status === "active"
                  ? input.status
                  : (() => {
                        throw new ProjectInputError("bad_status", "status is active or archived");
                    })(),
        auto_sort: input.auto_sort === undefined ? cur.auto_sort : input.auto_sort === true,
    };
    db.prepare(
        `UPDATE projects SET name = ?, description = ?, people = ?, keywords = ?, status = ?, auto_sort = ?, updated_at = ?
         WHERE tenant_id = ? AND product = ? AND project_id = ?`,
    ).run(next.name, next.description, JSON.stringify(next.people), JSON.stringify(next.keywords), next.status, next.auto_sort ? 1 : 0, now(), ns.tenant, ns.product, projectId);
    const changed = (Object.keys(next) as (keyof typeof next)[]).filter((k) => JSON.stringify(next[k]) !== JSON.stringify(cur[k]));
    if (changed.length > 0) recordEvent(db, ns, projectId, "edited", { actor, note: changed.join(", ") });
    return getProject(db, ns, projectId);
}

export function setProjectSummary(db: Database.Database, ns: Ns, projectId: string, summaryMd: string): void {
    db.prepare(
        `UPDATE projects SET summary_md = ?, summary_at = ? WHERE tenant_id = ? AND product = ? AND project_id = ?`,
    ).run(summaryMd, now(), ns.tenant, ns.product, projectId);
    recordEvent(db, ns, projectId, "summary");
}

/** Deletes the folder only: its links and its record. No mail, file, meeting or chat is touched. */
export function deleteProject(db: Database.Database, ns: Ns, projectId: string, actor: string): boolean {
    const tx = db.transaction(() => {
        const r = db.prepare(`DELETE FROM projects WHERE tenant_id = ? AND product = ? AND project_id = ?`).run(ns.tenant, ns.product, projectId);
        if (r.changes === 0) return false;
        db.prepare(`DELETE FROM project_items WHERE tenant_id = ? AND product = ? AND project_id = ?`).run(ns.tenant, ns.product, projectId);
        recordEvent(db, ns, projectId, "deleted", { actor });
        return true;
    });
    return tx();
}

/* ── items ──────────────────────────────────────────────────────────────────────────────────────────────────────── */

export function getItem(db: Database.Database, ns: Ns, projectId: string, kind: ItemKind, itemId: string): ProjectItem | null {
    const r = db
        .prepare(
            `SELECT project_id, item_kind, item_id, state, source, score, reasons, added_at, updated_at FROM project_items
             WHERE tenant_id = ? AND product = ? AND project_id = ? AND item_kind = ? AND item_id = ?`,
        )
        .get(ns.tenant, ns.product, projectId, kind, itemId) as ItemRow | undefined;
    return r ? toItem(r) : null;
}

export function listItems(db: Database.Database, ns: Ns, projectId: string, states: ItemState[] = ["in", "suggested"]): ProjectItem[] {
    const rows = db
        .prepare(
            `SELECT project_id, item_kind, item_id, state, source, score, reasons, added_at, updated_at FROM project_items
             WHERE tenant_id = ? AND product = ? AND project_id = ? ORDER BY added_at DESC`,
        )
        .all(ns.tenant, ns.product, projectId) as ItemRow[];
    return rows.map(toItem).filter((i) => states.includes(i.state));
}

/** Every project's item rows in this namespace (the sorter's view of what is already decided). */
export function allItems(db: Database.Database, ns: Ns): ProjectItem[] {
    return (
        db
            .prepare(
                `SELECT project_id, item_kind, item_id, state, source, score, reasons, added_at, updated_at FROM project_items
                 WHERE tenant_id = ? AND product = ?`,
            )
            .all(ns.tenant, ns.product) as ItemRow[]
    ).map(toItem);
}

function writeItem(db: Database.Database, ns: Ns, item: Omit<ProjectItem, "added_at" | "updated_at">, addedAt?: string): void {
    const t = now();
    db.prepare(
        `INSERT INTO project_items (tenant_id, product, project_id, item_kind, item_id, state, source, score, reasons, added_at, updated_at)
         VALUES (?,?,?,?,?,?,?,?,?,?,?)
         ON CONFLICT (tenant_id, product, project_id, item_kind, item_id) DO UPDATE SET
            state = excluded.state, source = excluded.source, score = excluded.score, reasons = excluded.reasons,
            updated_at = excluded.updated_at`,
    ).run(ns.tenant, ns.product, item.project_id, item.item_kind, item.item_id, item.state, item.source, item.score, JSON.stringify(item.reasons.slice(0, 6)), addedAt ?? t, t);
}

/** A person adds an item (or accepts a suggestion). Always applies. */
export function addItemManually(db: Database.Database, ns: Ns, projectId: string, kind: ItemKind, itemId: string, actor: string): ProjectItem {
    const cur = getItem(db, ns, projectId, kind, itemId);
    if (cur && cur.state === "in") return cur;
    const accepting = cur?.state === "suggested";
    writeItem(db, ns, {
        project_id: projectId,
        item_kind: kind,
        item_id: itemId,
        state: "in",
        // An accepted suggestion keeps why it was suggested; a plain add says it was added by hand.
        source: accepting ? cur.source : "manual",
        score: accepting ? cur.score : 1,
        reasons: accepting ? cur.reasons : [],
    }, cur?.added_at);
    recordEvent(db, ns, projectId, accepting ? "accepted" : "added", { item_kind: kind, item_id: itemId, actor });
    touchProject(db, ns, projectId);
    return getItem(db, ns, projectId, kind, itemId) as ProjectItem;
}

/** A person removes an item or dismisses a suggestion. Sticky: automatic sorting never brings it back. */
export function removeItem(db: Database.Database, ns: Ns, projectId: string, kind: ItemKind, itemId: string, actor: string): boolean {
    const cur = getItem(db, ns, projectId, kind, itemId);
    if (cur?.state === "removed") return true;
    writeItem(db, ns, { project_id: projectId, item_kind: kind, item_id: itemId, state: "removed", source: "manual", score: 0, reasons: cur?.reasons ?? [] }, cur?.added_at);
    recordEvent(db, ns, projectId, cur?.state === "suggested" ? "dismissed" : "removed", { item_kind: kind, item_id: itemId, actor });
    touchProject(db, ns, projectId);
    return true;
}

export type AutoDecision = { state: "in" | "suggested"; source: Exclude<ItemSource, "manual">; score: number; reasons: string[] };

/**
 * Automatic sorting proposes. Returns what changed ("added" | "suggested" | "promoted" | null). Never touches an item
 * a person added or removed; never demotes; a suggestion may become "in" when a later look is confident.
 */
export function applyAutoDecision(
    db: Database.Database,
    ns: Ns,
    projectId: string,
    kind: ItemKind,
    itemId: string,
    d: AutoDecision,
): "added" | "suggested" | "promoted" | "updated" | null {
    const cur = getItem(db, ns, projectId, kind, itemId);
    if (cur && (cur.state === "removed" || cur.source === "manual")) return null;
    if (cur && cur.state === "in") {
        if (d.score > cur.score + 1e-9) {
            writeItem(db, ns, { ...cur, source: d.source, score: d.score, reasons: d.reasons }, cur.added_at);
            return "updated";
        }
        return null;
    }
    if (cur && cur.state === "suggested") {
        if (d.state === "in") {
            writeItem(db, ns, { project_id: projectId, item_kind: kind, item_id: itemId, ...d }, cur.added_at);
            recordEvent(db, ns, projectId, "added", { item_kind: kind, item_id: itemId, actor: "auto", note: d.reasons.join("; ") });
            touchProject(db, ns, projectId);
            return "promoted";
        }
        if (d.score > cur.score + 1e-9) {
            writeItem(db, ns, { ...cur, source: d.source, score: d.score, reasons: d.reasons }, cur.added_at);
            return "updated";
        }
        return null;
    }
    writeItem(db, ns, { project_id: projectId, item_kind: kind, item_id: itemId, ...d });
    recordEvent(db, ns, projectId, d.state === "in" ? "added" : "suggested", { item_kind: kind, item_id: itemId, actor: "auto", note: d.reasons.join("; ") });
    touchProject(db, ns, projectId);
    return d.state === "in" ? "added" : "suggested";
}

/**
 * The model, asked about a borderline item, said it does not belong: neither filed nor suggested, and never asked again.
 * Kept as an automatic removal (source "model"), because an item with no row is re-scored by the rules on the next sweep
 * — which run without the model — and was suggested again three minutes later. Never touches an item that is in the
 * project, an item a person added or removed, or anything already removed. A person can still add it by hand.
 */
export function declineAutomatically(
    db: Database.Database,
    ns: Ns,
    projectId: string,
    kind: ItemKind,
    itemId: string,
    d: { score: number; reasons: string[] },
): boolean {
    const cur = getItem(db, ns, projectId, kind, itemId);
    if (cur && (cur.state !== "suggested" || cur.source === "manual")) return false;
    writeItem(db, ns, { project_id: projectId, item_kind: kind, item_id: itemId, state: "removed", source: "model", score: d.score, reasons: d.reasons }, cur?.added_at);
    recordEvent(db, ns, projectId, "declined", { item_kind: kind, item_id: itemId, actor: "auto", note: d.reasons.join("; ") });
    return true;
}

function touchProject(db: Database.Database, ns: Ns, projectId: string): void {
    db.prepare(`UPDATE projects SET updated_at = ? WHERE tenant_id = ? AND product = ? AND project_id = ?`).run(now(), ns.tenant, ns.product, projectId);
}

/** Which projects an item is in, or suggested for. */
export function projectsOfItem(db: Database.Database, ns: Ns, kind: ItemKind, itemId: string): { project_id: string; name: string; state: ItemState }[] {
    return db
        .prepare(
            `SELECT i.project_id AS project_id, p.name AS name, i.state AS state FROM project_items i
             JOIN projects p ON p.tenant_id = i.tenant_id AND p.product = i.product AND p.project_id = i.project_id
             WHERE i.tenant_id = ? AND i.product = ? AND i.item_kind = ? AND i.item_id = ? AND i.state != 'removed'
             ORDER BY p.name`,
        )
        .all(ns.tenant, ns.product, kind, itemId) as { project_id: string; name: string; state: ItemState }[];
}

export function itemCounts(db: Database.Database, ns: Ns, projectId: string): Record<ItemKind, number> & { suggested: number } {
    const out: Record<ItemKind, number> & { suggested: number } = { email_thread: 0, file: 0, meeting: 0, chat: 0, suggested: 0 };
    const rows = db
        .prepare(
            `SELECT item_kind, state, COUNT(*) AS n FROM project_items WHERE tenant_id = ? AND product = ? AND project_id = ?
             GROUP BY item_kind, state`,
        )
        .all(ns.tenant, ns.product, projectId) as { item_kind: string; state: string; n: number }[];
    for (const r of rows) {
        if (r.state === "suggested") out.suggested += r.n;
        else if (r.state === "in" && isItemKind(r.item_kind)) out[r.item_kind] += r.n;
    }
    return out;
}

export function listEvents(db: Database.Database, ns: Ns, projectId: string, limit = 50): ProjectEvent[] {
    return db
        .prepare(
            `SELECT event_id, at, kind, item_kind, item_id, actor, note FROM project_events
             WHERE tenant_id = ? AND product = ? AND project_id = ? ORDER BY event_id DESC LIMIT ?`,
        )
        .all(ns.tenant, ns.product, projectId, Math.min(Math.max(limit, 1), 500)) as ProjectEvent[];
}

/* ── sweep watermark ───────────────────────────────────────────────────────────────────────────────────────────── */

export function getSweepMark(db: Database.Database, ns: Ns): string | null {
    const r = db.prepare(`SELECT last_at FROM project_sweeps WHERE tenant_id = ? AND product = ?`).get(ns.tenant, ns.product) as { last_at: string } | undefined;
    return r ? r.last_at : null;
}

export function setSweepMark(db: Database.Database, ns: Ns, at: string): void {
    db.prepare(
        `INSERT INTO project_sweeps (tenant_id, product, last_at) VALUES (?,?,?)
         ON CONFLICT (tenant_id, product) DO UPDATE SET last_at = excluded.last_at`,
    ).run(ns.tenant, ns.product, at);
}

/** Namespaces that have at least one active project with automatic sorting on. */
export function namespacesWithAutoSort(db: Database.Database): Ns[] {
    return (
        db
            .prepare(`SELECT DISTINCT tenant_id, product FROM projects WHERE status = 'active' AND auto_sort = 1`)
            .all() as { tenant_id: string; product: string }[]
    ).map((r) => ({ tenant: r.tenant_id, product: r.product }));
}
