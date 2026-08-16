/** Catalog schema v1 — Stage 1 subset of desktop-runtime §5.3 */
export const CATALOG_SCHEMA_VERSION = 1;

export const CATALOG_V1_SQL = `
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
  project_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  description TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chats (
  chat_id TEXT PRIMARY KEY,
  project_id TEXT REFERENCES projects(project_id) ON DELETE SET NULL,
  title TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY,
  project_id TEXT REFERENCES projects(project_id) ON DELETE SET NULL,
  title TEXT NOT NULL,
  mime TEXT NOT NULL,
  byte_size INTEGER NOT NULL,
  blob_hash TEXT NOT NULL,
  source_kind TEXT NOT NULL,
  source_ref TEXT,
  content_hash TEXT NOT NULL,
  state TEXT NOT NULL,
  ingest_error TEXT,
  added_at TEXT NOT NULL,
  indexed_at TEXT,
  version INTEGER NOT NULL DEFAULT 1,
  supersedes TEXT REFERENCES documents(doc_id)
);

CREATE TABLE IF NOT EXISTS turns (
  turn_id TEXT PRIMARY KEY,
  chat_id TEXT NOT NULL REFERENCES chats(chat_id) ON DELETE CASCADE,
  seq INTEGER NOT NULL,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  reasoning TEXT,
  tool_calls TEXT,
  token_count INTEGER,
  model TEXT,
  created_at TEXT NOT NULL,
  visibility TEXT NOT NULL DEFAULT 'active',
  UNIQUE (chat_id, seq)
);

CREATE TABLE IF NOT EXISTS evidence (
  evidence_id TEXT PRIMARY KEY,
  turn_id TEXT NOT NULL REFERENCES turns(turn_id) ON DELETE CASCADE,
  doc_id TEXT NOT NULL REFERENCES documents(doc_id),
  chunk_id TEXT,
  quote TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
  job_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  state TEXT NOT NULL,
  payload TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_turns_chat_seq ON turns(chat_id, seq);
CREATE INDEX IF NOT EXISTS idx_documents_blob ON documents(blob_hash);
CREATE INDEX IF NOT EXISTS idx_evidence_turn ON evidence(turn_id);
`;

/** v1 → v2 example migration used by the framework corpus test */
export const MIGRATIONS = [
  {
    from: 1,
    to: 2,
    name: "add_documents_notes",
    sql: `ALTER TABLE documents ADD COLUMN notes TEXT;`,
  },
];

export const APP_CATALOG_VERSION = 2; // app understands up through v2
