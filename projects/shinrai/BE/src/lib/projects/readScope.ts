/**
 * projects/readScope.ts — limit the Assistant's own read tools to one project, for a turn asked from its page.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A project turn's pre-step grounding was already limited to the project's documents, but the runtime's tools (mail
 * list / search / read, calendar, files, Brain search) still read the whole mailbox: asked "which companies invited me
 * to an interview", the answer came from an inbox-wide search (2026-11-23). Now Core issues the run a scope id; the
 * runtime sends it back on every read (`x-shinrai-read-scope`), and the read channel answers from the project's items
 * only.
 *
 * The id is opaque and lives only in this process (a run cannot outlive Core: its read channel is Core). An id Core did
 * not issue, one that expired, or one issued to another namespace is REFUSED — never treated as "no scope", which would
 * silently widen the read back to the whole mailbox.
 */
import { randomBytes } from "node:crypto";
import type Database from "better-sqlite3";
import { readCatalog } from "./catalog.ts";
import { DOC_IDS_PER_CALL } from "./brainMatch.ts";
import { listItems, type Ns } from "./store.ts";

/** Longer than the runtime's 10-minute run cap, so a scope never expires under a live run. */
export const READ_SCOPE_TTL_MS = 20 * 60_000;
const SCOPE_ID = /^rs_[0-9a-f]{32}$/;

type Entry = { tenant: string; product: string; projectId: string; expiresAt: number };
const scopes = new Map<string, Entry>();

export function mintReadScope(ns: Ns, projectId: string, nowMs = Date.now()): string {
    for (const [id, e] of scopes) if (e.expiresAt <= nowMs) scopes.delete(id);
    const id = `rs_${randomBytes(16).toString("hex")}`;
    scopes.set(id, { tenant: ns.tenant, product: ns.product, projectId, expiresAt: nowMs + READ_SCOPE_TTL_MS });
    return id;
}

export type ScopeLookup = { ok: true; projectId: string } | { ok: false; reason: "malformed" | "unknown" | "expired" | "other_namespace" };

/** Resolve a scope id presented with a read, for the namespace that read is bound to. */
export function resolveReadScope(id: string, ns: Ns, nowMs = Date.now()): ScopeLookup {
    if (!SCOPE_ID.test(id)) return { ok: false, reason: "malformed" };
    const e = scopes.get(id);
    if (!e) return { ok: false, reason: "unknown" };
    if (e.expiresAt <= nowMs) {
        scopes.delete(id);
        return { ok: false, reason: "expired" };
    }
    if (e.tenant !== ns.tenant || e.product !== ns.product) return { ok: false, reason: "other_namespace" };
    return { ok: true, projectId: e.projectId };
}

/** What a project-scoped read may return. */
export type ProjectReadSet = {
    threads: Set<string>;
    /** The project's files, plus the recordings, transcripts and minutes of its meetings. */
    files: Set<string>;
    meetings: Set<string>;
    /** Brain documents (the project's mail, files and transcripts), newest first, at most one search's worth. */
    docIds: string[];
    docsTotal: number;
};

export function projectReadSet(db: Database.Database, ns: Ns, projectId: string): ProjectReadSet {
    const rows = listItems(db, ns, projectId, ["in"]);
    const items = rows.length ? readCatalog(db, ns, { only: rows.map((r) => ({ kind: r.item_kind, id: r.item_id })) }) : [];
    items.sort((a, b) => b.at.localeCompare(a.at));
    const set: ProjectReadSet = { threads: new Set(), files: new Set(), meetings: new Set(), docIds: [], docsTotal: 0 };
    for (const i of rows) {
        if (i.item_kind === "email_thread") set.threads.add(i.item_id);
        else if (i.item_kind === "file") set.files.add(i.item_id);
        else if (i.item_kind === "meeting") set.meetings.add(i.item_id);
    }
    if (set.meetings.size) {
        // A meeting's recording, transcript and minutes are file rows named by meeting_id: the project's too.
        const parts = db
            .prepare(`SELECT file_id, meta FROM files WHERE tenant_id = ? AND product = ? AND kind IN ('recording','transcript','minutes')`)
            .all(ns.tenant, ns.product) as { file_id: string; meta: string }[];
        for (const p of parts) {
            try {
                const mid = (JSON.parse(p.meta || "{}") as { meeting_id?: unknown }).meeting_id;
                if (typeof mid === "string" && set.meetings.has(mid)) set.files.add(p.file_id);
            } catch {
                /* a broken row belongs to no meeting */
            }
        }
    }
    const docs = [...new Set(items.flatMap((i) => i.brainDocIds))];
    set.docsTotal = docs.length;
    set.docIds = docs.slice(0, DOC_IDS_PER_CALL);
    return set;
}

/** For tests: forget every scope. */
export function clearReadScopes(): void {
    scopes.clear();
}
