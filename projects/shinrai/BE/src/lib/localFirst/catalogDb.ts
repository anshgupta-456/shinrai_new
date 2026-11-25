/**
 * localFirst/catalogDb.ts — workspace catalog.db (chats/turns/summaries + durable
 * runs + approvals + credential vaults + files + inbox/calendar mirrors +
 * semantic memory_facts).
 * Local-first SoR under SHINRAI_DATA_ROOT when SHINRAI_LOCAL_FIRST=1.
 */
import Database from "better-sqlite3";
import fs from "node:fs";
import path from "node:path";
import { ensureEducationSchema } from "../educationSchema.ts";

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
    CREATE TABLE IF NOT EXISTS runs (
      run_id TEXT PRIMARY KEY,
      chat_id TEXT NOT NULL,
      persona TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active','finished','error','cancelled')),
      hermes_run_id TEXT NOT NULL DEFAULT '',
      started_at TEXT NOT NULL,
      finished_at TEXT,
      terminal_code TEXT,
      terminal_message TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_runs_chat ON runs(chat_id, started_at DESC);
    CREATE TABLE IF NOT EXISTS run_events (
      run_id TEXT NOT NULL,
      seq INTEGER NOT NULL,
      event_type TEXT NOT NULL,
      payload_json TEXT NOT NULL,
      created_at TEXT NOT NULL,
      PRIMARY KEY (run_id, seq)
    );
    CREATE TABLE IF NOT EXISTS approvals (
      draft_id TEXT PRIMARY KEY,
      action_kind TEXT NOT NULL,
      token TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','approving','approved','rejected')),
      title TEXT NOT NULL DEFAULT '',
      summary TEXT NOT NULL DEFAULT '',
      expires_at TEXT NOT NULL,
      created_at TEXT NOT NULL,
      resolved_at TEXT NOT NULL DEFAULT '',
      meta TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_approvals_status
      ON approvals(status, created_at DESC);
    CREATE TABLE IF NOT EXISTS google_accounts (
      email TEXT NOT NULL,
      encrypted_refresh TEXT NOT NULL,
      scopes TEXT NOT NULL DEFAULT '',
      connected_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS github_accounts (
      login TEXT NOT NULL,
      encrypted_token TEXT NOT NULL,
      scopes TEXT NOT NULL DEFAULT '',
      connected_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS imap_accounts (
      address TEXT NOT NULL,
      imap_host TEXT NOT NULL,
      imap_port INTEGER NOT NULL,
      imap_secure INTEGER NOT NULL DEFAULT 1,
      smtp_host TEXT NOT NULL,
      smtp_port INTEGER NOT NULL,
      smtp_secure INTEGER NOT NULL DEFAULT 1,
      username TEXT NOT NULL,
      encrypted_password TEXT NOT NULL,
      sync_state TEXT NOT NULL DEFAULT '',
      connected_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS files (
      file_id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      kind TEXT NOT NULL,
      folder TEXT NOT NULL DEFAULT '/',
      size_bytes INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL,
      meta TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_files_created ON files(created_at DESC);
    CREATE TABLE IF NOT EXISTS email_accounts (
      account_id TEXT PRIMARY KEY,
      address TEXT NOT NULL,
      provider TEXT NOT NULL DEFAULT 'google',
      sync_state TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS inbox_threads (
      thread_id TEXT PRIMARY KEY,
      account_id TEXT NOT NULL DEFAULT '',
      subject TEXT NOT NULL DEFAULT '',
      snippet TEXT NOT NULL DEFAULT '',
      participants TEXT NOT NULL DEFAULT '[]',
      labels TEXT NOT NULL DEFAULT '[]',
      unread INTEGER NOT NULL DEFAULT 0,
      message_count INTEGER NOT NULL DEFAULT 0,
      last_message_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_inbox_threads_recency
      ON inbox_threads(last_message_at DESC);
    CREATE TABLE IF NOT EXISTS inbox_messages (
      message_id TEXT PRIMARY KEY,
      thread_id TEXT NOT NULL,
      from_addr TEXT NOT NULL DEFAULT '',
      to_addrs TEXT NOT NULL DEFAULT '[]',
      cc_addrs TEXT NOT NULL DEFAULT '[]',
      sent_at TEXT NOT NULL,
      snippet TEXT NOT NULL DEFAULT '',
      body_text TEXT NOT NULL DEFAULT '',
      body_html TEXT NOT NULL DEFAULT '',
      labels TEXT NOT NULL DEFAULT '[]',
      attachments TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_inbox_messages_thread
      ON inbox_messages(thread_id, sent_at);
    CREATE TABLE IF NOT EXISTS calendar_cals (
      cal_id TEXT PRIMARY KEY,
      title TEXT NOT NULL DEFAULT '',
      source TEXT NOT NULL DEFAULT 'local',
      sync_token TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS calendar_events (
      event_id TEXT PRIMARY KEY,
      cal_id TEXT NOT NULL DEFAULT '',
      uid TEXT NOT NULL DEFAULT '',
      title TEXT NOT NULL DEFAULT '',
      starts_at TEXT NOT NULL,
      ends_at TEXT NOT NULL,
      rrule TEXT NOT NULL DEFAULT '',
      location TEXT NOT NULL DEFAULT '',
      origin TEXT NOT NULL DEFAULT 'local',
      meta TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_calendar_events_time
      ON calendar_events(starts_at);
    CREATE TABLE IF NOT EXISTS email_ai_cache (
      message_id TEXT PRIMARY KEY,
      summary TEXT NOT NULL DEFAULT '',
      urgency TEXT NOT NULL DEFAULT '',
      is_spam INTEGER NOT NULL DEFAULT 0,
      suggested_reply TEXT NOT NULL DEFAULT '',
      model_meta TEXT NOT NULL DEFAULT '',
      updated_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_email_ai_cache_updated
      ON email_ai_cache(updated_at DESC);
    CREATE TABLE IF NOT EXISTS email_opinions (
      message_id TEXT PRIMARY KEY,
      needs_reply INTEGER NOT NULL,
      why TEXT NOT NULL DEFAULT '',
      updated_at TEXT NOT NULL
    );
    -- Message-IDs of IMAP threads the inbox forgot (an archive or a trash deletes the rows): a new mail under one is not that
    -- message, and takes neither its key nor its thread (lib/imap/imapClient.ts leftTraces). Bounded in chats.ts.
    CREATE TABLE IF NOT EXISTS inbox_forgotten_messages (
      message_id TEXT PRIMARY KEY,
      forgotten_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_inbox_forgotten_messages_age
      ON inbox_forgotten_messages(forgotten_at);
    CREATE TABLE IF NOT EXISTS memory_facts (
      fact_id TEXT PRIMARY KEY,
      content TEXT NOT NULL,
      source_ref TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_memory_facts_updated
      ON memory_facts(updated_at DESC);
    CREATE TABLE IF NOT EXISTS meetings (
      meeting_id TEXT PRIMARY KEY,
      title TEXT NOT NULL DEFAULT '',
      starts_at TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'draft',
      has_transcript INTEGER NOT NULL DEFAULT 0,
      has_minutes INTEGER NOT NULL DEFAULT 0,
      updated_at TEXT NOT NULL,
      meta TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_meetings_updated
      ON meetings(updated_at DESC);
    CREATE INDEX IF NOT EXISTS idx_turns_chat_seq ON turns(chat_id, seq);
  `);

    // Additive: whether a message's attachments are known ('' = never fetched in full, '[]' = fetched, none).
    const messageCols = (
        db.prepare(`PRAGMA table_info(inbox_messages)`).all() as { name: string }[]
    ).map((c) => c.name);
    if (!messageCols.includes("attachments")) {
        try {
            db.exec(`ALTER TABLE inbox_messages ADD COLUMN attachments TEXT NOT NULL DEFAULT ''`);
        } catch {
            /* present */
        }
    }
    // Additive: the sender's signal headers ('' = not read yet).
    if (!messageCols.includes("headers")) {
        try {
            db.exec(`ALTER TABLE inbox_messages ADD COLUMN headers TEXT NOT NULL DEFAULT ''`);
        } catch {
            /* present */
        }
    }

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
            /* column exists */
        }
    }
    // §5.3 HITL benchmark: the seal timestamp on local-first approvals. Its own
    // guard — a catalog that already had `persona` must still gain this column.
    const approvalCols = (
        db.prepare(`PRAGMA table_info(approvals)`).all() as { name: string }[]
    ).map((c) => c.name);
    if (!approvalCols.includes("resolved_at")) {
        try {
            db.exec(`ALTER TABLE approvals ADD COLUMN resolved_at TEXT NOT NULL DEFAULT ''`);
        } catch {
            /* present */
        }
    }

    db.prepare(
        `INSERT INTO schema_meta (key, value) VALUES ('catalog_version', '9')
         ON CONFLICT(key) DO UPDATE SET value = excluded.value
         WHERE schema_meta.value < excluded.value`,
    ).run();
    ensureEducationSchema(db);
}

export function openCatalogDb(catalogPath: string): Database.Database {
    fs.mkdirSync(path.dirname(catalogPath), { recursive: true, mode: 0o700 });
    const db = new Database(catalogPath);
    db.pragma("journal_mode = WAL");
    db.pragma("busy_timeout = 5000");
    ensureCatalogSchema(db);
    return db;
}
