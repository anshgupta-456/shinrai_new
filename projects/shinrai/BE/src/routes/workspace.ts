/**
 * workspace.ts — WR-1 Workspace Lifecycle + WR-2 Projects/Graph REST + SSE.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Mounted only when SHINRAI_WORKSPACE_RUNTIME=1. Flag off → routes absent.
 */
import { Router, type Request, type Response } from "express";
import { productOf, principalOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import {
    getWorkspaceLifecycle,
    getWorkspaceRegistry,
    getWorkspaceEventBus,
    getWorkspaceGraphStore,
    getProjectLifecycle,
    getProjectRegistry,
    getAgentLifecycle,
    getAgentRegistry,
    getWorkspaceScheduler,
    getTaskRegistry,
    getTaskDependencyStore,
    getSchedulerRegistry,
    getRecipeRuntime,
    getRecipeRunStore,
    listRecipes,
    resolveRecipe,
    recipePublicJson,
    recipeRunPublicJson,
    getToolRuntime,
    getToolInvocationStore,
    listToolsForProduct,
    resolveToolCapability,
    toolPublicJson,
    toolInvocationPublicJson,
    toolAuditPublicJson,
    getExecutionPipeline,
    getPipelineStore,
    pipelinePublicJson,
    pipelineAuditPublicJson,
    getCoordinatorRuntime,
    getCoordinatorStore,
    coordinatorPublicJson,
    sessionPublicJson,
    memberPublicJson,
    assignmentPublicJson,
    coordinationAuditPublicJson,
    projectPublicJson,
    agentPublicJson,
    taskPublicJson,
    resolveProjectTree,
    assertArtifactKind,
    assertRelationshipType,
    isWorkspaceRuntimeEnabled,
    workspacePublicJson,
    WorkspaceError,
} from "../lib/workspace/index.ts";

function sendErr(res: Response, err: unknown): void {
    if (err instanceof WorkspaceError) {
        res.status(err.httpStatus).json({ error: err.code, message: err.message });
        return;
    }
    // eslint-disable-next-line no-console
    console.error("[workspace] unhandled:", err);
    res.status(500).json({ error: "internal_error" });
}

function artifactPublic(a: {
    artifact_ref_id: string;
    project_id: string;
    workspace_id: string;
    kind: string;
    external_id: string;
    label: string;
    metadata_json: string;
    created_at: string;
    detached_at: string | null;
}): Record<string, unknown> {
    let metadata: Record<string, unknown> = {};
    try {
        const m = JSON.parse(a.metadata_json);
        if (m && typeof m === "object" && !Array.isArray(m)) metadata = m;
    } catch {
        metadata = {};
    }
    return {
        artifact_ref_id: a.artifact_ref_id,
        project_id: a.project_id,
        workspace_id: a.workspace_id,
        kind: a.kind,
        external_id: a.external_id,
        label: a.label,
        metadata,
        created_at: a.created_at,
        detached_at: a.detached_at,
    };
}

function relPublic(r: {
    relationship_id: string;
    project_id: string;
    workspace_id: string;
    rel_type: string;
    from_kind: string;
    from_id: string;
    to_kind: string;
    to_id: string;
    created_at: string;
    removed_at: string | null;
}): Record<string, unknown> {
    return {
        relationship_id: r.relationship_id,
        project_id: r.project_id,
        workspace_id: r.workspace_id,
        rel_type: r.rel_type,
        from_kind: r.from_kind,
        from_id: r.from_id,
        to_kind: r.to_kind,
        to_id: r.to_id,
        created_at: r.created_at,
        removed_at: r.removed_at,
    };
}

export function workspaceRouter(): Router {
    const router = Router();

    router.use((_req, res, next) => {
        if (!isWorkspaceRuntimeEnabled()) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        if (process.env.SHINRAI_WORKSPACE_RUNTIME_DEGRADED === "1") {
            res.status(503).json({
                error: "workspace_unavailable",
                message: "workspace runtime degraded",
            });
            return;
        }
        next();
    });

    // ── WR-1 workspace lifecycle ───────────────────────────────────────────

    router.post("/workspace", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const title = typeof req.body?.title === "string" ? req.body.title : undefined;
            const labels = Array.isArray(req.body?.labels)
                ? req.body.labels.filter((x: unknown) => typeof x === "string")
                : undefined;
            const row = await getWorkspaceLifecycle().create({
                tenantId: tenantOf(res),
                product,
                ownerPrincipalId: principalOf(res),
                title,
                labels,
            });
            res.status(201).json({ workspace: workspacePublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/workspace", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const rows = getWorkspaceRegistry().list(tenantOf(res), product);
            res.json({ workspaces: rows.map(workspacePublicJson) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/workspace/:id", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = getWorkspaceRegistry().get(tenantOf(res), product, req.params.id);
            if (!row) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const projects = getProjectRegistry().list(tenantOf(res), product, req.params.id);
            res.json({
                workspace: workspacePublicJson(row),
                projects: projects.map(projectPublicJson),
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/workspace/:id/open", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const out = await getWorkspaceLifecycle().open(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({
                workspace: workspacePublicJson(out.workspace),
                session_id: out.session_id,
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/workspace/:id/close", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getWorkspaceLifecycle().close(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ workspace: workspacePublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/workspace/:id/suspend", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getWorkspaceLifecycle().suspend(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ workspace: workspacePublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/workspace/:id/restore", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const out = await getWorkspaceLifecycle().restore(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({
                workspace: workspacePublicJson(out.workspace),
                session_id: out.session_id,
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.delete("/workspace/:id", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getWorkspaceLifecycle().destroy(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ workspace: workspacePublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/workspace/:id/events", requireAuth, (req: Request, res: Response) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = getWorkspaceRegistry().get(tenantOf(res), product, req.params.id);
            if (!row) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const afterRaw = typeof req.query.after_seq === "string" ? req.query.after_seq : "";
            const afterSeq = afterRaw === "" ? -1 : Number(afterRaw);
            getWorkspaceEventBus().subscribe(tenantOf(res), product, req.params.id, res, {
                afterSeq: Number.isFinite(afterSeq) ? afterSeq : -1,
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    // ── WR-2 projects under workspace ──────────────────────────────────────

    router.post("/workspace/:id/project", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const name = typeof req.body?.name === "string" ? req.body.name : "";
            const labels = Array.isArray(req.body?.labels)
                ? req.body.labels.filter((x: unknown) => typeof x === "string")
                : undefined;
            const metadata =
                req.body?.metadata && typeof req.body.metadata === "object"
                    ? req.body.metadata
                    : undefined;
            const row = await getProjectLifecycle().create({
                tenantId: tenantOf(res),
                product,
                workspaceId: req.params.id,
                ownerPrincipalId: principalOf(res),
                name,
                labels,
                metadata,
            });
            res.status(201).json({ project: projectPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/workspace/:id/project", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const ws = getWorkspaceRegistry().get(tenantOf(res), product, req.params.id);
            if (!ws) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const projects = getProjectRegistry().list(tenantOf(res), product, req.params.id);
            res.json({ projects: projects.map(projectPublicJson) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    // ── WR-2 project by id ─────────────────────────────────────────────────

    router.get("/project/:id", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = getProjectRegistry().get(tenantOf(res), product, req.params.id);
            if (!row || row.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            res.json({ project: projectPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.patch("/project/:id", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const patch: {
                name?: string;
                labels?: string[];
                metadata?: Record<string, unknown>;
            } = {};
            if (typeof req.body?.name === "string") patch.name = req.body.name;
            if (Array.isArray(req.body?.labels)) {
                patch.labels = req.body.labels.filter((x: unknown) => typeof x === "string");
            }
            if (req.body?.metadata && typeof req.body.metadata === "object") {
                patch.metadata = req.body.metadata;
            }
            const row = await getProjectLifecycle().updateMetadata(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
                patch,
            );
            res.json({ project: projectPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/project/:id/archive", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getProjectLifecycle().archive(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ project: projectPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/project/:id/restore", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getProjectLifecycle().restore(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ project: projectPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.delete("/project/:id", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getProjectLifecycle().destroy(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ project: projectPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/project/:id/artifact", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const project = getProjectRegistry().get(tenantOf(res), product, req.params.id);
            if (!project || project.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            if (project.state !== "active") {
                res.status(409).json({
                    error: "invalid_state",
                    message: "artifacts attach only on active projects",
                });
                return;
            }
            const kind = assertArtifactKind(req.body?.kind);
            const externalId =
                typeof req.body?.external_id === "string" ? req.body.external_id : "";
            const label = typeof req.body?.label === "string" ? req.body.label : undefined;
            const metadata =
                req.body?.metadata && typeof req.body.metadata === "object"
                    ? req.body.metadata
                    : undefined;
            const art = getWorkspaceGraphStore().attachArtifact({
                tenantId: tenantOf(res),
                product,
                workspaceId: project.workspace_id,
                projectId: project.project_id,
                kind,
                externalId,
                label,
                metadata,
            });
            getWorkspaceEventBus().emit(
                tenantOf(res),
                product,
                project.workspace_id,
                "artifact_attached",
                {
                    project_id: project.project_id,
                    artifact: artifactPublic(art),
                },
            );
            getWorkspaceEventBus().emit(
                tenantOf(res),
                product,
                project.workspace_id,
                "relationship_created",
                {
                    project_id: project.project_id,
                    rel_type: "contains",
                    from_kind: "project",
                    from_id: project.project_id,
                    to_kind: "artifact",
                    to_id: art.artifact_ref_id,
                },
            );
            res.status(201).json({ artifact: artifactPublic(art) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.delete("/project/:id/artifact/:artifactId", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const project = getProjectRegistry().get(tenantOf(res), product, req.params.id);
            if (!project || project.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const art = getWorkspaceGraphStore().detachArtifact(
                tenantOf(res),
                product,
                project.project_id,
                req.params.artifactId,
            );
            if (!art) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            getWorkspaceEventBus().emit(
                tenantOf(res),
                product,
                project.workspace_id,
                "artifact_detached",
                {
                    project_id: project.project_id,
                    artifact_ref_id: art.artifact_ref_id,
                },
            );
            res.json({ artifact: artifactPublic(art) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    // DELETE /project/:id/artifact with body.external_id — also support query form
    router.delete("/project/:id/artifact", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const project = getProjectRegistry().get(tenantOf(res), product, req.params.id);
            if (!project || project.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const refId =
                typeof req.body?.artifact_ref_id === "string"
                    ? req.body.artifact_ref_id
                    : typeof req.query.artifact_ref_id === "string"
                      ? req.query.artifact_ref_id
                      : "";
            if (!refId) {
                res.status(400).json({ error: "artifact_ref_id_required" });
                return;
            }
            const art = getWorkspaceGraphStore().detachArtifact(
                tenantOf(res),
                product,
                project.project_id,
                refId,
            );
            if (!art) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            getWorkspaceEventBus().emit(
                tenantOf(res),
                product,
                project.workspace_id,
                "artifact_detached",
                {
                    project_id: project.project_id,
                    artifact_ref_id: art.artifact_ref_id,
                },
            );
            res.json({ artifact: artifactPublic(art) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/project/:id/relationship", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const project = getProjectRegistry().get(tenantOf(res), product, req.params.id);
            if (!project || project.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const relType = assertRelationshipType(req.body?.rel_type);
            const fromKind = req.body?.from_kind;
            const toKind = req.body?.to_kind;
            const fromId = typeof req.body?.from_id === "string" ? req.body.from_id : "";
            const toId = typeof req.body?.to_id === "string" ? req.body.to_id : "";
            if (!fromId || !toId) {
                res.status(400).json({ error: "from_id_to_id_required" });
                return;
            }
            const rel = getWorkspaceGraphStore().createRelationship({
                tenantId: tenantOf(res),
                product,
                workspaceId: project.workspace_id,
                projectId: project.project_id,
                relType,
                fromKind,
                fromId,
                toKind,
                toId,
            });
            getWorkspaceEventBus().emit(
                tenantOf(res),
                product,
                project.workspace_id,
                "relationship_created",
                { relationship: relPublic(rel) },
            );
            res.status(201).json({ relationship: relPublic(rel) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.delete("/project/:id/relationship/:rid", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const project = getProjectRegistry().get(tenantOf(res), product, req.params.id);
            if (!project || project.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const rel = getWorkspaceGraphStore().removeRelationship(
                tenantOf(res),
                product,
                req.params.rid,
            );
            if (!rel || rel.project_id !== project.project_id) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            getWorkspaceEventBus().emit(
                tenantOf(res),
                product,
                project.workspace_id,
                "relationship_removed",
                { relationship: relPublic(rel) },
            );
            res.json({ relationship: relPublic(rel) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/project/:id/graph", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const tree = resolveProjectTree(tenantOf(res), product, req.params.id);
            res.json({
                project: projectPublicJson(tree.project),
                artifacts: tree.artifacts.map(artifactPublic),
                relationships: tree.relationships.map(relPublic),
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    // ── WR-3 persistent agents ─────────────────────────────────────────────

    router.post("/project/:id/agent", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const displayName =
                typeof req.body?.display_name === "string"
                    ? req.body.display_name
                    : typeof req.body?.name === "string"
                      ? req.body.name
                      : "";
            const description =
                typeof req.body?.description === "string" ? req.body.description : undefined;
            const labels = Array.isArray(req.body?.labels)
                ? req.body.labels.filter((x: unknown) => typeof x === "string")
                : undefined;
            const metadata =
                req.body?.metadata && typeof req.body.metadata === "object"
                    ? req.body.metadata
                    : undefined;
            const config =
                req.body?.config && typeof req.body.config === "object" ? req.body.config : undefined;
            const row = await getAgentLifecycle().create({
                tenantId: tenantOf(res),
                product,
                projectId: req.params.id,
                ownerPrincipalId: principalOf(res),
                displayName,
                description,
                labels,
                metadata,
                config,
            });
            res.status(201).json({ agent: agentPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/project/:id/agent", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const project = getProjectRegistry().get(tenantOf(res), product, req.params.id);
            if (!project || project.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const agents = getAgentRegistry().list(tenantOf(res), product, req.params.id);
            res.json({ agents: agents.map(agentPublicJson) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/agent/:id", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = getAgentRegistry().get(tenantOf(res), product, req.params.id);
            if (!row || row.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            res.json({ agent: agentPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.patch("/agent/:id", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const patch: {
                display_name?: string;
                description?: string;
                labels?: string[];
                metadata?: Record<string, unknown>;
                config?: Record<string, unknown>;
                execution_pointer?: string | null;
            } = {};
            if (typeof req.body?.display_name === "string") patch.display_name = req.body.display_name;
            if (typeof req.body?.description === "string") patch.description = req.body.description;
            if (Array.isArray(req.body?.labels)) {
                patch.labels = req.body.labels.filter((x: unknown) => typeof x === "string");
            }
            if (req.body?.metadata && typeof req.body.metadata === "object") {
                patch.metadata = req.body.metadata;
            }
            if (req.body?.config && typeof req.body.config === "object") {
                patch.config = req.body.config;
            }
            if (req.body?.execution_pointer === null || typeof req.body?.execution_pointer === "string") {
                patch.execution_pointer = req.body.execution_pointer;
            }
            const row = await getAgentLifecycle().update(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
                patch,
            );
            res.json({ agent: agentPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/agent/:id/attach", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const out = await getAgentLifecycle().attach(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ agent: agentPublicJson(out.agent), session_id: out.session_id });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/agent/:id/detach", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const sessionId =
                typeof req.body?.session_id === "string" ? req.body.session_id : undefined;
            const row = await getAgentLifecycle().detach(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
                sessionId,
            );
            res.json({ agent: agentPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/agent/:id/pause", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getAgentLifecycle().pause(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ agent: agentPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/agent/:id/resume", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const out = await getAgentLifecycle().resume(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ agent: agentPublicJson(out.agent), session_id: out.session_id });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/agent/:id/checkpoint", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const extra =
                req.body?.payload && typeof req.body.payload === "object" ? req.body.payload : {};
            const out = await getAgentLifecycle().checkpoint(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
                extra,
            );
            res.json({
                agent: agentPublicJson(out.agent),
                checkpoint: {
                    checkpoint_id: out.checkpoint.checkpoint_id,
                    created_at: out.checkpoint.created_at,
                    payload: JSON.parse(out.checkpoint.payload_json),
                },
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/agent/:id/cancel", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getAgentLifecycle().cancel(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ agent: agentPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/agent/:id/complete", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getAgentLifecycle().complete(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ agent: agentPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.delete("/agent/:id", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getAgentLifecycle().destroy(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ agent: agentPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    // ── WR-4 workspace scheduler (orchestration tasks) ─────────────────────

    router.post("/task", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const projectId =
                typeof req.body?.project_id === "string" ? req.body.project_id : "";
            if (!projectId) {
                res.status(400).json({ error: "project_id_required" });
                return;
            }
            const displayName =
                typeof req.body?.display_name === "string"
                    ? req.body.display_name
                    : typeof req.body?.name === "string"
                      ? req.body.name
                      : "";
            const dependsOn = Array.isArray(req.body?.depends_on)
                ? req.body.depends_on.filter((x: unknown) => typeof x === "string")
                : undefined;
            const labels = Array.isArray(req.body?.labels)
                ? req.body.labels.filter((x: unknown) => typeof x === "string")
                : undefined;
            const metadata =
                req.body?.metadata && typeof req.body.metadata === "object"
                    ? req.body.metadata
                    : undefined;
            const backoff =
                req.body?.backoff && typeof req.body.backoff === "object"
                    ? req.body.backoff
                    : undefined;
            const row = await getWorkspaceScheduler().create({
                tenantId: tenantOf(res),
                product,
                projectId,
                ownerPrincipalId: principalOf(res),
                displayName,
                agentId: typeof req.body?.agent_id === "string" ? req.body.agent_id : null,
                recipeRef: typeof req.body?.recipe_ref === "string" ? req.body.recipe_ref : null,
                toolRef: typeof req.body?.tool_ref === "string" ? req.body.tool_ref : null,
                priority: typeof req.body?.priority === "number" ? req.body.priority : undefined,
                background: req.body?.background === true,
                maxRetries:
                    typeof req.body?.max_retries === "number" ? req.body.max_retries : undefined,
                dependsOn,
                labels,
                metadata,
                backoff,
            });
            res.status(201).json({
                task: taskPublicJson(row),
                dependencies: getTaskDependencyStore()
                    .listForTask(tenantOf(res), product, row.task_id)
                    .map((d) => ({
                        dependency_id: d.dependency_id,
                        depends_on_task_id: d.depends_on_task_id,
                    })),
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/project/:id/tasks", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const project = getProjectRegistry().get(tenantOf(res), product, req.params.id);
            if (!project || project.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const tasks = getTaskRegistry().listByProject(tenantOf(res), product, req.params.id);
            res.json({ tasks: tasks.map(taskPublicJson) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/task/:id", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = getTaskRegistry().get(tenantOf(res), product, req.params.id);
            if (!row) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            res.json({
                task: taskPublicJson(row),
                dependencies: getTaskDependencyStore()
                    .listForTask(tenantOf(res), product, row.task_id)
                    .map((d) => ({
                        dependency_id: d.dependency_id,
                        depends_on_task_id: d.depends_on_task_id,
                    })),
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.patch("/task/:id", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const patch: {
                display_name?: string;
                priority?: number;
                background?: boolean;
                max_retries?: number;
                labels?: string[];
                metadata?: Record<string, unknown>;
                recipe_ref?: string | null;
                tool_ref?: string | null;
            } = {};
            if (typeof req.body?.display_name === "string") patch.display_name = req.body.display_name;
            if (typeof req.body?.priority === "number") patch.priority = req.body.priority;
            if (typeof req.body?.background === "boolean") patch.background = req.body.background;
            if (typeof req.body?.max_retries === "number") patch.max_retries = req.body.max_retries;
            if (Array.isArray(req.body?.labels)) {
                patch.labels = req.body.labels.filter((x: unknown) => typeof x === "string");
            }
            if (req.body?.metadata && typeof req.body.metadata === "object") {
                patch.metadata = req.body.metadata;
            }
            if (req.body?.recipe_ref === null || typeof req.body?.recipe_ref === "string") {
                patch.recipe_ref = req.body.recipe_ref;
            }
            if (req.body?.tool_ref === null || typeof req.body?.tool_ref === "string") {
                patch.tool_ref = req.body.tool_ref;
            }
            const row = await getWorkspaceScheduler().update(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
                patch,
            );
            res.json({ task: taskPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/task/:id/start", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getWorkspaceScheduler().start(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ task: taskPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/task/:id/pause", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getWorkspaceScheduler().pause(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ task: taskPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/task/:id/resume", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getWorkspaceScheduler().resume(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ task: taskPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/task/:id/cancel", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getWorkspaceScheduler().cancel(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ task: taskPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/task/:id/complete", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getWorkspaceScheduler().complete(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ task: taskPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/task/:id/fail", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const reason = typeof req.body?.reason === "string" ? req.body.reason : "failed";
            const backoffUntil =
                typeof req.body?.backoff_until === "string" ? req.body.backoff_until : null;
            const backoff =
                req.body?.backoff && typeof req.body.backoff === "object"
                    ? req.body.backoff
                    : undefined;
            const row = await getWorkspaceScheduler().fail(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
                reason,
                { backoffUntil, backoff },
            );
            res.json({ task: taskPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/task/:id/requeue", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getWorkspaceScheduler().requeueFromRetry(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ task: taskPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/workspace/:id/scheduler/dequeue", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getWorkspaceScheduler().dequeueNext(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ task: row ? taskPublicJson(row) : null });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/workspace/:id/scheduler", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const st = getSchedulerRegistry().get(tenantOf(res), product, req.params.id);
            res.json({
                scheduler: {
                    workspace_id: st.workspace_id,
                    paused: st.paused === 1,
                    last_tick_at: st.last_tick_at,
                    updated_at: st.updated_at,
                },
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    // ── WR-5 recipe runtime ────────────────────────────────────────────────

    router.get("/recipe", requireAuth, (_req, res) => {
        res.json({ recipes: listRecipes().map(recipePublicJson) });
    });

    // Static path segments before /recipe/:id
    router.get("/recipe/run/:id", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = getRecipeRunStore().get(tenantOf(res), product, req.params.id);
            if (!row) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            res.json({ run: recipeRunPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/recipe/run/:id/cancel", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getRecipeRuntime().cancel(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ run: recipeRunPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/recipe/:id", requireAuth, (req, res) => {
        try {
            const def = resolveRecipe(req.params.id);
            res.json({ recipe: recipePublicJson(def) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/task/:id/execute", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const message = typeof req.body?.message === "string" ? req.body.message : undefined;
            const locale = typeof req.body?.locale === "string" ? req.body.locale : undefined;
            const out = await getRecipeRuntime().execute({
                tenantId: tenantOf(res),
                product,
                taskId: req.params.id,
                principalId: principalOf(res),
                message,
                locale,
            });
            res.status(201).json({
                run: recipeRunPublicJson(out.run),
                recipe: recipePublicJson(out.recipe),
                sil_run_id: out.sil?.runId ?? null,
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/project/:id/recipe-runs", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const project = getProjectRegistry().get(tenantOf(res), product, req.params.id);
            if (!project || project.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const runs = getRecipeRunStore().listByProject(
                tenantOf(res),
                product,
                req.params.id,
            );
            res.json({ runs: runs.map(recipeRunPublicJson) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    // ── WR-6 tool runtime ──────────────────────────────────────────────────

    router.get("/tool", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        res.json({ tools: listToolsForProduct(product).map(toolPublicJson) });
    });

    // Static segments before /tool/:ref
    router.get("/tool/invocation/:id", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = getToolInvocationStore().get(tenantOf(res), product, req.params.id);
            if (!row) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            res.json({ invocation: toolInvocationPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/tool/invocation/:id/audit", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = getToolInvocationStore().get(tenantOf(res), product, req.params.id);
            if (!row) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const audits = getToolRuntime().listAudit(tenantOf(res), product, req.params.id);
            res.json({ audits: audits.map(toolAuditPublicJson) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/tool/invocation/:id/cancel", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getToolRuntime().cancel(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ invocation: toolInvocationPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/tool/:ref", requireAuth, (req, res) => {
        try {
            const cap = resolveToolCapability(req.params.ref);
            res.json({ tool: toolPublicJson(cap) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/tool/invoke", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const projectId =
                typeof req.body?.project_id === "string" ? req.body.project_id : "";
            if (!projectId) {
                res.status(400).json({ error: "project_id_required" });
                return;
            }
            const toolRef =
                typeof req.body?.tool_ref === "string"
                    ? req.body.tool_ref
                    : typeof req.body?.tool === "string"
                      ? req.body.tool
                      : "";
            const message = typeof req.body?.message === "string" ? req.body.message : undefined;
            const locale = typeof req.body?.locale === "string" ? req.body.locale : undefined;
            const args =
                req.body?.args && typeof req.body.args === "object" && !Array.isArray(req.body.args)
                    ? (req.body.args as Record<string, unknown>)
                    : undefined;
            const out = await getToolRuntime().invoke({
                tenantId: tenantOf(res),
                product,
                projectId,
                principalId: principalOf(res),
                toolRef,
                message,
                args,
                locale,
                recipeRunId:
                    typeof req.body?.recipe_run_id === "string" ? req.body.recipe_run_id : null,
                taskId: typeof req.body?.task_id === "string" ? req.body.task_id : null,
                agentId: typeof req.body?.agent_id === "string" ? req.body.agent_id : null,
            });
            res.status(201).json({
                invocation: toolInvocationPublicJson(out.invocation),
                tool: toolPublicJson(out.capability),
                sil_run_id: out.sil?.runId ?? null,
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/project/:id/tool-invocations", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const project = getProjectRegistry().get(tenantOf(res), product, req.params.id);
            if (!project || project.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const rows = getToolInvocationStore().listByProject(
                tenantOf(res),
                product,
                req.params.id,
            );
            res.json({ invocations: rows.map(toolInvocationPublicJson) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    // ── WR-7 execution pipeline ────────────────────────────────────────────

    router.post("/task/:id/pipeline", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const message = typeof req.body?.message === "string" ? req.body.message : undefined;
            const locale = typeof req.body?.locale === "string" ? req.body.locale : undefined;
            const out = await getExecutionPipeline().run({
                tenantId: tenantOf(res),
                product,
                taskId: req.params.id,
                principalId: principalOf(res),
                message,
                locale,
            });
            res.status(201).json({
                pipeline: pipelinePublicJson(out.pipeline),
                recipe_run_id: out.recipe_run_id,
                tool_invocation_id: out.tool_invocation_id,
                sil_run_id: out.sil_run_id,
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/pipeline/:id", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = getPipelineStore().get(tenantOf(res), product, req.params.id);
            if (!row) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            res.json({ pipeline: pipelinePublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/pipeline/:id/audit", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = getPipelineStore().get(tenantOf(res), product, req.params.id);
            if (!row) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const audits = getExecutionPipeline().listAudit(
                tenantOf(res),
                product,
                req.params.id,
            );
            res.json({ audits: audits.map(pipelineAuditPublicJson) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/pipeline/:id/cancel", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getExecutionPipeline().cancel(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ pipeline: pipelinePublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/project/:id/pipelines", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const project = getProjectRegistry().get(tenantOf(res), product, req.params.id);
            if (!project || project.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const rows = getPipelineStore().listByProject(
                tenantOf(res),
                product,
                req.params.id,
            );
            res.json({ pipelines: rows.map(pipelinePublicJson) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    // ── WR-8 multi-agent coordination ──────────────────────────────────────

    router.post("/coordinator", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const workspaceId =
                typeof req.body?.workspace_id === "string" ? req.body.workspace_id.trim() : "";
            const displayName =
                typeof req.body?.display_name === "string" ? req.body.display_name : "";
            if (!workspaceId) {
                res.status(400).json({ error: "invalid_workspace", message: "workspace_id required" });
                return;
            }
            const row = await getCoordinatorRuntime().create({
                tenantId: tenantOf(res),
                product,
                workspaceId,
                ownerPrincipalId: principalOf(res),
                displayName,
                description:
                    typeof req.body?.description === "string" ? req.body.description : undefined,
                metadata:
                    req.body?.metadata && typeof req.body.metadata === "object"
                        ? req.body.metadata
                        : undefined,
            });
            res.status(201).json({ coordinator: coordinatorPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/workspace/:id/coordinators", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const rows = getCoordinatorRuntime().list(tenantOf(res), product, req.params.id);
            res.json({ coordinators: rows.map(coordinatorPublicJson) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/coordinator/:id", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = getCoordinatorRuntime().get(tenantOf(res), product, req.params.id);
            if (!row || row.state === "destroyed") {
                res.status(404).json({ error: "not_found" });
                return;
            }
            res.json({ coordinator: coordinatorPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.patch("/coordinator/:id", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getCoordinatorRuntime().patch({
                tenantId: tenantOf(res),
                product,
                coordinatorId: req.params.id,
                principalId: principalOf(res),
                displayName:
                    typeof req.body?.display_name === "string" ? req.body.display_name : undefined,
                description:
                    typeof req.body?.description === "string" ? req.body.description : undefined,
                metadata:
                    req.body?.metadata && typeof req.body.metadata === "object"
                        ? req.body.metadata
                        : undefined,
            });
            res.json({ coordinator: coordinatorPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.delete("/coordinator/:id", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getCoordinatorRuntime().destroy(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ coordinator: coordinatorPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/coordinator/:id/start", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const out = await getCoordinatorRuntime().start(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({
                coordinator: coordinatorPublicJson(out.coordinator),
                session: sessionPublicJson(out.session),
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/coordinator/:id/pause", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getCoordinatorRuntime().pause(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ coordinator: coordinatorPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/coordinator/:id/resume", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getCoordinatorRuntime().resume(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ coordinator: coordinatorPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/coordinator/:id/complete", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getCoordinatorRuntime().complete(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ coordinator: coordinatorPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/coordinator/:id/assign", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const agentId = typeof req.body?.agent_id === "string" ? req.body.agent_id.trim() : "";
            if (!agentId) {
                res.status(400).json({ error: "invalid_agent", message: "agent_id required" });
                return;
            }
            const kindRaw = typeof req.body?.kind === "string" ? req.body.kind : "worker";
            const out = await getCoordinatorRuntime().assign({
                tenantId: tenantOf(res),
                product,
                coordinatorId: req.params.id,
                principalId: principalOf(res),
                agentId,
                kind: kindRaw as "worker" | "task" | "project" | "recipe",
                projectId:
                    typeof req.body?.project_id === "string" ? req.body.project_id : undefined,
                recipeRef:
                    typeof req.body?.recipe_ref === "string" ? req.body.recipe_ref : null,
                toolRef: typeof req.body?.tool_ref === "string" ? req.body.tool_ref : null,
                displayName:
                    typeof req.body?.display_name === "string" ? req.body.display_name : undefined,
                message: typeof req.body?.message === "string" ? req.body.message : undefined,
                locale: typeof req.body?.locale === "string" ? req.body.locale : undefined,
            });
            res.status(201).json({
                coordinator: coordinatorPublicJson(out.coordinator),
                member: memberPublicJson(out.member),
                assignment: out.assignment ? assignmentPublicJson(out.assignment) : null,
                pipeline: out.pipeline,
                task: out.task,
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/coordinator/:id/unassign", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const agentId = typeof req.body?.agent_id === "string" ? req.body.agent_id.trim() : "";
            if (!agentId) {
                res.status(400).json({ error: "invalid_agent", message: "agent_id required" });
                return;
            }
            const out = await getCoordinatorRuntime().unassign({
                tenantId: tenantOf(res),
                product,
                coordinatorId: req.params.id,
                principalId: principalOf(res),
                agentId,
            });
            res.json({
                coordinator: coordinatorPublicJson(out.coordinator),
                member: memberPublicJson(out.member),
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/coordinator/:id/workers", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const workers = getCoordinatorRuntime().listWorkers(
                tenantOf(res),
                product,
                req.params.id,
            );
            res.json({
                workers: workers.map((w) => ({
                    member: memberPublicJson(w.member),
                    agent: w.agent,
                })),
            });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/coordinator/:id/progress", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const progress = getCoordinatorRuntime().progress(
                tenantOf(res),
                product,
                req.params.id,
            );
            res.json({ progress });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/coordinator/:id/assignments", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const rows = getCoordinatorRuntime().listAssignments(
                tenantOf(res),
                product,
                req.params.id,
            );
            res.json({ assignments: rows.map(assignmentPublicJson) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.get("/coordinator/:id/audit", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const audits = getCoordinatorStore().listAudit(
                tenantOf(res),
                product,
                req.params.id,
            );
            res.json({ audits: audits.map(coordinationAuditPublicJson) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    router.post("/coordinator/:id/cancel", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const row = await getCoordinatorRuntime().cancel(
                tenantOf(res),
                product,
                req.params.id,
                principalOf(res),
            );
            res.json({ coordinator: coordinatorPublicJson(row) });
        } catch (err) {
            sendErr(res, err);
        }
    });

    return router;
}
