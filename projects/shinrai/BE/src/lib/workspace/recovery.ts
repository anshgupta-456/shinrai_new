/**
 * WR-1 restart / recovery policy.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * On Core boot (flag on): invalidate sessions; sticky `running`/`restoring` →
 * `suspended` (or `open` when already drained); corrupt → `failed`.
 * Does NOT auto-resume SIL runs.
 */
import type { Product } from "../product.ts";
import { getWorkspaceRegistry } from "./registry.ts";
import { getWorkspaceSessionManager } from "./session.ts";
import { getWorkspaceEventBus } from "./events.ts";
import { getProjectRegistry } from "./projects.ts";
import {
    getAgentRegistry,
    getAgentSessionManager,
} from "./agents.ts";
import {
    getTaskRegistry,
} from "./scheduler.ts";
import { recoverRecipeRunsOnBoot } from "./recipeRuntime.ts";
import { recoverToolInvocationsOnBoot } from "./toolRuntime.ts";
import { recoverPipelinesOnBoot } from "./executionPipeline.ts";
import { recoverCoordinatorsOnBoot } from "./coordinators.ts";
import type { WorkspaceRow, WorkspaceState } from "./types.ts";

const PLANES: Product[] = ["corporate", "education", "factory"];

export type RecoveryReport = {
    scanned: number;
    suspended: number;
    opened: number;
    closed: number;
    failed: number;
    sessions_invalidated: number;
    projects_recovered: number;
    agents_recovered: number;
    agent_sessions_detached: number;
    tasks_recovered: number;
    recipe_runs_recovered: number;
    tool_invocations_recovered: number;
    pipelines_recovered: number;
    coordinators_recovered: number;
    details: Array<{ workspace_id: string; product: string; from: string; to: string }>;
};

function recoverOne(row: WorkspaceRow): {
    to: WorkspaceState | null;
    sessions: number;
} {
    const registry = getWorkspaceRegistry();
    const sessions = getWorkspaceSessionManager();
    const events = getWorkspaceEventBus();
    const product = row.product as Product;
    const n = sessions.invalidateAll(row.tenant_id, product, row.workspace_id);

    if (row.state === "destroyed" || row.state === "closed" || row.state === "suspended") {
        return { to: null, sessions: n };
    }

    if (row.state === "failed") {
        return { to: null, sessions: n };
    }

    if (row.state === "open") {
        // Sessions drained; remain open/idle (no zombie running).
        return { to: null, sessions: n };
    }

    if (row.state === "running" || row.state === "restoring") {
        // Boot recovery is privileged (brief §7/§11): sticky in-flight → suspended
        // even when restoring↛suspended is not a normal API edge.
        registry.setState(row.tenant_id, product, row.workspace_id, "suspended", {
            checkpoint_ref: `recovery:${row.workspace_id}`,
            checkpoint_json: JSON.stringify({
                recovered_at: new Date().toISOString(),
                prior_state: row.state,
            }),
        });
        events.emit(row.tenant_id, product, row.workspace_id, "workspace_paused", {
            reason: "boot_recovery",
            prior_state: row.state,
        });
        return { to: "suspended", sessions: n };
    }

    if (row.state === "closing") {
        registry.setState(row.tenant_id, product, row.workspace_id, "closed", {
            closed_at: new Date().toISOString(),
        });
        events.emit(row.tenant_id, product, row.workspace_id, "workspace_closed", {
            reason: "boot_recovery",
        });
        return { to: "closed", sessions: n };
    }

    if (row.state === "creating" || row.state === "destroying") {
        registry.setState(row.tenant_id, product, row.workspace_id, "failed", {
            fail_reason: `boot_recovery_stuck_${row.state}`,
        });
        events.emit(row.tenant_id, product, row.workspace_id, "workspace_failed", {
            reason: `boot_recovery_stuck_${row.state}`,
        });
        return { to: "failed", sessions: n };
    }

    return { to: null, sessions: n };
}

/**
 * Run WR-1 boot recovery across Core + Factory planes.
 * Safe to call only when the Workspace Runtime flag is on.
 */
export function recoverWorkspacesOnBoot(): RecoveryReport {
    const registry = getWorkspaceRegistry();
    const report: RecoveryReport = {
        scanned: 0,
        suspended: 0,
        opened: 0,
        closed: 0,
        failed: 0,
        sessions_invalidated: 0,
        projects_recovered: 0,
        agents_recovered: 0,
        agent_sessions_detached: 0,
        tasks_recovered: 0,
        recipe_runs_recovered: 0,
        tool_invocations_recovered: 0,
        pipelines_recovered: 0,
        coordinators_recovered: 0,
        details: [],
    };

    // corporate+education share core plane — list once via corporate open.
    const seen = new Set<string>();
    for (const product of PLANES) {
        let rows: WorkspaceRow[] = [];
        try {
            rows = registry.listAllOnPlane(product);
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn(`[workspace] recovery list failed for ${product}:`, err);
            continue;
        }
        for (const row of rows) {
            const id = `${row.tenant_id}:${row.product}:${row.workspace_id}`;
            if (seen.has(id)) continue;
            seen.add(id);
            report.scanned += 1;
            const from = row.state;
            const { to, sessions } = recoverOne(row);
            report.sessions_invalidated += sessions;
            if (!to) continue;
            report.details.push({
                workspace_id: row.workspace_id,
                product: row.product,
                from,
                to,
            });
            if (to === "suspended") report.suspended += 1;
            if (to === "open") report.opened += 1;
            if (to === "closed") report.closed += 1;
            if (to === "failed") report.failed += 1;
        }
    }

    // WR-2: stuck project creating → destroyed; restoring → active
    const projectSeen = new Set<string>();
    const projects = getProjectRegistry();
    for (const product of PLANES) {
        let stuck;
        try {
            stuck = projects.listStuckOnPlane(product);
        } catch {
            continue;
        }
        for (const p of stuck) {
            const id = `${p.tenant_id}:${p.product}:${p.project_id}`;
            if (projectSeen.has(id)) continue;
            projectSeen.add(id);
            if (p.state === "creating") {
                projects.setState(p.tenant_id, p.product as Product, p.project_id, "destroyed", {
                    destroyed_at: new Date().toISOString(),
                });
                report.projects_recovered += 1;
            } else if (p.state === "restoring") {
                projects.setState(p.tenant_id, p.product as Product, p.project_id, "active", {
                    archived_at: null,
                });
                report.projects_recovered += 1;
            }
        }
    }

    // WR-3: recover sticky agents — never auto-resume execution.
    // running|checkpointing → paused; restoring|creating → idle/failed; detach sessions.
    const agentSeen = new Set<string>();
    const agents = getAgentRegistry();
    const agentSessions = getAgentSessionManager();
    const events = getWorkspaceEventBus();
    for (const product of PLANES) {
        let sticky;
        try {
            sticky = agents.listRecoverableOnPlane(product);
        } catch {
            continue;
        }
        for (const a of sticky) {
            const id = `${a.tenant_id}:${a.product}:${a.agent_id}`;
            if (agentSeen.has(id)) continue;
            agentSeen.add(id);
            const prod = a.product as Product;
            report.agent_sessions_detached += agentSessions.detachAll(
                a.tenant_id,
                prod,
                a.agent_id,
            );
            if (a.state === "running" || a.state === "checkpointing") {
                agents.setState(a.tenant_id, prod, a.agent_id, "paused", {
                    last_activity_at: new Date().toISOString(),
                });
                events.emit(a.tenant_id, prod, a.workspace_id, "agent_paused", {
                    agent_id: a.agent_id,
                    reason: "boot_recovery",
                    prior_state: a.state,
                });
                report.agents_recovered += 1;
            } else if (a.state === "restoring") {
                agents.setState(a.tenant_id, prod, a.agent_id, "idle", {
                    fail_reason: null,
                    last_activity_at: new Date().toISOString(),
                });
                events.emit(a.tenant_id, prod, a.workspace_id, "agent_restored", {
                    agent_id: a.agent_id,
                    reason: "boot_recovery",
                });
                report.agents_recovered += 1;
            } else if (a.state === "creating") {
                agents.setState(a.tenant_id, prod, a.agent_id, "failed", {
                    fail_reason: "boot_recovery_stuck_creating",
                    last_activity_at: new Date().toISOString(),
                });
                events.emit(a.tenant_id, prod, a.workspace_id, "agent_failed", {
                    agent_id: a.agent_id,
                    reason: "boot_recovery_stuck_creating",
                });
                report.agents_recovered += 1;
            }
        }
    }

    // WR-4: recover sticky tasks — never auto-resume orchestration execution.
    // running → paused; waiting stays waiting (deps still apply); queued/retry_wait preserved.
    const taskSeen = new Set<string>();
    const tasks = getTaskRegistry();
    for (const product of PLANES) {
        let sticky;
        try {
            sticky = tasks.listRecoverableOnPlane(product);
        } catch {
            continue;
        }
        for (const t of sticky) {
            const id = `${t.tenant_id}:${t.product}:${t.task_id}`;
            if (taskSeen.has(id)) continue;
            taskSeen.add(id);
            const prod = t.product as Product;
            if (t.state === "running") {
                tasks.setState(t.tenant_id, prod, t.task_id, "paused", {
                    last_activity_at: new Date().toISOString(),
                });
                events.emit(t.tenant_id, prod, t.workspace_id, "task_paused", {
                    task_id: t.task_id,
                    reason: "boot_recovery",
                    prior_state: "running",
                });
                report.tasks_recovered += 1;
            }
            // waiting / queued / retry_wait / terminals: leave unchanged (brief).
        }
    }

    report.recipe_runs_recovered = recoverRecipeRunsOnBoot();
    report.tool_invocations_recovered = recoverToolInvocationsOnBoot();
    report.pipelines_recovered = recoverPipelinesOnBoot();
    report.coordinators_recovered = recoverCoordinatorsOnBoot();

    if (
        report.scanned > 0 ||
        report.projects_recovered > 0 ||
        report.agents_recovered > 0 ||
        report.tasks_recovered > 0 ||
        report.recipe_runs_recovered > 0 ||
        report.tool_invocations_recovered > 0 ||
        report.pipelines_recovered > 0 ||
        report.coordinators_recovered > 0
    ) {
        // eslint-disable-next-line no-console
        console.log(
            `[workspace] boot recovery: scanned=${report.scanned} suspended=${report.suspended} ` +
                `closed=${report.closed} failed=${report.failed} sessions_invalidated=${report.sessions_invalidated} ` +
                `projects_recovered=${report.projects_recovered} agents_recovered=${report.agents_recovered} ` +
                `tasks_recovered=${report.tasks_recovered} recipe_runs_recovered=${report.recipe_runs_recovered} ` +
                `tool_invocations_recovered=${report.tool_invocations_recovered} ` +
                `pipelines_recovered=${report.pipelines_recovered} ` +
                `coordinators_recovered=${report.coordinators_recovered}`,
        );
    }
    return report;
}
