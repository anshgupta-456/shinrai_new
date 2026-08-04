/**
 * localFirst/chats.ts — B1 local chat/turn store under catalog.db.
 * Returns Core-shaped ChatRow/TurnRow for route compatibility.
 * Does NOT touch moat, Hermes SessionDB, or Core shinrai.db chat tables.
 */
import crypto from "node:crypto";
import type {
    ChatRow,
    ChatSummaryRow,
    ChatSummaryUpsert,
    ChatUpsert,
    TurnInsert,
    TurnRow,
} from "../../types/shinraiDb.d.ts";
import type { Product } from "../product.ts";
import { openCatalogDb } from "./catalogDb.ts";
import { ensureWorkspace } from "./workspace.ts";

export type LocalChatSearchHit = {
    chat_id: string;
    title: string;
    snippet: string;
    updated_at: string;
};

export class LocalChatStore {
    readonly tenantId: string;
    readonly product: Product;
    readonly catalogPath: string;
    private readonly db;

    constructor(tenantId: string, product: Product, catalogPath: string) {
        this.tenantId = tenantId;
        this.product = product;
        this.catalogPath = catalogPath;
        this.db = openCatalogDb(catalogPath);
    }

    close(): void {
        this.db.close();
    }

    private asChat(row: {
        chat_id: string;
        title: string;
        updated_at: string;
        last_turn_preview: string;
    }): ChatRow {
        return {
            chat_id: row.chat_id,
            tenant_id: this.tenantId,
            product: this.product,
            title: row.title,
            updated_at: row.updated_at,
            last_turn_preview: row.last_turn_preview ?? "",
        };
    }

    private asTurn(row: {
        chat_id: string;
        seq: number;
        role: string;
        content: string;
        persona: string | null;
        created_at: string;
        reasoning: string | null;
    }): TurnRow {
        const role = row.role === "assistant" ? "assistant" : "user";
        return {
            tenant_id: this.tenantId,
            product: this.product,
            chat_id: row.chat_id,
            seq: row.seq,
            role,
            content: row.content,
            persona: row.persona ?? "",
            created_at: row.created_at,
            thinking: row.reasoning ?? "",
        };
    }

    upsertChat(input: ChatUpsert): ChatRow {
        const now = new Date().toISOString();
        const existing = this.getChat(input.chat_id);
        const updatedAt = input.updated_at ?? now;
        const preview = input.last_turn_preview ?? existing?.last_turn_preview ?? "";
        if (existing) {
            this.db
                .prepare(
                    `UPDATE chats SET title = ?, updated_at = ?, last_turn_preview = ? WHERE chat_id = ?`,
                )
                .run(input.title, updatedAt, preview, input.chat_id);
        } else {
            this.db
                .prepare(
                    `INSERT INTO chats (chat_id, project_id, title, created_at, updated_at, last_turn_preview)
                     VALUES (?, NULL, ?, ?, ?, ?)`,
                )
                .run(input.chat_id, input.title, now, updatedAt, preview);
        }
        const row = this.getChat(input.chat_id);
        if (!row) throw new Error("local upsertChat: row vanished");
        return row;
    }

    listChats(): ChatRow[] {
        const rows = this.db
            .prepare(
                `SELECT chat_id, title, updated_at, last_turn_preview
                 FROM chats ORDER BY updated_at DESC`,
            )
            .all() as {
            chat_id: string;
            title: string;
            updated_at: string;
            last_turn_preview: string;
        }[];
        return rows.map((r) => this.asChat(r));
    }

    getChat(chatId: string): ChatRow | null {
        const row = this.db
            .prepare(
                `SELECT chat_id, title, updated_at, last_turn_preview FROM chats WHERE chat_id = ?`,
            )
            .get(chatId) as
            | {
                  chat_id: string;
                  title: string;
                  updated_at: string;
                  last_turn_preview: string;
              }
            | undefined;
        return row ? this.asChat(row) : null;
    }

    renameChat(chatId: string, title: string): ChatRow | null {
        const info = this.db
            .prepare(`UPDATE chats SET title = ?, updated_at = ? WHERE chat_id = ?`)
            .run(title, new Date().toISOString(), chatId);
        if (info.changes === 0) return null;
        return this.getChat(chatId);
    }

    deleteChat(chatId: string): number {
        // FK CASCADE removes turns; summaries also cascade.
        const info = this.db.prepare(`DELETE FROM chats WHERE chat_id = ?`).run(chatId);
        return info.changes;
    }

    appendTurn(chatId: string, input: TurnInsert): TurnRow {
        if (this.getChat(chatId) === null) {
            // Auto-create empty chat so turn routes can persist before network (fail-closed durable).
            this.upsertChat({ chat_id: chatId, title: "" });
        }
        const createdAt = input.created_at ?? new Date().toISOString();
        const turnId = `t_${crypto.randomUUID()}`;
        const row = this.db
            .prepare(
                `INSERT INTO turns (turn_id, chat_id, seq, role, content, reasoning, persona, created_at, visibility)
                 SELECT @turn_id, @chat_id,
                        COALESCE(MAX(seq), 0) + 1, @role, @content, @reasoning, @persona, @created_at, 'active'
                 FROM turns WHERE chat_id = @chat_id
                 RETURNING chat_id, seq, role, content, persona, created_at, reasoning`,
            )
            .get({
                turn_id: turnId,
                chat_id: chatId,
                role: input.role,
                content: input.content,
                reasoning: input.thinking ?? "",
                persona: input.persona ?? "",
                created_at: createdAt,
            }) as
            | {
                  chat_id: string;
                  seq: number;
                  role: string;
                  content: string;
                  persona: string | null;
                  created_at: string;
                  reasoning: string | null;
              }
            | undefined;
        if (!row) throw new Error("local appendTurn: row vanished");
        // Bump chat recency + preview.
        const preview = input.content.trim().slice(0, 240);
        this.db
            .prepare(
                `UPDATE chats SET updated_at = ?, last_turn_preview = ? WHERE chat_id = ?`,
            )
            .run(createdAt, preview, chatId);
        return this.asTurn(row);
    }

    listTurns(chatId: string): TurnRow[] {
        const rows = this.db
            .prepare(
                `SELECT chat_id, seq, role, content, persona, created_at, reasoning
                 FROM turns
                 WHERE chat_id = ? AND visibility = 'active'
                 ORDER BY seq ASC`,
            )
            .all(chatId) as {
            chat_id: string;
            seq: number;
            role: string;
            content: string;
            persona: string | null;
            created_at: string;
            reasoning: string | null;
        }[];
        return rows.map((r) => this.asTurn(r));
    }

    searchChats(query: string, limit = 5): LocalChatSearchHit[] {
        const q = String(query || "").trim();
        if (!q) return [];
        const like = `%${q.replace(/[%_\\]/g, (c) => `\\${c}`)}%`;
        return this.db
            .prepare(
                `SELECT c.chat_id, c.title, c.updated_at,
                        COALESCE(NULLIF(c.last_turn_preview, ''), c.title, '') AS snippet
                 FROM chats c
                 WHERE c.title LIKE ? ESCAPE '\\'
                    OR c.last_turn_preview LIKE ? ESCAPE '\\'
                    OR EXISTS (
                      SELECT 1 FROM turns t
                      WHERE t.chat_id = c.chat_id AND t.content LIKE ? ESCAPE '\\'
                    )
                 ORDER BY c.updated_at DESC
                 LIMIT ?`,
            )
            .all(like, like, like, limit) as LocalChatSearchHit[];
    }

    getChatSummary(chatId: string): ChatSummaryRow | null {
        const row = this.db
            .prepare(
                `SELECT chat_id, version, summary, key_facts, last_summarized_seq, updated_at
                 FROM chat_summaries WHERE chat_id = ?`,
            )
            .get(chatId) as
            | {
                  chat_id: string;
                  version: number;
                  summary: string;
                  key_facts: string;
                  last_summarized_seq: number;
                  updated_at: string;
              }
            | undefined;
        if (!row) return null;
        return {
            tenant_id: this.tenantId,
            product: this.product,
            chat_id: row.chat_id,
            version: row.version,
            summary: row.summary,
            key_facts: row.key_facts,
            last_summarized_seq: row.last_summarized_seq,
            updated_at: row.updated_at,
        };
    }

    upsertChatSummary(chatId: string, input: ChatSummaryUpsert): ChatSummaryRow {
        if (this.getChat(chatId) === null) {
            this.upsertChat({ chat_id: chatId, title: "" });
        }
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT INTO chat_summaries
                   (chat_id, version, summary, key_facts, last_summarized_seq, updated_at)
                 VALUES (@chat_id, 1, @summary, @key_facts, @last_summarized_seq, @updated_at)
                 ON CONFLICT(chat_id) DO UPDATE SET
                   version = chat_summaries.version + 1,
                   summary = excluded.summary,
                   key_facts = excluded.key_facts,
                   last_summarized_seq = excluded.last_summarized_seq,
                   updated_at = excluded.updated_at`,
            )
            .run({
                chat_id: chatId,
                summary: input.summary.slice(0, 1200),
                key_facts: JSON.stringify(input.key_facts.slice(0, 12)),
                last_summarized_seq: input.last_summarized_seq,
                updated_at: now,
            });
        const row = this.getChatSummary(chatId);
        if (!row) throw new Error("local upsertChatSummary: row vanished");
        return row;
    }
}

/** Open (or create) the workspace catalog chat store for (tenant, product). */
export function openLocalChatStore(
    tenant: string,
    product: Product,
    env: NodeJS.ProcessEnv = process.env,
): LocalChatStore {
    const ws = ensureWorkspace(tenant, product, env);
    return new LocalChatStore(tenant, product, ws.catalog);
}
