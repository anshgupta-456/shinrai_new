/**
 * localFirst/chats.ts — B1 local chat/turn store under catalog.db.
 * Returns Core-shaped ChatRow/TurnRow for route compatibility.
 * Does NOT touch moat, Hermes SessionDB, or Core shinrai.db chat tables.
 */
import crypto from "node:crypto";
import type {
    ApprovalDraftInsert,
    ApprovalDraftRow,
    ApprovalDraftStatus,
    CalendarCalRow,
    CalendarCalUpsert,
    CalendarEventRow,
    CalendarEventUpsert,
    ChatRow,
    ChatSummaryRow,
    ChatSummaryUpsert,
    ChatUpsert,
    EmailAccountRow,
    EmailAccountUpsert,
    EmailAiCacheRow,
    EmailAiCacheUpsert,
    FileInsert,
    FileRow,
    GithubAccountRow,
    GithubAccountUpsert,
    GoogleAccountRow,
    GoogleAccountUpsert,
    ImapAccountRow,
    ImapAccountUpsert,
    InboxMessageRow,
    InboxMessageUpsert,
    InboxThreadRow,
    InboxThreadUpsert,
    RunEventRow,
    RunRow,
    TurnInsert,
    TurnRow,
} from "../../types/shinraiDb.d.ts";
import type { Product } from "../product.ts";
import {
    backfillEducationFromFileRows as eduBackfillEducationFromFileRows,
    bindGradeRubric as eduBindGradeRubric,
    bindGradeStudent as eduBindGradeStudent,
    claimWebhookDelivery as eduClaimWebhookDelivery,
    getExam as eduGetExam,
    getGrade as eduGetGrade,
    getStudent as eduGetStudent,
    importRosterCsv as eduImportRosterCsv,
    insertExam as eduInsertExam,
    insertGrade as eduInsertGrade,
    insertRubric as eduInsertRubric,
    insertRubricAdjustments as eduInsertRubricAdjustments,
    listRecentRubricAdjustments as eduListRecentRubricAdjustments,
    insertStudent as eduInsertStudent,
    listExamQuestions as eduListExamQuestions,
    listExams as eduListExams,
    listGradeItems as eduListGradeItems,
    listGrades as eduListGrades,
    listRubricCriteria as eduListRubricCriteria,
    listRubrics as eduListRubrics,
    listStudents as eduListStudents,
    promoteRubricFromFileRow as eduPromoteRubricFromFileRow,
    proposeStudentsForName as eduProposeStudentsForName,
    upsertRubric as eduUpsertRubric,
    type EduCriterionInput,
    type EduExamInsert,
    type EduGradeInsert,
    type EduRubricAdjustmentInsert,
    type EduStudentInsert,
} from "../educationDomain.ts";
import { openCatalogDb } from "./catalogDb.ts";
import { ensureWorkspace } from "./workspace.ts";

/** Open (or reuse) the workspace catalog chat store for (tenant, product). */
const _storeCache = new Map<string, LocalChatStore>();

/** Forgotten IMAP Message-IDs kept in a workspace, newest first (the same bound as the Core store). */
const FORGOTTEN_MESSAGES_KEPT = 50_000;

export type LocalChatSearchHit = {
    chat_id: string;
    title: string;
    snippet: string;
    updated_at: string;
};

/** Local-first meetings SoR (desktop catalog; not Core shinrai.db yet). */
export type MeetingRow = {
    tenant_id: string;
    product: Product;
    meeting_id: string;
    title: string;
    starts_at: string;
    status: string;
    has_transcript: number;
    has_minutes: number;
    updated_at: string;
    meta: string;
};

export type MeetingUpsert = {
    meeting_id: string;
    title: string;
    starts_at?: string;
    status?: string;
    has_transcript?: number;
    has_minutes?: number;
    updated_at?: string;
    meta?: string;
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
        if (_storeCache.get(this.catalogPath) === this) {
            _storeCache.delete(this.catalogPath);
        }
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
            // The local-first workspace store has no TRUST columns yet, so a
            // rehydrated turn carries no chips rather than pretending to.
            citations: "",
            verifications: "",
            // ...nor a run-stats column: a rehydrated turn shows no token line and
            // does not feed the context meter until the next answer.
            run_stats: "",
            // ...nor a trajectory column: a rehydrated turn has no Trajectory rows.
            trajectory: "",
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
        // FK CASCADE removes turns + summaries. Runs have no FK (match Core) — wipe explicitly.
        const runIds = (
            this.db.prepare(`SELECT run_id FROM runs WHERE chat_id = ?`).all(chatId) as {
                run_id: string;
            }[]
        ).map((r) => r.run_id);
        const wipeEvents = this.db.prepare(`DELETE FROM run_events WHERE run_id = ?`);
        for (const id of runIds) wipeEvents.run(id);
        this.db.prepare(`DELETE FROM runs WHERE chat_id = ?`).run(chatId);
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

    // ── durable agent runs (local-first journal on catalog.db) ───────────────
    private asRun(row: {
        run_id: string;
        chat_id: string;
        persona: string;
        status: string;
        hermes_run_id: string;
        started_at: string;
        finished_at: string | null;
        terminal_code: string | null;
        terminal_message: string | null;
    }): RunRow {
        const status =
            row.status === "finished" || row.status === "error" || row.status === "cancelled"
                ? row.status
                : "active";
        return {
            tenant_id: this.tenantId,
            product: this.product,
            run_id: row.run_id,
            chat_id: row.chat_id,
            persona: row.persona ?? "",
            status,
            hermes_run_id: row.hermes_run_id ?? "",
            started_at: row.started_at,
            finished_at: row.finished_at,
            terminal_code: row.terminal_code,
            terminal_message: row.terminal_message,
        };
    }

    insertRun(input: {
        run_id: string;
        chat_id: string;
        persona?: string;
        hermes_run_id?: string;
    }): void {
        this.db
            .prepare(
                `INSERT INTO runs (run_id, chat_id, persona, status, hermes_run_id, started_at)
                 VALUES (@run_id, @chat_id, @persona, 'active', @hermes_run_id, @started_at)
                 ON CONFLICT (run_id) DO NOTHING`,
            )
            .run({
                run_id: input.run_id,
                chat_id: input.chat_id,
                persona: input.persona ?? "",
                hermes_run_id: input.hermes_run_id ?? input.run_id,
                started_at: new Date().toISOString(),
            });
    }

    updateRunTerminal(
        runId: string,
        status: "finished" | "error" | "cancelled",
        code?: string,
        message?: string,
    ): void {
        this.db
            .prepare(
                `UPDATE runs SET status = @status, finished_at = @finished_at,
                        terminal_code = @code, terminal_message = @message
                 WHERE run_id = @run_id AND status = 'active'`,
            )
            .run({
                run_id: runId,
                status,
                finished_at: new Date().toISOString(),
                code: code ?? null,
                message: message ? message.slice(0, 2000) : null,
            });
    }

    getRun(runId: string): RunRow | null {
        const row = this.db.prepare(`SELECT * FROM runs WHERE run_id = ?`).get(runId) as
            | {
                  run_id: string;
                  chat_id: string;
                  persona: string;
                  status: string;
                  hermes_run_id: string;
                  started_at: string;
                  finished_at: string | null;
                  terminal_code: string | null;
                  terminal_message: string | null;
              }
            | undefined;
        return row ? this.asRun(row) : null;
    }

    getActiveRunForChat(chatId: string): RunRow | null {
        const row = this.db
            .prepare(
                `SELECT * FROM runs
                 WHERE chat_id = ? AND status = 'active'
                   AND started_at > datetime('now', '-20 minutes')
                 ORDER BY started_at DESC LIMIT 1`,
            )
            .get(chatId) as
            | {
                  run_id: string;
                  chat_id: string;
                  persona: string;
                  status: string;
                  hermes_run_id: string;
                  started_at: string;
                  finished_at: string | null;
                  terminal_code: string | null;
                  terminal_message: string | null;
              }
            | undefined;
        return row ? this.asRun(row) : null;
    }

    appendRunEvent(runId: string, eventType: string, payloadJson: string): number {
        const row = this.db
            .prepare(
                `INSERT INTO run_events (run_id, seq, event_type, payload_json, created_at)
                 SELECT @run_id, COALESCE(MAX(seq), 0) + 1, @event_type, @payload_json, @created_at
                 FROM run_events
                 WHERE run_id = @run_id
                 RETURNING seq`,
            )
            .get({
                run_id: runId,
                event_type: eventType,
                payload_json: payloadJson,
                created_at: new Date().toISOString(),
            }) as { seq: number } | undefined;
        if (!row) throw new Error("local appendRunEvent: row vanished after write");
        return row.seq;
    }

    getRunEventsSince(runId: string, afterSeq: number): RunEventRow[] {
        const rows = this.db
            .prepare(
                `SELECT run_id, seq, event_type, payload_json, created_at
                 FROM run_events
                 WHERE run_id = ? AND seq > ?
                 ORDER BY seq ASC`,
            )
            .all(runId, afterSeq) as Array<{
            run_id: string;
            seq: number;
            event_type: string;
            payload_json: string;
            created_at: string;
        }>;
        return rows.map((r) => ({
            tenant_id: this.tenantId,
            product: this.product,
            run_id: r.run_id,
            seq: r.seq,
            event_type: r.event_type,
            payload_json: r.payload_json,
            created_at: r.created_at,
        }));
    }

    countRunEvents(runId: string): number {
        const row = this.db
            .prepare(`SELECT COUNT(*) AS n FROM run_events WHERE run_id = ?`)
            .get(runId) as { n: number };
        return row.n;
    }

    // ── approvals (local-first moat draft store on catalog.db) ────────────────
    private asDraft(row: {
        draft_id: string;
        action_kind: string;
        token: string;
        status: string;
        title: string;
        summary: string;
        expires_at: string;
        created_at: string;
        resolved_at: string;
        meta: string;
    }): ApprovalDraftRow {
        const status = (
            ["pending", "approving", "approved", "rejected"] as const
        ).includes(row.status as ApprovalDraftStatus)
            ? (row.status as ApprovalDraftStatus)
            : "pending";
        return {
            draft_id: row.draft_id,
            tenant_id: this.tenantId,
            product: this.product,
            action_kind: row.action_kind,
            token: row.token,
            status,
            title: row.title ?? "",
            summary: row.summary ?? "",
            expires_at: row.expires_at,
            created_at: row.created_at,
            resolved_at: row.resolved_at ?? "",
            meta: row.meta ?? "",
        };
    }

    insertDraft(input: ApprovalDraftInsert): ApprovalDraftRow {
        this.db
            .prepare(
                `INSERT INTO approvals (draft_id, action_kind, token, status, title, summary, expires_at, created_at, meta)
                 VALUES (@draft_id, @action_kind, @token, 'pending', @title, @summary, @expires_at, @created_at, '')`,
            )
            .run({
                draft_id: input.draft_id,
                action_kind: input.action_kind,
                token: input.token,
                title: input.title,
                summary: input.summary,
                expires_at: input.expires_at,
                created_at: input.created_at ?? new Date().toISOString(),
            });
        const row = this.getDraft(input.draft_id);
        if (!row) throw new Error("local insertDraft: row vanished after write");
        return row;
    }

    claimDraft(draftId: string): boolean {
        const info = this.db
            .prepare(
                `UPDATE approvals SET status = 'approving'
                 WHERE draft_id = ? AND status = 'pending'`,
            )
            .run(draftId);
        return info.changes === 1;
    }

    releaseClaim(draftId: string): boolean {
        const info = this.db
            .prepare(
                `UPDATE approvals SET status = 'pending'
                 WHERE draft_id = ? AND status = 'approving'`,
            )
            .run(draftId);
        return info.changes === 1;
    }

    getDraft(draftId: string): ApprovalDraftRow | null {
        const row = this.db
            .prepare(
                `SELECT draft_id, action_kind, token, status, title, summary, expires_at, created_at, resolved_at, meta
                 FROM approvals WHERE draft_id = ?`,
            )
            .get(draftId) as
            | {
                  draft_id: string;
                  action_kind: string;
                  token: string;
                  status: string;
                  title: string;
                  summary: string;
                  expires_at: string;
                  created_at: string;
                  resolved_at: string;
                  meta: string;
              }
            | undefined;
        return row ? this.asDraft(row) : null;
    }

    listDrafts(status?: ApprovalDraftStatus): ApprovalDraftRow[] {
        const rows = status
            ? (this.db
                  .prepare(
                      `SELECT draft_id, action_kind, token, status, title, summary, expires_at, created_at, resolved_at, meta
                       FROM approvals WHERE status = ? ORDER BY created_at DESC`,
                  )
                  .all(status) as Array<{
                  draft_id: string;
                  action_kind: string;
                  token: string;
                  status: string;
                  title: string;
                  summary: string;
                  expires_at: string;
                  created_at: string;
                  resolved_at: string;
                  meta: string;
              }>)
            : (this.db
                  .prepare(
                      `SELECT draft_id, action_kind, token, status, title, summary, expires_at, created_at, resolved_at, meta
                       FROM approvals ORDER BY created_at DESC`,
                  )
                  .all() as Array<{
                  draft_id: string;
                  action_kind: string;
                  token: string;
                  status: string;
                  title: string;
                  summary: string;
                  expires_at: string;
                  created_at: string;
                  resolved_at: string;
                  meta: string;
              }>);
        return rows.map((r) => this.asDraft(r));
    }

    resolveDraft(draftId: string, status: "approved" | "rejected"): ApprovalDraftRow | null {
        const info = this.db
            .prepare(`UPDATE approvals SET status = ?, resolved_at = ? WHERE draft_id = ?`)
            .run(status, new Date().toISOString(), draftId);
        if (info.changes === 0) return null;
        return this.getDraft(draftId);
    }

    setApprovalMeta(draftId: string, meta: string): number {
        return this.db
            .prepare(`UPDATE approvals SET meta = ? WHERE draft_id = ?`)
            .run(meta, draftId).changes;
    }

    // ── credential vaults (encrypted blobs; Core still owns AES key) ──────────
    getGoogleAccount(): GoogleAccountRow | null {
        const row = this.db
            .prepare(
                `SELECT email, encrypted_refresh, scopes, connected_at FROM google_accounts LIMIT 1`,
            )
            .get() as
            | {
                  email: string;
                  encrypted_refresh: string;
                  scopes: string;
                  connected_at: string;
              }
            | undefined;
        if (!row) return null;
        return {
            tenant_id: this.tenantId,
            product: this.product,
            email: row.email,
            encrypted_refresh: row.encrypted_refresh,
            scopes: row.scopes,
            connected_at: row.connected_at,
        };
    }

    upsertGoogleAccount(input: GoogleAccountUpsert): GoogleAccountRow {
        const now = input.connected_at ?? new Date().toISOString();
        this.db.exec(`DELETE FROM google_accounts`);
        this.db
            .prepare(
                `INSERT INTO google_accounts (email, encrypted_refresh, scopes, connected_at)
                 VALUES (@email, @encrypted_refresh, @scopes, @connected_at)`,
            )
            .run({
                email: input.email,
                encrypted_refresh: input.encrypted_refresh,
                scopes: input.scopes,
                connected_at: now,
            });
        const row = this.getGoogleAccount();
        if (!row) throw new Error("local upsertGoogleAccount: row vanished");
        return row;
    }

    deleteGoogleAccount(): number {
        return this.db.prepare(`DELETE FROM google_accounts`).run().changes;
    }

    getGithubAccount(): GithubAccountRow | null {
        const row = this.db
            .prepare(
                `SELECT login, encrypted_token, scopes, connected_at FROM github_accounts LIMIT 1`,
            )
            .get() as
            | {
                  login: string;
                  encrypted_token: string;
                  scopes: string;
                  connected_at: string;
              }
            | undefined;
        if (!row) return null;
        return {
            tenant_id: this.tenantId,
            product: this.product,
            login: row.login,
            encrypted_token: row.encrypted_token,
            scopes: row.scopes,
            connected_at: row.connected_at,
        };
    }

    upsertGithubAccount(input: GithubAccountUpsert): GithubAccountRow {
        const now = input.connected_at ?? new Date().toISOString();
        this.db.exec(`DELETE FROM github_accounts`);
        this.db
            .prepare(
                `INSERT INTO github_accounts (login, encrypted_token, scopes, connected_at)
                 VALUES (@login, @encrypted_token, @scopes, @connected_at)`,
            )
            .run({
                login: input.login,
                encrypted_token: input.encrypted_token,
                scopes: input.scopes ?? "",
                connected_at: now,
            });
        const row = this.getGithubAccount();
        if (!row) throw new Error("local upsertGithubAccount: row vanished");
        return row;
    }

    deleteGithubAccount(): number {
        return this.db.prepare(`DELETE FROM github_accounts`).run().changes;
    }

    getImapAccount(): ImapAccountRow | null {
        const row = this.db
            .prepare(
                `SELECT address, imap_host, imap_port, imap_secure, smtp_host, smtp_port,
                        smtp_secure, username, encrypted_password, sync_state, connected_at
                 FROM imap_accounts LIMIT 1`,
            )
            .get() as
            | {
                  address: string;
                  imap_host: string;
                  imap_port: number;
                  imap_secure: number;
                  smtp_host: string;
                  smtp_port: number;
                  smtp_secure: number;
                  username: string;
                  encrypted_password: string;
                  sync_state: string;
                  connected_at: string;
              }
            | undefined;
        if (!row) return null;
        return {
            tenant_id: this.tenantId,
            product: this.product,
            ...row,
        };
    }

    upsertImapAccount(input: ImapAccountUpsert): ImapAccountRow {
        const now = input.connected_at ?? new Date().toISOString();
        this.db.exec(`DELETE FROM imap_accounts`);
        this.db
            .prepare(
                `INSERT INTO imap_accounts (
                   address, imap_host, imap_port, imap_secure, smtp_host, smtp_port,
                   smtp_secure, username, encrypted_password, sync_state, connected_at
                 ) VALUES (
                   @address, @imap_host, @imap_port, @imap_secure, @smtp_host, @smtp_port,
                   @smtp_secure, @username, @encrypted_password, @sync_state, @connected_at
                 )`,
            )
            .run({
                address: input.address,
                imap_host: input.imap_host,
                imap_port: input.imap_port,
                imap_secure: input.imap_secure,
                smtp_host: input.smtp_host,
                smtp_port: input.smtp_port,
                smtp_secure: input.smtp_secure,
                username: input.username,
                encrypted_password: input.encrypted_password,
                sync_state: input.sync_state ?? "",
                connected_at: now,
            });
        const row = this.getImapAccount();
        if (!row) throw new Error("local upsertImapAccount: row vanished");
        return row;
    }

    setImapSyncState(syncState: string): void {
        this.db.prepare(`UPDATE imap_accounts SET sync_state = ?`).run(syncState);
    }

    deleteImapAccount(): number {
        return this.db.prepare(`DELETE FROM imap_accounts`).run().changes;
    }

    // ── files (local-first catalog; blobs live under workspace/blobs) ─────────
    private asFile(row: {
        file_id: string;
        name: string;
        kind: string;
        folder: string;
        size_bytes: number;
        created_at: string;
        meta: string;
    }): FileRow {
        return {
            file_id: row.file_id,
            tenant_id: this.tenantId,
            product: this.product,
            name: row.name,
            kind: row.kind,
            folder: row.folder,
            size_bytes: row.size_bytes,
            created_at: row.created_at,
            meta: row.meta ?? "",
        };
    }

    insertFile(input: FileInsert): FileRow {
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT INTO files (file_id, name, kind, folder, size_bytes, created_at, meta)
                 VALUES (@file_id, @name, @kind, @folder, @size_bytes, @created_at, @meta)`,
            )
            .run({
                file_id: input.file_id,
                name: input.name,
                kind: input.kind,
                folder: input.folder ?? "/",
                size_bytes: input.size_bytes,
                created_at: input.created_at ?? now,
                meta: input.meta ?? "",
            });
        const row = this.getFile(input.file_id);
        if (row === null) throw new Error("local insertFile: row vanished after write");
        return row;
    }

    listFiles(): FileRow[] {
        const rows = this.db
            .prepare(
                `SELECT file_id, name, kind, folder, size_bytes, created_at, meta
                 FROM files ORDER BY created_at DESC`,
            )
            .all() as Array<{
            file_id: string;
            name: string;
            kind: string;
            folder: string;
            size_bytes: number;
            created_at: string;
            meta: string;
        }>;
        return rows.map((r) => this.asFile(r));
    }

    upsertMeeting(input: MeetingUpsert): MeetingRow {
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT INTO meetings (meeting_id, title, starts_at, status,
                                       has_transcript, has_minutes, updated_at, meta)
                 VALUES (@meeting_id, @title, @starts_at, @status,
                         @has_transcript, @has_minutes, @updated_at, @meta)
                 ON CONFLICT (meeting_id) DO UPDATE SET
                     title = excluded.title,
                     starts_at = excluded.starts_at,
                     status = excluded.status,
                     has_transcript = excluded.has_transcript,
                     has_minutes = excluded.has_minutes,
                     updated_at = excluded.updated_at,
                     meta = excluded.meta`,
            )
            .run({
                meeting_id: input.meeting_id,
                title: input.title,
                starts_at: input.starts_at ?? "",
                status: input.status ?? "draft",
                has_transcript: input.has_transcript ?? 0,
                has_minutes: input.has_minutes ?? 0,
                updated_at: input.updated_at ?? now,
                meta: input.meta ?? "",
            });
        const row = this.getMeeting(input.meeting_id);
        if (!row) throw new Error("local upsertMeeting: row vanished");
        return row;
    }

    listMeetings(limit = 50): MeetingRow[] {
        const rows = this.db
            .prepare(
                `SELECT * FROM meetings
                 ORDER BY CASE WHEN starts_at = '' THEN updated_at ELSE starts_at END DESC
                 LIMIT ?`,
            )
            .all(limit) as Array<Omit<MeetingRow, "tenant_id" | "product">>;
        return rows.map((r) => ({
            tenant_id: this.tenantId,
            product: this.product,
            ...r,
        }));
    }

    getMeeting(meetingId: string): MeetingRow | null {
        const row = this.db
            .prepare(`SELECT * FROM meetings WHERE meeting_id = ?`)
            .get(meetingId) as Omit<MeetingRow, "tenant_id" | "product"> | undefined;
        if (!row) return null;
        return { tenant_id: this.tenantId, product: this.product, ...row };
    }

    deleteMeeting(meetingId: string): void {
        this.db.prepare(`DELETE FROM meetings WHERE meeting_id = ?`).run(meetingId);
    }

    searchFiles(query: string, limit = 5): FileRow[] {
        const q = String(query || "").trim();
        if (!q) return [];
        const like = `%${q.replace(/[%_\\]/g, (c) => `\\${c}`)}%`;
        const rows = this.db
            .prepare(
                `SELECT file_id, name, kind, folder, size_bytes, created_at, meta
                 FROM files
                 WHERE name LIKE ? ESCAPE '\\'
                 ORDER BY created_at DESC
                 LIMIT ?`,
            )
            .all(like, limit) as Array<{
            file_id: string;
            name: string;
            kind: string;
            folder: string;
            size_bytes: number;
            created_at: string;
            meta: string;
        }>;
        return rows.map((r) => this.asFile(r));
    }

    getFile(fileId: string): FileRow | null {
        const row = this.db
            .prepare(
                `SELECT file_id, name, kind, folder, size_bytes, created_at, meta
                 FROM files WHERE file_id = ?`,
            )
            .get(fileId) as
            | {
                  file_id: string;
                  name: string;
                  kind: string;
                  folder: string;
                  size_bytes: number;
                  created_at: string;
                  meta: string;
              }
            | undefined;
        return row ? this.asFile(row) : null;
    }

    deleteFile(fileId: string): number {
        return this.db.prepare(`DELETE FROM files WHERE file_id = ?`).run(fileId).changes;
    }

    // ── inbox / calendar mirrors (local-first read plane on catalog.db) ───────
    upsertEmailAccount(input: EmailAccountUpsert): EmailAccountRow {
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT INTO email_accounts (account_id, address, provider, sync_state, created_at)
                 VALUES (@account_id, @address, @provider, @sync_state, @created_at)
                 ON CONFLICT (account_id) DO UPDATE SET
                     address = excluded.address, provider = excluded.provider,
                     sync_state = excluded.sync_state`,
            )
            .run({
                account_id: input.account_id,
                address: input.address,
                provider: input.provider,
                sync_state: input.sync_state ?? "",
                created_at: now,
            });
        const row = this.getEmailAccount(input.account_id);
        if (!row) throw new Error("local upsertEmailAccount: row vanished");
        return row;
    }

    listEmailAccounts(): EmailAccountRow[] {
        const rows = this.db
            .prepare(`SELECT * FROM email_accounts ORDER BY created_at`)
            .all() as Array<{
            account_id: string;
            address: string;
            provider: string;
            sync_state: string;
            created_at: string;
        }>;
        return rows.map((r) => ({
            tenant_id: this.tenantId,
            product: this.product,
            ...r,
        }));
    }

    getEmailAccount(accountId: string): EmailAccountRow | null {
        const row = this.db
            .prepare(`SELECT * FROM email_accounts WHERE account_id = ?`)
            .get(accountId) as
            | {
                  account_id: string;
                  address: string;
                  provider: string;
                  sync_state: string;
                  created_at: string;
              }
            | undefined;
        if (!row) return null;
        return { tenant_id: this.tenantId, product: this.product, ...row };
    }

    upsertInboxThread(input: InboxThreadUpsert): InboxThreadRow {
        this.db
            .prepare(
                `INSERT INTO inbox_threads (thread_id, account_id, subject, snippet,
                                            participants, labels, unread, message_count, last_message_at)
                 VALUES (@thread_id, @account_id, @subject, @snippet, @participants, @labels,
                         @unread, @message_count, @last_message_at)
                 ON CONFLICT (thread_id) DO UPDATE SET
                     account_id = excluded.account_id, subject = excluded.subject,
                     snippet = excluded.snippet, participants = excluded.participants,
                     labels = excluded.labels, unread = excluded.unread,
                     message_count = excluded.message_count, last_message_at = excluded.last_message_at`,
            )
            .run({
                thread_id: input.thread_id,
                account_id: input.account_id,
                subject: input.subject,
                snippet: input.snippet ?? "",
                participants: input.participants ?? "[]",
                labels: input.labels ?? "[]",
                unread: input.unread ?? 0,
                message_count: input.message_count ?? 0,
                last_message_at: input.last_message_at,
            });
        const row = this.getInboxThread(input.thread_id);
        if (!row) throw new Error("local upsertInboxThread: row vanished");
        return row;
    }

    listInboxThreads(limit = 50, offset = 0): InboxThreadRow[] {
        const rows = this.db
            .prepare(
                `SELECT * FROM inbox_threads ORDER BY last_message_at DESC, thread_id DESC LIMIT ? OFFSET ?`,
            )
            .all(limit, Math.max(0, Math.floor(offset) || 0)) as Array<Omit<InboxThreadRow, "tenant_id" | "product">>;
        return rows.map((r) => ({
            tenant_id: this.tenantId,
            product: this.product,
            ...r,
        }));
    }

    countInboxThreads(): number {
        return (this.db.prepare(`SELECT COUNT(*) AS n FROM inbox_threads`).get() as { n: number }).n;
    }

    listInboxThreadsByLabel(label: string, limit = 50): InboxThreadRow[] {
        const rows = this.db
            .prepare(
                `SELECT t.* FROM inbox_threads t
                 WHERE EXISTS (SELECT 1 FROM json_each(t.labels) je WHERE je.value = ?)
                 ORDER BY t.last_message_at DESC LIMIT ?`,
            )
            .all(label, limit) as Array<Omit<InboxThreadRow, "tenant_id" | "product">>;
        return rows.map((r) => ({
            tenant_id: this.tenantId,
            product: this.product,
            ...r,
        }));
    }

    getInboxThread(threadId: string): InboxThreadRow | null {
        const row = this.db
            .prepare(`SELECT * FROM inbox_threads WHERE thread_id = ?`)
            .get(threadId) as Omit<InboxThreadRow, "tenant_id" | "product"> | undefined;
        if (!row) return null;
        return { tenant_id: this.tenantId, product: this.product, ...row };
    }

    setInboxThreadUnread(threadId: string, unread: number): void {
        this.db
            .prepare(`UPDATE inbox_threads SET unread = ? WHERE thread_id = ?`)
            .run(unread, threadId);
    }

    deleteInboxThread(threadId: string): void {
        this.db.prepare(`DELETE FROM inbox_messages WHERE thread_id = ?`).run(threadId);
        this.db.prepare(`DELETE FROM inbox_threads WHERE thread_id = ?`).run(threadId);
    }

    /** The same contract as the Core store (db/shinraiDb.ts): the ids of an IMAP thread the inbox forgot, the newest `keep` kept. */
    rememberForgottenMessages(messageIds: readonly string[], keep = FORGOTTEN_MESSAGES_KEPT): void {
        if (messageIds.length === 0) return;
        const now = new Date().toISOString();
        // REPLACE, not an update: an id forgotten again is the newest, ties within one millisecond included (rowid breaks them).
        const put = this.db.prepare(`INSERT OR REPLACE INTO inbox_forgotten_messages (message_id, forgotten_at) VALUES (?, ?)`);
        this.db.transaction(() => {
            for (const id of messageIds) put.run(id, now);
            this.db
                .prepare(
                    `DELETE FROM inbox_forgotten_messages WHERE rowid IN
                         (SELECT rowid FROM inbox_forgotten_messages ORDER BY forgotten_at DESC, rowid DESC LIMIT -1 OFFSET ?)`,
                )
                .run(Math.max(0, Math.floor(keep)));
        })();
    }

    isForgottenMessage(messageId: string): boolean {
        return this.db.prepare(`SELECT 1 FROM inbox_forgotten_messages WHERE message_id = ?`).get(messageId) !== undefined;
    }

    /**
     * One stored message by its id, or null. The IMAP sync asks before it stores: without this read every Message-ID looked new
     * here, so a second mail under a stored one's id rewrote it and no reply found the message it answers.
     */
    getInboxMessage(messageId: string): InboxMessageRow | null {
        const row = this.db
            .prepare(`SELECT * FROM inbox_messages WHERE message_id = ?`)
            .get(messageId) as Omit<InboxMessageRow, "tenant_id" | "product"> | undefined;
        return row ? { tenant_id: this.tenantId, product: this.product, ...row } : null;
    }

    upsertInboxMessage(input: InboxMessageUpsert): InboxMessageRow {
        this.db
            .prepare(
                `INSERT INTO inbox_messages (message_id, thread_id, from_addr,
                                             to_addrs, cc_addrs, sent_at, snippet, body_text, body_html, labels, attachments, headers)
                 VALUES (@message_id, @thread_id, @from_addr, @to_addrs, @cc_addrs,
                         @sent_at, @snippet, @body_text, @body_html, @labels, @attachments, @headers)
                 ON CONFLICT (message_id) DO UPDATE SET
                     thread_id = excluded.thread_id, from_addr = excluded.from_addr,
                     to_addrs = excluded.to_addrs, cc_addrs = excluded.cc_addrs,
                     sent_at = excluded.sent_at, snippet = excluded.snippet,
                     body_text = excluded.body_text, body_html = excluded.body_html,
                     labels = excluded.labels,
                     attachments = CASE WHEN excluded.attachments = '' THEN inbox_messages.attachments ELSE excluded.attachments END,
                     headers = CASE WHEN excluded.headers = '' THEN inbox_messages.headers ELSE excluded.headers END,
                     cc_addrs = CASE WHEN excluded.headers = '' AND excluded.cc_addrs = '[]' THEN inbox_messages.cc_addrs ELSE excluded.cc_addrs END`,
            )
            .run({
                message_id: input.message_id,
                thread_id: input.thread_id,
                from_addr: input.from_addr,
                to_addrs: input.to_addrs ?? "[]",
                cc_addrs: input.cc_addrs ?? "[]",
                sent_at: input.sent_at,
                snippet: input.snippet ?? "",
                body_text: input.body_text ?? "",
                body_html: input.body_html ?? "",
                labels: input.labels ?? "[]",
                attachments: input.attachments ?? "",
                headers: input.headers ?? "",
            });
        const row = this.db
            .prepare(`SELECT * FROM inbox_messages WHERE message_id = ?`)
            .get(input.message_id) as Omit<InboxMessageRow, "tenant_id" | "product"> | undefined;
        if (!row) throw new Error("local upsertInboxMessage: row vanished");
        return { tenant_id: this.tenantId, product: this.product, ...row };
    }

    listThreadMessagesLite(threadId: string): InboxMessageRow[] {
        const rows = this.db
            .prepare(
                `SELECT message_id, thread_id, from_addr, to_addrs, cc_addrs, sent_at, snippet,
                        substr(body_text, 1, 80000) AS body_text, '' AS body_html, labels, attachments, headers
                 FROM inbox_messages WHERE thread_id = ? ORDER BY sent_at`,
            )
            .all(threadId) as Array<Omit<InboxMessageRow, "tenant_id" | "product">>;
        return rows.map((r) => ({ tenant_id: this.tenantId, product: this.product, ...r }));
    }

    setInboxMessageSignals(messageId: string, ccAddrs: string, headers: string): number {
        return this.db
            .prepare(`UPDATE inbox_messages SET cc_addrs = ?, headers = ? WHERE message_id = ?`)
            .run(ccAddrs, headers, messageId).changes;
    }

    listThreadsMissingSignals(limit: number): string[] {
        return (
            this.db
                .prepare(
                    `SELECT t.thread_id FROM inbox_threads t
                     WHERE EXISTS (SELECT 1 FROM inbox_messages m WHERE m.thread_id = t.thread_id AND m.headers = '')
                     ORDER BY t.last_message_at DESC LIMIT ?`,
                )
                .all(Math.max(1, Math.floor(limit))) as { thread_id: string }[]
        ).map((r) => r.thread_id);
    }

    /** The same contract as the Core store (db/shinraiDb.ts): Gmail threads whose stored labels say they may have left the inbox. */
    listThreadsMaybeOutsideInbox(afterThreadId: string, limit: number): string[] {
        return (
            this.db
                .prepare(
                    `SELECT t.thread_id FROM inbox_threads t
                     WHERE t.account_id = 'google-primary' AND t.thread_id > ?
                       AND EXISTS (SELECT 1 FROM inbox_messages m WHERE m.thread_id = t.thread_id)
                       AND (instr(t.labels, '"INBOX"') = 0 OR instr(t.labels, '"SPAM"') > 0 OR instr(t.labels, '"TRASH"') > 0
                            OR EXISTS (SELECT 1 FROM inbox_messages m
                                       WHERE m.thread_id = t.thread_id AND (instr(m.labels, '"SPAM"') > 0 OR instr(m.labels, '"TRASH"') > 0)))
                     ORDER BY t.thread_id LIMIT ?`,
                )
                .all(afterThreadId, Math.max(1, Math.floor(limit))) as { thread_id: string }[]
        ).map((r) => r.thread_id);
    }

    /**
     * The same contract as the Core store (db/shinraiDb.ts): only mail the owner SENT counts — a SENT label, or a Gmail thread
     * ('google-primary') stored before message labels were kept — and only rows whose From line `isOwner` accepts; without it,
     * none. A From line is the sender's to write: counting any that held the owner's address let a display name make strangers
     * "people the owner writes to".
     */
    listRecipientsOfMessagesFrom(address: string, isOwner: (fromAddr: string) => boolean): string[] {
        const a = address.trim().toLowerCase();
        if (a === "") return [];
        const rows = this.db
            .prepare(
                `SELECT m.from_addr, m.to_addrs, m.cc_addrs FROM inbox_messages m
                 WHERE instr(lower(m.from_addr), ?) > 0
                   AND (instr(m.labels, '"SENT"') > 0
                        OR (m.labels = '[]'
                            AND EXISTS (SELECT 1 FROM inbox_threads t
                                        WHERE t.thread_id = m.thread_id AND t.account_id = 'google-primary')
                            AND NOT EXISTS (SELECT 1 FROM inbox_messages o
                                            WHERE o.thread_id = m.thread_id AND o.labels <> '[]')))`,
            )
            .all(a) as Array<{ from_addr: string; to_addrs: string; cc_addrs: string }>;
        return rows.filter((r) => isOwner?.(r.from_addr) === true).flatMap((r) => [r.to_addrs, r.cc_addrs]);
    }

    listThreadMessages(threadId: string): InboxMessageRow[] {
        const rows = this.db
            .prepare(
                `SELECT * FROM inbox_messages WHERE thread_id = ? ORDER BY sent_at`,
            )
            .all(threadId) as Array<Omit<InboxMessageRow, "tenant_id" | "product">>;
        return rows.map((r) => ({
            tenant_id: this.tenantId,
            product: this.product,
            ...r,
        }));
    }

    searchInboxMessages(query: string, limit = 20): InboxMessageRow[] {
        const q = String(query || "").trim();
        if (!q) return [];
        const like = `%${q.replace(/[%_\\]/g, (c) => `\\${c}`)}%`;
        const rows = this.db
            .prepare(
                // Not body_html: markup, not text, and most of the bytes (see shinraiDb.ts searchInboxMessages).
                `SELECT * FROM inbox_messages
                 WHERE (from_addr LIKE ? ESCAPE '\\' OR snippet LIKE ? ESCAPE '\\' OR body_text LIKE ? ESCAPE '\\')
                 ORDER BY sent_at DESC LIMIT ?`,
            )
            .all(like, like, like, limit) as Array<
            Omit<InboxMessageRow, "tenant_id" | "product">
        >;
        return rows.map((r) => ({
            tenant_id: this.tenantId,
            product: this.product,
            ...r,
        }));
    }

    upsertCalendarCal(input: CalendarCalUpsert): CalendarCalRow {
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT INTO calendar_cals (cal_id, title, source, sync_token, created_at)
                 VALUES (@cal_id, @title, @source, @sync_token, @created_at)
                 ON CONFLICT (cal_id) DO UPDATE SET
                     title = excluded.title, source = excluded.source, sync_token = excluded.sync_token`,
            )
            .run({
                cal_id: input.cal_id,
                title: input.title,
                source: input.source,
                sync_token: input.sync_token ?? "",
                created_at: now,
            });
        const row = this.db
            .prepare(`SELECT * FROM calendar_cals WHERE cal_id = ?`)
            .get(input.cal_id) as Omit<CalendarCalRow, "tenant_id" | "product"> | undefined;
        if (!row) throw new Error("local upsertCalendarCal: row vanished");
        return { tenant_id: this.tenantId, product: this.product, ...row };
    }

    listCalendarCals(): CalendarCalRow[] {
        const rows = this.db
            .prepare(`SELECT * FROM calendar_cals ORDER BY created_at`)
            .all() as Array<Omit<CalendarCalRow, "tenant_id" | "product">>;
        return rows.map((r) => ({
            tenant_id: this.tenantId,
            product: this.product,
            ...r,
        }));
    }

    upsertCalendarEvent(input: CalendarEventUpsert): CalendarEventRow {
        this.db
            .prepare(
                `INSERT INTO calendar_events (event_id, cal_id, uid, title,
                                              starts_at, ends_at, rrule, location, origin, meta)
                 VALUES (@event_id, @cal_id, @uid, @title, @starts_at, @ends_at,
                         @rrule, @location, @origin, @meta)
                 ON CONFLICT (event_id) DO UPDATE SET
                     cal_id = excluded.cal_id, uid = excluded.uid, title = excluded.title,
                     starts_at = excluded.starts_at, ends_at = excluded.ends_at,
                     rrule = excluded.rrule, location = excluded.location,
                     origin = excluded.origin, meta = excluded.meta`,
            )
            .run({
                event_id: input.event_id,
                cal_id: input.cal_id,
                uid: input.uid ?? "",
                title: input.title,
                starts_at: input.starts_at,
                ends_at: input.ends_at,
                rrule: input.rrule ?? "",
                location: input.location ?? "",
                origin: input.origin ?? "local",
                meta: input.meta ?? "",
            });
        const row = this.db
            .prepare(`SELECT * FROM calendar_events WHERE event_id = ?`)
            .get(input.event_id) as Omit<CalendarEventRow, "tenant_id" | "product"> | undefined;
        if (!row) throw new Error("local upsertCalendarEvent: row vanished");
        return { tenant_id: this.tenantId, product: this.product, ...row };
    }

    listCalendarEvents(fromIso: string, toIso: string): CalendarEventRow[] {
        const rows = this.db
            .prepare(
                `SELECT * FROM calendar_events
                 WHERE starts_at < ? AND ends_at >= ?
                 ORDER BY starts_at`,
            )
            .all(toIso, fromIso) as Array<Omit<CalendarEventRow, "tenant_id" | "product">>;
        return rows.map((r) => ({
            tenant_id: this.tenantId,
            product: this.product,
            ...r,
        }));
    }

    searchCalendarEventsByTitle(query: string, limit = 5): CalendarEventRow[] {
        const q = String(query || "").trim();
        if (!q) return [];
        const like = `%${q.replace(/[%_\\]/g, (c) => `\\${c}`)}%`;
        const rows = this.db
            .prepare(
                `SELECT * FROM calendar_events
                 WHERE title LIKE ? ESCAPE '\\'
                 ORDER BY starts_at ASC LIMIT ?`,
            )
            .all(like, limit) as Array<Omit<CalendarEventRow, "tenant_id" | "product">>;
        return rows.map((r) => ({
            tenant_id: this.tenantId,
            product: this.product,
            ...r,
        }));
    }

    upsertEmailAiCache(input: EmailAiCacheUpsert): EmailAiCacheRow {
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT INTO email_ai_cache (message_id, summary, urgency,
                                             is_spam, suggested_reply, model_meta, updated_at)
                 VALUES (@message_id, @summary, @urgency, @is_spam, @suggested_reply, @model_meta, @updated_at)
                 ON CONFLICT (message_id) DO UPDATE SET
                     summary = excluded.summary, urgency = excluded.urgency,
                     is_spam = excluded.is_spam, suggested_reply = excluded.suggested_reply,
                     model_meta = excluded.model_meta, updated_at = excluded.updated_at`,
            )
            .run({
                message_id: input.message_id,
                summary: input.summary ?? "",
                urgency: input.urgency ?? "",
                is_spam: input.is_spam ?? 0,
                suggested_reply: input.suggested_reply ?? "",
                model_meta: input.model_meta ?? "",
                updated_at: now,
            });
        const row = this.getEmailAiCache(input.message_id);
        if (!row) throw new Error("local upsertEmailAiCache: row vanished");
        return row;
    }

    getEmailAiCache(messageId: string): EmailAiCacheRow | null {
        const row = this.db
            .prepare(`SELECT * FROM email_ai_cache WHERE message_id = ?`)
            .get(messageId) as Omit<EmailAiCacheRow, "tenant_id" | "product"> | undefined;
        if (!row) return null;
        return { tenant_id: this.tenantId, product: this.product, ...row };
    }

    mapLatestMessageIdsForThreads(threadIds: string[]): Map<string, string> {
        if (threadIds.length === 0) return new Map();
        const placeholders = threadIds.map(() => "?").join(",");
        const rows = this.db
            .prepare(
                `SELECT im.thread_id, im.message_id
                 FROM inbox_messages im
                 INNER JOIN (
                     SELECT thread_id, MAX(sent_at) AS max_sent
                     FROM inbox_messages
                     WHERE thread_id IN (${placeholders})
                     GROUP BY thread_id
                 ) latest ON im.thread_id = latest.thread_id AND im.sent_at = latest.max_sent`,
            )
            .all(...threadIds) as { thread_id: string; message_id: string }[];
        const out = new Map<string, string>();
        for (const row of rows) out.set(row.thread_id, row.message_id);
        return out;
    }

    getEmailAiCaches(messageIds: string[]): Map<string, EmailAiCacheRow> {
        if (messageIds.length === 0) return new Map();
        const placeholders = messageIds.map(() => "?").join(",");
        const rows = this.db
            .prepare(
                `SELECT * FROM email_ai_cache WHERE message_id IN (${placeholders})`,
            )
            .all(...messageIds) as Array<Omit<EmailAiCacheRow, "tenant_id" | "product">>;
        return new Map(
            rows.map((r) => [
                r.message_id,
                { tenant_id: this.tenantId, product: this.product, ...r },
            ]),
        );
    }

    setEmailOpinion(messageId: string, needsReply: boolean, why: string): void {
        this.db
            .prepare(
                `INSERT INTO email_opinions (message_id, needs_reply, why, updated_at) VALUES (?, ?, ?, ?)
                 ON CONFLICT (message_id) DO UPDATE SET
                     needs_reply = excluded.needs_reply, why = excluded.why, updated_at = excluded.updated_at`,
            )
            .run(messageId, needsReply ? 1 : 0, why.slice(0, 200), new Date().toISOString());
    }

    getEmailOpinions(messageIds: string[]): Map<string, { needs_reply: boolean; why: string }> {
        if (messageIds.length === 0) return new Map();
        const placeholders = messageIds.map(() => "?").join(",");
        const rows = this.db
            .prepare(`SELECT message_id, needs_reply, why FROM email_opinions WHERE message_id IN (${placeholders})`)
            .all(...messageIds) as Array<{ message_id: string; needs_reply: number; why: string }>;
        return new Map(rows.map((r) => [r.message_id, { needs_reply: r.needs_reply === 1, why: r.why }]));
    }

    // ── semantic memory facts (local-first GBrain memory-lane replacement) ───
    rememberFacts(
        facts: Array<{ content: string; source_ref?: string; fact_id?: string }>,
    ): void {
        const now = new Date().toISOString();
        const upsert = this.db.prepare(
            `INSERT INTO memory_facts (fact_id, content, source_ref, created_at, updated_at)
             VALUES (@fact_id, @content, @source_ref, @created_at, @updated_at)
             ON CONFLICT (fact_id) DO UPDATE SET
                 content = excluded.content,
                 source_ref = excluded.source_ref,
                 updated_at = excluded.updated_at`,
        );
        const tx = this.db.transaction(() => {
            for (const f of facts) {
                const content = String(f.content || "").trim();
                if (!content) continue;
                const factId =
                    (typeof f.fact_id === "string" && f.fact_id.trim()) ||
                    `fact_${crypto.randomUUID().replace(/-/g, "").slice(0, 20)}`;
                upsert.run({
                    fact_id: factId,
                    content,
                    source_ref: typeof f.source_ref === "string" ? f.source_ref : "",
                    created_at: now,
                    updated_at: now,
                });
            }
        });
        tx();
    }

    recallFacts(query: string, k = 5): Array<{
        fact_id: string;
        content: string;
        source_ref: string;
    }> {
        const q = String(query || "").trim();
        if (!q) return this.listFacts(k).map((f) => ({
            fact_id: f.fact_id,
            content: f.content,
            source_ref: f.source_ref,
        }));
        const like = `%${q.replace(/[%_\\]/g, (c) => `\\${c}`)}%`;
        const rows = this.db
            .prepare(
                `SELECT fact_id, content, source_ref FROM memory_facts
                 WHERE content LIKE ? ESCAPE '\\'
                 ORDER BY updated_at DESC LIMIT ?`,
            )
            .all(like, k) as Array<{ fact_id: string; content: string; source_ref: string }>;
        if (rows.length > 0) return rows;
        // Fail-soft: no lexical hit → newest facts (still useful workspace memory).
        return this.listFacts(k).map((f) => ({
            fact_id: f.fact_id,
            content: f.content,
            source_ref: f.source_ref,
        }));
    }

    listFacts(limit = 100): Array<{
        fact_id: string;
        content: string;
        source_ref: string;
        created_at: string;
        updated_at: string;
    }> {
        return this.db
            .prepare(
                `SELECT fact_id, content, source_ref, created_at, updated_at
                 FROM memory_facts ORDER BY updated_at DESC LIMIT ?`,
            )
            .all(limit) as Array<{
            fact_id: string;
            content: string;
            source_ref: string;
            created_at: string;
            updated_at: string;
        }>;
    }

    // ── Education domain (E3) — same SQL as Core, ns baked into this store ──
    private eduNs() {
        return { db: this.db, tenantId: this.tenantId, product: this.product };
    }
    insertStudent(input: EduStudentInsert) {
        return eduInsertStudent(this.eduNs(), input);
    }
    getStudent(studentId: string) {
        return eduGetStudent(this.eduNs(), studentId);
    }
    listStudents() {
        return eduListStudents(this.eduNs());
    }
    importRosterCsv(csv: string) {
        return eduImportRosterCsv(this.eduNs(), csv);
    }
    proposeStudentsForName(nameHint: string, limit?: number) {
        return eduProposeStudentsForName(this.eduNs(), nameHint, limit);
    }
    insertGrade(input: EduGradeInsert) {
        return eduInsertGrade(this.eduNs(), input);
    }
    getGrade(gradeId: string) {
        return eduGetGrade(this.eduNs(), gradeId);
    }
    listGrades() {
        return eduListGrades(this.eduNs());
    }
    listGradeItems(gradeId: string) {
        return eduListGradeItems(this.eduNs(), gradeId);
    }
    bindGradeStudent(gradeId: string, studentId: string) {
        return eduBindGradeStudent(this.eduNs(), gradeId, studentId);
    }
    insertExam(input: EduExamInsert) {
        return eduInsertExam(this.eduNs(), input);
    }
    getExam(examId: string) {
        return eduGetExam(this.eduNs(), examId);
    }
    listExams() {
        return eduListExams(this.eduNs());
    }
    listExamQuestions(examId: string) {
        return eduListExamQuestions(this.eduNs(), examId);
    }
    insertRubricAdjustments(rows: readonly EduRubricAdjustmentInsert[]) {
        return eduInsertRubricAdjustments(this.eduNs(), rows);
    }
    listRecentRubricAdjustments(limit?: number) {
        return eduListRecentRubricAdjustments(this.eduNs(), limit);
    }
    insertRubric(input: { rubric_id?: string; title: string; source_file_id?: string }) {
        return eduInsertRubric(this.eduNs(), input);
    }
    upsertRubric(input: {
        rubric_id?: string;
        title: string;
        source_file_id?: string;
        criteria?: readonly EduCriterionInput[];
    }) {
        return eduUpsertRubric(this.eduNs(), input);
    }
    listRubrics() {
        return eduListRubrics(this.eduNs());
    }
    listRubricCriteria(rubricId: string) {
        return eduListRubricCriteria(this.eduNs(), rubricId);
    }
    promoteRubricFromFile(fileId: string) {
        return eduPromoteRubricFromFileRow(this.eduNs(), this.getFile(fileId));
    }
    bindGradeRubric(gradeId: string, rubricId: string) {
        return eduBindGradeRubric(this.eduNs(), gradeId, rubricId);
    }
    claimWebhookDelivery(routeId: string, deliveryId: string) {
        return eduClaimWebhookDelivery(this.eduNs(), routeId, deliveryId);
    }
    backfillEducationRecords() {
        return eduBackfillEducationFromFileRows(this.eduNs(), this.listFiles());
    }
}

export function openLocalChatStore(
    tenant: string,
    product: Product,
    env: NodeJS.ProcessEnv = process.env,
): LocalChatStore {
    const ws = ensureWorkspace(tenant, product, env);
    const cached = _storeCache.get(ws.catalog);
    if (cached) return cached;
    const store = new LocalChatStore(tenant, product, ws.catalog);
    _storeCache.set(ws.catalog, store);
    return store;
}

/** Test helper — drop cached handles (does not delete catalog files). */
export function resetLocalChatStoreCacheForTests(): void {
    const stores = [..._storeCache.values()];
    _storeCache.clear();
    for (const s of stores) {
        try {
            s.close();
        } catch {
            /* ignore */
        }
    }
}
