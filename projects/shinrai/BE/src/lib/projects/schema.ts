/**
 * projects/schema.ts — the Projects tables (docs/PROJECTS-PLAN.md).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A project is one folder across mail, files, meetings and chats. Its own three tables — the Factory Cases pattern
 * (entity + link table + append-only event log) — not the workspace runtime's project tables, which belong to an agent
 * runtime and cannot hold email threads, meetings or chats. Namespaced by (tenant_id, product) like every table, so
 * the Corporate ⟂ Education wall is the same primitive here as everywhere else. Additive: CREATE IF NOT EXISTS only.
 */
import type Database from "better-sqlite3";

export function ensureProjectSchema(db: Database.Database): void {
    db.exec(`
        CREATE TABLE IF NOT EXISTS projects (
            tenant_id   TEXT NOT NULL,
            product     TEXT NOT NULL,
            project_id  TEXT NOT NULL,
            name        TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            people      TEXT NOT NULL DEFAULT '[]',
            keywords    TEXT NOT NULL DEFAULT '[]',
            status      TEXT NOT NULL DEFAULT 'active',
            auto_sort   INTEGER NOT NULL DEFAULT 1,
            summary_md  TEXT NOT NULL DEFAULT '',
            summary_at  TEXT,
            created_at  TEXT NOT NULL,
            updated_at  TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, project_id)
        );
        CREATE INDEX IF NOT EXISTS projects_ns_recency
            ON projects (tenant_id, product, updated_at DESC);

        /* One row per item per project. state: in | suggested | removed — removed is sticky (automatic sorting never
           brings it back). source: manual | follow | rule | brain | model. reasons: JSON list of short strings. */
        CREATE TABLE IF NOT EXISTS project_items (
            tenant_id   TEXT NOT NULL,
            product     TEXT NOT NULL,
            project_id  TEXT NOT NULL,
            item_kind   TEXT NOT NULL,
            item_id     TEXT NOT NULL,
            state       TEXT NOT NULL,
            source      TEXT NOT NULL,
            score       REAL NOT NULL DEFAULT 0,
            reasons     TEXT NOT NULL DEFAULT '[]',
            added_at    TEXT NOT NULL,
            updated_at  TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, project_id, item_kind, item_id)
        );
        CREATE INDEX IF NOT EXISTS project_items_by_item
            ON project_items (tenant_id, product, item_kind, item_id);

        CREATE TABLE IF NOT EXISTS project_events (
            event_id    INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant_id   TEXT NOT NULL,
            product     TEXT NOT NULL,
            project_id  TEXT NOT NULL,
            at          TEXT NOT NULL,
            kind        TEXT NOT NULL,
            item_kind   TEXT NOT NULL DEFAULT '',
            item_id     TEXT NOT NULL DEFAULT '',
            actor       TEXT NOT NULL DEFAULT '',
            note        TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS project_events_ns_project
            ON project_events (tenant_id, product, project_id, event_id DESC);

        /* How far automatic sorting has looked, per namespace. */
        CREATE TABLE IF NOT EXISTS project_sweeps (
            tenant_id   TEXT NOT NULL,
            product     TEXT NOT NULL,
            last_at     TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product)
        );
    `);
}
