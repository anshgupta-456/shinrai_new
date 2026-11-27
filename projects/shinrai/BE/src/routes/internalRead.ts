/**
 * routes/internalRead.ts — the runtime→BE READ channel (P9·4 task 3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The agent read tools (email_list/email_search/email_read/calendar_list)
 * call THESE endpoints — loopback-only by deployment, authenticated by a
 * shared service key the runtime homes carry (the same trust class as
 * MOAT_SECRET: the runtime is bound infrastructure, not a user).
 *
 * FAIL-CLOSED LAW:
 * - SHINRAI_RUNTIME_SERVICE_KEY unset/short → every route 503s.
 * - Wrong key → 401 (timing-safe compare, no oracle).
 * - tenant/product arrive in headers FROM THE RUNTIME's run binding (the
 *   contextvar the mint tools already use) — the ns handle is opened on
 *   exactly that pair, so the SQL wall applies as everywhere else.
 * - Responses are TRUNCATED at the edge (bodies ≤ 4000 chars) — the tool
 *   layer re-fences them as UNTRUSTED before the model sees a byte.
 */
import { timingSafeEqual } from "node:crypto";
import { Router, type NextFunction, type Request, type Response } from "express";
import { getDb } from "../db/shinraiDb.ts";
import { mailProvenanceLabel } from "../lib/brainClient.ts";
import { documentText, search } from "../lib/gbrainClient.ts";
import { openMirrorStore } from "../lib/localFirst/index.ts";
import type { Product } from "../lib/product.ts";
import { projectReadSet, resolveReadScope, type ProjectReadSet } from "../lib/projects/readScope.ts";
import { coreProjectsDb } from "../lib/projects/store.ts";
import { searchAlternatives } from "../lib/searchQuery.ts";

const BODY_CAP = 4000;

function serviceKey(): string | null {
    const k = process.env.SHINRAI_RUNTIME_SERVICE_KEY;
    if (!k || k.length < 32) return null;
    return k;
}

function keysEqual(a: string, b: string): boolean {
    const ba = Buffer.from(a, "utf8");
    const bb = Buffer.from(b, "utf8");
    if (ba.length !== bb.length) return false;
    return timingSafeEqual(ba, bb);
}

const SAFE_TENANT_ID = /^[a-z0-9._:-]{1,128}$/i;

function requireServiceNs(req: Request, res: Response, next: NextFunction): void {
    res.setHeader("Cache-Control", "no-store");
    // The public ingress forwards every path here — anything that came through
    // the tunnel carries cloudflared's headers. The runtime calls loopback
    // directly and never has them. Cut the public path BEFORE the key check.
    if (req.header("cf-ray") || req.header("cf-connecting-ip")) {
        res.status(404).json({ error: "not_found" });
        return;
    }
    const key = serviceKey();
    if (key === null) {
        res.status(503).json({ error: "runtime_read_channel_unconfigured" });
        return;
    }
    const presented = req.header("x-shinrai-service-key") ?? "";
    if (!keysEqual(presented, key)) {
        res.status(401).json({ error: "unauthorized" });
        return;
    }
    const tenant = req.header("x-shinrai-tenant") ?? "";
    const product = req.header("x-shinrai-product") ?? "";
    // The tenant names a folder and a database: only the characters real tenant ids use (the same rule as the blob store).
    if (!SAFE_TENANT_ID.test(tenant) || tenant.includes("..") || (product !== "corporate" && product !== "education" && product !== "factory")) {
        res.status(422).json({ error: "tenant/product headers required" });
        return;
    }
    res.locals.ns = { tenant, product: product as Product };
    next();
}

function handleOf(res: Response) {
    const { tenant, product } = res.locals.ns as { tenant: string; product: Product };
    return openMirrorStore(tenant, product);
}

/**
 * A project page's turn: the runtime sends Core's read scope back with every read (lib/projects/readScope.ts), and every
 * route below answers from that project's items only. A scope Core did not issue, that expired, or that belongs to
 * another namespace is REFUSED (403) — never read as "no scope", which would widen the read to the whole mailbox.
 * No header: an ordinary turn, unchanged.
 */
function applyReadScope(req: Request, res: Response, next: NextFunction): void {
    const raw = req.header("x-shinrai-read-scope");
    if (raw === undefined || raw === "") {
        next();
        return;
    }
    const ns = res.locals.ns as { tenant: string; product: Product };
    const found = resolveReadScope(raw, ns);
    if (!found.ok) {
        res.status(403).json({ error: "read_scope_refused", reason: found.reason });
        return;
    }
    try {
        res.locals.scope = projectReadSet(coreProjectsDb(), ns, found.projectId);
    } catch {
        res.status(503).json({ error: "read_scope_unavailable" });
        return;
    }
    next();
}

function scopeOf(res: Response): ProjectReadSet | null {
    return (res.locals.scope as ProjectReadSet | undefined) ?? null;
}

function cap(s: string): string {
    return s.length > BODY_CAP ? `${s.slice(0, BODY_CAP)}…[truncated]` : s;
}

export function internalReadRouter(): Router {
    const router = Router();
    router.use(requireServiceNs);
    router.use(applyReadScope);

    router.get("/inbox/threads", (req, res) => {
        const limit = Math.min(Math.max(Number(req.query.limit) || 20, 1), 50);
        const scope = scopeOf(res);
        if (scope) {
            const h = handleOf(res);
            const rows = [...scope.threads]
                .map((id) => h.getInboxThread(id))
                .filter((t): t is NonNullable<typeof t> => t !== null)
                .sort((a, b) => b.last_message_at.localeCompare(a.last_message_at))
                .slice(0, limit);
            res.json({ threads: rows });
            return;
        }
        const rows = handleOf(res).listInboxThreads(limit);
        res.json({ threads: rows });
    });

    router.get("/inbox/threads/:id/messages", (req, res) => {
        const h = handleOf(res);
        const scope = scopeOf(res);
        const thread = scope && !scope.threads.has(req.params.id) ? null : h.getInboxThread(req.params.id);
        if (thread === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const messages = h.listThreadMessages(req.params.id).map((m) => ({
            ...m,
            body_text: cap(m.body_text),
        }));
        res.json({ thread, messages });
    });

    router.get("/inbox/search", (req, res) => {
        const q = String(req.query.q ?? "").trim();
        if (q.length === 0) {
            res.status(422).json({ error: "q required" });
            return;
        }
        const limit = Math.min(Math.max(Number(req.query.limit) || 10, 1), 25);
        const scope = scopeOf(res);
        const h = handleOf(res);
        // Each alternative ("a | b", "a OR b") is searched on its own, as written; the matches merge newest first.
        // Scoped: search wider, then keep the project's threads (the store's own limit would otherwise be spent on
        // matches outside the project).
        const seen = new Set<string>();
        const found: ReturnType<typeof h.searchInboxMessages> = [];
        for (const alt of searchAlternatives(q)) {
            for (const m of h.searchInboxMessages(alt, scope ? 250 : limit)) {
                if (seen.has(m.message_id) || (scope && !scope.threads.has(m.thread_id))) continue;
                seen.add(m.message_id);
                found.push(m);
            }
        }
        const messages = found
            .sort((a, b) => b.sent_at.localeCompare(a.sent_at))
            .slice(0, limit)
            .map((m) => ({ ...m, body_text: cap(m.body_text) }));
        res.json({ messages });
    });

    router.get("/calendar/events", (req, res) => {
        const from = String(req.query.from ?? "");
        const to = String(req.query.to ?? "");
        if (!from || !to) {
            res.status(422).json({ error: "from/to required (ISO-8601)" });
            return;
        }
        const scope = scopeOf(res);
        const events = handleOf(res).listCalendarEvents(from, to);
        if (scope && req.query.busy === "1") {
            // Free-slot finding (calendar_propose) in a project chat: a slot is only free if NO meeting holds it, so it
            // gets every event — as busy times only, nothing about the meetings outside the project.
            res.json({ events: events.map((e) => ({ starts_at: e.starts_at, ends_at: e.ends_at })) });
            return;
        }
        res.json({ events: scope ? events.filter((e) => scope.meetings.has(e.event_id)) : events });
    });

    // ── Documents (E0.1) ──────────────────────────────────────────────────
    // Until this slice the channel carried inbox + calendar only, so a persona
    // could mint a grade but never READ the answer sheet: `shinrai_brain`
    // shipped `tools: []` ("pending P4-7", docs/architecture/agents.md) and
    // Education inherited no read surface at all. These three routes are that
    // surface, on the same fail-closed contract as everything above.
    //
    // Separation note: `getFile` is opened on the run-bound (tenant, product),
    // so a foreign file_id is simply absent → 404-as-separation (ADR-0005),
    // and the id never reaches GBrain.

    router.get("/files", (req, res) => {
        const limit = Math.min(Math.max(Number(req.query.limit) || 20, 1), 50);
        const q = String(req.query.q ?? "").trim();
        const kind = String(req.query.kind ?? "").trim();
        const h = handleOf(res);
        // Filter by kind BEFORE limiting. searchFiles applies its limit in SQL,
        // so limiting first and filtering after would return an empty page
        // whenever the newest `limit` matches happen to be a different kind —
        // "no submissions" when there are plenty. Over-fetch, then narrow.
        const scope = scopeOf(res);
        const rows = (q.length > 0 ? h.searchFiles(q, kind.length > 0 || scope ? 200 : limit) : h.listFiles()).filter(
            (f) => !scope || scope.files.has(f.file_id),
        );
        const files = (kind.length > 0 ? rows.filter((f) => f.kind === kind) : rows)
            .slice(0, limit)
            .map((f) => ({
                file_id: f.file_id,
                name: f.name,
                kind: f.kind,
                folder: f.folder,
                size_bytes: f.size_bytes,
                created_at: f.created_at,
            }));
        res.json({ files, count: files.length });
    });

    router.get("/files/:id/text", async (req, res) => {
        const h = handleOf(res);
        const scope = scopeOf(res);
        const row = scope && !scope.files.has(req.params.id) ? null : h.getFile(req.params.id);
        if (row === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const { tenant, product } = res.locals.ns as { tenant: string; product: Product };
        let full: string;
        try {
            // FAIL-SOFT by contract: documentText warns and returns "" when
            // GBrain is down, so an unreadable document reads as empty rather
            // than throwing — the tool layer turns that into an honest refusal.
            full = await documentText(tenant, product, req.params.id);
        } catch {
            res.status(502).json({ error: "document_text_unavailable" });
            return;
        }
        // Paged so a whole answer sheet is readable WITHOUT breaking the
        // channel's ≤ BODY_CAP edge law — the tool walks `next_offset`.
        const offset = Math.min(Math.max(Number(req.query.offset) || 0, 0), full.length);
        let sliceEnd = Math.min(offset + BODY_CAP, full.length);
        // Never cut a surrogate pair in half: an emoji or a rare CJK ideograph
        // straddling the boundary would emit a lone surrogate that JSON-encodes
        // to U+FFFD, corrupting a character the agent may be asked to grade.
        // Back off one unit so the pair starts the NEXT page instead.
        if (sliceEnd < full.length) {
            const code = full.charCodeAt(sliceEnd - 1);
            if (code >= 0xd800 && code <= 0xdbff) sliceEnd -= 1;
        }
        const slice = full.slice(offset, sliceEnd);
        const end = offset + slice.length;
        res.json({
            file_id: row.file_id,
            name: row.name,
            kind: row.kind,
            text: slice,
            offset,
            next_offset: end < full.length ? end : null,
            total_chars: full.length,
        });
    });

    router.get("/brain/search", async (req, res) => {
        const q = String(req.query.q ?? "").trim();
        if (q.length === 0) {
            res.status(422).json({ error: "q required" });
            return;
        }
        const topK = Math.min(Math.max(Number(req.query.top_k) || 8, 1), 25);
        const documentId = String(req.query.document_id ?? "").trim();
        const { tenant, product } = res.locals.ns as { tenant: string; product: Product };
        const scope = scopeOf(res);
        if (scope && documentId.length > 0 && !scope.docIds.includes(documentId)) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        if (!scope && documentId.length > 0 && handleOf(res).getFile(documentId) === null) {
            // Same 404-as-separation rule as /files/:id/text — a scope id the
            // namespace does not own is never forwarded to GBrain.
            res.status(404).json({ error: "not_found" });
            return;
        }
        if (scope && scope.docIds.length === 0) {
            res.json({ results: [] }); // a project with nothing in the Brain: nothing to find
            return;
        }
        let results;
        try {
            results = await search(tenant, product, q, {
                topK,
                warnTag: "internal-read",
                ...(documentId.length > 0 ? { documentId } : scope ? { documentIds: scope.docIds } : {}),
            });
        } catch {
            res.status(502).json({ error: "brain_search_unavailable" });
            return;
        }
        res.json({
            results: results.map((r) => ({
                chunk_id: r.chunk_id,
                document_id: r.document_id,
                title: r.title,
                // Synced mail and its attachments are what their senders wrote, and an attachment's title can be the one
                // its own text declares: "email from …" / "email attachment … from …", "" for the company's own documents.
                provenance_label: mailProvenanceLabel(tenant, product, r),
                page_start: r.page_start,
                page_end: r.page_end,
                section_path: r.section_path ?? null,
                content: cap(r.content),
            })),
        });
    });

    return router;
}
