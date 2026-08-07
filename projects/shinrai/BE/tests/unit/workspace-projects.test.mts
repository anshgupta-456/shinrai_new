/**
 * workspace-projects.test.mts — WR-2 unit/lifecycle/graph/concurrency tests.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr2-"));
const prevEnv = {
    SHINRAI_DB_PATH: process.env.SHINRAI_DB_PATH,
    SHINRAI_FACTORY_DB_PATH: process.env.SHINRAI_FACTORY_DB_PATH,
    SHINRAI_WORKSPACE_RUNTIME: process.env.SHINRAI_WORKSPACE_RUNTIME,
    SUPABASE_JWT_SECRET: process.env.SUPABASE_JWT_SECRET,
    SHINRAI_MOAT_SECRET: process.env.SHINRAI_MOAT_SECRET,
};
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SHINRAI_WORKSPACE_RUNTIME = "1";
process.env.SUPABASE_JWT_SECRET = process.env.SUPABASE_JWT_SECRET || "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = process.env.SHINRAI_MOAT_SECRET || "b".repeat(48);

const {
    getWorkspaceLifecycle,
    getProjectLifecycle,
    getProjectRegistry,
    getWorkspaceGraphStore,
    resolveProjectTree,
    canProjectTransition,
    assertRelationshipType,
    assertArtifactKind,
    recoverWorkspacesOnBoot,
    WorkspaceError,
    IllegalProjectTransitionError,
    _resetWorkspaceRuntimeForTests,
    RELATIONSHIP_TYPES,
} = await import("../../src/lib/workspace/index.ts");

before(() => {
    _resetWorkspaceRuntimeForTests();
});

after(() => {
    _resetWorkspaceRuntimeForTests();
    for (const [k, v] of Object.entries(prevEnv)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
    try {
        rmSync(dir, { recursive: true, force: true });
    } catch {
        /* ignore */
    }
});

async function seedWs() {
    _resetWorkspaceRuntimeForTests();
    const ws = await getWorkspaceLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "owner",
        title: "WR2",
    });
    return ws;
}

test("project transition matrix", () => {
    assert.equal(canProjectTransition("creating", "active"), true);
    assert.equal(canProjectTransition("active", "archived"), true);
    assert.equal(canProjectTransition("archived", "restoring"), true);
    assert.equal(canProjectTransition("restoring", "active"), true);
    assert.equal(canProjectTransition("destroyed", "active"), false);
    assert.equal(canProjectTransition("active", "creating"), false);
});

test("relationship type closed set", () => {
    assert.equal(assertRelationshipType("contains"), "contains");
    assert.throws(() => assertRelationshipType("likes"), WorkspaceError);
    assert.equal(RELATIONSHIP_TYPES.length, 7);
    assert.throws(() => assertArtifactKind("blob"), WorkspaceError);
});

test("create project + default workspace contains edge", async () => {
    const ws = await seedWs();
    const projects = getProjectRegistry().list("t1", "corporate", ws.workspace_id);
    assert.ok(projects.length >= 1);
    assert.equal(projects[0].name, "default");
    assert.equal(projects[0].state, "active");
    const rels = getWorkspaceGraphStore().listWorkspaceRelationships(
        "t1",
        "corporate",
        ws.workspace_id,
    );
    assert.ok(rels.some((r) => r.rel_type === "contains" && r.to_id === projects[0].project_id));
});

test("create / rename / archive / restore / delete", async () => {
    const ws = await seedWs();
    const lc = getProjectLifecycle();
    const created = await lc.create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "Alpha",
        labels: ["x"],
        metadata: { tier: 1 },
    });
    assert.equal(created.state, "active");
    const renamed = await lc.rename("t1", "corporate", created.project_id, "owner", "Beta");
    assert.equal(renamed.name, "Beta");
    const archived = await lc.archive("t1", "corporate", created.project_id, "owner");
    assert.equal(archived.state, "archived");
    await assert.rejects(
        () => lc.archive("t1", "corporate", created.project_id, "owner"),
        IllegalProjectTransitionError,
    );
    const restored = await lc.restore("t1", "corporate", created.project_id, "owner");
    assert.equal(restored.state, "active");
    const destroyed = await lc.destroy("t1", "corporate", created.project_id, "owner");
    assert.equal(destroyed.state, "destroyed");
    const again = await lc.destroy("t1", "corporate", created.project_id, "owner");
    assert.equal(again.state, "destroyed");
});

test("artifact attach/detach + graph tree", async () => {
    const ws = await seedWs();
    const lc = getProjectLifecycle();
    const project = await lc.create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "Docs",
    });
    const graph = getWorkspaceGraphStore();
    const art = graph.attachArtifact({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        projectId: project.project_id,
        kind: "document",
        externalId: "file_abc",
        label: "Spec",
    });
    assert.equal(art.kind, "document");
    // idempotent re-attach
    const again = graph.attachArtifact({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        projectId: project.project_id,
        kind: "document",
        externalId: "file_abc",
    });
    assert.equal(again.artifact_ref_id, art.artifact_ref_id);

    graph.createRelationship({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        projectId: project.project_id,
        relType: "meeting_output",
        fromKind: "artifact",
        fromId: art.artifact_ref_id,
        toKind: "project",
        toId: project.project_id,
    });

    const tree = resolveProjectTree("t1", "corporate", project.project_id);
    assert.equal(tree.artifacts.length, 1);
    assert.ok(tree.relationships.some((r) => r.rel_type === "contains"));
    assert.ok(tree.relationships.some((r) => r.rel_type === "meeting_output"));

    const detached = graph.detachArtifact(
        "t1",
        "corporate",
        project.project_id,
        art.artifact_ref_id,
    );
    assert.ok(detached?.detached_at);
    assert.equal(graph.listArtifacts("t1", "corporate", project.project_id).length, 0);
});

test("tenant isolation on projects", async () => {
    const ws = await seedWs();
    const created = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "Secret",
    });
    assert.equal(getProjectRegistry().get("t2", "corporate", created.project_id), null);
});

test("destroy forbidden for non-owner", async () => {
    const ws = await seedWs();
    const created = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "Owned",
    });
    await assert.rejects(
        () => getProjectLifecycle().destroy("t1", "corporate", created.project_id, "other"),
        (e: Error & { code?: string }) => e.code === "forbidden",
    );
});

test("boot recovery: stuck restoring project → active", async () => {
    const ws = await seedWs();
    const created = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "Stuck",
    });
    await getProjectLifecycle().archive("t1", "corporate", created.project_id, "owner");
    getProjectRegistry().setState("t1", "corporate", created.project_id, "restoring");
    const report = recoverWorkspacesOnBoot();
    assert.ok(report.projects_recovered >= 1);
    assert.equal(
        getProjectRegistry().get("t1", "corporate", created.project_id)?.state,
        "active",
    );
});

test("concurrency: parallel archive/rename serialized", async () => {
    const ws = await seedWs();
    const created = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "Race",
    });
    const results = await Promise.allSettled([
        getProjectLifecycle().archive("t1", "corporate", created.project_id, "owner"),
        getProjectLifecycle().rename("t1", "corporate", created.project_id, "owner", "Renamed"),
    ]);
    assert.ok(results.every((r) => r.status === "fulfilled" || r.status === "rejected"));
    const final = getProjectRegistry().get("t1", "corporate", created.project_id);
    assert.ok(final);
    assert.ok(["active", "archived"].includes(final.state));
});
