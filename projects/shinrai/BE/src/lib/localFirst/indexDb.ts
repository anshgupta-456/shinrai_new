/**
 * localFirst/indexDb.ts — local chunks + FTS5 schema (stage4/5 wire contract).
 */
import Database from "better-sqlite3";
import fs from "node:fs";
import path from "node:path";

export type ChunkRow = {
    chunk_id: string;
    doc_id: string;
    chunk_index: number;
    content: string;
    wakati: string;
    char_start: number | null;
    char_end: number | null;
    page_start: number | null;
    page_end: number | null;
    bbox_json: string | null;
    embed_state: string;
    rowid?: number;
};

/** Minimal wakati stub (space-tokenize EN; keep JA runs) — Sudachi optional later. */
export function wakatiStub(text: string): string {
    const t = String(text || "").trim();
    if (!t) return "";
    const tokens =
        t.match(/[\u3040-\u30ff\u3400-\u9fff]+|[A-Za-z0-9]+/g) || t.split(/\s+/).filter(Boolean);
    return tokens.join(" ");
}

export function ensureIndexSchema(db: Database.Database): void {
    const cols = db.prepare(`PRAGMA table_info(chunks)`).all() as { name: string }[];
    const names = cols.map((c) => c.name);
    if (names.length && !names.includes("chunk_index")) {
        db.exec(`DROP TABLE IF EXISTS chunks`);
        db.exec(`DROP TABLE IF EXISTS chunks_fts`);
    }
    db.exec(`
    CREATE TABLE IF NOT EXISTS chunks (
      rowid INTEGER PRIMARY KEY,
      chunk_id TEXT NOT NULL UNIQUE,
      doc_id TEXT NOT NULL,
      doc_version INTEGER NOT NULL DEFAULT 1,
      chunk_index INTEGER NOT NULL,
      evidence_type TEXT NOT NULL DEFAULT 'chunk',
      content TEXT NOT NULL,
      primary_content TEXT NOT NULL,
      wakati TEXT NOT NULL,
      char_start INTEGER, char_end INTEGER,
      page_start INTEGER, page_end INTEGER,
      bbox_json TEXT,
      embed_state TEXT NOT NULL DEFAULT 'pending'
    );
    CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id, chunk_index);
  `);
    const after = (db.prepare(`PRAGMA table_info(chunks)`).all() as { name: string }[]).map(
        (c) => c.name,
    );
    if (!after.includes("bbox_json")) {
        try {
            db.exec(`ALTER TABLE chunks ADD COLUMN bbox_json TEXT`);
        } catch {
            /* race / present */
        }
    }
    const fts = db
        .prepare(`SELECT name FROM sqlite_master WHERE type='table' AND name='chunks_fts'`)
        .get() as { name?: string } | undefined;
    if (!fts) {
        db.exec(`
      CREATE VIRTUAL TABLE chunks_fts USING fts5(
        wakati,
        content='chunks',
        content_rowid='rowid'
      );
    `);
    }
}

export function openIndexDb(indexPath: string): Database.Database {
    fs.mkdirSync(path.dirname(indexPath), { recursive: true, mode: 0o700 });
    const db = new Database(indexPath);
    db.pragma("journal_mode = WAL");
    db.pragma("busy_timeout = 5000");
    ensureIndexSchema(db);
    return db;
}
