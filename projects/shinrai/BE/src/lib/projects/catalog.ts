/**
 * projects/catalog.ts — what SHINRAI holds, read as project items: email threads, files, meetings, chats.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * One reader for both uses: the sorter gets each item's features (title, people, a text excerpt, its parent, its Brain
 * document ids) and the project page gets the same rows to show. Reads Core's own tables in one namespace, never
 * writes. Text is bounded on read (excerpts, not whole mailboxes), and an excerpt is only ever used for matching.
 *
 *   email_thread  inbox_threads (+ the newest message's body and the thread's addresses)
 *   file          files, except a meeting's own recording / transcript / minutes (those are the meeting)
 *   meeting       calendar_events, plus meetings known only from their recording / transcript / minutes rows
 *   chat          chats (title and last preview; chats are not in the Brain)
 */
import type Database from "better-sqlite3";
import { emailThreadDocumentId } from "../google/emailBrainIndex.ts";
import { looksLikeBulkMail } from "../google/smartInbox.ts";
import { htmlToPlainText } from "../htmlText.ts";
import type { ItemKind, Ns } from "./store.ts";

export type ItemParent = { kind: ItemKind; id: string; relation: "attachment_of" | "shared_in" };

export type CatalogItem = {
    kind: ItemKind;
    id: string;
    title: string;
    /** Latest activity (ISO). */
    at: string;
    /** Lower-cased email addresses (from / to / cc / attendees). */
    people: string[];
    /** A bounded excerpt for matching only. */
    text: string;
    parent: ItemParent | null;
    /** GBrain document ids that hold this item's text. */
    brainDocIds: string[];
    /** What the page shows under the title (sender, folder, size, state, …). */
    detail: Record<string, string | number | boolean>;
    /** A mailing (newsletter, job alert, digest, marketing): never filed on words alone. */
    bulk: boolean;
    /** Written by the user (their newest mail in the thread, their chat): the words in it were chosen deliberately. */
    mine: boolean;
    /** An email thread's newest message: who wrote it and its text (readable, not markup). */
    latest?: { from: string; text: string };
};

const TEXT_MAX = 3000;
const MEETING_PART_KINDS = new Set(["recording", "transcript", "minutes"]);
// Every character an address may have before the @ (RFC 5322 atext and dots). Job boards encode the employer in it:
// `careersY2xtaWNyb21lZC5jb20=@naukri.com` was not read at all, and its thread showed "unknown sender" (2026-11-26).
const ADDRESS = /[A-Za-z0-9.!#$%&'*+\/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;

function safeJson(raw: string | null | undefined): Record<string, unknown> {
    try {
        const v = JSON.parse(raw || "{}") as unknown;
        return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
    } catch {
        return {};
    }
}

/** Every address in a set of header strings ("Name <a@b.c>", JSON lists of them), lower-cased, once each. */
export function addressesIn(...values: unknown[]): string[] {
    const out = new Set<string>();
    const visit = (v: unknown) => {
        if (typeof v === "string") {
            let parsed: unknown = null;
            if (v.startsWith("[")) {
                try {
                    parsed = JSON.parse(v);
                } catch {
                    parsed = null;
                }
            }
            if (Array.isArray(parsed)) parsed.forEach(visit);
            else for (const m of v.match(ADDRESS) ?? []) out.add(m.toLowerCase());
        } else if (Array.isArray(v)) v.forEach(visit);
        else if (v && typeof v === "object") {
            const o = v as Record<string, unknown>;
            visit(o.email ?? o.address ?? "");
        }
    };
    values.forEach(visit);
    return [...out];
}

const str = (v: unknown): string => (typeof v === "string" ? v : "");

/* ── email threads ──────────────────────────────────────────────────────────────────────────────────────────────── */

type ThreadRow = {
    thread_id: string;
    subject: string;
    snippet: string;
    participants: string;
    labels: string;
    last_message_at: string;
    message_count: number;
    unread: number;
    addrs: string | null;
    body: string | null;
    attach: string | null;
    last_from: string | null;
    last_headers: string | null;
};

/** A few threads (a project's items, the sweep's last days): per-thread lookups on the thread index. */
const THREAD_SQL_FEW = `
    SELECT t.thread_id, t.subject, t.snippet, t.participants, t.labels, t.last_message_at, t.message_count, t.unread,
           (SELECT group_concat(m.from_addr || ' ' || m.to_addrs || ' ' || m.cc_addrs, ' ')
              FROM inbox_messages m WHERE m.tenant_id = t.tenant_id AND m.product = t.product AND m.thread_id = t.thread_id) AS addrs,
           (SELECT group_concat(m.attachments, ' ')
              FROM inbox_messages m WHERE m.tenant_id = t.tenant_id AND m.product = t.product AND m.thread_id = t.thread_id) AS attach,
           (SELECT substr(m.body_text, 1, ${TEXT_MAX}) || char(0) || m.from_addr || char(0) || m.headers
              FROM inbox_messages m WHERE m.tenant_id = t.tenant_id AND m.product = t.product AND m.thread_id = t.thread_id
              ORDER BY m.sent_at DESC LIMIT 1) AS latest
      FROM inbox_threads t
     WHERE t.tenant_id = ? AND t.product = ?`;

/**
 * Every thread: three plain queries joined here. One SQL statement joining the per-thread aggregate and the newest
 * message took 2.6–8.9 s on 6,700 threads / 7,200 messages (SQLite joins the two derived tables without an index);
 * the three alone take about 0.1 + 0.5 + 0.05 s.
 */
function allThreadRows(db: Database.Database, ns: Ns): RawThreadRow[] {
    const threads = db
        .prepare(
            `SELECT thread_id, subject, snippet, participants, labels, last_message_at, message_count, unread FROM inbox_threads
              WHERE tenant_id = ? AND product = ? ORDER BY last_message_at DESC LIMIT 10000`,
        )
        .all(ns.tenant, ns.product) as Omit<RawThreadRow, "addrs" | "attach" | "latest">[];
    const agg = new Map<string, { addrs: string; attach: string }>();
    for (const r of db
        .prepare(
            `SELECT thread_id, group_concat(from_addr || ' ' || to_addrs || ' ' || cc_addrs, ' ') AS addrs,
                    group_concat(attachments, ' ') AS attach
               FROM inbox_messages WHERE tenant_id = ? AND product = ? GROUP BY thread_id`,
        )
        .all(ns.tenant, ns.product) as { thread_id: string; addrs: string | null; attach: string | null }[]) {
        agg.set(r.thread_id, { addrs: r.addrs ?? "", attach: r.attach ?? "" });
    }
    const latest = new Map<string, string>();
    for (const r of db
        .prepare(
            `SELECT thread_id, substr(body_text, 1, ${TEXT_MAX}) || char(0) || from_addr || char(0) || headers AS latest
               FROM inbox_messages WHERE tenant_id = ? AND product = ? ORDER BY thread_id, sent_at DESC`,
        )
        .all(ns.tenant, ns.product) as { thread_id: string; latest: string }[]) {
        if (!latest.has(r.thread_id)) latest.set(r.thread_id, r.latest);
    }
    return threads.map((t) => ({
        ...t,
        addrs: agg.get(t.thread_id)?.addrs ?? null,
        attach: agg.get(t.thread_id)?.attach ?? null,
        latest: latest.get(t.thread_id) ?? null,
    }));
}

type RawThreadRow = Omit<ThreadRow, "body" | "last_from" | "last_headers"> & { latest: string | null };

/** The newest message's body, sender and headers travel as one NUL-joined column (one subquery instead of three). */
function splitLatest(r: RawThreadRow): ThreadRow {
    const [body = "", from = "", headers = ""] = (r.latest ?? "").split("\u0000");
    return { ...r, body, last_from: from, last_headers: headers };
}

function attachmentNames(raw: string | null): string[] {
    if (!raw) return [];
    const out: string[] = [];
    for (const m of raw.matchAll(/"(?:filename|name)"\s*:\s*"([^"]{1,200})"/g)) if (!out.includes(m[1])) out.push(m[1]);
    return out.slice(0, 20);
}

function jsonStrings(raw: string): string[] {
    try {
        const v = JSON.parse(raw || "[]") as unknown;
        return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
    } catch {
        return [];
    }
}

/** A "plain text" body that is really an HTML page (some mailers put their HTML in the text part). */
const HTML_DOCUMENT_START = /^\s*<(?:!doctype\s+html|html|head|body|table|div|meta|style)\b/i;

function threadItem(r: ThreadRow, own: Set<string>): CatalogItem {
    const attachments = attachmentNames(r.attach);
    const lastFrom = r.last_from ?? "";
    const fromOwner = addressesIn(lastFrom).some((a) => own.has(a));
    const lastBody = r.body ?? "";
    return {
        kind: "email_thread",
        id: r.thread_id,
        title: r.subject || "(no subject)",
        at: r.last_message_at,
        people: addressesIn(r.participants, r.addrs ?? ""),
        text: [r.snippet, r.body ?? "", attachments.join(" ")].join("\n").slice(0, TEXT_MAX),
        parent: null,
        brainDocIds: [emailThreadDocumentId(r.thread_id)],
        detail: {
            from: addressesIn(r.participants)[0] ?? "",
            snippet: r.snippet.slice(0, 200),
            messages: r.message_count,
            unread: r.unread > 0,
            ...(attachments.length ? { attachments: attachments.length } : {}),
        },
        bulk: !fromOwner && looksLikeBulkMail({ labels: jsonStrings(r.labels), lastFrom, lastHeaders: r.last_headers, lastBody: r.body ?? "" }),
        mine: fromOwner,
        latest: { from: addressesIn(lastFrom)[0] ?? "", text: HTML_DOCUMENT_START.test(lastBody) ? htmlToPlainText(lastBody) : lastBody },
    };
}

/* ── files and meetings ─────────────────────────────────────────────────────────────────────────────────────────── */

type FileRow = { file_id: string; name: string; kind: string; folder: string; size_bytes: number; created_at: string; meta: string };

function fileItem(r: FileRow, meta: Record<string, unknown>, threadOfMessage: (id: string) => string | null): CatalogItem {
    // The thread it arrived in: recorded on newer attachments (origin_thread), else found through its message.
    const originMessage = str(meta.origin_message);
    const thread = str(meta.origin_thread) || (originMessage ? threadOfMessage(originMessage) : null);
    return {
        kind: "file",
        id: r.file_id,
        title: r.name,
        at: r.created_at,
        people: addressesIn(str(meta.origin_from)),
        text: [r.name, str(meta.extracted_text).slice(0, TEXT_MAX)].join("\n").slice(0, TEXT_MAX),
        parent: thread ? { kind: "email_thread", id: thread, relation: "attachment_of" } : null,
        brainDocIds: [r.file_id],
        detail: {
            folder: r.folder,
            size: r.size_bytes,
            status: str(meta.status),
            ...(meta.page_count !== undefined ? { pages: Number(meta.page_count) || 0 } : {}),
        },
        bulk: false,
        mine: false,
    };
}

type EventRow = { event_id: string; title: string; starts_at: string; ends_at: string; location: string; meta: string };

type MeetingParts = { recording: FileRow[]; transcript: FileRow[]; minutes: FileRow[] };

const MEET_ID = /^gmeet-([a-z]{3,4}-[a-z]{3,4}-[a-z]{3,4})-\d{4}-\d{2}-\d{2}$/;

function meetingTitle(id: string, ev: EventRow | null, parts: MeetingParts): string {
    if (ev?.title) return ev.title;
    const gm = MEET_ID.exec(id);
    if (gm) return `Google Meet ${gm[1]}`;
    for (const t of parts.transcript) {
        const title = str(safeJson(t.meta).title).trim();
        if (title && !/^meet-[a-z-]+-\d{4}-\d{2}-\d{2}$/.test(title)) return title;
    }
    return parts.recording[0]?.name ?? id;
}

function meetingItem(id: string, ev: EventRow | null, parts: MeetingParts): CatalogItem {
    const evMeta = ev ? safeJson(ev.meta) : {};
    const transcriptText = parts.transcript
        .map((t) => {
            const segs = safeJson(t.meta).segments;
            return Array.isArray(segs) ? segs.map((s) => str((s as Record<string, unknown>).text)).join(" ") : "";
        })
        .join(" ");
    const minutesText = parts.minutes.map((m) => str(safeJson(m.meta).minutes_md)).join("\n");
    const times = [ev?.starts_at, ...parts.recording.map((r) => r.created_at), ...parts.transcript.map((r) => r.created_at)].filter(
        (x): x is string => typeof x === "string" && x.length > 0,
    );
    return {
        kind: "meeting",
        id,
        title: meetingTitle(id, ev, parts),
        at: ev?.starts_at || times.sort().at(-1) || "",
        people: addressesIn(evMeta.attendees),
        text: [str(evMeta.description), minutesText, transcriptText].join("\n").slice(0, TEXT_MAX),
        parent: null,
        brainDocIds: [...parts.transcript.map((t) => t.file_id), ...parts.minutes.map((m) => m.file_id)],
        detail: {
            scheduled: !!ev,
            recorded: parts.recording.length > 0,
            transcript: parts.transcript.length > 0,
            minutes: parts.minutes.length > 0,
            ...(ev?.location ? { location: ev.location } : {}),
        },
        bulk: false,
        mine: false,
    };
}

/* ── the catalog ────────────────────────────────────────────────────────────────────────────────────────────────── */

export type CatalogQuery = {
    /** Only items with activity at or after this time (the sweep's watermark). */
    since?: string | null;
    /** Only these items (the project page). */
    only?: { kind: ItemKind; id: string }[];
    /** Only these kinds. */
    kinds?: ItemKind[];
};

/** Read items. Bounded: the newest 10,000 threads, 5,000 files, 2,000 events, 2,000 chats. */
export function readCatalog(db: Database.Database, ns: Ns, q: CatalogQuery = {}): CatalogItem[] {
    const since = q.since ?? null;
    const want = q.only ? new Set(q.only.map((o) => `${o.kind}\u0000${o.id}`)) : null;
    const wants = (kind: ItemKind, id: string) => !want || want.has(`${kind}\u0000${id}`);
    const wantKind = (kind: ItemKind) => (!q.kinds || q.kinds.includes(kind)) && (!q.only || q.only.some((o) => o.kind === kind));
    const out: CatalogItem[] = [];

    if (wantKind("email_thread")) {
        const own = ownAddresses(db, ns);
        const ids = q.only?.filter((o) => o.kind === "email_thread").map((o) => o.id);
        const nsArgs = [ns.tenant, ns.product];
        const rows = ids
            ? ids.length === 0
                ? []
                : (db.prepare(`${THREAD_SQL_FEW} AND t.thread_id IN (${ids.map(() => "?").join(",")})`).all(...nsArgs, ...ids) as RawThreadRow[])
            : since
              ? (db.prepare(`${THREAD_SQL_FEW} AND t.last_message_at >= ? ORDER BY t.last_message_at DESC LIMIT 10000`).all(...nsArgs, since) as RawThreadRow[])
              : allThreadRows(db, ns);
        for (const r of rows) out.push(threadItem(splitLatest(r), own));
    }

    const needFiles = wantKind("file") || wantKind("meeting");
    if (needFiles) {
        const threadOf = db.prepare(`SELECT thread_id FROM inbox_messages WHERE tenant_id = ? AND product = ? AND message_id = ?`);
        const threadOfMessage = (id: string) => ((threadOf.get(ns.tenant, ns.product, id) as { thread_id: string } | undefined)?.thread_id ?? null);
        const files = db
            .prepare(`SELECT file_id, name, kind, folder, size_bytes, created_at, meta FROM files WHERE tenant_id = ? AND product = ? ORDER BY created_at DESC LIMIT 5000`)
            .all(ns.tenant, ns.product) as FileRow[];
        const parts = new Map<string, MeetingParts>();
        for (const f of files) {
            const meta = safeJson(f.meta);
            if (MEETING_PART_KINDS.has(f.kind)) {
                const mid = str(meta.meeting_id);
                if (!mid || meta.superseded === true) continue;
                const p = parts.get(mid) ?? { recording: [], transcript: [], minutes: [] };
                p[f.kind as keyof MeetingParts].push(f);
                parts.set(mid, p);
                continue;
            }
            if (!wantKind("file") || !wants("file", f.file_id)) continue;
            if (since && f.created_at < since) continue;
            out.push(fileItem(f, meta, threadOfMessage));
        }
        if (wantKind("meeting")) {
            const events = db
                .prepare(`SELECT event_id, title, starts_at, ends_at, location, meta FROM calendar_events WHERE tenant_id = ? AND product = ? ORDER BY starts_at DESC LIMIT 2000`)
                .all(ns.tenant, ns.product) as EventRow[];
            const byId = new Map(events.map((e) => [e.event_id, e]));
            const ids = new Set<string>([...byId.keys(), ...parts.keys()]);
            for (const id of ids) {
                if (!wants("meeting", id)) continue;
                const item = meetingItem(id, byId.get(id) ?? null, parts.get(id) ?? { recording: [], transcript: [], minutes: [] });
                const p = parts.get(id);
                const latest = [item.at, ...(p ? [...p.recording, ...p.transcript, ...p.minutes].map((r) => r.created_at) : [])].sort().at(-1) ?? "";
                if (since && latest < since) continue;
                out.push(item);
            }
        }
    }

    if (wantKind("chat")) {
        const rows = db
            .prepare(`SELECT chat_id, title, updated_at, last_turn_preview FROM chats WHERE tenant_id = ? AND product = ? ORDER BY updated_at DESC LIMIT 2000`)
            .all(ns.tenant, ns.product) as { chat_id: string; title: string; updated_at: string; last_turn_preview: string }[];
        for (const r of rows) {
            if (!wants("chat", r.chat_id)) continue;
            if (since && r.updated_at < since) continue;
            out.push({
                kind: "chat",
                id: r.chat_id,
                title: r.title || "(untitled chat)",
                at: r.updated_at,
                people: [],
                text: `${r.title}\n${r.last_turn_preview}`.slice(0, TEXT_MAX),
                parent: null,
                brainDocIds: [],
                detail: { preview: r.last_turn_preview.slice(0, 200) },
                bulk: false,
                mine: true,
            });
        }
    }
    return out;
}

/** Who the user wrote to in these threads: every To / Cc address of a message sent from one of their own addresses. */
export function addressesWrittenTo(db: Database.Database, ns: Ns, threadIds: string[], own: Set<string>): string[] {
    const out = new Set<string>();
    for (let i = 0; i < threadIds.length; i += 400) {
        const batch = threadIds.slice(i, i + 400);
        const rows = db
            .prepare(
                `SELECT from_addr, to_addrs, cc_addrs FROM inbox_messages WHERE tenant_id = ? AND product = ? AND thread_id IN (${batch.map(() => "?").join(",")})`,
            )
            .all(ns.tenant, ns.product, ...batch) as { from_addr: string | null; to_addrs: string | null; cc_addrs: string | null }[];
        for (const r of rows) {
            const from = addressesIn(r.from_addr)[0];
            if (!from || !own.has(from)) continue;
            for (const a of addressesIn(r.to_addrs, r.cc_addrs)) if (!own.has(a)) out.add(a);
        }
    }
    return [...out];
}

/** The user's own mailbox addresses in this namespace: never evidence of anything, and never a mailing. */
export function ownAddresses(db: Database.Database, ns: Ns): Set<string> {
    const out = new Set<string>();
    const q = (sql: string) => {
        try {
            for (const r of db.prepare(sql).all(ns.tenant, ns.product) as { a: string }[]) if (r.a) out.add(r.a.toLowerCase());
        } catch {
            /* a table this database does not have */
        }
    };
    q(`SELECT email AS a FROM google_accounts WHERE tenant_id = ? AND product = ?`);
    q(`SELECT address AS a FROM imap_accounts WHERE tenant_id = ? AND product = ?`);
    q(`SELECT address AS a FROM email_accounts WHERE tenant_id = ? AND product = ?`);
    return out;
}

/**
 * How many thread subjects and file names contain `term` (SQLite LIKE: case-insensitive for Latin letters). A word in
 * dozens of subjects ("internship" in every job alert) is generic, weaker evidence than a project code.
 */
export function termFrequency(db: Database.Database, ns: Ns, term: string): number {
    const like = `%${term.replace(/[!%_]/g, (c) => `!${c}`)}%`;
    const t = db
        .prepare(`SELECT COUNT(*) AS n FROM inbox_threads WHERE tenant_id = ? AND product = ? AND subject LIKE ? ESCAPE '!'`)
        .get(ns.tenant, ns.product, like) as { n: number };
    const f = db
        .prepare(`SELECT COUNT(*) AS n FROM files WHERE tenant_id = ? AND product = ? AND name LIKE ? ESCAPE '!'`)
        .get(ns.tenant, ns.product, like) as { n: number };
    return t.n + f.n;
}

/** Files shared in each meeting (meeting_shared_files): file_id → meeting ids. */
export function meetingSharedFiles(db: Database.Database, ns: Ns): Map<string, string[]> {
    const rows = db
        .prepare(`SELECT meeting_id, file_id FROM meeting_shared_files WHERE tenant_id = ? AND product = ?`)
        .all(ns.tenant, ns.product) as { meeting_id: string; file_id: string }[];
    const out = new Map<string, string[]>();
    for (const r of rows) out.set(r.file_id, [...(out.get(r.file_id) ?? []), r.meeting_id]);
    return out;
}
