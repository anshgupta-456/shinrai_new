/**
 * WR-8 Multi-Agent Coordination — orchestration only.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Coordinator owns membership, assignment history, dispatch into the existing
 * WR-7 Execution Pipeline, progress/result aggregation (refs), and cancellation
 * propagation. Never performs inference, selects models, schedules GPUs, or
 * calls Spark / ToolPort / SIL directly.
 */
import { randomUUID } from "node:crypto";
import type { Product } from "../product.ts";
import { ensureWorkspaceStore } from "./registry.ts";
import { getWorkspaceRegistry } from "./registry.ts";
import { getProjectRegistry } from "./projects.ts";
import { getAgentRegistry, getAgentLifecycle, agentPublicJson } from "./agents.ts";
import { getWorkspaceScheduler, taskPublicJson } from "./scheduler.ts";
import { getExecutionPipeline, pipelinePublicJson } from "./executionPipeline.ts";
import { isRegisteredRecipeId } from "./recipes.ts";
import { getWorkspaceEventBus } from "./events.ts";
import { planeDb, nowIso } from "./db.ts";
import {
    ASSIGNMENT_STATES,
    COORDINATOR_STATES,
    IllegalCoordinatorTransitionError,
    WorkspaceError,
    type AssignmentKind,
    type AssignmentRow,
    type AssignmentState,
    type CoordinationAuditRow,
    type CoordinationMemberRow,
    type CoordinationSessionRow,
    type CoordinatorRow,
    type CoordinatorState,
} from "./types.ts";

const LEGAL: ReadonlyMap<CoordinatorState, ReadonlySet<CoordinatorState>> = new Map([
    ["creating", new Set(["idle", "failed", "destroyed"])],
    ["idle", new Set(["coordinating", "cancelled", "destroyed"])],
    ["coordinating", new Set(["paused", "completed", "cancelled", "failed"])],
    ["paused", new Set(["coordinating", "completed", "cancelled", "failed"])],
    ["completed", new Set(["destroyed"])],
    ["cancelled", new Set(["destroyed"])],
    ["failed", new Set(["destroyed"])],
    ["destroyed", new Set()],
]);

const STICKY_ASSIGNMENT: ReadonlySet<AssignmentState> = new Set(["dispatched", "running"]);

export function canCoordinatorTransition(
    from: CoordinatorState,
    to: CoordinatorState,
): boolean {
    return LEGAL.get(from)?.has(to) === true;
}

function assertCoordinatorTransition(from: CoordinatorState, to: CoordinatorState): void {
    if (!canCoordinatorTransition(from, to)) {
        throw new IllegalCoordinatorTransitionError(from, to);
    }
}

function isCoordinatorState(v: unknown): v is CoordinatorState {
    return typeof v === "string" && (COORDINATOR_STATES as readonly string[]).includes(v);
}

function isAssignmentState(v: unknown): v is AssignmentState {
    return typeof v === "string" && (ASSIGNMENT_STATES as readonly string[]).includes(v);
}

function isAssignmentKind(v: unknown): v is AssignmentKind {
    return v === "task" || v === "project" || v === "recipe";
}

function coordRowFrom(raw: Record<string, unknown>): CoordinatorRow {
    const stateRaw = raw.state;
    if (!isCoordinatorState(stateRaw)) {
        throw new WorkspaceError(
            "corrupt_coordinator_state",
            `invalid coordinator state: ${String(stateRaw)}`,
            500,
        );
    }
    return {
        coordinator_id: String(raw.coordinator_id),
        workspace_id: String(raw.workspace_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        owner_principal_id: String(raw.owner_principal_id),
        display_name: String(raw.display_name),
        description: String(raw.description ?? ""),
        state: stateRaw,
        active_session_id:
            raw.active_session_id == null || raw.active_session_id === ""
                ? null
                : String(raw.active_session_id),
        metadata_json: String(raw.metadata_json ?? "{}"),
        fail_reason: raw.fail_reason == null ? null : String(raw.fail_reason),
        created_at: String(raw.created_at),
        updated_at: String(raw.updated_at),
        destroyed_at: raw.destroyed_at == null ? null : String(raw.destroyed_at),
    };
}

function sessionRowFrom(raw: Record<string, unknown>): CoordinationSessionRow {
    return {
        session_id: String(raw.session_id),
        coordinator_id: String(raw.coordinator_id),
        workspace_id: String(raw.workspace_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        state: String(raw.state),
        metadata_json: String(raw.metadata_json ?? "{}"),
        created_at: String(raw.created_at),
        closed_at: raw.closed_at == null ? null : String(raw.closed_at),
    };
}

function memberRowFrom(raw: Record<string, unknown>): CoordinationMemberRow {
    return {
        member_id: String(raw.member_id),
        session_id: String(raw.session_id),
        coordinator_id: String(raw.coordinator_id),
        agent_id: String(raw.agent_id),
        workspace_id: String(raw.workspace_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        role: String(raw.role ?? "worker"),
        assigned_at: String(raw.assigned_at),
        unassigned_at: raw.unassigned_at == null ? null : String(raw.unassigned_at),
    };
}

function assignmentRowFrom(raw: Record<string, unknown>): AssignmentRow {
    const stateRaw = raw.state;
    if (!isAssignmentState(stateRaw)) {
        throw new WorkspaceError(
            "corrupt_assignment_state",
            `invalid assignment state: ${String(stateRaw)}`,
            500,
        );
    }
    const kindRaw = raw.kind;
    if (!isAssignmentKind(kindRaw)) {
        throw new WorkspaceError(
            "corrupt_assignment_kind",
            `invalid assignment kind: ${String(kindRaw)}`,
            500,
        );
    }
    return {
        assignment_id: String(raw.assignment_id),
        coordinator_id: String(raw.coordinator_id),
        session_id: String(raw.session_id),
        agent_id: String(raw.agent_id),
        workspace_id: String(raw.workspace_id),
        project_id: String(raw.project_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        kind: kindRaw,
        task_id: raw.task_id == null || raw.task_id === "" ? null : String(raw.task_id),
        recipe_ref:
            raw.recipe_ref == null || raw.recipe_ref === "" ? null : String(raw.recipe_ref),
        tool_ref: raw.tool_ref == null || raw.tool_ref === "" ? null : String(raw.tool_ref),
        pipeline_id:
            raw.pipeline_id == null || raw.pipeline_id === "" ? null : String(raw.pipeline_id),
        state: stateRaw,
        result_ref_json: String(raw.result_ref_json ?? "{}"),
        metadata_json: String(raw.metadata_json ?? "{}"),
        fail_reason: raw.fail_reason == null ? null : String(raw.fail_reason),
        created_at: String(raw.created_at),
        updated_at: String(raw.updated_at),
        completed_at: raw.completed_at == null ? null : String(raw.completed_at),
    };
}

export function coordinatorPublicJson(row: CoordinatorRow): Record<string, unknown> {
    let metadata: Record<string, unknown> = {};
    try {
        const m = JSON.parse(row.metadata_json);
        if (m && typeof m === "object" && !Array.isArray(m)) metadata = m;
    } catch {
        metadata = {};
    }
    return {
        coordinator_id: row.coordinator_id,
        workspace_id: row.workspace_id,
        tenant_id: row.tenant_id,
        product: row.product,
        owner_principal_id: row.owner_principal_id,
        display_name: row.display_name,
        description: row.description,
        state: row.state,
        active_session_id: row.active_session_id,
        metadata,
        fail_reason: row.fail_reason,
        created_at: row.created_at,
        updated_at: row.updated_at,
        destroyed_at: row.destroyed_at,
    };
}

export function sessionPublicJson(row: CoordinationSessionRow): Record<string, unknown> {
    let metadata: Record<string, unknown> = {};
    try {
        const m = JSON.parse(row.metadata_json);
        if (m && typeof m === "object" && !Array.isArray(m)) metadata = m;
    } catch {
        metadata = {};
    }
    return {
        session_id: row.session_id,
        coordinator_id: row.coordinator_id,
        workspace_id: row.workspace_id,
        state: row.state,
        metadata,
        created_at: row.created_at,
        closed_at: row.closed_at,
    };
}

export function memberPublicJson(row: CoordinationMemberRow): Record<string, unknown> {
    return {
        member_id: row.member_id,
        session_id: row.session_id,
        coordinator_id: row.coordinator_id,
        agent_id: row.agent_id,
        role: row.role,
        assigned_at: row.assigned_at,
        unassigned_at: row.unassigned_at,
    };
}

export function assignmentPublicJson(row: AssignmentRow): Record<string, unknown> {
    let result_ref: Record<string, unknown> = {};
    let metadata: Record<string, unknown> = {};
    try {
        const r = JSON.parse(row.result_ref_json);
        if (r && typeof r === "object" && !Array.isArray(r)) result_ref = r;
    } catch {
        result_ref = {};
    }
    try {
        const m = JSON.parse(row.metadata_json);
        if (m && typeof m === "object" && !Array.isArray(m)) metadata = m;
    } catch {
        metadata = {};
    }
    return {
        assignment_id: row.assignment_id,
        coordinator_id: row.coordinator_id,
        session_id: row.session_id,
        agent_id: row.agent_id,
        workspace_id: row.workspace_id,
        project_id: row.project_id,
        kind: row.kind,
        task_id: row.task_id,
        recipe_ref: row.recipe_ref,
        tool_ref: row.tool_ref,
        pipeline_id: row.pipeline_id,
        state: row.state,
        result_ref,
        metadata,
        fail_reason: row.fail_reason,
        created_at: row.created_at,
        updated_at: row.updated_at,
        completed_at: row.completed_at,
    };
}

export function coordinationAuditPublicJson(row: CoordinationAuditRow): Record<string, unknown> {
    let detail: Record<string, unknown> = {};
    try {
        const d = JSON.parse(row.detail_json);
        if (d && typeof d === "object" && !Array.isArray(d)) detail = d;
    } catch {
        detail = {};
    }
    return {
        audit_id: row.audit_id,
        coordinator_id: row.coordinator_id,
        action: row.action,
        from_state: row.from_state,
        to_state: row.to_state,
        principal_id: row.principal_id,
        detail,
        created_at: row.created_at,
    };
}

const coordLocks = new Map<string, Promise<unknown>>();

async function withCoordinatorLock<T>(
    tenantId: string,
    product: string,
    coordinatorId: string,
    fn: () => Promise<T> | T,
): Promise<T> {
    const key = `${tenantId}\0${product}\0${coordinatorId}`;
    const prev = coordLocks.get(key) ?? Promise.resolve();
    let release!: () => void;
    const gate = new Promise<void>((r) => {
        release = r;
    });
    const tail = prev.then(() => gate);
    coordLocks.set(
        key,
        tail.catch(() => undefined),
    );
    await prev.catch(() => undefined);
    try {
        return await fn();
    } finally {
        release();
        if (coordLocks.get(key) === tail) coordLocks.delete(key);
    }
}

export interface CoordinatorStore {
    get(tenantId: string, product: Product, coordinatorId: string): CoordinatorRow | null;
    listByWorkspace(
        tenantId: string,
        product: Product,
        workspaceId: string,
        opts?: { includeDestroyed?: boolean },
    ): CoordinatorRow[];
    insert(row: CoordinatorRow): CoordinatorRow;
    setState(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        state: CoordinatorState,
        patch?: Partial<{
            display_name: string;
            description: string;
            metadata_json: string;
            active_session_id: string | null;
            fail_reason: string | null;
            destroyed_at: string | null;
        }>,
    ): CoordinatorRow;
    listRecoverableOnPlane(product: Product): CoordinatorRow[];
    insertSession(row: CoordinationSessionRow): CoordinationSessionRow;
    getSession(
        tenantId: string,
        product: Product,
        sessionId: string,
    ): CoordinationSessionRow | null;
    closeSession(tenantId: string, product: Product, sessionId: string, state: string): void;
    insertMember(row: CoordinationMemberRow): CoordinationMemberRow;
    listActiveMembers(
        tenantId: string,
        product: Product,
        sessionId: string,
    ): CoordinationMemberRow[];
    getActiveMember(
        tenantId: string,
        product: Product,
        sessionId: string,
        agentId: string,
    ): CoordinationMemberRow | null;
    unassignMember(
        tenantId: string,
        product: Product,
        memberId: string,
    ): CoordinationMemberRow | null;
    insertAssignment(row: AssignmentRow): AssignmentRow;
    getAssignment(
        tenantId: string,
        product: Product,
        assignmentId: string,
    ): AssignmentRow | null;
    listAssignments(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): AssignmentRow[];
    setAssignmentState(
        tenantId: string,
        product: Product,
        assignmentId: string,
        state: AssignmentState,
        patch?: Partial<{
            task_id: string | null;
            pipeline_id: string | null;
            result_ref_json: string;
            metadata_json: string;
            fail_reason: string | null;
            completed_at: string | null;
        }>,
    ): AssignmentRow;
    listStickyAssignmentsOnPlane(product: Product): AssignmentRow[];
    appendAudit(row: CoordinationAuditRow): void;
    listAudit(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): CoordinationAuditRow[];
}

class SqliteCoordinatorStore implements CoordinatorStore {
    get(tenantId: string, product: Product, coordinatorId: string): CoordinatorRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_coordinators
                 WHERE tenant_id = ? AND product = ? AND coordinator_id = ?`,
            )
            .get(tenantId, product, coordinatorId) as Record<string, unknown> | undefined;
        return raw ? coordRowFrom(raw) : null;
    }

    listByWorkspace(
        tenantId: string,
        product: Product,
        workspaceId: string,
        opts?: { includeDestroyed?: boolean },
    ): CoordinatorRow[] {
        ensureWorkspaceStore(product);
        const includeDestroyed = opts?.includeDestroyed === true;
        const rows = planeDb(product)
            .prepare(
                includeDestroyed
                    ? `SELECT * FROM wr_coordinators
                       WHERE tenant_id = ? AND product = ? AND workspace_id = ?
                       ORDER BY created_at DESC`
                    : `SELECT * FROM wr_coordinators
                       WHERE tenant_id = ? AND product = ? AND workspace_id = ?
                         AND state != 'destroyed'
                       ORDER BY created_at DESC`,
            )
            .all(tenantId, product, workspaceId) as Array<Record<string, unknown>>;
        return rows.map(coordRowFrom);
    }

    insert(row: CoordinatorRow): CoordinatorRow {
        ensureWorkspaceStore(row.product as Product);
        planeDb(row.product as Product)
            .prepare(
                `INSERT INTO wr_coordinators (
                    coordinator_id, workspace_id, tenant_id, product, owner_principal_id,
                    display_name, description, state, active_session_id, metadata_json,
                    fail_reason, created_at, updated_at, destroyed_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
            )
            .run(
                row.coordinator_id,
                row.workspace_id,
                row.tenant_id,
                row.product,
                row.owner_principal_id,
                row.display_name,
                row.description,
                row.state,
                row.active_session_id,
                row.metadata_json,
                row.fail_reason,
                row.created_at,
                row.updated_at,
                row.destroyed_at,
            );
        return row;
    }

    setState(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        state: CoordinatorState,
        patch: Parameters<CoordinatorStore["setState"]>[4] = {},
    ): CoordinatorRow {
        ensureWorkspaceStore(product);
        const now = nowIso();
        const sets = ["state = ?", "updated_at = ?"];
        const vals: unknown[] = [state, now];
        const map: Array<[keyof NonNullable<typeof patch>, string]> = [
            ["display_name", "display_name"],
            ["description", "description"],
            ["metadata_json", "metadata_json"],
            ["active_session_id", "active_session_id"],
            ["fail_reason", "fail_reason"],
            ["destroyed_at", "destroyed_at"],
        ];
        for (const [k, col] of map) {
            if (patch[k] !== undefined) {
                sets.push(`${col} = ?`);
                vals.push(patch[k]);
            }
        }
        vals.push(tenantId, product, coordinatorId);
        planeDb(product)
            .prepare(
                `UPDATE wr_coordinators SET ${sets.join(", ")}
                 WHERE tenant_id = ? AND product = ? AND coordinator_id = ?`,
            )
            .run(...vals);
        const row = this.get(tenantId, product, coordinatorId);
        if (!row) throw new WorkspaceError("not_found", "coordinator not found", 404);
        return row;
    }

    listRecoverableOnPlane(product: Product): CoordinatorRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_coordinators
                 WHERE product = ? AND state IN ('creating', 'coordinating')
                 ORDER BY created_at ASC`,
            )
            .all(product) as Array<Record<string, unknown>>;
        return rows.map(coordRowFrom);
    }

    insertSession(row: CoordinationSessionRow): CoordinationSessionRow {
        ensureWorkspaceStore(row.product as Product);
        planeDb(row.product as Product)
            .prepare(
                `INSERT INTO wr_coordination_sessions (
                    session_id, coordinator_id, workspace_id, tenant_id, product,
                    state, metadata_json, created_at, closed_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
            )
            .run(
                row.session_id,
                row.coordinator_id,
                row.workspace_id,
                row.tenant_id,
                row.product,
                row.state,
                row.metadata_json,
                row.created_at,
                row.closed_at,
            );
        return row;
    }

    getSession(
        tenantId: string,
        product: Product,
        sessionId: string,
    ): CoordinationSessionRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_coordination_sessions
                 WHERE tenant_id = ? AND product = ? AND session_id = ?`,
            )
            .get(tenantId, product, sessionId) as Record<string, unknown> | undefined;
        return raw ? sessionRowFrom(raw) : null;
    }

    closeSession(tenantId: string, product: Product, sessionId: string, state: string): void {
        ensureWorkspaceStore(product);
        planeDb(product)
            .prepare(
                `UPDATE wr_coordination_sessions
                 SET state = ?, closed_at = ?
                 WHERE tenant_id = ? AND product = ? AND session_id = ?`,
            )
            .run(state, nowIso(), tenantId, product, sessionId);
    }

    insertMember(row: CoordinationMemberRow): CoordinationMemberRow {
        ensureWorkspaceStore(row.product as Product);
        planeDb(row.product as Product)
            .prepare(
                `INSERT INTO wr_coordination_members (
                    member_id, session_id, coordinator_id, agent_id, workspace_id,
                    tenant_id, product, role, assigned_at, unassigned_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
            )
            .run(
                row.member_id,
                row.session_id,
                row.coordinator_id,
                row.agent_id,
                row.workspace_id,
                row.tenant_id,
                row.product,
                row.role,
                row.assigned_at,
                row.unassigned_at,
            );
        return row;
    }

    listActiveMembers(
        tenantId: string,
        product: Product,
        sessionId: string,
    ): CoordinationMemberRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_coordination_members
                 WHERE tenant_id = ? AND product = ? AND session_id = ?
                   AND unassigned_at IS NULL
                 ORDER BY assigned_at ASC`,
            )
            .all(tenantId, product, sessionId) as Array<Record<string, unknown>>;
        return rows.map(memberRowFrom);
    }

    getActiveMember(
        tenantId: string,
        product: Product,
        sessionId: string,
        agentId: string,
    ): CoordinationMemberRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_coordination_members
                 WHERE tenant_id = ? AND product = ? AND session_id = ? AND agent_id = ?
                   AND unassigned_at IS NULL`,
            )
            .get(tenantId, product, sessionId, agentId) as Record<string, unknown> | undefined;
        return raw ? memberRowFrom(raw) : null;
    }

    unassignMember(
        tenantId: string,
        product: Product,
        memberId: string,
    ): CoordinationMemberRow | null {
        ensureWorkspaceStore(product);
        const now = nowIso();
        planeDb(product)
            .prepare(
                `UPDATE wr_coordination_members SET unassigned_at = ?
                 WHERE tenant_id = ? AND product = ? AND member_id = ?
                   AND unassigned_at IS NULL`,
            )
            .run(now, tenantId, product, memberId);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_coordination_members
                 WHERE tenant_id = ? AND product = ? AND member_id = ?`,
            )
            .get(tenantId, product, memberId) as Record<string, unknown> | undefined;
        return raw ? memberRowFrom(raw) : null;
    }

    insertAssignment(row: AssignmentRow): AssignmentRow {
        ensureWorkspaceStore(row.product as Product);
        planeDb(row.product as Product)
            .prepare(
                `INSERT INTO wr_assignments (
                    assignment_id, coordinator_id, session_id, agent_id, workspace_id,
                    project_id, tenant_id, product, kind, task_id, recipe_ref, tool_ref,
                    pipeline_id, state, result_ref_json, metadata_json, fail_reason,
                    created_at, updated_at, completed_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
            )
            .run(
                row.assignment_id,
                row.coordinator_id,
                row.session_id,
                row.agent_id,
                row.workspace_id,
                row.project_id,
                row.tenant_id,
                row.product,
                row.kind,
                row.task_id,
                row.recipe_ref,
                row.tool_ref,
                row.pipeline_id,
                row.state,
                row.result_ref_json,
                row.metadata_json,
                row.fail_reason,
                row.created_at,
                row.updated_at,
                row.completed_at,
            );
        return row;
    }

    getAssignment(
        tenantId: string,
        product: Product,
        assignmentId: string,
    ): AssignmentRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_assignments
                 WHERE tenant_id = ? AND product = ? AND assignment_id = ?`,
            )
            .get(tenantId, product, assignmentId) as Record<string, unknown> | undefined;
        return raw ? assignmentRowFrom(raw) : null;
    }

    listAssignments(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): AssignmentRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_assignments
                 WHERE tenant_id = ? AND product = ? AND coordinator_id = ?
                 ORDER BY created_at DESC`,
            )
            .all(tenantId, product, coordinatorId) as Array<Record<string, unknown>>;
        return rows.map(assignmentRowFrom);
    }

    setAssignmentState(
        tenantId: string,
        product: Product,
        assignmentId: string,
        state: AssignmentState,
        patch: Parameters<CoordinatorStore["setAssignmentState"]>[4] = {},
    ): AssignmentRow {
        ensureWorkspaceStore(product);
        const now = nowIso();
        const sets = ["state = ?", "updated_at = ?"];
        const vals: unknown[] = [state, now];
        const map: Array<[keyof NonNullable<typeof patch>, string]> = [
            ["task_id", "task_id"],
            ["pipeline_id", "pipeline_id"],
            ["result_ref_json", "result_ref_json"],
            ["metadata_json", "metadata_json"],
            ["fail_reason", "fail_reason"],
            ["completed_at", "completed_at"],
        ];
        for (const [k, col] of map) {
            if (patch[k] !== undefined) {
                sets.push(`${col} = ?`);
                vals.push(patch[k]);
            }
        }
        vals.push(tenantId, product, assignmentId);
        planeDb(product)
            .prepare(
                `UPDATE wr_assignments SET ${sets.join(", ")}
                 WHERE tenant_id = ? AND product = ? AND assignment_id = ?`,
            )
            .run(...vals);
        const row = this.getAssignment(tenantId, product, assignmentId);
        if (!row) throw new WorkspaceError("not_found", "assignment not found", 404);
        return row;
    }

    listStickyAssignmentsOnPlane(product: Product): AssignmentRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_assignments
                 WHERE product = ? AND state IN ('dispatched', 'running')
                 ORDER BY created_at ASC`,
            )
            .all(product) as Array<Record<string, unknown>>;
        return rows.map(assignmentRowFrom);
    }

    appendAudit(row: CoordinationAuditRow): void {
        ensureWorkspaceStore(row.product as Product);
        planeDb(row.product as Product)
            .prepare(
                `INSERT INTO wr_coordination_audit (
                    audit_id, coordinator_id, workspace_id, tenant_id, product,
                    action, from_state, to_state, principal_id, detail_json, created_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
            )
            .run(
                row.audit_id,
                row.coordinator_id,
                row.workspace_id,
                row.tenant_id,
                row.product,
                row.action,
                row.from_state,
                row.to_state,
                row.principal_id,
                row.detail_json,
                row.created_at,
            );
    }

    listAudit(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): CoordinationAuditRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_coordination_audit
                 WHERE tenant_id = ? AND product = ? AND coordinator_id = ?
                 ORDER BY created_at ASC`,
            )
            .all(tenantId, product, coordinatorId) as Array<Record<string, unknown>>;
        return rows.map((raw) => ({
            audit_id: String(raw.audit_id),
            coordinator_id: String(raw.coordinator_id),
            workspace_id: String(raw.workspace_id),
            tenant_id: String(raw.tenant_id),
            product: String(raw.product),
            action: String(raw.action),
            from_state: raw.from_state == null ? null : String(raw.from_state),
            to_state: raw.to_state == null ? null : String(raw.to_state),
            principal_id: String(raw.principal_id),
            detail_json: String(raw.detail_json ?? "{}"),
            created_at: String(raw.created_at),
        }));
    }
}

let store: CoordinatorStore | null = null;

export function getCoordinatorStore(): CoordinatorStore {
    if (!store) store = new SqliteCoordinatorStore();
    return store;
}

export function _resetCoordinatorStoreForTests(): void {
    store = null;
}

function audit(
    row: CoordinatorRow,
    action: string,
    principalId: string,
    from: CoordinatorState | null,
    to: CoordinatorState | null,
    detail: Record<string, unknown> = {},
): void {
    getCoordinatorStore().appendAudit({
        audit_id: `caud_${randomUUID().replace(/-/g, "").slice(0, 24)}`,
        coordinator_id: row.coordinator_id,
        workspace_id: row.workspace_id,
        tenant_id: row.tenant_id,
        product: row.product,
        action,
        from_state: from,
        to_state: to,
        principal_id: principalId,
        detail_json: JSON.stringify(detail),
        created_at: nowIso(),
    });
}

export type CoordinatorProgress = {
    tasks: Record<string, number>;
    assignments: Record<string, number>;
    workers: Array<{
        agent_id: string;
        agent_state: string | null;
        task_counts: Record<string, number>;
    }>;
    results: Array<{
        assignment_id: string;
        agent_id: string;
        task_id: string | null;
        pipeline_id: string | null;
        result_ref: Record<string, unknown>;
    }>;
};

export interface CoordinatorRuntime {
    create(input: {
        tenantId: string;
        product: Product;
        workspaceId: string;
        ownerPrincipalId: string;
        displayName: string;
        description?: string;
        metadata?: Record<string, unknown>;
    }): Promise<CoordinatorRow>;
    get(tenantId: string, product: Product, coordinatorId: string): CoordinatorRow | null;
    list(
        tenantId: string,
        product: Product,
        workspaceId: string,
        opts?: { includeDestroyed?: boolean },
    ): CoordinatorRow[];
    patch(input: {
        tenantId: string;
        product: Product;
        coordinatorId: string;
        principalId: string;
        displayName?: string;
        description?: string;
        metadata?: Record<string, unknown>;
    }): Promise<CoordinatorRow>;
    destroy(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        principalId: string,
    ): Promise<CoordinatorRow>;
    start(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        principalId: string,
    ): Promise<{ coordinator: CoordinatorRow; session: CoordinationSessionRow }>;
    pause(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        principalId: string,
    ): Promise<CoordinatorRow>;
    resume(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        principalId: string,
    ): Promise<CoordinatorRow>;
    complete(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        principalId: string,
    ): Promise<CoordinatorRow>;
    assign(input: {
        tenantId: string;
        product: Product;
        coordinatorId: string;
        principalId: string;
        agentId: string;
        kind?: AssignmentKind | "worker";
        projectId?: string;
        recipeRef?: string | null;
        toolRef?: string | null;
        displayName?: string;
        message?: string;
        locale?: string;
        env?: NodeJS.ProcessEnv;
        fetchImpl?: typeof fetch;
    }): Promise<{
        coordinator: CoordinatorRow;
        member: CoordinationMemberRow;
        assignment: AssignmentRow | null;
        pipeline: ReturnType<typeof pipelinePublicJson> | null;
        task: ReturnType<typeof taskPublicJson> | null;
    }>;
    unassign(input: {
        tenantId: string;
        product: Product;
        coordinatorId: string;
        principalId: string;
        agentId: string;
    }): Promise<{ coordinator: CoordinatorRow; member: CoordinationMemberRow }>;
    listWorkers(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): Array<{
        member: CoordinationMemberRow;
        agent: ReturnType<typeof agentPublicJson> | null;
    }>;
    progress(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): CoordinatorProgress;
    cancel(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        principalId: string,
    ): Promise<CoordinatorRow>;
    listAudit(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): CoordinationAuditRow[];
    listAssignments(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): AssignmentRow[];
}

class CoordinatorRuntimeImpl implements CoordinatorRuntime {
    private readonly store: CoordinatorStore;
    private readonly events: ReturnType<typeof getWorkspaceEventBus>;

    constructor(
        storeInst: CoordinatorStore = getCoordinatorStore(),
        events: ReturnType<typeof getWorkspaceEventBus> = getWorkspaceEventBus(),
    ) {
        this.store = storeInst;
        this.events = events;
    }

    get(tenantId: string, product: Product, coordinatorId: string): CoordinatorRow | null {
        return this.store.get(tenantId, product, coordinatorId);
    }

    list(
        tenantId: string,
        product: Product,
        workspaceId: string,
        opts?: { includeDestroyed?: boolean },
    ): CoordinatorRow[] {
        return this.store.listByWorkspace(tenantId, product, workspaceId, opts);
    }

    listAudit(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): CoordinationAuditRow[] {
        return this.store.listAudit(tenantId, product, coordinatorId);
    }

    listAssignments(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): AssignmentRow[] {
        return this.store.listAssignments(tenantId, product, coordinatorId);
    }

    async create(input: {
        tenantId: string;
        product: Product;
        workspaceId: string;
        ownerPrincipalId: string;
        displayName: string;
        description?: string;
        metadata?: Record<string, unknown>;
    }): Promise<CoordinatorRow> {
        const ws = getWorkspaceRegistry().get(input.tenantId, input.product, input.workspaceId);
        if (!ws || ws.state === "destroyed" || ws.state === "closed") {
            throw new WorkspaceError("not_found", "workspace not found", 404);
        }
        if (ws.state !== "open" && ws.state !== "running" && ws.state !== "suspended") {
            throw new WorkspaceError(
                "invalid_state",
                "coordinator requires an open/running/suspended workspace",
                409,
            );
        }
        const displayName = input.displayName.trim();
        if (!displayName) {
            throw new WorkspaceError("invalid_name", "display_name required");
        }

        ensureWorkspaceStore(input.product);
        const coordinatorId = `crd_${randomUUID().replace(/-/g, "").slice(0, 24)}`;
        const now = nowIso();
        this.store.insert({
            coordinator_id: coordinatorId,
            workspace_id: input.workspaceId,
            tenant_id: input.tenantId,
            product: input.product,
            owner_principal_id: input.ownerPrincipalId,
            display_name: displayName,
            description: input.description?.trim() || "",
            state: "creating",
            active_session_id: null,
            metadata_json: JSON.stringify(input.metadata ?? {}),
            fail_reason: null,
            created_at: now,
            updated_at: now,
            destroyed_at: null,
        });

        return withCoordinatorLock(input.tenantId, input.product, coordinatorId, async () => {
            const idle = this.store.setState(
                input.tenantId,
                input.product,
                coordinatorId,
                "idle",
                { fail_reason: null },
            );
            audit(idle, "created", input.ownerPrincipalId, "creating", "idle");
            this.events.emit(
                input.tenantId,
                input.product,
                input.workspaceId,
                "coordinator_created",
                {
                    coordinator_id: coordinatorId,
                    workspace_id: input.workspaceId,
                },
            );
            return idle;
        });
    }

    async patch(input: {
        tenantId: string;
        product: Product;
        coordinatorId: string;
        principalId: string;
        displayName?: string;
        description?: string;
        metadata?: Record<string, unknown>;
    }): Promise<CoordinatorRow> {
        return withCoordinatorLock(
            input.tenantId,
            input.product,
            input.coordinatorId,
            async () => {
                const row = this.require(input.tenantId, input.product, input.coordinatorId);
                if (
                    row.state === "destroyed" ||
                    row.state === "cancelled" ||
                    row.state === "completed" ||
                    row.state === "failed"
                ) {
                    throw new WorkspaceError(
                        "invalid_state",
                        `cannot patch coordinator in ${row.state}`,
                        409,
                    );
                }
                const patch: Parameters<CoordinatorStore["setState"]>[4] = {};
                if (input.displayName !== undefined) {
                    const name = input.displayName.trim();
                    if (!name) throw new WorkspaceError("invalid_name", "display_name required");
                    patch.display_name = name;
                }
                if (input.description !== undefined) {
                    patch.description = input.description.trim();
                }
                if (input.metadata !== undefined) {
                    patch.metadata_json = JSON.stringify(input.metadata);
                }
                const updated = this.store.setState(
                    input.tenantId,
                    input.product,
                    input.coordinatorId,
                    row.state,
                    patch,
                );
                audit(updated, "patched", input.principalId, row.state, row.state, {
                    keys: Object.keys(patch),
                });
                return updated;
            },
        );
    }

    async destroy(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        principalId: string,
    ): Promise<CoordinatorRow> {
        return withCoordinatorLock(tenantId, product, coordinatorId, async () => {
            const row = this.require(tenantId, product, coordinatorId);
            if (row.state === "destroyed") return row;
            if (row.state === "coordinating" || row.state === "paused") {
                throw new WorkspaceError(
                    "invalid_state",
                    "cancel coordination before destroy",
                    409,
                );
            }
            assertCoordinatorTransition(row.state, "destroyed");
            if (row.active_session_id) {
                this.store.closeSession(tenantId, product, row.active_session_id, "destroyed");
            }
            const destroyed = this.store.setState(tenantId, product, coordinatorId, "destroyed", {
                destroyed_at: nowIso(),
                active_session_id: null,
            });
            audit(destroyed, "destroyed", principalId, row.state, "destroyed");
            return destroyed;
        });
    }

    async start(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        principalId: string,
    ): Promise<{ coordinator: CoordinatorRow; session: CoordinationSessionRow }> {
        return withCoordinatorLock(tenantId, product, coordinatorId, async () => {
            const row = this.require(tenantId, product, coordinatorId);
            const from = row.state;
            if (from !== "idle" && from !== "paused") {
                throw new IllegalCoordinatorTransitionError(from, "coordinating");
            }
            assertCoordinatorTransition(from, "coordinating");

            let session: CoordinationSessionRow;
            if (from === "paused" && row.active_session_id) {
                const existing = this.store.getSession(tenantId, product, row.active_session_id);
                if (!existing || existing.closed_at) {
                    throw new WorkspaceError(
                        "invalid_state",
                        "paused coordinator missing open session",
                        409,
                    );
                }
                session = existing;
            } else {
                const now = nowIso();
                session = this.store.insertSession({
                    session_id: `css_${randomUUID().replace(/-/g, "").slice(0, 24)}`,
                    coordinator_id: coordinatorId,
                    workspace_id: row.workspace_id,
                    tenant_id: tenantId,
                    product,
                    state: "open",
                    metadata_json: "{}",
                    created_at: now,
                    closed_at: null,
                });
            }

            const coordinating = this.store.setState(tenantId, product, coordinatorId, "coordinating", {
                active_session_id: session.session_id,
                fail_reason: null,
            });
            audit(coordinating, "started", principalId, from, "coordinating", {
                session_id: session.session_id,
            });
            this.events.emit(tenantId, product, row.workspace_id, "coordinator_started", {
                coordinator_id: coordinatorId,
                session_id: session.session_id,
            });
            if (from === "idle") {
                this.events.emit(tenantId, product, row.workspace_id, "coordination_started", {
                    coordinator_id: coordinatorId,
                    session_id: session.session_id,
                });
            }
            return { coordinator: coordinating, session };
        });
    }

    async pause(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        principalId: string,
    ): Promise<CoordinatorRow> {
        return withCoordinatorLock(tenantId, product, coordinatorId, async () => {
            const row = this.require(tenantId, product, coordinatorId);
            assertCoordinatorTransition(row.state, "paused");
            const paused = this.store.setState(tenantId, product, coordinatorId, "paused");
            audit(paused, "paused", principalId, row.state, "paused");
            return paused;
        });
    }

    async resume(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        principalId: string,
    ): Promise<CoordinatorRow> {
        const out = await this.start(tenantId, product, coordinatorId, principalId);
        return out.coordinator;
    }

    async complete(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        principalId: string,
    ): Promise<CoordinatorRow> {
        return withCoordinatorLock(tenantId, product, coordinatorId, async () => {
            const row = this.require(tenantId, product, coordinatorId);
            assertCoordinatorTransition(row.state, "completed");
            if (row.active_session_id) {
                this.store.closeSession(tenantId, product, row.active_session_id, "completed");
            }
            const completed = this.store.setState(tenantId, product, coordinatorId, "completed", {
                active_session_id: null,
            });
            audit(completed, "completed", principalId, row.state, "completed");
            this.events.emit(tenantId, product, row.workspace_id, "coordination_completed", {
                coordinator_id: coordinatorId,
            });
            return completed;
        });
    }

    private require(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): CoordinatorRow {
        const row = this.store.get(tenantId, product, coordinatorId);
        if (!row || row.state === "destroyed") {
            throw new WorkspaceError("not_found", "coordinator not found", 404);
        }
        return row;
    }

    private requireOpenSession(row: CoordinatorRow): CoordinationSessionRow {
        if (!row.active_session_id) {
            throw new WorkspaceError(
                "invalid_state",
                "coordination session required (start coordinator first)",
                409,
            );
        }
        const session = this.store.getSession(
            row.tenant_id,
            row.product as Product,
            row.active_session_id,
        );
        if (!session || session.closed_at) {
            throw new WorkspaceError("invalid_state", "coordination session is closed", 409);
        }
        return session;
    }

    private ensureMember(
        row: CoordinatorRow,
        session: CoordinationSessionRow,
        agentId: string,
        principalId: string,
    ): CoordinationMemberRow {
        const existing = this.store.getActiveMember(
            row.tenant_id,
            row.product as Product,
            session.session_id,
            agentId,
        );
        if (existing) return existing;

        const agent = getAgentRegistry().get(
            row.tenant_id,
            row.product as Product,
            agentId,
        );
        if (!agent || agent.state === "destroyed") {
            throw new WorkspaceError("not_found", "agent not found", 404);
        }
        if (agent.workspace_id !== row.workspace_id) {
            throw new WorkspaceError(
                "invalid_agent",
                "worker agent must belong to the coordinator workspace",
                409,
            );
        }

        const member = this.store.insertMember({
            member_id: `cmem_${randomUUID().replace(/-/g, "").slice(0, 24)}`,
            session_id: session.session_id,
            coordinator_id: row.coordinator_id,
            agent_id: agentId,
            workspace_id: row.workspace_id,
            tenant_id: row.tenant_id,
            product: row.product,
            role: "worker",
            assigned_at: nowIso(),
            unassigned_at: null,
        });
        audit(row, "worker_assigned", principalId, row.state, row.state, {
            agent_id: agentId,
            member_id: member.member_id,
            session_id: session.session_id,
        });
        this.events.emit(
            row.tenant_id,
            row.product as Product,
            row.workspace_id,
            "worker_assigned",
            {
                coordinator_id: row.coordinator_id,
                agent_id: agentId,
                session_id: session.session_id,
            },
        );
        return member;
    }

    async assign(input: {
        tenantId: string;
        product: Product;
        coordinatorId: string;
        principalId: string;
        agentId: string;
        kind?: AssignmentKind | "worker";
        projectId?: string;
        recipeRef?: string | null;
        toolRef?: string | null;
        displayName?: string;
        message?: string;
        locale?: string;
        env?: NodeJS.ProcessEnv;
        fetchImpl?: typeof fetch;
    }): Promise<{
        coordinator: CoordinatorRow;
        member: CoordinationMemberRow;
        assignment: AssignmentRow | null;
        pipeline: ReturnType<typeof pipelinePublicJson> | null;
        task: ReturnType<typeof taskPublicJson> | null;
    }> {
        return withCoordinatorLock(
            input.tenantId,
            input.product,
            input.coordinatorId,
            async () => {
                const row = this.require(input.tenantId, input.product, input.coordinatorId);
                if (row.state !== "coordinating" && row.state !== "paused") {
                    throw new WorkspaceError(
                        "invalid_state",
                        "assign requires coordinating or paused coordinator",
                        409,
                    );
                }
                const session = this.requireOpenSession(row);
                const member = this.ensureMember(
                    row,
                    session,
                    input.agentId,
                    input.principalId,
                );

                const kind = input.kind ?? "worker";
                if (kind === "worker") {
                    return {
                        coordinator: row,
                        member,
                        assignment: null,
                        pipeline: null,
                        task: null,
                    };
                }

                const projectId = input.projectId?.trim();
                if (!projectId) {
                    throw new WorkspaceError("invalid_project", "project_id required", 400);
                }
                const project = getProjectRegistry().get(
                    input.tenantId,
                    input.product,
                    projectId,
                );
                if (!project || project.state === "destroyed") {
                    throw new WorkspaceError("not_found", "project not found", 404);
                }
                if (project.workspace_id !== row.workspace_id) {
                    throw new WorkspaceError(
                        "invalid_project",
                        "project must belong to coordinator workspace",
                        409,
                    );
                }
                const agent = getAgentRegistry().get(
                    input.tenantId,
                    input.product,
                    input.agentId,
                );
                if (!agent || agent.project_id !== projectId) {
                    throw new WorkspaceError(
                        "invalid_agent",
                        "worker agent must belong to the assignment project",
                        409,
                    );
                }

                let recipeRef = input.recipeRef ?? null;
                if (kind === "recipe" || kind === "task") {
                    if (!recipeRef || !isRegisteredRecipeId(recipeRef)) {
                        throw new WorkspaceError(
                            "invalid_recipe",
                            "registered recipe_ref required for task/recipe assignment",
                            400,
                        );
                    }
                }

                const now = nowIso();
                let assignment = this.store.insertAssignment({
                    assignment_id: `asn_${randomUUID().replace(/-/g, "").slice(0, 24)}`,
                    coordinator_id: row.coordinator_id,
                    session_id: session.session_id,
                    agent_id: input.agentId,
                    workspace_id: row.workspace_id,
                    project_id: projectId,
                    tenant_id: input.tenantId,
                    product: input.product,
                    kind,
                    task_id: null,
                    recipe_ref: recipeRef,
                    tool_ref: input.toolRef ?? null,
                    pipeline_id: null,
                    state: "pending",
                    result_ref_json: "{}",
                    metadata_json: JSON.stringify({
                        display_name: input.displayName ?? null,
                    }),
                    fail_reason: null,
                    created_at: now,
                    updated_at: now,
                    completed_at: null,
                });
                audit(row, "assignment_created", input.principalId, row.state, row.state, {
                    assignment_id: assignment.assignment_id,
                    kind,
                    agent_id: input.agentId,
                });

                if (kind === "project") {
                    return {
                        coordinator: row,
                        member,
                        assignment,
                        pipeline: null,
                        task: null,
                    };
                }

                // Dispatch: Scheduler → Execution Pipeline → Worker (never tools directly).
                const task = await getWorkspaceScheduler().create({
                    tenantId: input.tenantId,
                    product: input.product,
                    projectId,
                    ownerPrincipalId: input.principalId,
                    displayName:
                        (input.displayName ?? "").trim() ||
                        `coord:${row.coordinator_id}:${kind}`,
                    agentId: input.agentId,
                    recipeRef,
                    toolRef: input.toolRef ?? null,
                    metadata: {
                        coordinator_id: row.coordinator_id,
                        assignment_id: assignment.assignment_id,
                        session_id: session.session_id,
                    },
                });

                assignment = this.store.setAssignmentState(
                    input.tenantId,
                    input.product,
                    assignment.assignment_id,
                    "dispatched",
                    { task_id: task.task_id },
                );

                let pipelineJson: ReturnType<typeof pipelinePublicJson> | null = null;
                try {
                    assignment = this.store.setAssignmentState(
                        input.tenantId,
                        input.product,
                        assignment.assignment_id,
                        "running",
                    );
                    const out = await getExecutionPipeline().run({
                        tenantId: input.tenantId,
                        product: input.product,
                        taskId: task.task_id,
                        principalId: input.principalId,
                        message: input.message,
                        locale: input.locale,
                        env: input.env,
                        fetchImpl: input.fetchImpl,
                    });
                    const resultRef = {
                        pipeline_id: out.pipeline.pipeline_id,
                        task_id: task.task_id,
                        recipe_run_id: out.recipe_run_id,
                        tool_invocation_id: out.tool_invocation_id,
                        sil_run_id: out.sil_run_id,
                    };
                    assignment = this.store.setAssignmentState(
                        input.tenantId,
                        input.product,
                        assignment.assignment_id,
                        "completed",
                        {
                            pipeline_id: out.pipeline.pipeline_id,
                            result_ref_json: JSON.stringify(resultRef),
                            completed_at: nowIso(),
                        },
                    );
                    pipelineJson = pipelinePublicJson(out.pipeline);
                    audit(row, "assignment_completed", input.principalId, row.state, row.state, {
                        assignment_id: assignment.assignment_id,
                        ...resultRef,
                    });
                } catch (err) {
                    const reason =
                        err instanceof WorkspaceError
                            ? err.message
                            : err instanceof Error
                              ? err.message
                              : "dispatch failed";
                    assignment = this.store.setAssignmentState(
                        input.tenantId,
                        input.product,
                        assignment.assignment_id,
                        "failed",
                        {
                            fail_reason: reason,
                            completed_at: nowIso(),
                        },
                    );
                    audit(row, "assignment_failed", input.principalId, row.state, row.state, {
                        assignment_id: assignment.assignment_id,
                        reason,
                    });
                    throw err;
                }

                return {
                    coordinator: row,
                    member,
                    assignment,
                    pipeline: pipelineJson,
                    task: taskPublicJson(task),
                };
            },
        );
    }

    async unassign(input: {
        tenantId: string;
        product: Product;
        coordinatorId: string;
        principalId: string;
        agentId: string;
    }): Promise<{ coordinator: CoordinatorRow; member: CoordinationMemberRow }> {
        return withCoordinatorLock(
            input.tenantId,
            input.product,
            input.coordinatorId,
            async () => {
                const row = this.require(input.tenantId, input.product, input.coordinatorId);
                const session = this.requireOpenSession(row);
                const member = this.store.getActiveMember(
                    input.tenantId,
                    input.product,
                    session.session_id,
                    input.agentId,
                );
                if (!member) {
                    throw new WorkspaceError("not_found", "worker not assigned", 404);
                }

                // Cancel in-flight assignments for this worker via pipeline (not tools).
                const assignments = this.store
                    .listAssignments(input.tenantId, input.product, input.coordinatorId)
                    .filter(
                        (a) =>
                            a.agent_id === input.agentId &&
                            (a.state === "pending" ||
                                a.state === "dispatched" ||
                                a.state === "running"),
                    );
                for (const a of assignments) {
                    if (a.pipeline_id) {
                        try {
                            await getExecutionPipeline().cancel(
                                input.tenantId,
                                input.product,
                                a.pipeline_id,
                                input.principalId,
                            );
                        } catch {
                            /* already terminal */
                        }
                    }
                    this.store.setAssignmentState(
                        input.tenantId,
                        input.product,
                        a.assignment_id,
                        "cancelled",
                        { completed_at: nowIso() },
                    );
                }

                const updated = this.store.unassignMember(
                    input.tenantId,
                    input.product,
                    member.member_id,
                );
                if (!updated) {
                    throw new WorkspaceError("not_found", "worker not assigned", 404);
                }
                audit(row, "worker_unassigned", input.principalId, row.state, row.state, {
                    agent_id: input.agentId,
                    member_id: member.member_id,
                });
                this.events.emit(
                    input.tenantId,
                    input.product,
                    row.workspace_id,
                    "worker_unassigned",
                    {
                        coordinator_id: row.coordinator_id,
                        agent_id: input.agentId,
                        session_id: session.session_id,
                    },
                );
                return { coordinator: row, member: updated };
            },
        );
    }

    listWorkers(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): Array<{
        member: CoordinationMemberRow;
        agent: ReturnType<typeof agentPublicJson> | null;
    }> {
        const row = this.require(tenantId, product, coordinatorId);
        if (!row.active_session_id) return [];
        const members = this.store.listActiveMembers(
            tenantId,
            product,
            row.active_session_id,
        );
        return members.map((member) => {
            const agent = getAgentRegistry().get(tenantId, product, member.agent_id);
            return {
                member,
                agent: agent ? agentPublicJson(agent) : null,
            };
        });
    }

    progress(
        tenantId: string,
        product: Product,
        coordinatorId: string,
    ): CoordinatorProgress {
        const row = this.require(tenantId, product, coordinatorId);
        const workers = this.listWorkers(tenantId, product, coordinatorId);
        const agentIds = workers.map((w) => w.member.agent_id);

        const taskCounts: Record<string, number> = {
            queued: 0,
            running: 0,
            paused: 0,
            completed: 0,
            failed: 0,
            cancelled: 0,
            waiting: 0,
            retry_wait: 0,
        };
        const workerDetails: CoordinatorProgress["workers"] = [];

        ensureWorkspaceStore(product);
        if (agentIds.length > 0) {
            const placeholders = agentIds.map(() => "?").join(",");
            const rows = planeDb(product)
                .prepare(
                    `SELECT agent_id, state, COUNT(*) AS n FROM wr_tasks
                     WHERE tenant_id = ? AND product = ? AND workspace_id = ?
                       AND agent_id IN (${placeholders})
                     GROUP BY agent_id, state`,
                )
                .all(tenantId, product, row.workspace_id, ...agentIds) as Array<{
                agent_id: string;
                state: string;
                n: number;
            }>;

            const byAgent = new Map<string, Record<string, number>>();
            for (const id of agentIds) byAgent.set(id, {});
            for (const r of rows) {
                const bucket = byAgent.get(r.agent_id) ?? {};
                bucket[r.state] = Number(r.n);
                byAgent.set(r.agent_id, bucket);
                if (r.state in taskCounts) {
                    taskCounts[r.state] += Number(r.n);
                }
            }
            for (const w of workers) {
                workerDetails.push({
                    agent_id: w.member.agent_id,
                    agent_state:
                        typeof w.agent?.state === "string" ? (w.agent.state as string) : null,
                    task_counts: byAgent.get(w.member.agent_id) ?? {},
                });
            }
        }

        const assignments = this.store.listAssignments(tenantId, product, coordinatorId);
        const assignmentCounts: Record<string, number> = {};
        for (const s of ASSIGNMENT_STATES) assignmentCounts[s] = 0;
        const results: CoordinatorProgress["results"] = [];
        for (const a of assignments) {
            assignmentCounts[a.state] = (assignmentCounts[a.state] ?? 0) + 1;
            if (a.state === "completed") {
                let result_ref: Record<string, unknown> = {};
                try {
                    const parsed = JSON.parse(a.result_ref_json);
                    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
                        result_ref = parsed;
                    }
                } catch {
                    result_ref = {};
                }
                results.push({
                    assignment_id: a.assignment_id,
                    agent_id: a.agent_id,
                    task_id: a.task_id,
                    pipeline_id: a.pipeline_id,
                    result_ref,
                });
            }
        }

        return {
            tasks: taskCounts,
            assignments: assignmentCounts,
            workers: workerDetails,
            results,
        };
    }

    async cancel(
        tenantId: string,
        product: Product,
        coordinatorId: string,
        principalId: string,
    ): Promise<CoordinatorRow> {
        return withCoordinatorLock(tenantId, product, coordinatorId, async () => {
            const row = this.require(tenantId, product, coordinatorId);
            if (row.state === "cancelled") return row;
            assertCoordinatorTransition(row.state, "cancelled");

            const assignments = this.store
                .listAssignments(tenantId, product, coordinatorId)
                .filter(
                    (a) =>
                        a.state === "pending" ||
                        a.state === "dispatched" ||
                        a.state === "running",
                );

            for (const a of assignments) {
                if (a.pipeline_id) {
                    try {
                        await getExecutionPipeline().cancel(
                            tenantId,
                            product,
                            a.pipeline_id,
                            principalId,
                        );
                    } catch {
                        /* already terminal */
                    }
                } else if (a.task_id) {
                    try {
                        await getWorkspaceScheduler().cancel(
                            tenantId,
                            product,
                            a.task_id,
                            principalId,
                        );
                    } catch {
                        /* scheduler may not expose cancel or already terminal */
                    }
                }
                this.store.setAssignmentState(tenantId, product, a.assignment_id, "cancelled", {
                    completed_at: nowIso(),
                });
            }

            // Cancel assigned workers that are still running (WR-3 lifecycle).
            if (row.active_session_id) {
                const members = this.store.listActiveMembers(
                    tenantId,
                    product,
                    row.active_session_id,
                );
                for (const m of members) {
                    const agent = getAgentRegistry().get(tenantId, product, m.agent_id);
                    if (
                        agent &&
                        (agent.state === "running" ||
                            agent.state === "checkpointing" ||
                            agent.state === "paused")
                    ) {
                        try {
                            await getAgentLifecycle().cancel(
                                tenantId,
                                product,
                                m.agent_id,
                                principalId,
                            );
                        } catch {
                            /* already terminal / illegal */
                        }
                    }
                    this.store.unassignMember(tenantId, product, m.member_id);
                }
                this.store.closeSession(tenantId, product, row.active_session_id, "cancelled");
            }

            const cancelled = this.store.setState(tenantId, product, coordinatorId, "cancelled", {
                active_session_id: null,
            });
            audit(cancelled, "cancelled", principalId, row.state, "cancelled");
            this.events.emit(tenantId, product, row.workspace_id, "coordination_cancelled", {
                coordinator_id: coordinatorId,
            });
            return cancelled;
        });
    }
}

let runtime: CoordinatorRuntime | null = null;

export function getCoordinatorRuntime(): CoordinatorRuntime {
    if (!runtime) runtime = new CoordinatorRuntimeImpl();
    return runtime;
}

export function _resetCoordinatorRuntimeForTests(): void {
    runtime = null;
}

/** Boot recovery: sticky coordinating → paused; creating → failed; sticky assignments → failed. Never auto-resume workers. */
export function recoverCoordinatorsOnBoot(): number {
    const cstore = getCoordinatorStore();
    const events = getWorkspaceEventBus();
    let n = 0;
    for (const product of ["corporate", "education", "factory"] as Product[]) {
        let sticky: CoordinatorRow[] = [];
        try {
            sticky = cstore.listRecoverableOnPlane(product);
        } catch {
            continue;
        }
        for (const r of sticky) {
            const prod = r.product as Product;
            if (r.state === "coordinating") {
                try {
                    assertCoordinatorTransition(r.state, "paused");
                } catch {
                    continue;
                }
                cstore.setState(r.tenant_id, prod, r.coordinator_id, "paused");
                cstore.appendAudit({
                    audit_id: `caud_${randomUUID().replace(/-/g, "").slice(0, 24)}`,
                    coordinator_id: r.coordinator_id,
                    workspace_id: r.workspace_id,
                    tenant_id: r.tenant_id,
                    product: r.product,
                    action: "boot_recovery",
                    from_state: "coordinating",
                    to_state: "paused",
                    principal_id: "system",
                    detail_json: JSON.stringify({ reason: "boot_recovery_no_auto_resume" }),
                    created_at: nowIso(),
                });
                n += 1;
            } else if (r.state === "creating") {
                try {
                    assertCoordinatorTransition(r.state, "failed");
                } catch {
                    continue;
                }
                cstore.setState(r.tenant_id, prod, r.coordinator_id, "failed", {
                    fail_reason: "boot_recovery_stuck_creating",
                });
                cstore.appendAudit({
                    audit_id: `caud_${randomUUID().replace(/-/g, "").slice(0, 24)}`,
                    coordinator_id: r.coordinator_id,
                    workspace_id: r.workspace_id,
                    tenant_id: r.tenant_id,
                    product: r.product,
                    action: "boot_recovery",
                    from_state: "creating",
                    to_state: "failed",
                    principal_id: "system",
                    detail_json: JSON.stringify({ reason: "boot_recovery_stuck_creating" }),
                    created_at: nowIso(),
                });
                events.emit(r.tenant_id, prod, r.workspace_id, "coordination_failed", {
                    coordinator_id: r.coordinator_id,
                    reason: "boot_recovery_stuck_creating",
                });
                n += 1;
            }
        }

        let stickyAsn: AssignmentRow[] = [];
        try {
            stickyAsn = cstore.listStickyAssignmentsOnPlane(product);
        } catch {
            continue;
        }
        for (const a of stickyAsn) {
            if (!STICKY_ASSIGNMENT.has(a.state)) continue;
            cstore.setAssignmentState(a.tenant_id, a.product as Product, a.assignment_id, "failed", {
                fail_reason: "boot_recovery_no_auto_resume",
                completed_at: nowIso(),
            });
            cstore.appendAudit({
                audit_id: `caud_${randomUUID().replace(/-/g, "").slice(0, 24)}`,
                coordinator_id: a.coordinator_id,
                workspace_id: a.workspace_id,
                tenant_id: a.tenant_id,
                product: a.product,
                action: "assignment_boot_recovery",
                from_state: a.state,
                to_state: "failed",
                principal_id: "system",
                detail_json: JSON.stringify({
                    assignment_id: a.assignment_id,
                    reason: "boot_recovery_no_auto_resume",
                }),
                created_at: nowIso(),
            });
            n += 1;
        }
    }
    return n;
}
