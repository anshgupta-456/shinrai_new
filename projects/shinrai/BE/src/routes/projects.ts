/**
 * routes/projects.ts — Projects: one folder per project across mail, files, meetings and chats (docs/PROJECTS-PLAN.md).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 *   GET    /agent/projects                          the namespace's projects, with counts
 *   POST   /agent/projects                          create (then Find everything runs in the background)
 *   GET    /agent/projects/ideas                    project ideas from recurring topics
 *   GET    /agent/projects/of?kind=&id=             which projects an item is in
 *   GET    /agent/projects/:id                      the project, its items (resolved) and suggestions
 *   PATCH  /agent/projects/:id                      edit, archive, auto-sort
 *   DELETE /agent/projects/:id                      the folder only — no mail, file, meeting or chat is deleted
 *   POST   /agent/projects/:id/items                {kind, id} add by hand (its attachments follow)
 *   POST   /agent/projects/:id/items/:kind/:item/accept
 *   DELETE /agent/projects/:id/items/:kind/:item    remove / dismiss (sticky)
 *   POST   /agent/projects/:id/discover             Find everything
 *   POST   /agent/projects/:id/summary              write the status note
 *
 * SECURITY: requireAuth + the product header; Corporate only (Education and Factory get 403 — separation is a sacred
 * invariant, and Factory has its own Cases). Every read and write is namespaced by the verified tenant and product;
 * nothing comes from the body that could widen reach. NO EXECUTION: filing only — nothing is sent, scheduled or approved.
 */
import { Router, type Request, type Response } from "express";
import { principalOf, productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { brainAvailable } from "../lib/gbrainClient.ts";
import { buildInsights } from "../lib/google/inboxHealth.ts";
import type { Product } from "../lib/product.ts";
import { ownAddresses, readCatalog, type CatalogItem } from "../lib/projects/catalog.ts";
import { gbrainPort } from "../lib/projects/brainMatch.ts";
import { writeProjectSummary } from "../lib/projects/context.ts";
import { mentions } from "../lib/projects/match.ts";
import { fastModelPort } from "../lib/projects/modelCheck.ts";
import { discoverProject, followChildren, sweepNamespace, type SortPorts, type SortReport } from "../lib/projects/sorter.ts";
import {
    ProjectInputError,
    addItemManually,
    cleanItemId,
    coreProjectsDb,
    createProject,
    deleteProject,
    getProject,
    isItemKind,
    itemCounts,
    listEvents,
    listItems,
    listProjects,
    namespacesWithAutoSort,
    projectsOfItem,
    removeItem,
    setProjectSummary,
    updateProject,
    type ItemKind,
    type Ns,
} from "../lib/projects/store.ts";

/** Projects whose Find everything is running now (in this process). */
const discovering = new Set<string>();

function brainPortFor(ns: Ns): SortPorts {
    const product = ns.product as Product;
    return {
        brain: brainAvailable(product) ? gbrainPort(ns.tenant, product) : null,
        model: process.env.SHINRAI_PROJECTS_MODEL_CHECK === "0" ? null : fastModelPort(),
    };
}

/** The namespace of a Corporate request, or null after answering (wrong product → 403). */
function corporateNs(req: Request, res: Response): Ns | null {
    const product = productOf(req, res);
    if (product === null) return null;
    res.setHeader("Cache-Control", "no-store");
    if (product !== "corporate") {
        res.status(403).json({ error: "corporate_only", message: "Projects are a Corporate feature" });
        return null;
    }
    return { tenant: tenantOf(res), product };
}

function inputError(res: Response, err: unknown): boolean {
    if (err instanceof ProjectInputError) {
        res.status(400).json({ error: err.code, message: err.message });
        return true;
    }
    return false;
}

function itemView(c: CatalogItem | undefined, row: { item_kind: ItemKind; item_id: string; state: string; source: string; score: number; reasons: string[]; added_at: string }) {
    return {
        kind: row.item_kind,
        id: row.item_id,
        state: row.state,
        source: row.source,
        score: row.score,
        reasons: row.reasons,
        added_at: row.added_at,
        // An item that no longer exists (a deleted file, a forgotten thread) is still listed, so it can be removed.
        exists: !!c,
        title: c?.title ?? row.item_id,
        at: c?.at ?? row.added_at,
        people: c?.people.slice(0, 8) ?? [],
        detail: c?.detail ?? {},
        parent: c?.parent ?? null,
    };
}

function runDiscover(ns: Ns, projectId: string): Promise<SortReport | null> {
    const key = `${ns.tenant}\u0000${projectId}`;
    discovering.add(key);
    // Start after the current request has answered: reading the whole mailbox is synchronous (SQLite), and run inline it
    // held "Create" for ~8 s on 6,700 threads (measured 2026-11-23). The sort itself gives way between its steps.
    return new Promise<void>((resolve) => setImmediate(resolve))
        .then(() => discoverProject(coreProjectsDb(), ns, projectId, brainPortFor(ns)))
        .catch((err) => {
            // eslint-disable-next-line no-console
            console.warn("[projects] find everything failed:", err instanceof Error ? err.message : err);
            return null;
        })
        .finally(() => discovering.delete(key));
}

export function projectsRouter(): Router {
    const router = Router();

    router.get("/projects", requireAuth, (req, res) => {
        const ns = corporateNs(req, res);
        if (!ns) return;
        const db = coreProjectsDb();
        const projects = listProjects(db, ns, { includeArchived: req.query.archived === "1" }).map((p) => ({
            ...p,
            counts: itemCounts(db, ns, p.project_id),
            sorting: discovering.has(`${ns.tenant}\u0000${p.project_id}`),
        }));
        res.json({ projects });
    });

    router.post("/projects", requireAuth, (req, res) => {
        const ns = corporateNs(req, res);
        if (!ns) return;
        const db = coreProjectsDb();
        try {
            const body = (req.body ?? {}) as Record<string, unknown>;
            const project = createProject(db, ns, body, principalOf(res));
            // Bring in the project's items now, in the background: the page shows "sorting…" until it is done.
            void runDiscover(ns, project.project_id);
            res.status(201).json({ project, sorting: true });
        } catch (err) {
            if (!inputError(res, err)) throw err;
        }
    });

    router.get("/projects/ideas", requireAuth, (req, res) => {
        const ns = corporateNs(req, res);
        if (!ns) return;
        const db = coreProjectsDb();
        const existing = listProjects(db, ns, { includeArchived: true });
        const taken = (anchor: string) => existing.some((p) => [p.name, ...p.keywords].some((t) => mentions(anchor, t) || mentions(t, anchor)));
        // The user's own name is in the subject of everything they send ("… | Ansh Gupta"): never a project idea.
        const ownNames = [...ownAddresses(db, ns)].map((a) => (a.split("@")[0] ?? "").toLowerCase());
        const isOwnName = (anchor: string) => anchor.length >= 3 && ownNames.some((local) => local.includes(anchor.toLowerCase()));
        let topics: { anchor: string; thread_ids: string[] }[] = [];
        try {
            topics = buildInsights(ns.tenant, ns.product as Product, { limit: 300, max: 20 }).insights.filter((i) => i.kind === "topic");
        } catch {
            topics = [];
        }
        const others = readCatalog(db, ns, { kinds: ["file", "meeting"] });
        const ideas = topics
            .filter((t) => t.thread_ids.length >= 2 && !taken(t.anchor) && !isOwnName(t.anchor))
            .map((t) => ({
                name: t.anchor.replace(/^\p{L}/u, (c) => c.toUpperCase()),
                keywords: [t.anchor],
                threads: t.thread_ids.length,
                files: others.filter((o) => o.kind === "file" && mentions(o.title, t.anchor)).length,
                meetings: others.filter((o) => o.kind === "meeting" && mentions(o.title, t.anchor)).length,
            }))
            .sort((a, b) => b.threads + b.files + b.meetings - (a.threads + a.files + a.meetings))
            .slice(0, 8);
        res.json({ ideas });
    });

    router.get("/projects/of", requireAuth, (req, res) => {
        const ns = corporateNs(req, res);
        if (!ns) return;
        const kind = req.query.kind;
        if (!isItemKind(kind)) {
            res.status(400).json({ error: "bad_kind", message: "kind is email_thread, file, meeting or chat" });
            return;
        }
        try {
            res.json({ projects: projectsOfItem(coreProjectsDb(), ns, kind, cleanItemId(req.query.id)) });
        } catch (err) {
            if (!inputError(res, err)) throw err;
        }
    });

    router.get("/projects/:id", requireAuth, (req, res) => {
        const ns = corporateNs(req, res);
        if (!ns) return;
        const db = coreProjectsDb();
        const project = getProject(db, ns, req.params.id);
        if (!project) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const rows = listItems(db, ns, project.project_id, ["in", "suggested"]);
        const catalog = new Map(
            (rows.length ? readCatalog(db, ns, { only: rows.map((r) => ({ kind: r.item_kind, id: r.item_id })) }) : []).map((c) => [`${c.kind}:${c.id}`, c]),
        );
        const views = rows.map((r) => itemView(catalog.get(`${r.item_kind}:${r.item_id}`), r)).sort((a, b) => b.at.localeCompare(a.at));
        res.json({
            project,
            counts: itemCounts(db, ns, project.project_id),
            sorting: discovering.has(`${ns.tenant}\u0000${project.project_id}`),
            items: views.filter((v) => v.state === "in"),
            suggested: views.filter((v) => v.state === "suggested").sort((a, b) => b.score - a.score),
            events: listEvents(db, ns, project.project_id, 30),
        });
    });

    router.patch("/projects/:id", requireAuth, (req, res) => {
        const ns = corporateNs(req, res);
        if (!ns) return;
        try {
            const db = coreProjectsDb();
            const before = getProject(db, ns, req.params.id);
            const project = updateProject(db, ns, req.params.id, (req.body ?? {}) as Record<string, unknown>, principalOf(res));
            if (!project) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            // New words or people can find new items: look again, in the background.
            const widened =
                before &&
                project.status === "active" &&
                (JSON.stringify(before.keywords) !== JSON.stringify(project.keywords) ||
                    JSON.stringify(before.people) !== JSON.stringify(project.people) ||
                    before.name !== project.name ||
                    before.description !== project.description ||
                    (!before.auto_sort && project.auto_sort));
            if (widened) void runDiscover(ns, project.project_id);
            res.json({ project, sorting: !!widened });
        } catch (err) {
            if (!inputError(res, err)) throw err;
        }
    });

    router.delete("/projects/:id", requireAuth, (req, res) => {
        const ns = corporateNs(req, res);
        if (!ns) return;
        if (!deleteProject(coreProjectsDb(), ns, req.params.id, principalOf(res))) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ deleted: true });
    });

    router.post("/projects/:id/items", requireAuth, (req, res) => {
        const ns = corporateNs(req, res);
        if (!ns) return;
        const db = coreProjectsDb();
        if (!getProject(db, ns, req.params.id)) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const body = (req.body ?? {}) as Record<string, unknown>;
        if (!isItemKind(body.kind)) {
            res.status(400).json({ error: "bad_kind", message: "kind is email_thread, file, meeting or chat" });
            return;
        }
        try {
            const id = cleanItemId(body.id);
            // Only an item this namespace holds can be filed: the body never widens reach.
            if (readCatalog(db, ns, { only: [{ kind: body.kind, id }] }).length === 0) {
                res.status(404).json({ error: "item_not_found" });
                return;
            }
            const item = addItemManually(db, ns, req.params.id, body.kind, id, principalOf(res));
            const followed = followChildren(db, ns, req.params.id);
            res.status(201).json({ item, followed: followed.length });
        } catch (err) {
            if (!inputError(res, err)) throw err;
        }
    });

    router.post("/projects/:id/items/:kind/:item/accept", requireAuth, (req, res) => {
        const ns = corporateNs(req, res);
        if (!ns) return;
        const db = coreProjectsDb();
        const { kind } = req.params;
        if (!isItemKind(kind) || !getProject(db, ns, req.params.id)) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        try {
            const id = cleanItemId(req.params.item);
            const cur = listItems(db, ns, req.params.id, ["suggested", "in"]).find((i) => i.item_kind === kind && i.item_id === id);
            if (!cur) {
                res.status(404).json({ error: "not_suggested" });
                return;
            }
            const item = addItemManually(db, ns, req.params.id, kind, id, principalOf(res));
            const followed = followChildren(db, ns, req.params.id);
            res.json({ item, followed: followed.length });
        } catch (err) {
            if (!inputError(res, err)) throw err;
        }
    });

    router.delete("/projects/:id/items/:kind/:item", requireAuth, (req, res) => {
        const ns = corporateNs(req, res);
        if (!ns) return;
        const db = coreProjectsDb();
        const { kind } = req.params;
        if (!isItemKind(kind) || !getProject(db, ns, req.params.id)) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        try {
            removeItem(db, ns, req.params.id, kind, cleanItemId(req.params.item), principalOf(res));
            res.json({ removed: true });
        } catch (err) {
            if (!inputError(res, err)) throw err;
        }
    });

    router.post("/projects/:id/discover", requireAuth, async (req, res) => {
        const ns = corporateNs(req, res);
        if (!ns) return;
        if (!getProject(coreProjectsDb(), ns, req.params.id)) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        if (discovering.has(`${ns.tenant}\u0000${req.params.id}`)) {
            res.status(409).json({ error: "already_sorting", message: "Find everything is already running for this project" });
            return;
        }
        const report = await runDiscover(ns, req.params.id);
        if (!report) {
            res.status(500).json({ error: "discover_failed" });
            return;
        }
        res.json({
            looked_at: report.looked_at,
            added: report.outcomes.filter((o) => o.change === "added" || o.change === "promoted").length,
            suggested: report.outcomes.filter((o) => o.change === "suggested").length,
            brain_used: report.brain_used,
            model_checks: report.model_checks,
        });
    });

    router.post("/projects/:id/summary", requireAuth, async (req, res) => {
        const ns = corporateNs(req, res);
        if (!ns) return;
        const db = coreProjectsDb();
        const locale = (req.body as Record<string, unknown> | undefined)?.locale === "ja" ? "ja" : "en";
        const out = await writeProjectSummary(db, ns, req.params.id, locale);
        if (!out.ok) {
            const status = out.error === "not_found" ? 404 : out.error === "empty_project" ? 409 : 503;
            res.status(status).json({ error: out.error });
            return;
        }
        setProjectSummary(db, ns, req.params.id, out.summary_md);
        res.json({ summary_md: out.summary_md, used: out.used, total: out.total });
    });

    return router;
}

/* ── the periodic sweep ─────────────────────────────────────────────────────────────────────────────────────────── */

let sweepTimer: NodeJS.Timeout | null = null;
let sweeping = false;

/** One sweep over every Corporate namespace with an auto-sort project. Never throws. */
export async function sweepProjectsOnce(): Promise<number> {
    if (sweeping) return 0;
    sweeping = true;
    let changes = 0;
    try {
        const db = coreProjectsDb();
        for (const ns of namespacesWithAutoSort(db).filter((n) => n.product === "corporate")) {
            try {
                const r = await sweepNamespace(db, ns, brainPortFor(ns));
                changes += r.outcomes.length;
                if (r.outcomes.length) {
                    // eslint-disable-next-line no-console
                    console.log(`[projects] sorted ${r.outcomes.length} item(s) for ${ns.tenant} (looked at ${r.looked_at}; brain ${r.brain_used ? "on" : "off"}; ${r.model_checks} model check(s))`);
                }
            } catch (err) {
                // eslint-disable-next-line no-console
                console.warn(`[projects] sweep failed for ${ns.tenant}:`, err instanceof Error ? err.message : err);
            }
        }
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[projects] sweep failed:", err instanceof Error ? err.message : err);
    } finally {
        sweeping = false;
    }
    return changes;
}

/** Every 3 minutes (the mail sync's own interval); the timer never keeps the process alive. SHINRAI_PROJECTS_SWEEP=0 stops it. */
export function startProjectSweep(): void {
    if (sweepTimer || process.env.SHINRAI_PROJECTS_SWEEP === "0") return;
    sweepTimer = setInterval(() => void sweepProjectsOnce(), 180_000);
    sweepTimer.unref();
}
