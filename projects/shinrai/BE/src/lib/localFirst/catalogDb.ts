/**
 * localFirst/catalogDb.ts — workspace catalog.db (Stage 1 chats/turns + summaries).
 * First real writer for catalog.db under the Core local-first wedge (B1 chats).
 */
import Database from "better-sqlite3";
import fs from "node:fs";
import path from "node:path";

export function ensureCatalogSchema(db: Database.Database): void {
    db.pragma("foreign_keys = ON");
    db.exec(`
    CREATE TABLE IF NOT EXISTS schema_meta (
      key TEXT PRIMARY KEY,
      value TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS chats (
      chat_id TEXT PRIMARY KEY,
      project_id TEXT,
      title TEXT NOT NULL,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      last_turn_preview TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS turns (
      turn_id TEXT PRIMARY KEY,
      chat_id TEXT NOT NULL REFERENCES chats(chat_id) ON DELETE CASCADE,
      seq INTEGER NOT NULL,
      role TEXT NOT NULL,
      content TEXT NOT NULL,
      reasoning TEXT,
      persona TEXT NOT NULL DEFAULT '',
      tool_calls TEXT,
      token_count INTEGER,
      model TEXT,
      created_at TEXT NOT NULL,
      visibility TEXT NOT NULL DEFAULT 'active',
      UNIQUE (chat_id, seq)
    );
    CREATE TABLE IF NOT EXISTS chat_summaries (
      chat_id TEXT PRIMARY KEY REFERENCES chats(chat_id) ON DELETE CASCADE,
      version INTEGER NOT NULL,
      summary TEXT NOT NULL,
      key_facts TEXT NOT NULL,
      last_summarized_seq INTEGER NOT NULL,
      updated_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_turns_chat_seq ON turns(chat_id, seq);
  `);

    // Additive columns for older Stage-1-only catalogs.
    const chatCols = (
        db.prepare(`PRAGMA table_info(chats)`).all() as { name: string }[]
    ).map((c) => c.name);
    if (!chatCols.includes("last_turn_preview")) {
        try {
            db.exec(`ALTER TABLE chats ADD COLUMN last_turn_preview TEXT NOT NULL DEFAULT ''`);
        } catch {
            /* present */
        }
    }
    const turnCols = (
        db.prepare(`PRAGMA table_info(turns)`).all() as { name: string }[]
    ).map((c) => c.name);
    if (!turnCols.includes("persona")) {
        try {
            db.exec(`ALTER TABLE turns ADD COLUMN persona TEXT NOT NULL DEFAULT ''`);
        } catch {
            /* present */
        }
    }

    db.prepare(
        `INSERT INTO schema_meta (key, value) VALUES ('catalog_version', '1')
         ON CONFLICT(key) DO NOTHING`,
    ).run();
}

export function openCatalogDb(catalogPath: string): Database.Database {
    fs.mkdirSync(path.dirname(catalogPath), { recursive: true, mode: 0o700 });
    const db = new Database(catalogPath);
    db.pragma("journal_mode = WAL");
    db.pragma("busy_timeout = 5000");
    ensureCatalogSchema(db);
    return db;
}
