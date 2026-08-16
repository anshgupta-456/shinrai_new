/**
 * WR-1 + WR-2 workspace SQL schema (Core DB plane, ns-keyed).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * WR-2 is additive: new columns on wr_projects + wr_artifacts + wr_relationships.
 * Existing WR-1 tables/rows remain readable.
 */
import type Database from "better-sqlite3";

function tableColumns(db: Database.Database, table: string): Set<string> {
    const rows = db.prepare(`PRAGMA table_info(${table})`).all() as Array<{ name: string }>;
    return new Set(rows.map((r) => r.name));
}

function addColumnIfMissing(
    db: Database.Database,
    table: string,
    column: string,
    ddl: string,
): void {
    const cols = tableColumns(db, table);
    if (!cols.has(column)) {
        db.exec(`ALTER TABLE ${table} ADD COLUMN ${ddl}`);
    }
}

/** WR-2 additive columns + artifact/relationship tables. */
export function ensureWr2Schema(db: Database.Database): void {
    // Extend wr_projects for project lifecycle (defaults keep WR-1 rows valid).
    addColumnIfMissing(db, "wr_projects", "state", "state TEXT NOT NULL DEFAULT 'active'");
    addColumnIfMissing(
        db,
        "wr_projects",
        "owner_principal_id",
        "owner_principal_id TEXT NOT NULL DEFAULT ''",
    );
    addColumnIfMissing(
        db,
        "wr_projects",
        "metadata_json",
        "metadata_json TEXT NOT NULL DEFAULT '{}'",
    );
    addColumnIfMissing(db, "wr_projects", "labels_json", "labels_json TEXT NOT NULL DEFAULT '[]'");
    addColumnIfMissing(db, "wr_projects", "updated_at", "updated_at TEXT");
    addColumnIfMissing(db, "wr_projects", "archived_at", "archived_at TEXT");
    addColumnIfMissing(db, "wr_projects", "destroyed_at", "destroyed_at TEXT");

    // Backfill updated_at for legacy rows.
    db.prepare(
        `UPDATE wr_projects SET updated_at = created_at WHERE updated_at IS NULL OR updated_at = ''`,
    ).run();

    db.exec(`
        CREATE TABLE IF NOT EXISTS wr_artifacts (
            artifact_ref_id   TEXT NOT NULL,
            tenant_id         TEXT NOT NULL,
            product           TEXT NOT NULL,
            workspace_id      TEXT NOT NULL,
            project_id        TEXT NOT NULL,
            kind              TEXT NOT NULL,
            external_id       TEXT NOT NULL,
            label             TEXT NOT NULL DEFAULT '',
            metadata_json     TEXT NOT NULL DEFAULT '{}',
            created_at        TEXT NOT NULL,
            detached_at       TEXT,
            PRIMARY KEY (tenant_id, product, artifact_ref_id)
        );
        CREATE INDEX IF NOT EXISTS wr_artifacts_project
            ON wr_artifacts (tenant_id, product, project_id, detached_at);
        CREATE UNIQUE INDEX IF NOT EXISTS wr_artifacts_active_ext
            ON wr_artifacts (tenant_id, product, project_id, kind, external_id)
            WHERE detached_at IS NULL;

        CREATE TABLE IF NOT EXISTS wr_relationships (
            relationship_id   TEXT NOT NULL,
            tenant_id         TEXT NOT NULL,
            product           TEXT NOT NULL,
            workspace_id      TEXT NOT NULL,
            project_id        TEXT NOT NULL,
            rel_type          TEXT NOT NULL,
            from_kind         TEXT NOT NULL,
            from_id           TEXT NOT NULL,
            to_kind           TEXT NOT NULL,
            to_id             TEXT NOT NULL,
            created_at        TEXT NOT NULL,
            removed_at        TEXT,
            PRIMARY KEY (tenant_id, product, relationship_id)
        );
        CREATE INDEX IF NOT EXISTS wr_relationships_project
            ON wr_relationships (tenant_id, product, project_id, removed_at);
        CREATE INDEX IF NOT EXISTS wr_relationships_ws
            ON wr_relationships (tenant_id, product, workspace_id, removed_at);
    `);
}

/** WR-3 additive: persistent agents, sessions, orchestration checkpoints. */
export function ensureWr3Schema(db: Database.Database): void {
    db.exec(`
        CREATE TABLE IF NOT EXISTS wr_agents (
            agent_id             TEXT NOT NULL,
            workspace_id         TEXT NOT NULL,
            project_id           TEXT NOT NULL,
            tenant_id            TEXT NOT NULL,
            product              TEXT NOT NULL,
            owner_principal_id   TEXT NOT NULL,
            display_name         TEXT NOT NULL DEFAULT '',
            description          TEXT NOT NULL DEFAULT '',
            labels_json          TEXT NOT NULL DEFAULT '[]',
            metadata_json        TEXT NOT NULL DEFAULT '{}',
            state                TEXT NOT NULL,
            config_json          TEXT NOT NULL DEFAULT '{}',
            last_activity_at     TEXT,
            execution_pointer    TEXT,
            fail_reason          TEXT,
            created_at           TEXT NOT NULL,
            updated_at           TEXT NOT NULL,
            destroyed_at         TEXT,
            PRIMARY KEY (tenant_id, product, agent_id)
        );
        CREATE INDEX IF NOT EXISTS wr_agents_project
            ON wr_agents (tenant_id, product, project_id, state);
        CREATE INDEX IF NOT EXISTS wr_agents_workspace
            ON wr_agents (tenant_id, product, workspace_id, state);

        CREATE TABLE IF NOT EXISTS wr_agent_sessions (
            session_id     TEXT NOT NULL,
            agent_id       TEXT NOT NULL,
            workspace_id   TEXT NOT NULL,
            project_id     TEXT NOT NULL,
            tenant_id      TEXT NOT NULL,
            product        TEXT NOT NULL,
            principal_id   TEXT NOT NULL,
            created_at     TEXT NOT NULL,
            detached_at    TEXT,
            PRIMARY KEY (tenant_id, product, session_id)
        );
        CREATE INDEX IF NOT EXISTS wr_agent_sessions_agent
            ON wr_agent_sessions (tenant_id, product, agent_id, detached_at);

        CREATE TABLE IF NOT EXISTS wr_agent_checkpoints (
            checkpoint_id  TEXT NOT NULL,
            agent_id       TEXT NOT NULL,
            workspace_id   TEXT NOT NULL,
            project_id     TEXT NOT NULL,
            tenant_id      TEXT NOT NULL,
            product        TEXT NOT NULL,
            payload_json   TEXT NOT NULL,
            created_at     TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, checkpoint_id)
        );
        CREATE INDEX IF NOT EXISTS wr_agent_checkpoints_agent
            ON wr_agent_checkpoints (tenant_id, product, agent_id, created_at DESC);
    `);
}

/** WR-4 additive: orchestration task queue, deps, scheduler control plane. */
export function ensureWr4Schema(db: Database.Database): void {
    db.exec(`
        CREATE TABLE IF NOT EXISTS wr_tasks (
            task_id              TEXT NOT NULL,
            workspace_id         TEXT NOT NULL,
            project_id           TEXT NOT NULL,
            agent_id             TEXT,
            tenant_id            TEXT NOT NULL,
            product              TEXT NOT NULL,
            owner_principal_id   TEXT NOT NULL,
            display_name         TEXT NOT NULL DEFAULT '',
            recipe_ref           TEXT,
            tool_ref             TEXT,
            state                TEXT NOT NULL,
            priority             INTEGER NOT NULL DEFAULT 0,
            background           INTEGER NOT NULL DEFAULT 0,
            retry_count          INTEGER NOT NULL DEFAULT 0,
            max_retries          INTEGER NOT NULL DEFAULT 0,
            retry_reason         TEXT,
            backoff_until        TEXT,
            backoff_json         TEXT NOT NULL DEFAULT '{}',
            metadata_json        TEXT NOT NULL DEFAULT '{}',
            labels_json          TEXT NOT NULL DEFAULT '[]',
            last_activity_at     TEXT,
            fail_reason          TEXT,
            created_at           TEXT NOT NULL,
            updated_at           TEXT NOT NULL,
            completed_at         TEXT,
            cancelled_at         TEXT,
            PRIMARY KEY (tenant_id, product, task_id)
        );
        CREATE INDEX IF NOT EXISTS wr_tasks_project_queue
            ON wr_tasks (tenant_id, product, project_id, state, priority DESC, created_at ASC);
        CREATE INDEX IF NOT EXISTS wr_tasks_workspace_state
            ON wr_tasks (tenant_id, product, workspace_id, state);
        CREATE INDEX IF NOT EXISTS wr_tasks_agent
            ON wr_tasks (tenant_id, product, agent_id, state);

        CREATE TABLE IF NOT EXISTS wr_task_dependencies (
            dependency_id        TEXT NOT NULL,
            tenant_id            TEXT NOT NULL,
            product              TEXT NOT NULL,
            workspace_id         TEXT NOT NULL,
            project_id           TEXT NOT NULL,
            task_id              TEXT NOT NULL,
            depends_on_task_id   TEXT NOT NULL,
            created_at           TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, dependency_id)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS wr_task_deps_edge
            ON wr_task_dependencies (tenant_id, product, task_id, depends_on_task_id);
        CREATE INDEX IF NOT EXISTS wr_task_deps_reverse
            ON wr_task_dependencies (tenant_id, product, depends_on_task_id);

        CREATE TABLE IF NOT EXISTS wr_scheduler_state (
            workspace_id   TEXT NOT NULL,
            tenant_id      TEXT NOT NULL,
            product        TEXT NOT NULL,
            paused         INTEGER NOT NULL DEFAULT 0,
            last_tick_at   TEXT,
            metadata_json  TEXT NOT NULL DEFAULT '{}',
            updated_at     TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, workspace_id)
        );
    `);
}

/** WR-5 additive: recipe run metadata (deterministic SIL recipe execution). */
export function ensureWr5Schema(db: Database.Database): void {
    db.exec(`
        CREATE TABLE IF NOT EXISTS wr_recipe_runs (
            run_id           TEXT NOT NULL,
            task_id          TEXT NOT NULL,
            workspace_id     TEXT NOT NULL,
            project_id       TEXT NOT NULL,
            agent_id         TEXT,
            tenant_id        TEXT NOT NULL,
            product          TEXT NOT NULL,
            recipe_id        TEXT NOT NULL,
            recipe_version   TEXT NOT NULL DEFAULT '1',
            state            TEXT NOT NULL,
            sil_run_id       TEXT,
            progress_json    TEXT NOT NULL DEFAULT '{}',
            result_json      TEXT NOT NULL DEFAULT '{}',
            fail_reason      TEXT,
            created_at       TEXT NOT NULL,
            updated_at       TEXT NOT NULL,
            completed_at     TEXT,
            PRIMARY KEY (tenant_id, product, run_id)
        );
        CREATE INDEX IF NOT EXISTS wr_recipe_runs_task
            ON wr_recipe_runs (tenant_id, product, task_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS wr_recipe_runs_project
            ON wr_recipe_runs (tenant_id, product, project_id, state);
        CREATE INDEX IF NOT EXISTS wr_recipe_runs_workspace
            ON wr_recipe_runs (tenant_id, product, workspace_id, state);
    `);
}

/** WR-6 additive: tool invocations + append-only audit (ToolPort-delegated). */
export function ensureWr6Schema(db: Database.Database): void {
    db.exec(`
        CREATE TABLE IF NOT EXISTS wr_tool_invocations (
            invocation_id    TEXT NOT NULL,
            workspace_id     TEXT NOT NULL,
            project_id       TEXT NOT NULL,
            tenant_id        TEXT NOT NULL,
            product          TEXT NOT NULL,
            tool_ref         TEXT NOT NULL,
            tool_class       TEXT NOT NULL,
            recipe_run_id    TEXT,
            task_id          TEXT,
            agent_id         TEXT,
            state            TEXT NOT NULL,
            sil_run_id       TEXT,
            sil_recipe_id    TEXT NOT NULL,
            args_json        TEXT NOT NULL DEFAULT '{}',
            progress_json    TEXT NOT NULL DEFAULT '{}',
            result_json      TEXT NOT NULL DEFAULT '{}',
            fail_reason      TEXT,
            requested_by     TEXT NOT NULL,
            created_at       TEXT NOT NULL,
            updated_at       TEXT NOT NULL,
            completed_at     TEXT,
            PRIMARY KEY (tenant_id, product, invocation_id)
        );
        CREATE INDEX IF NOT EXISTS wr_tool_invocations_project
            ON wr_tool_invocations (tenant_id, product, project_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS wr_tool_invocations_workspace
            ON wr_tool_invocations (tenant_id, product, workspace_id, state);
        CREATE INDEX IF NOT EXISTS wr_tool_invocations_tool
            ON wr_tool_invocations (tenant_id, product, tool_ref, created_at DESC);

        CREATE TABLE IF NOT EXISTS wr_tool_audit (
            audit_id         TEXT NOT NULL,
            invocation_id    TEXT NOT NULL,
            workspace_id     TEXT NOT NULL,
            tenant_id        TEXT NOT NULL,
            product          TEXT NOT NULL,
            action           TEXT NOT NULL,
            from_state       TEXT,
            to_state         TEXT,
            principal_id     TEXT NOT NULL,
            detail_json      TEXT NOT NULL DEFAULT '{}',
            created_at       TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, audit_id)
        );
        CREATE INDEX IF NOT EXISTS wr_tool_audit_invocation
            ON wr_tool_audit (tenant_id, product, invocation_id, created_at ASC);
    `);
}

/** WR-7 additive: execution pipeline + append-only audit. */
export function ensureWr7Schema(db: Database.Database): void {
    db.exec(`
        CREATE TABLE IF NOT EXISTS wr_pipeline_runs (
            pipeline_id         TEXT NOT NULL,
            task_id             TEXT NOT NULL,
            workspace_id        TEXT NOT NULL,
            project_id          TEXT NOT NULL,
            tenant_id           TEXT NOT NULL,
            product             TEXT NOT NULL,
            agent_id            TEXT,
            state               TEXT NOT NULL,
            recipe_run_id       TEXT,
            tool_invocation_id  TEXT,
            sil_run_id          TEXT,
            context_json        TEXT NOT NULL DEFAULT '{}',
            progress_json       TEXT NOT NULL DEFAULT '{}',
            result_json         TEXT NOT NULL DEFAULT '{}',
            fail_reason         TEXT,
            requested_by        TEXT NOT NULL,
            created_at          TEXT NOT NULL,
            updated_at          TEXT NOT NULL,
            completed_at        TEXT,
            PRIMARY KEY (tenant_id, product, pipeline_id)
        );
        CREATE INDEX IF NOT EXISTS wr_pipeline_runs_task
            ON wr_pipeline_runs (tenant_id, product, task_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS wr_pipeline_runs_project
            ON wr_pipeline_runs (tenant_id, product, project_id, state);
        CREATE INDEX IF NOT EXISTS wr_pipeline_runs_workspace
            ON wr_pipeline_runs (tenant_id, product, workspace_id, state);

        CREATE TABLE IF NOT EXISTS wr_pipeline_audit (
            audit_id         TEXT NOT NULL,
            pipeline_id      TEXT NOT NULL,
            workspace_id     TEXT NOT NULL,
            tenant_id        TEXT NOT NULL,
            product          TEXT NOT NULL,
            action           TEXT NOT NULL,
            from_state       TEXT,
            to_state         TEXT,
            principal_id     TEXT NOT NULL,
            detail_json      TEXT NOT NULL DEFAULT '{}',
            created_at       TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, audit_id)
        );
        CREATE INDEX IF NOT EXISTS wr_pipeline_audit_pipeline
            ON wr_pipeline_audit (tenant_id, product, pipeline_id, created_at ASC);
    `);
}

/** WR-8 additive: multi-agent coordinator + sessions + assignments + audit. */
export function ensureWr8Schema(db: Database.Database): void {
    db.exec(`
        CREATE TABLE IF NOT EXISTS wr_coordinators (
            coordinator_id       TEXT NOT NULL,
            workspace_id         TEXT NOT NULL,
            tenant_id            TEXT NOT NULL,
            product              TEXT NOT NULL,
            owner_principal_id   TEXT NOT NULL,
            display_name         TEXT NOT NULL,
            description          TEXT NOT NULL DEFAULT '',
            state                TEXT NOT NULL,
            active_session_id    TEXT,
            metadata_json        TEXT NOT NULL DEFAULT '{}',
            fail_reason          TEXT,
            created_at           TEXT NOT NULL,
            updated_at           TEXT NOT NULL,
            destroyed_at         TEXT,
            PRIMARY KEY (tenant_id, product, coordinator_id)
        );
        CREATE INDEX IF NOT EXISTS wr_coordinators_workspace
            ON wr_coordinators (tenant_id, product, workspace_id, state);

        CREATE TABLE IF NOT EXISTS wr_coordination_sessions (
            session_id       TEXT NOT NULL,
            coordinator_id   TEXT NOT NULL,
            workspace_id     TEXT NOT NULL,
            tenant_id        TEXT NOT NULL,
            product          TEXT NOT NULL,
            state            TEXT NOT NULL,
            metadata_json    TEXT NOT NULL DEFAULT '{}',
            created_at       TEXT NOT NULL,
            closed_at        TEXT,
            PRIMARY KEY (tenant_id, product, session_id)
        );
        CREATE INDEX IF NOT EXISTS wr_coord_sessions_coord
            ON wr_coordination_sessions (tenant_id, product, coordinator_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS wr_coordination_members (
            member_id        TEXT NOT NULL,
            session_id       TEXT NOT NULL,
            coordinator_id   TEXT NOT NULL,
            agent_id         TEXT NOT NULL,
            workspace_id     TEXT NOT NULL,
            tenant_id        TEXT NOT NULL,
            product          TEXT NOT NULL,
            role             TEXT NOT NULL DEFAULT 'worker',
            assigned_at      TEXT NOT NULL,
            unassigned_at    TEXT,
            PRIMARY KEY (tenant_id, product, member_id)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS wr_coord_members_active
            ON wr_coordination_members (tenant_id, product, session_id, agent_id)
            WHERE unassigned_at IS NULL;
        CREATE INDEX IF NOT EXISTS wr_coord_members_agent
            ON wr_coordination_members (tenant_id, product, agent_id, session_id);

        CREATE TABLE IF NOT EXISTS wr_assignments (
            assignment_id    TEXT NOT NULL,
            coordinator_id   TEXT NOT NULL,
            session_id       TEXT NOT NULL,
            agent_id         TEXT NOT NULL,
            workspace_id     TEXT NOT NULL,
            project_id       TEXT NOT NULL,
            tenant_id        TEXT NOT NULL,
            product          TEXT NOT NULL,
            kind             TEXT NOT NULL,
            task_id          TEXT,
            recipe_ref       TEXT,
            tool_ref         TEXT,
            pipeline_id      TEXT,
            state            TEXT NOT NULL,
            result_ref_json  TEXT NOT NULL DEFAULT '{}',
            metadata_json    TEXT NOT NULL DEFAULT '{}',
            fail_reason      TEXT,
            created_at       TEXT NOT NULL,
            updated_at       TEXT NOT NULL,
            completed_at     TEXT,
            PRIMARY KEY (tenant_id, product, assignment_id)
        );
        CREATE INDEX IF NOT EXISTS wr_assignments_coord
            ON wr_assignments (tenant_id, product, coordinator_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS wr_assignments_agent
            ON wr_assignments (tenant_id, product, agent_id, state);
        CREATE INDEX IF NOT EXISTS wr_assignments_session
            ON wr_assignments (tenant_id, product, session_id, state);

        CREATE TABLE IF NOT EXISTS wr_coordination_audit (
            audit_id         TEXT NOT NULL,
            coordinator_id   TEXT NOT NULL,
            workspace_id     TEXT NOT NULL,
            tenant_id        TEXT NOT NULL,
            product          TEXT NOT NULL,
            action           TEXT NOT NULL,
            from_state       TEXT,
            to_state         TEXT,
            principal_id     TEXT NOT NULL,
            detail_json      TEXT NOT NULL DEFAULT '{}',
            created_at       TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, audit_id)
        );
        CREATE INDEX IF NOT EXISTS wr_coord_audit_coord
            ON wr_coordination_audit (tenant_id, product, coordinator_id, created_at ASC);
    `);
}

export function ensureWorkspaceSchema(db: Database.Database): void {
    db.exec(`
        CREATE TABLE IF NOT EXISTS wr_workspaces (
            workspace_id         TEXT NOT NULL,
            tenant_id            TEXT NOT NULL,
            product              TEXT NOT NULL,
            owner_principal_id   TEXT NOT NULL,
            title                TEXT NOT NULL DEFAULT '',
            labels_json          TEXT NOT NULL DEFAULT '[]',
            state                TEXT NOT NULL,
            default_project_id   TEXT,
            checkpoint_ref       TEXT,
            checkpoint_json      TEXT,
            created_at           TEXT NOT NULL,
            updated_at           TEXT NOT NULL,
            closed_at            TEXT,
            destroyed_at         TEXT,
            fail_reason          TEXT,
            PRIMARY KEY (tenant_id, product, workspace_id)
        );
        CREATE INDEX IF NOT EXISTS wr_workspaces_ns_updated
            ON wr_workspaces (tenant_id, product, updated_at DESC);
        CREATE INDEX IF NOT EXISTS wr_workspaces_ns_state
            ON wr_workspaces (tenant_id, product, state);

        CREATE TABLE IF NOT EXISTS wr_projects (
            project_id    TEXT NOT NULL,
            workspace_id  TEXT NOT NULL,
            tenant_id     TEXT NOT NULL,
            product       TEXT NOT NULL,
            name          TEXT NOT NULL,
            created_at    TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, project_id)
        );
        CREATE INDEX IF NOT EXISTS wr_projects_ws
            ON wr_projects (tenant_id, product, workspace_id);

        CREATE TABLE IF NOT EXISTS wr_sessions (
            session_id      TEXT NOT NULL,
            workspace_id    TEXT NOT NULL,
            tenant_id       TEXT NOT NULL,
            product         TEXT NOT NULL,
            principal_id    TEXT NOT NULL,
            created_at      TEXT NOT NULL,
            expires_at      TEXT NOT NULL,
            invalidated_at  TEXT,
            PRIMARY KEY (tenant_id, product, session_id)
        );
        CREATE INDEX IF NOT EXISTS wr_sessions_ws_active
            ON wr_sessions (tenant_id, product, workspace_id, invalidated_at);

        CREATE TABLE IF NOT EXISTS wr_event_seq (
            workspace_id  TEXT NOT NULL,
            tenant_id     TEXT NOT NULL,
            product       TEXT NOT NULL,
            next_seq      INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (tenant_id, product, workspace_id)
        );
    `);
    ensureWr2Schema(db);
    ensureWr3Schema(db);
    ensureWr4Schema(db);
    ensureWr5Schema(db);
    ensureWr6Schema(db);
    ensureWr7Schema(db);
    ensureWr8Schema(db);
}
