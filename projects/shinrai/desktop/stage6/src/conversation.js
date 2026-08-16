/**
 * Conversation runtime (§11) — catalog.db sole store; offline load; compaction view.
 */
import { ulid } from "../../stage1/src/ulid.js";
import { countTokens } from "./tokens.js";

export function ensureConversationExtras(catalog) {
  catalog.exec(`
    CREATE TABLE IF NOT EXISTS chat_summaries (
      summary_id TEXT PRIMARY KEY,
      chat_id TEXT NOT NULL REFERENCES chats(chat_id) ON DELETE CASCADE,
      version INTEGER NOT NULL,
      text TEXT NOT NULL,
      covers_through_seq INTEGER NOT NULL,
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS turn_parts (
      part_id TEXT PRIMARY KEY,
      turn_id TEXT NOT NULL REFERENCES turns(turn_id) ON DELETE CASCADE,
      seq INTEGER NOT NULL,
      text TEXT NOT NULL,
      created_at TEXT NOT NULL
    );
  `);
  // visibility column may already exist on turns
  const cols = catalog.prepare(`PRAGMA table_info(turns)`).all().map((c) => c.name);
  if (!cols.includes("visibility")) {
    catalog.exec(`ALTER TABLE turns ADD COLUMN visibility TEXT NOT NULL DEFAULT 'active'`);
  }
  if (!cols.includes("token_count")) {
    catalog.exec(`ALTER TABLE turns ADD COLUMN token_count INTEGER`);
  }
}

export class ConversationManager {
  constructor(catalog) {
    this.db = catalog;
    ensureConversationExtras(catalog);
  }

  createChat({ title = "Chat", projectId = null } = {}) {
    const chatId = ulid();
    const now = new Date().toISOString();
    this.db
      .prepare(
        `INSERT INTO chats(chat_id, project_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)`
      )
      .run(chatId, projectId, title, now, now);
    return chatId;
  }

  appendTurn(chatId, { role, content, createdAt = null, visibility = "active" }) {
    const turnId = ulid();
    const now = createdAt || new Date().toISOString();
    const seqRow = this.db
      .prepare(`SELECT COALESCE(MAX(seq), 0) AS m FROM turns WHERE chat_id = ?`)
      .get(chatId);
    const seq = Number(seqRow.m) + 1;
    const tokens = countTokens(content);
    this.db
      .prepare(
        `INSERT INTO turns(turn_id, chat_id, seq, role, content, created_at, visibility, token_count)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?)`
      )
      .run(turnId, chatId, seq, role, content, now, visibility, tokens);
    this.db
      .prepare(`UPDATE chats SET updated_at = ? WHERE chat_id = ?`)
      .run(now, chatId);
    return { turnId, seq, token_count: tokens };
  }

  /** Offline page load — last N turns, no network. */
  loadChat(chatId, { limit = 50 } = {}) {
    const chat = this.db.prepare(`SELECT * FROM chats WHERE chat_id = ?`).get(chatId);
    if (!chat) {
      const err = new Error("chat not found");
      err.code = "CHAT_NOT_FOUND";
      throw err;
    }
    const turns = this.db
      .prepare(
        `SELECT * FROM turns WHERE chat_id = ? ORDER BY seq DESC LIMIT ?`
      )
      .all(chatId, limit)
      .reverse();
    const summary = this.db
      .prepare(
        `SELECT * FROM chat_summaries WHERE chat_id = ? ORDER BY version DESC LIMIT 1`
      )
      .get(chatId);
    return { chat, turns, summary: summary || null };
  }

  /** Mark older elastic turns compacted (non-destructive). */
  compactBefore(chatId, keepLast = 6) {
    const rows = this.db
      .prepare(
        `SELECT turn_id, seq FROM turns WHERE chat_id = ? AND visibility = 'active' ORDER BY seq`
      )
      .all(chatId);
    if (rows.length <= keepLast) return { compacted: 0 };
    const victims = rows.slice(0, rows.length - keepLast);
    const stmt = this.db.prepare(
      `UPDATE turns SET visibility = 'compacted' WHERE turn_id = ?`
    );
    for (const v of victims) stmt.run(v.turn_id);
    return { compacted: victims.length };
  }

  activeHistory(chatId, { limit = 50 } = {}) {
    return this.db
      .prepare(
        `SELECT * FROM turns WHERE chat_id = ? AND visibility = 'active' ORDER BY seq DESC LIMIT ?`
      )
      .all(chatId, limit)
      .reverse();
  }

  /** Rolling summary every 6 turns (§11.5) — stub text, durable row. */
  maybeSummarize(chatId) {
    const active = this.activeHistory(chatId, { limit: 1000 });
    const last = this.db
      .prepare(
        `SELECT * FROM chat_summaries WHERE chat_id = ? ORDER BY version DESC LIMIT 1`
      )
      .get(chatId);
    const since = last ? active.filter((t) => t.seq > last.covers_through_seq) : active;
    if (since.length < 6) return null;
    const batch = since.slice(0, 6);
    const version = (last?.version || 0) + 1;
    const text = `Summary v${version}: ${batch.map((t) => t.content.slice(0, 40)).join(" · ")}`;
    const summaryId = ulid();
    this.db
      .prepare(
        `INSERT INTO chat_summaries(summary_id, chat_id, version, text, covers_through_seq, created_at)
         VALUES (?, ?, ?, ?, ?, ?)`
      )
      .run(
        summaryId,
        chatId,
        version,
        text,
        batch[batch.length - 1].seq,
        new Date().toISOString()
      );
    return { summaryId, version, text };
  }

  /** Reconstruction inputs for a new turn (§11.3) — evidence re-retrieved by caller. */
  reconstruct(chatId) {
    const { chat, summary } = this.loadChat(chatId, { limit: 1 });
    const history = this.activeHistory(chatId, { limit: 50 });
    const afterSummary = summary
      ? history.filter((t) => t.seq > summary.covers_through_seq)
      : history;
    return {
      chat,
      summary: summary?.text || null,
      history: afterSummary,
    };
  }
}
