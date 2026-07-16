/**
 * shinraiDb.ts — the ns-gated data plane (sacred invariant #3: Edu⟂Corp +
 * tenant isolation enforced in SQL, default-DENY, fail-closed).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * THE NON-NEGOTIABLE: a `ShinraiHandle` is opened for exactly ONE
 * (tenant_id, product). Every statement the handle runs has the predicate
 *
 *     WHERE tenant_id = ? AND product = ?
 *
 * with the handle's OWN (tenantId, product) bound first — the caller supplies
 * only the in-ns key (chat_id / file_id). It is therefore IMPOSSIBLE for a
 * caller to read or write another namespace: the ns is structural, baked into
 * the bound parameters at open() time, not a value the caller threads through.
 *
 * Writes carry tenant_id + product in the row; reads/updates/deletes filter on
 * them. A getX for an id outside the handle's ns returns null — a cross-ns id is
 * indistinguishable from a missing id (404-as-separation; we NEVER confirm
 * existence across the wall).
 */
import { randomBytes, createHash } from "node:crypto";
import { closeSync, constants, fstatSync, lstatSync, mkdirSync, openSync, readSync } from "node:fs";
import { dirname, isAbsolute } from "node:path";
import bcrypt from "bcryptjs";
import Database from "better-sqlite3";
import { isProduct, type Product } from "../lib/product.ts";
import type {
    ApprovalDraftInsert,
    ChatSummaryRow,
    ChatSummaryUpsert,
    ApprovalDraftRow,
    ApprovalDraftStatus,
    CalendarCalRow,
    CalendarCalUpsert,
    CalendarEventRow,
    CalendarEventUpsert,
    ChatRow,
    ChatUpsert,
    EmailAccountRow,
    EmailAccountUpsert,
    EmailAiCacheRow,
    EmailAiCacheUpsert,
    FileInsert,
    FileRow,
    GoogleAccountRow,
    GoogleAccountUpsert,
    ImapAccountRow,
    ImapAccountUpsert,
    MemoryObservationInsert,
    MemoryObservationRow,
    InboxMessageRow,
    InboxMessageUpsert,
    InboxThreadRow,
    InboxThreadUpsert,
    RunEventRow,
    RunRow,
    ShinraiDB,
    ShinraiHandle,
    TurnInsert,
    TurnRow,
    UserRow,
    UserTenantRow,
} from "../types/shinraiDb.d.ts";

const DEFAULT_DB_PATH = "./.dev-data/shinrai.db";
const OPERATOR_BOOTSTRAP_EMAIL_ENV = "SHINRAI_OPERATOR_BOOTSTRAP_EMAIL";
const OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV = "SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE";
// Demo operator access is intentionally limited to the deployed allowlist.
// Keep this aligned with ops/lib/ws-product-env.sh.
const OPERATOR_BOOTSTRAP_MIN_PASSWORD_LENGTH = 11;
const OPERATOR_BOOTSTRAP_MAX_PASSWORD_LENGTH = 256;
const OPERATOR_BOOTSTRAP_MAX_PATH_LENGTH = 4096;
const PASSWORD_AUTH_BOUNDARY_MIGRATION = "2026-07-disable-pre-boundary-password-principals-v1";

// Fixed noncredential hash used to make unknown-user login perform the same
// bcrypt work as a known-user login. It contains no deployable password.
const DUMMY_PASSWORD_HASH = "$2a$10$4p8.s9fSbqyHFwFzFsr2au4coIJyH9n61qCJ7IlVTFqvdep0HAOKy";

function disabledPasswordHash(): string {
    return bcrypt.hashSync(randomBytes(32).toString("base64url"), 10);
}

function normalizeOperatorEmail(raw: string): string {
    const email = raw.trim().toLowerCase();
    if (email.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        throw new Error(`${OPERATOR_BOOTSTRAP_EMAIL_ENV} must be a valid email address`);
    }
    return email;
}

function operatorUserId(email: string): string {
    return `operator-${createHash("sha256").update(email).digest("hex").slice(0, 24)}`;
}

function readOperatorBootstrapPassword(path: string): string {
    if (!isAbsolute(path) || path.length > OPERATOR_BOOTSTRAP_MAX_PATH_LENGTH || path.includes("\0")) {
        throw new Error(`${OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV} must be a bounded absolute path`);
    }

    const before = lstatSync(path);
    if (before.isSymbolicLink() || !before.isFile()) {
        throw new Error(`${OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV} must name a regular non-symlink file`);
    }
    if ((before.mode & 0o777) !== 0o600) {
        throw new Error(`${OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV} mode must be exactly 0600`);
    }
    if (before.size === 0) {
        throw new Error(`${OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV} must not be empty`);
    }
    if (before.size > OPERATOR_BOOTSTRAP_MAX_PASSWORD_LENGTH) {
        throw new Error(
            `${OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV} must be at most ${OPERATOR_BOOTSTRAP_MAX_PASSWORD_LENGTH} bytes`,
        );
    }

    let descriptor: number | null = null;
    try {
        descriptor = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW);
        const opened = fstatSync(descriptor);
        if (!opened.isFile() || opened.dev !== before.dev || opened.ino !== before.ino || opened.size !== before.size) {
            throw new Error(`${OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV} changed during validation`);
        }
        const bytes = Buffer.alloc(opened.size);
        const bytesRead = readSync(descriptor, bytes, 0, bytes.length, 0);
        if (bytesRead !== bytes.length) {
            throw new Error(`${OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV} could not be read completely`);
        }
        const password = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
        if (password.length < OPERATOR_BOOTSTRAP_MIN_PASSWORD_LENGTH) {
            throw new Error(
                `${OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV} must contain at least ${OPERATOR_BOOTSTRAP_MIN_PASSWORD_LENGTH} characters`,
            );
        }
        if (!/^[!-~]+$/.test(password)) {
            throw new Error(`${OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV} must contain printable ASCII without whitespace`);
        }
        return password;
    } catch (error) {
        if (error instanceof Error) throw error;
        throw new Error(`${OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV} could not be read`);
    } finally {
        if (descriptor !== null) closeSync(descriptor);
    }
}

/** Resolve the DB file path from env (verify-state: read the live env, no bake). */
function dbPath(): string {
    return process.env.SHINRAI_DB_PATH || DEFAULT_DB_PATH;
}

/** Create the schema if absent. ns columns (tenant_id, product) are part of the
 *  PRIMARY KEY so the same logical id can exist independently per namespace, and
 *  every ns-scoped lookup hits the index. */
function ensureSchema(db: Database.Database): void {
    db.exec(`
        CREATE TABLE IF NOT EXISTS chats (
            chat_id           TEXT NOT NULL,
            tenant_id         TEXT NOT NULL,
            product           TEXT NOT NULL,
            title             TEXT NOT NULL DEFAULT '',
            updated_at        TEXT NOT NULL,
            last_turn_preview TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (tenant_id, product, chat_id)
        );
        CREATE INDEX IF NOT EXISTS chats_ns_recency
            ON chats (tenant_id, product, updated_at DESC);

        CREATE TABLE IF NOT EXISTS chat_turns (
            tenant_id   TEXT NOT NULL,
            product     TEXT NOT NULL,
            chat_id     TEXT NOT NULL,
            seq         INTEGER NOT NULL,
            role        TEXT NOT NULL,
            content     TEXT NOT NULL,
            persona     TEXT NOT NULL DEFAULT '',
            created_at  TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, chat_id, seq)
        );

        CREATE TABLE IF NOT EXISTS files (
            file_id     TEXT NOT NULL,
            tenant_id   TEXT NOT NULL,
            product     TEXT NOT NULL,
            name        TEXT NOT NULL,
            kind        TEXT NOT NULL DEFAULT 'doc',
            folder      TEXT NOT NULL DEFAULT '/',
            size_bytes  INTEGER NOT NULL DEFAULT 0,
            created_at  TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, file_id)
        );
        CREATE INDEX IF NOT EXISTS files_ns_recency
            ON files (tenant_id, product, created_at DESC);

        CREATE TABLE IF NOT EXISTS approvals (
            draft_id    TEXT NOT NULL,
            tenant_id   TEXT NOT NULL,
            product     TEXT NOT NULL,
            action_kind TEXT NOT NULL,
            token       TEXT NOT NULL,
            status      TEXT NOT NULL DEFAULT 'pending',
            title       TEXT NOT NULL DEFAULT '',
            summary     TEXT NOT NULL DEFAULT '',
            expires_at  TEXT NOT NULL,
            created_at  TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, draft_id)
        );
        CREATE INDEX IF NOT EXISTS approvals_ns_pending
            ON approvals (tenant_id, product, status, created_at DESC);

        CREATE TABLE IF NOT EXISTS google_accounts (
            tenant_id          TEXT NOT NULL,
            product            TEXT NOT NULL,
            email              TEXT NOT NULL,
            encrypted_refresh  TEXT NOT NULL,
            scopes             TEXT NOT NULL DEFAULT '',
            connected_at       TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product)
        );
    `);
    // additive migration: approvals.meta (consistency verdicts etc. — P9·3)
    try {
        db.exec(`ALTER TABLE approvals ADD COLUMN meta TEXT NOT NULL DEFAULT ''`);
    } catch {
        /* column exists */
    }
    // additive migration: files.meta (JSON payload for grade/exam/minutes records)
    try {
        db.exec(`ALTER TABLE files ADD COLUMN meta TEXT NOT NULL DEFAULT ''`);
    } catch {
        /* column exists */
    }
    db.exec(`
        CREATE TABLE IF NOT EXISTS chat_summaries (
            tenant_id           TEXT NOT NULL,
            product             TEXT NOT NULL,
            chat_id             TEXT NOT NULL,
            version             INTEGER NOT NULL DEFAULT 1,
            summary             TEXT NOT NULL DEFAULT '',
            key_facts           TEXT NOT NULL DEFAULT '[]',
            last_summarized_seq INTEGER NOT NULL DEFAULT 0,
            updated_at          TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, chat_id)
        );
        -- Memory Fabric source-of-record. Every Handle query binds the ns first;
        -- the retrieval service only mirrors these source-linked candidates.
        CREATE TABLE IF NOT EXISTS memory_observations (
            tenant_id       TEXT NOT NULL,
            product         TEXT NOT NULL,
            observation_id  TEXT NOT NULL,
            content         TEXT NOT NULL,
            source_ref      TEXT NOT NULL DEFAULT '',
            state           TEXT NOT NULL DEFAULT 'pending'
                                CHECK (state IN ('pending','consolidated','forgotten')),
            created_at      TEXT NOT NULL,
            updated_at      TEXT NOT NULL,
            consolidated_at TEXT,
            forgotten_at    TEXT,
            PRIMARY KEY (tenant_id, product, observation_id)
        );
        CREATE INDEX IF NOT EXISTS memory_observations_ns_state
            ON memory_observations (tenant_id, product, state, updated_at ASC);
    `);
    // additive migration: chat_turns.thinking — the model's reasoning is KEPT
    // (labelled, referable later in the conversation) but never shown raw in
    // the UI (founder UX directive 2026-06-11).
    try {
        db.exec(`ALTER TABLE chat_turns ADD COLUMN thinking TEXT NOT NULL DEFAULT ''`);
    } catch {
        /* column exists */
    }
    // P9·4 task 1: the email/calendar READ plane — sync layer writes here,
    // agent read tools + the FE read from here. Same ns law as everything else.
    db.exec(`
        CREATE TABLE IF NOT EXISTS email_accounts (
            tenant_id   TEXT NOT NULL,
            product     TEXT NOT NULL,
            account_id  TEXT NOT NULL,
            address     TEXT NOT NULL,
            provider    TEXT NOT NULL DEFAULT 'google',
            sync_state  TEXT NOT NULL DEFAULT '',
            created_at  TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, account_id)
        );

        CREATE TABLE IF NOT EXISTS imap_accounts (
            tenant_id          TEXT NOT NULL,
            product            TEXT NOT NULL,
            address            TEXT NOT NULL,
            imap_host          TEXT NOT NULL,
            imap_port          INTEGER NOT NULL,
            imap_secure        INTEGER NOT NULL DEFAULT 1,
            smtp_host          TEXT NOT NULL,
            smtp_port          INTEGER NOT NULL,
            smtp_secure        INTEGER NOT NULL DEFAULT 1,
            username           TEXT NOT NULL,
            encrypted_password TEXT NOT NULL,
            sync_state         TEXT NOT NULL DEFAULT '',
            connected_at       TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product)
        );

        CREATE TABLE IF NOT EXISTS inbox_threads (
            tenant_id       TEXT NOT NULL,
            product         TEXT NOT NULL,
            thread_id       TEXT NOT NULL,
            account_id      TEXT NOT NULL DEFAULT '',
            subject         TEXT NOT NULL DEFAULT '',
            snippet         TEXT NOT NULL DEFAULT '',
            participants    TEXT NOT NULL DEFAULT '[]',
            labels          TEXT NOT NULL DEFAULT '[]',
            unread          INTEGER NOT NULL DEFAULT 0,
            message_count   INTEGER NOT NULL DEFAULT 0,
            last_message_at TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, thread_id)
        );
        CREATE INDEX IF NOT EXISTS inbox_threads_ns_recency
            ON inbox_threads (tenant_id, product, last_message_at DESC);

        CREATE TABLE IF NOT EXISTS inbox_messages (
            tenant_id  TEXT NOT NULL,
            product    TEXT NOT NULL,
            message_id TEXT NOT NULL,
            thread_id  TEXT NOT NULL,
            from_addr  TEXT NOT NULL DEFAULT '',
            to_addrs   TEXT NOT NULL DEFAULT '[]',
            cc_addrs   TEXT NOT NULL DEFAULT '[]',
            sent_at    TEXT NOT NULL,
            snippet    TEXT NOT NULL DEFAULT '',
            body_text  TEXT NOT NULL DEFAULT '',
            body_html  TEXT NOT NULL DEFAULT '',
            labels     TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY (tenant_id, product, message_id)
        );
        CREATE INDEX IF NOT EXISTS inbox_messages_ns_thread
            ON inbox_messages (tenant_id, product, thread_id, sent_at);

        CREATE TABLE IF NOT EXISTS calendar_cals (
            tenant_id  TEXT NOT NULL,
            product    TEXT NOT NULL,
            cal_id     TEXT NOT NULL,
            title      TEXT NOT NULL DEFAULT '',
            source     TEXT NOT NULL DEFAULT 'local',
            sync_token TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, cal_id)
        );

        CREATE TABLE IF NOT EXISTS calendar_events (
            tenant_id TEXT NOT NULL,
            product   TEXT NOT NULL,
            event_id  TEXT NOT NULL,
            cal_id    TEXT NOT NULL DEFAULT '',
            uid       TEXT NOT NULL DEFAULT '',
            title     TEXT NOT NULL DEFAULT '',
            starts_at TEXT NOT NULL,
            ends_at   TEXT NOT NULL,
            rrule     TEXT NOT NULL DEFAULT '',
            location  TEXT NOT NULL DEFAULT '',
            origin    TEXT NOT NULL DEFAULT 'local',
            meta      TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (tenant_id, product, event_id)
        );
        CREATE INDEX IF NOT EXISTS calendar_events_ns_time
            ON calendar_events (tenant_id, product, starts_at);

        CREATE TABLE IF NOT EXISTS email_ai_cache (
            tenant_id       TEXT NOT NULL,
            product         TEXT NOT NULL,
            message_id      TEXT NOT NULL,
            summary         TEXT NOT NULL DEFAULT '',
            urgency         TEXT NOT NULL DEFAULT '',
            is_spam         INTEGER NOT NULL DEFAULT 0,
            suggested_reply TEXT NOT NULL DEFAULT '',
            model_meta      TEXT NOT NULL DEFAULT '',
            updated_at      TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, message_id)
        );
        CREATE INDEX IF NOT EXISTS email_ai_cache_ns_updated ON email_ai_cache (tenant_id, product, updated_at DESC);
    `);

    // Additive: body_html for rich email rendering (HTML part from Gmail multipart or IMAP).
    // Existing rows get '' (safe default); new fetches populate it.
    try {
        db.exec(`ALTER TABLE inbox_messages ADD COLUMN body_html TEXT NOT NULL DEFAULT ''`);
    } catch {
        /* column exists */
    }

    // Global identity layer (users + cross-ns memberships). Not inside any Handle.
    // Operator password hashes are bcryptjs cost-10. OIDC/SAML can layer on top.
    db.exec(`
        CREATE TABLE IF NOT EXISTS users (
            user_id        TEXT PRIMARY KEY,
            email          TEXT UNIQUE NOT NULL,
            password_hash  TEXT NOT NULL,
            display_name   TEXT NOT NULL DEFAULT '',
            created_at     TEXT NOT NULL,
            auth_version   INTEGER NOT NULL DEFAULT 1,
            password_disabled INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS user_tenants (
            user_id    TEXT NOT NULL,
            tenant_id  TEXT NOT NULL,
            product    TEXT NOT NULL,
            role       TEXT NOT NULL DEFAULT 'member',
            created_at TEXT NOT NULL,
            PRIMARY KEY (user_id, tenant_id, product)
        );
        CREATE TABLE IF NOT EXISTS auth_boundary_migrations (
            migration_id TEXT PRIMARY KEY,
            applied_at   TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS operator_principal (
            singleton_id INTEGER PRIMARY KEY CHECK (singleton_id = 1),
            user_id      TEXT NOT NULL,
            activated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agent_artifacts (
            tenant_id    TEXT NOT NULL,
            product      TEXT NOT NULL,
            artifact_id  TEXT NOT NULL,
            from_persona TEXT NOT NULL,
            to_persona   TEXT NOT NULL,
            kind         TEXT NOT NULL DEFAULT 'handover',
            content      TEXT NOT NULL,
            created_at   TEXT NOT NULL,
            expires_at   TEXT,
            strength     REAL NOT NULL DEFAULT 1.0,
            PRIMARY KEY (tenant_id, product, artifact_id)
        );
        CREATE INDEX IF NOT EXISTS agent_artifacts_ns_recency
            ON agent_artifacts (tenant_id, product, created_at DESC        );
        CREATE INDEX IF NOT EXISTS agent_artifacts_ns_strength
            ON agent_artifacts (tenant_id, product, strength DESC, created_at DESC);

        -- Durable agent runs (DURABLE-RUN-PLAN §1): a run is a first-class
        -- ns-gated resource so it survives the browser connection — navigating
        -- away no longer kills it. run_events is the buffered, replayable event
        -- log (DB-assigned monotonic seq within (ns, run_id) — the appendTurn
        -- cursor pattern, NOT the per-connection SseEmitter seq which resets).
        CREATE TABLE IF NOT EXISTS runs (
            tenant_id        TEXT NOT NULL,
            product          TEXT NOT NULL,
            run_id           TEXT NOT NULL,
            chat_id          TEXT NOT NULL,
            persona          TEXT NOT NULL DEFAULT '',
            status           TEXT NOT NULL DEFAULT 'active'
                                 CHECK (status IN ('active','finished','error','cancelled')),
            hermes_run_id    TEXT NOT NULL DEFAULT '',
            started_at       TEXT NOT NULL,
            finished_at      TEXT,
            terminal_code    TEXT,
            terminal_message TEXT,
            PRIMARY KEY (tenant_id, product, run_id)
        );
        CREATE INDEX IF NOT EXISTS runs_by_chat
            ON runs (tenant_id, product, chat_id, started_at DESC);
        CREATE TABLE IF NOT EXISTS run_events (
            tenant_id   TEXT NOT NULL,
            product     TEXT NOT NULL,
            run_id      TEXT NOT NULL,
            seq         INTEGER NOT NULL,
            event_type  TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at  TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, run_id, seq)
        );
    `);
    const userColumns = new Set(
        (db.prepare(`PRAGMA table_info(users)`).all() as Array<{ name: string }>).map((column) => column.name),
    );
    if (!userColumns.has("auth_version")) {
        db.exec(`ALTER TABLE users ADD COLUMN auth_version INTEGER NOT NULL DEFAULT 1`);
    }
    if (!userColumns.has("password_disabled")) {
        db.exec(`ALTER TABLE users ADD COLUMN password_disabled INTEGER NOT NULL DEFAULT 0`);
    }
}

/**
 * A namespace-locked handle. The constructor captures (tenantId, product); every
 * method binds them as the FIRST parameters of every prepared statement, so the
 * ns predicate is structural and unforgeable.
 */
class Handle implements ShinraiHandle {
    readonly tenantId: string;
    readonly product: Product;
    private readonly db: Database.Database;

    constructor(db: Database.Database, tenantId: string, product: Product) {
        this.db = db;
        this.tenantId = tenantId;
        this.product = product;
    }

    /** The two bound ns values, in PK column order, prepended to every call. */
    private get ns(): [string, Product] {
        return [this.tenantId, this.product];
    }

    private likePattern(query: string): string {
        const escaped = query.replace(/[\\%_]/g, (m) => `\\${m}`);
        return `%${escaped}%`;
    }

    // ── chats ────────────────────────────────────────────────────────────────
    upsertChat(input: ChatUpsert): ChatRow {
        const now = new Date().toISOString();
        // INSERT carries the handle's ns into the row; ON CONFLICT updates within
        // the same (tenant_id, product, chat_id) PK only — a foreign ns can never
        // be the conflict target, so an upsert can never touch another namespace.
        this.db
            .prepare(
                `INSERT INTO chats (chat_id, tenant_id, product, title, updated_at, last_turn_preview)
                 VALUES (@chat_id, @tenant_id, @product, @title, @updated_at, @last_turn_preview)
                 ON CONFLICT (tenant_id, product, chat_id) DO UPDATE SET
                     title             = excluded.title,
                     updated_at        = excluded.updated_at,
                     last_turn_preview = excluded.last_turn_preview`,
            )
            .run({
                chat_id: input.chat_id,
                tenant_id: this.tenantId,
                product: this.product,
                title: input.title,
                updated_at: input.updated_at ?? now,
                last_turn_preview: input.last_turn_preview ?? "",
            });
        const row = this.getChat(input.chat_id);
        if (row === null) throw new Error("upsertChat: row vanished after write");
        return row;
    }

    listChats(): ChatRow[] {
        return this.db
            .prepare(
                `SELECT chat_id, tenant_id, product, title, updated_at, last_turn_preview
                 FROM chats
                 WHERE tenant_id = ? AND product = ?
                 ORDER BY updated_at DESC`,
            )
            .all(...this.ns) as ChatRow[];
    }

    searchChats(
        query: string,
        limit = 5,
    ): { chat_id: string; title: string; snippet: string; updated_at: string }[] {
        const like = this.likePattern(query);
        return this.db
            .prepare(
                `SELECT c.chat_id, c.title, c.updated_at,
                        COALESCE(NULLIF(c.last_turn_preview, ''), c.title, '') AS snippet
                 FROM chats c
                 WHERE c.tenant_id = ? AND c.product = ?
                   AND (
                     c.title LIKE ? ESCAPE '\\'
                     OR c.last_turn_preview LIKE ? ESCAPE '\\'
                     OR EXISTS (
                       SELECT 1 FROM chat_turns t
                       WHERE t.tenant_id = c.tenant_id AND t.product = c.product
                         AND t.chat_id = c.chat_id AND t.content LIKE ? ESCAPE '\\'
                     )
                   )
                 ORDER BY c.updated_at DESC
                 LIMIT ?`,
            )
            .all(...this.ns, like, like, like, limit) as {
            chat_id: string;
            title: string;
            snippet: string;
            updated_at: string;
        }[];
    }

    getChat(chatId: string): ChatRow | null {
        const row = this.db
            .prepare(
                `SELECT chat_id, tenant_id, product, title, updated_at, last_turn_preview
                 FROM chats
                 WHERE tenant_id = ? AND product = ? AND chat_id = ?`,
            )
            .get(...this.ns, chatId) as ChatRow | undefined;
        return row ?? null;
    }

    renameChat(chatId: string, title: string): ChatRow | null {
        const info = this.db
            .prepare(
                `UPDATE chats SET title = ?, updated_at = ?
                 WHERE tenant_id = ? AND product = ? AND chat_id = ?`,
            )
            .run(title, new Date().toISOString(), ...this.ns, chatId);
        if (info.changes === 0) return null; // not in this ns → null (no cross-ns confirm)
        return this.getChat(chatId);
    }

    deleteChat(chatId: string): number {
        // transcript rows go with the chat (same ns predicate)
        this.db
            .prepare(`DELETE FROM chat_turns WHERE tenant_id = ? AND product = ? AND chat_id = ?`)
            .run(...this.ns, chatId);
        // DURABLE-RUN: cascade the chat's runs + their journaled events (no FK on
        // run_events, so delete it explicitly first — same ns predicate). Without
        // this, deleting a chat orphaned its runs/run_events forever (unbounded growth).
        this.db
            .prepare(
                `DELETE FROM run_events WHERE tenant_id = ? AND product = ?
                 AND run_id IN (SELECT run_id FROM runs WHERE tenant_id = ? AND product = ? AND chat_id = ?)`,
            )
            .run(...this.ns, ...this.ns, chatId);
        this.db
            .prepare(`DELETE FROM runs WHERE tenant_id = ? AND product = ? AND chat_id = ?`)
            .run(...this.ns, chatId);
        const info = this.db
            .prepare(`DELETE FROM chats WHERE tenant_id = ? AND product = ? AND chat_id = ?`)
            .run(...this.ns, chatId);
        return info.changes;
    }

    // ── chat_turns (the persisted transcript) ───────────────────────────────
    appendTurn(chatId: string, input: TurnInsert): TurnRow {
        // seq = next within (ns, chat) — single-statement, race-safe under
        // better-sqlite3's serialized access.
        const row = this.db
            .prepare(
                `INSERT INTO chat_turns (tenant_id, product, chat_id, seq, role, content, persona, created_at, thinking)
                 SELECT @tenant_id, @product, @chat_id,
                        COALESCE(MAX(seq), 0) + 1, @role, @content, @persona, @created_at, @thinking
                 FROM chat_turns
                 WHERE tenant_id = @tenant_id AND product = @product AND chat_id = @chat_id
                 RETURNING tenant_id, product, chat_id, seq, role, content, persona, created_at, thinking`,
            )
            .get({
                tenant_id: this.tenantId,
                product: this.product,
                chat_id: chatId,
                role: input.role,
                content: input.content,
                persona: input.persona ?? "",
                created_at: input.created_at ?? new Date().toISOString(),
                thinking: input.thinking ?? "",
            }) as TurnRow | undefined;
        if (!row) throw new Error("appendTurn: row vanished after write");
        return row;
    }

    // ── chat_summaries (the EPISODIC memory tier — rolling, budgeted) ───────
    getChatSummary(chatId: string): ChatSummaryRow | null {
        const row = this.db
            .prepare(
                `SELECT tenant_id, product, chat_id, version, summary, key_facts,
                        last_summarized_seq, updated_at
                 FROM chat_summaries
                 WHERE tenant_id = ? AND product = ? AND chat_id = ?`,
            )
            .get(...this.ns, chatId) as ChatSummaryRow | undefined;
        return row ?? null;
    }

    upsertChatSummary(chatId: string, input: ChatSummaryUpsert): ChatSummaryRow {
        this.db
            .prepare(
                `INSERT INTO chat_summaries
                     (tenant_id, product, chat_id, version, summary, key_facts,
                      last_summarized_seq, updated_at)
                 VALUES (@tenant_id, @product, @chat_id, 1, @summary, @key_facts,
                         @last_summarized_seq, @updated_at)
                 ON CONFLICT (tenant_id, product, chat_id) DO UPDATE SET
                     version             = chat_summaries.version + 1,
                     summary             = excluded.summary,
                     key_facts           = excluded.key_facts,
                     last_summarized_seq = excluded.last_summarized_seq,
                     updated_at          = excluded.updated_at`,
            )
            .run({
                tenant_id: this.tenantId,
                product: this.product,
                chat_id: chatId,
                summary: input.summary.slice(0, 1200),
                key_facts: JSON.stringify(input.key_facts.slice(0, 12)),
                last_summarized_seq: input.last_summarized_seq,
                updated_at: new Date().toISOString(),
            });
        const row = this.getChatSummary(chatId);
        if (row === null) throw new Error("upsertChatSummary: row vanished after write");
        return row;
    }

    // ── memory_observations (Memory Fabric canonical candidate ledger) ───────
    upsertMemoryObservation(input: MemoryObservationInsert): MemoryObservationRow {
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT INTO memory_observations
                     (tenant_id, product, observation_id, content, source_ref, state, created_at, updated_at)
                 VALUES (@tenant_id, @product, @observation_id, @content, @source_ref, 'pending', @created_at, @updated_at)
                 ON CONFLICT (tenant_id, product, observation_id) DO UPDATE SET
                     content = excluded.content,
                     source_ref = excluded.source_ref,
                     state = CASE WHEN memory_observations.state = 'forgotten' THEN 'forgotten' ELSE 'pending' END,
                     updated_at = excluded.updated_at,
                     consolidated_at = CASE WHEN memory_observations.state = 'forgotten' THEN memory_observations.consolidated_at ELSE NULL END`,
            )
            .run({
                tenant_id: this.tenantId,
                product: this.product,
                observation_id: input.observation_id,
                content: input.content.slice(0, 600),
                source_ref: (input.source_ref ?? "").slice(0, 512),
                created_at: now,
                updated_at: now,
            });
        const row = this.db
            .prepare(
                `SELECT tenant_id, product, observation_id, content, source_ref, state,
                        created_at, updated_at, consolidated_at, forgotten_at
                 FROM memory_observations
                 WHERE tenant_id = ? AND product = ? AND observation_id = ?`,
            )
            .get(...this.ns, input.observation_id) as MemoryObservationRow | undefined;
        if (!row) throw new Error("upsertMemoryObservation: row vanished after write");
        return row;
    }

    listMemoryObservations(state?: MemoryObservationRow["state"], limit = 100): MemoryObservationRow[] {
        const safeLimit = Number.isFinite(limit) ? Math.max(1, Math.min(Math.floor(limit), 200)) : 100;
        const base = `SELECT tenant_id, product, observation_id, content, source_ref, state,
                             created_at, updated_at, consolidated_at, forgotten_at
                      FROM memory_observations WHERE tenant_id = ? AND product = ?`;
        if (state !== undefined) {
            return this.db
                .prepare(`${base} AND state = ? ORDER BY updated_at ASC LIMIT ?`)
                .all(...this.ns, state, safeLimit) as MemoryObservationRow[];
        }
        return this.db
            .prepare(`${base} ORDER BY updated_at DESC LIMIT ?`)
            .all(...this.ns, safeLimit) as MemoryObservationRow[];
    }

    markMemoryObservationsConsolidated(observationIds: string[]): number {
        const ids = [...new Set(observationIds)].filter(Boolean).slice(0, 64);
        if (!ids.length) return 0;
        const marks = ids.map(() => "?").join(",");
        const now = new Date().toISOString();
        return this.db
            .prepare(
                `UPDATE memory_observations
                 SET state = 'consolidated', consolidated_at = ?, updated_at = ?
                 WHERE tenant_id = ? AND product = ? AND state = 'pending'
                   AND observation_id IN (${marks})`,
            )
            .run(now, now, ...this.ns, ...ids).changes;
    }

    markMemoryObservationForgotten(observationId: string): number {
        const now = new Date().toISOString();
        return this.db
            .prepare(
                `UPDATE memory_observations
                 SET state = 'forgotten', forgotten_at = ?, updated_at = ?
                 WHERE tenant_id = ? AND product = ? AND observation_id = ?`,
            )
            .run(now, now, ...this.ns, observationId).changes;
    }

    listTurns(chatId: string): TurnRow[] {
        return this.db
            .prepare(
                `SELECT tenant_id, product, chat_id, seq, role, content, persona, created_at, thinking
                 FROM chat_turns
                 WHERE tenant_id = ? AND product = ? AND chat_id = ?
                 ORDER BY seq ASC`,
            )
            .all(...this.ns, chatId) as TurnRow[];
    }

    // ── files ────────────────────────────────────────────────────────────────
    insertFile(input: FileInsert): FileRow {
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT INTO files (file_id, tenant_id, product, name, kind, folder, size_bytes, created_at, meta)
                 VALUES (@file_id, @tenant_id, @product, @name, @kind, @folder, @size_bytes, @created_at, @meta)`,
            )
            .run({
                file_id: input.file_id,
                tenant_id: this.tenantId,
                product: this.product,
                name: input.name,
                kind: input.kind,
                folder: input.folder ?? "/",
                size_bytes: input.size_bytes,
                created_at: input.created_at ?? now,
                meta: input.meta ?? "",
            });
        const row = this.getFile(input.file_id);
        if (row === null) throw new Error("insertFile: row vanished after write");
        return row;
    }

    listFiles(): FileRow[] {
        return this.db
            .prepare(
                `SELECT file_id, tenant_id, product, name, kind, folder, size_bytes, created_at, meta
                 FROM files
                 WHERE tenant_id = ? AND product = ?
                 ORDER BY created_at DESC`,
            )
            .all(...this.ns) as FileRow[];
    }

    searchFiles(query: string, limit = 5): FileRow[] {
        const like = this.likePattern(query);
        return this.db
            .prepare(
                `SELECT file_id, tenant_id, product, name, kind, folder, size_bytes, created_at, meta
                 FROM files
                 WHERE tenant_id = ? AND product = ? AND name LIKE ? ESCAPE '\\'
                 ORDER BY created_at DESC
                 LIMIT ?`,
            )
            .all(...this.ns, like, limit) as FileRow[];
    }

    getFile(fileId: string): FileRow | null {
        const row = this.db
            .prepare(
                `SELECT file_id, tenant_id, product, name, kind, folder, size_bytes, created_at, meta
                 FROM files
                 WHERE tenant_id = ? AND product = ? AND file_id = ?`,
            )
            .get(...this.ns, fileId) as FileRow | undefined;
        return row ?? null;
    }

    deleteFile(fileId: string): number {
        const info = this.db
            .prepare(`DELETE FROM files WHERE tenant_id = ? AND product = ? AND file_id = ?`)
            .run(...this.ns, fileId);
        return info.changes;
    }

    // ── approvals (THE MOAT's draft store) ───────────────────────────────────
    /** Attach/replace advisory metadata on an approval row (ns-gated). */
    setApprovalMeta(draftId: string, meta: string): number {
        return this.db
            .prepare(
                `UPDATE approvals SET meta = ? WHERE tenant_id = ? AND product = ? AND draft_id = ?`,
            )
            .run(meta, ...this.ns, draftId).changes;
    }

    insertDraft(input: ApprovalDraftInsert): ApprovalDraftRow {
        // The token is stored BYTE-INTACT — its signature is the ONLY
        // authorization; the row's other columns are display metadata.
        this.db
            .prepare(
                `INSERT INTO approvals (draft_id, tenant_id, product, action_kind, token,
                                        status, title, summary, expires_at, created_at)
                 VALUES (@draft_id, @tenant_id, @product, @action_kind, @token,
                         'pending', @title, @summary, @expires_at, @created_at)`,
            )
            .run({
                draft_id: input.draft_id,
                tenant_id: this.tenantId,
                product: this.product,
                action_kind: input.action_kind,
                token: input.token,
                title: input.title,
                summary: input.summary,
                expires_at: input.expires_at,
                created_at: input.created_at ?? new Date().toISOString(),
            });
        const row = this.getDraft(input.draft_id);
        if (row === null) throw new Error("insertDraft: row vanished after write");
        return row;
    }

    /** The ONE-SHOT CAS: pending → approving. Exactly one caller can ever win
     *  this transition for a draft (replay/double-approve loses with false). */
    claimDraft(draftId: string): boolean {
        const info = this.db
            .prepare(
                `UPDATE approvals SET status = 'approving'
                 WHERE tenant_id = ? AND product = ? AND draft_id = ? AND status = 'pending'`,
            )
            .run(...this.ns, draftId);
        return info.changes === 1;
    }

    /** The inverse CAS approving→pending — ONLY for the executor-unavailable
     *  landing path, where provably nothing fired (the draft becomes
     *  approvable again once the executor is wired). */
    releaseClaim(draftId: string): boolean {
        const info = this.db
            .prepare(
                `UPDATE approvals SET status = 'pending'
                 WHERE tenant_id = ? AND product = ? AND draft_id = ? AND status = 'approving'`,
            )
            .run(...this.ns, draftId);
        return info.changes === 1;
    }

    getDraft(draftId: string): ApprovalDraftRow | null {
        const row = this.db
            .prepare(
                `SELECT draft_id, tenant_id, product, action_kind, token, status,
                        title, summary, expires_at, created_at, meta
                 FROM approvals
                 WHERE tenant_id = ? AND product = ? AND draft_id = ?`,
            )
            .get(...this.ns, draftId) as ApprovalDraftRow | undefined;
        return row ?? null;
    }

    listDrafts(status?: ApprovalDraftStatus): ApprovalDraftRow[] {
        const base = `SELECT draft_id, tenant_id, product, action_kind, token, status,
                             title, summary, expires_at, created_at, meta
                      FROM approvals WHERE tenant_id = ? AND product = ?`;
        if (status) {
            return this.db
                .prepare(`${base} AND status = ? ORDER BY created_at DESC`)
                .all(...this.ns, status) as ApprovalDraftRow[];
        }
        return this.db
            .prepare(`${base} ORDER BY created_at DESC`)
            .all(...this.ns) as ApprovalDraftRow[];
    }

    resolveDraft(draftId: string, status: "approved" | "rejected"): ApprovalDraftRow | null {
        const info = this.db
            .prepare(
                `UPDATE approvals SET status = ?
                 WHERE tenant_id = ? AND product = ? AND draft_id = ?`,
            )
            .run(status, ...this.ns, draftId);
        if (info.changes === 0) return null;
        return this.getDraft(draftId);
    }

    // ── google_accounts (OAuth refresh token vault, ns-gated) ───────────────
    getGoogleAccount(): GoogleAccountRow | null {
        const row = this.db
            .prepare(
                `SELECT tenant_id, product, email, encrypted_refresh, scopes, connected_at
                 FROM google_accounts
                 WHERE tenant_id = ? AND product = ?`,
            )
            .get(...this.ns) as GoogleAccountRow | undefined;
        return row ?? null;
    }

    upsertGoogleAccount(input: GoogleAccountUpsert): GoogleAccountRow {
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT INTO google_accounts (tenant_id, product, email, encrypted_refresh, scopes, connected_at)
                 VALUES (@tenant_id, @product, @email, @encrypted_refresh, @scopes, @connected_at)
                 ON CONFLICT (tenant_id, product) DO UPDATE SET
                     email = excluded.email,
                     encrypted_refresh = excluded.encrypted_refresh,
                     scopes = excluded.scopes,
                     connected_at = excluded.connected_at`,
            )
            .run({
                tenant_id: this.tenantId,
                product: this.product,
                email: input.email,
                encrypted_refresh: input.encrypted_refresh,
                scopes: input.scopes,
                connected_at: input.connected_at ?? now,
            });
        const row = this.getGoogleAccount();
        if (row === null) throw new Error("upsertGoogleAccount: row vanished after write");
        return row;
    }

    deleteGoogleAccount(): number {
        const info = this.db
            .prepare(`DELETE FROM google_accounts WHERE tenant_id = ? AND product = ?`)
            .run(...this.ns);
        return info.changes;
    }

    // ── imap_accounts (on-prem IMAP/SMTP vault, ns-gated) ────────────────────
    getImapAccount(): ImapAccountRow | null {
        const row = this.db
            .prepare(
                `SELECT tenant_id, product, address, imap_host, imap_port, imap_secure,
                        smtp_host, smtp_port, smtp_secure, username, encrypted_password,
                        sync_state, connected_at
                 FROM imap_accounts
                 WHERE tenant_id = ? AND product = ?`,
            )
            .get(...this.ns) as ImapAccountRow | undefined;
        return row ?? null;
    }

    upsertImapAccount(input: ImapAccountUpsert): ImapAccountRow {
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT INTO imap_accounts (tenant_id, product, address, imap_host, imap_port,
                     imap_secure, smtp_host, smtp_port, smtp_secure, username,
                     encrypted_password, sync_state, connected_at)
                 VALUES (@tenant_id, @product, @address, @imap_host, @imap_port,
                     @imap_secure, @smtp_host, @smtp_port, @smtp_secure, @username,
                     @encrypted_password, @sync_state, @connected_at)
                 ON CONFLICT (tenant_id, product) DO UPDATE SET
                     address = excluded.address,
                     imap_host = excluded.imap_host,
                     imap_port = excluded.imap_port,
                     imap_secure = excluded.imap_secure,
                     smtp_host = excluded.smtp_host,
                     smtp_port = excluded.smtp_port,
                     smtp_secure = excluded.smtp_secure,
                     username = excluded.username,
                     encrypted_password = excluded.encrypted_password,
                     sync_state = excluded.sync_state,
                     connected_at = excluded.connected_at`,
            )
            .run({
                tenant_id: this.tenantId,
                product: this.product,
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
                connected_at: input.connected_at ?? now,
            });
        const row = this.getImapAccount();
        if (row === null) throw new Error("upsertImapAccount: row vanished after write");
        return row;
    }

    setImapSyncState(syncState: string): void {
        this.db
            .prepare(
                `UPDATE imap_accounts SET sync_state = ? WHERE tenant_id = ? AND product = ?`,
            )
            .run(syncState, ...this.ns);
    }

    deleteImapAccount(): number {
        const info = this.db
            .prepare(`DELETE FROM imap_accounts WHERE tenant_id = ? AND product = ?`)
            .run(...this.ns);
        return info.changes;
    }

    // ── P9·4 email/calendar read plane ───────────────────────────────────────
    upsertEmailAccount(input: EmailAccountUpsert): EmailAccountRow {
        this.db
            .prepare(
                `INSERT INTO email_accounts (tenant_id, product, account_id, address, provider, sync_state, created_at)
                 VALUES (?, ?, @account_id, @address, @provider, @sync_state, @created_at)
                 ON CONFLICT (tenant_id, product, account_id) DO UPDATE SET
                     address = excluded.address, provider = excluded.provider,
                     sync_state = excluded.sync_state`,
            )
            .run(...this.ns, {
                account_id: input.account_id,
                address: input.address,
                provider: input.provider,
                sync_state: input.sync_state ?? "",
                created_at: new Date().toISOString(),
            });
        const row = this.getEmailAccount(input.account_id);
        if (row === null) throw new Error("upsertEmailAccount: row vanished after write");
        return row;
    }

    listEmailAccounts(): EmailAccountRow[] {
        return this.db
            .prepare(`SELECT * FROM email_accounts WHERE tenant_id = ? AND product = ? ORDER BY created_at`)
            .all(...this.ns) as EmailAccountRow[];
    }

    getEmailAccount(accountId: string): EmailAccountRow | null {
        return (this.db
            .prepare(`SELECT * FROM email_accounts WHERE tenant_id = ? AND product = ? AND account_id = ?`)
            .get(...this.ns, accountId) ?? null) as EmailAccountRow | null;
    }

    upsertInboxThread(input: InboxThreadUpsert): InboxThreadRow {
        this.db
            .prepare(
                `INSERT INTO inbox_threads (tenant_id, product, thread_id, account_id, subject, snippet,
                                            participants, labels, unread, message_count, last_message_at)
                 VALUES (?, ?, @thread_id, @account_id, @subject, @snippet, @participants, @labels,
                         @unread, @message_count, @last_message_at)
                 ON CONFLICT (tenant_id, product, thread_id) DO UPDATE SET
                     account_id = excluded.account_id, subject = excluded.subject,
                     snippet = excluded.snippet, participants = excluded.participants,
                     labels = excluded.labels, unread = excluded.unread,
                     message_count = excluded.message_count, last_message_at = excluded.last_message_at`,
            )
            .run(...this.ns, {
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
        if (row === null) throw new Error("upsertInboxThread: row vanished after write");
        return row;
    }

    listInboxThreads(limit = 50): InboxThreadRow[] {
        return this.db
            .prepare(
                `SELECT * FROM inbox_threads WHERE tenant_id = ? AND product = ?
                 ORDER BY last_message_at DESC LIMIT ?`,
            )
            .all(...this.ns, limit) as InboxThreadRow[];
    }

    listInboxThreadsByLabel(label: string, limit = 50): InboxThreadRow[] {
        return this.db
            .prepare(
                `SELECT t.* FROM inbox_threads t
                 WHERE t.tenant_id = ? AND t.product = ?
                   AND EXISTS (SELECT 1 FROM json_each(t.labels) je WHERE je.value = ?)
                 ORDER BY t.last_message_at DESC LIMIT ?`,
            )
            .all(...this.ns, label, limit) as InboxThreadRow[];
    }

    getInboxThread(threadId: string): InboxThreadRow | null {
        return (this.db
            .prepare(`SELECT * FROM inbox_threads WHERE tenant_id = ? AND product = ? AND thread_id = ?`)
            .get(...this.ns, threadId) ?? null) as InboxThreadRow | null;
    }

    setInboxThreadUnread(threadId: string, unread: number): void {
        this.db
            .prepare(
                `UPDATE inbox_threads SET unread = ? WHERE tenant_id = ? AND product = ? AND thread_id = ?`,
            )
            .run(unread, ...this.ns, threadId);
    }

    deleteInboxThread(threadId: string): void {
        this.db
            .prepare(
                `DELETE FROM inbox_messages WHERE tenant_id = ? AND product = ? AND thread_id = ?`,
            )
            .run(...this.ns, threadId);
        this.db
            .prepare(`DELETE FROM inbox_threads WHERE tenant_id = ? AND product = ? AND thread_id = ?`)
            .run(...this.ns, threadId);
    }

    upsertInboxMessage(input: InboxMessageUpsert): InboxMessageRow {
        this.db
            .prepare(
                `INSERT INTO inbox_messages (tenant_id, product, message_id, thread_id, from_addr,
                                             to_addrs, cc_addrs, sent_at, snippet, body_text, body_html, labels)
                 VALUES (?, ?, @message_id, @thread_id, @from_addr, @to_addrs, @cc_addrs,
                         @sent_at, @snippet, @body_text, @body_html, @labels)
                 ON CONFLICT (tenant_id, product, message_id) DO UPDATE SET
                     thread_id = excluded.thread_id, from_addr = excluded.from_addr,
                     to_addrs = excluded.to_addrs, cc_addrs = excluded.cc_addrs,
                     sent_at = excluded.sent_at, snippet = excluded.snippet,
                     body_text = excluded.body_text, body_html = excluded.body_html,
                     labels = excluded.labels`,
            )
            .run(...this.ns, {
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
            });
        const row = (this.db
            .prepare(`SELECT * FROM inbox_messages WHERE tenant_id = ? AND product = ? AND message_id = ?`)
            .get(...this.ns, input.message_id) ?? null) as InboxMessageRow | null;
        if (row === null) throw new Error("upsertInboxMessage: row vanished after write");
        return row;
    }

    listThreadMessages(threadId: string): InboxMessageRow[] {
        return this.db
            .prepare(
                `SELECT * FROM inbox_messages WHERE tenant_id = ? AND product = ? AND thread_id = ?
                 ORDER BY sent_at`,
            )
            .all(...this.ns, threadId) as InboxMessageRow[];
    }

    searchInboxMessages(query: string, limit = 20): InboxMessageRow[] {
        // substring v1 (LIKE with escaped wildcards); FTS lane arrives with the
        // triage cache job if measured necessary
        const escaped = query.replace(/[\\%_]/g, (m) => `\\${m}`);
        const like = `%${escaped}%`;
        return this.db
            .prepare(
                `SELECT * FROM inbox_messages WHERE tenant_id = ? AND product = ?
                 AND (from_addr LIKE ? ESCAPE '\\' OR snippet LIKE ? ESCAPE '\\' OR body_text LIKE ? ESCAPE '\\' OR body_html LIKE ? ESCAPE '\\')
                 ORDER BY sent_at DESC LIMIT ?`,
            )
            .all(...this.ns, like, like, like, like, limit) as InboxMessageRow[];
    }

    upsertCalendarCal(input: CalendarCalUpsert): CalendarCalRow {
        this.db
            .prepare(
                `INSERT INTO calendar_cals (tenant_id, product, cal_id, title, source, sync_token, created_at)
                 VALUES (?, ?, @cal_id, @title, @source, @sync_token, @created_at)
                 ON CONFLICT (tenant_id, product, cal_id) DO UPDATE SET
                     title = excluded.title, source = excluded.source, sync_token = excluded.sync_token`,
            )
            .run(...this.ns, {
                cal_id: input.cal_id,
                title: input.title,
                source: input.source,
                sync_token: input.sync_token ?? "",
                created_at: new Date().toISOString(),
            });
        const row = (this.db
            .prepare(`SELECT * FROM calendar_cals WHERE tenant_id = ? AND product = ? AND cal_id = ?`)
            .get(...this.ns, input.cal_id) ?? null) as CalendarCalRow | null;
        if (row === null) throw new Error("upsertCalendarCal: row vanished after write");
        return row;
    }

    listCalendarCals(): CalendarCalRow[] {
        return this.db
            .prepare(`SELECT * FROM calendar_cals WHERE tenant_id = ? AND product = ? ORDER BY created_at`)
            .all(...this.ns) as CalendarCalRow[];
    }

    upsertCalendarEvent(input: CalendarEventUpsert): CalendarEventRow {
        this.db
            .prepare(
                `INSERT INTO calendar_events (tenant_id, product, event_id, cal_id, uid, title,
                                              starts_at, ends_at, rrule, location, origin, meta)
                 VALUES (?, ?, @event_id, @cal_id, @uid, @title, @starts_at, @ends_at,
                         @rrule, @location, @origin, @meta)
                 ON CONFLICT (tenant_id, product, event_id) DO UPDATE SET
                     cal_id = excluded.cal_id, uid = excluded.uid, title = excluded.title,
                     starts_at = excluded.starts_at, ends_at = excluded.ends_at,
                     rrule = excluded.rrule, location = excluded.location,
                     origin = excluded.origin, meta = excluded.meta`,
            )
            .run(...this.ns, {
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
        const row = (this.db
            .prepare(`SELECT * FROM calendar_events WHERE tenant_id = ? AND product = ? AND event_id = ?`)
            .get(...this.ns, input.event_id) ?? null) as CalendarEventRow | null;
        if (row === null) throw new Error("upsertCalendarEvent: row vanished after write");
        return row;
    }

    listCalendarEvents(fromIso: string, toIso: string): CalendarEventRow[] {
        return this.db
            .prepare(
                `SELECT * FROM calendar_events WHERE tenant_id = ? AND product = ?
                 AND starts_at < ? AND ends_at >= ?
                 ORDER BY starts_at`,
            )
            .all(...this.ns, toIso, fromIso) as CalendarEventRow[];
    }

    searchCalendarEventsByTitle(query: string, limit = 5): CalendarEventRow[] {
        const like = this.likePattern(query);
        return this.db
            .prepare(
                `SELECT * FROM calendar_events
                 WHERE tenant_id = ? AND product = ? AND title LIKE ? ESCAPE '\\'
                 ORDER BY starts_at ASC
                 LIMIT ?`,
            )
            .all(...this.ns, like, limit) as CalendarEventRow[];
    }

    upsertEmailAiCache(input: EmailAiCacheUpsert): EmailAiCacheRow {
        this.db
            .prepare(
                `INSERT INTO email_ai_cache (tenant_id, product, message_id, summary, urgency,
                                             is_spam, suggested_reply, model_meta, updated_at)
                 VALUES (?, ?, @message_id, @summary, @urgency, @is_spam, @suggested_reply, @model_meta, @updated_at)
                 ON CONFLICT (tenant_id, product, message_id) DO UPDATE SET
                     summary = excluded.summary, urgency = excluded.urgency,
                     is_spam = excluded.is_spam, suggested_reply = excluded.suggested_reply,
                     model_meta = excluded.model_meta, updated_at = excluded.updated_at`,
            )
            .run(...this.ns, {
                message_id: input.message_id,
                summary: input.summary ?? "",
                urgency: input.urgency ?? "",
                is_spam: input.is_spam ?? 0,
                suggested_reply: input.suggested_reply ?? "",
                model_meta: input.model_meta ?? "",
                updated_at: new Date().toISOString(),
            });
        const row = this.getEmailAiCache(input.message_id);
        if (row === null) throw new Error("upsertEmailAiCache: row vanished after write");
        return row;
    }

    getEmailAiCache(messageId: string): EmailAiCacheRow | null {
        return (this.db
            .prepare(`SELECT * FROM email_ai_cache WHERE tenant_id = ? AND product = ? AND message_id = ?`)
            .get(...this.ns, messageId) ?? null) as EmailAiCacheRow | null;
    }

    /** Latest message_id per thread — one round-trip for inbox list triage enrichment. */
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
                     WHERE tenant_id = ? AND product = ? AND thread_id IN (${placeholders})
                     GROUP BY thread_id
                 ) latest ON im.thread_id = latest.thread_id AND im.sent_at = latest.max_sent
                 WHERE im.tenant_id = ? AND product = ?`,
            )
            .all(...this.ns, ...threadIds, ...this.ns) as { thread_id: string; message_id: string }[];
        const out = new Map<string, string>();
        for (const row of rows) out.set(row.thread_id, row.message_id);
        return out;
    }

    getEmailAiCaches(messageIds: string[]): Map<string, EmailAiCacheRow> {
        if (messageIds.length === 0) return new Map();
        const placeholders = messageIds.map(() => "?").join(",");
        const rows = this.db
            .prepare(
                `SELECT * FROM email_ai_cache
                 WHERE tenant_id = ? AND product = ? AND message_id IN (${placeholders})`,
            )
            .all(...this.ns, ...messageIds) as EmailAiCacheRow[];
        return new Map(rows.map((r) => [r.message_id, r]));
    }

    /** Batch upsert chat summaries (genius access pattern — avoids N+1 on memory jobs). */
    upsertChatSummariesBatch(
        items: Array<{
            chat_id: string;
            summary: string;
            key_facts: string[];
            last_summarized_seq: number;
        }>,
    ): void {
        if (items.length === 0) return;
        const now = new Date().toISOString();
        const stmt = this.db.prepare(
            `INSERT INTO chat_summaries (tenant_id, product, chat_id, summary, key_facts, last_summarized_seq, updated_at, version)
             VALUES (?, ?, ?, ?, ?, ?, ?, 1)
             ON CONFLICT (tenant_id, product, chat_id) DO UPDATE SET
                 summary = excluded.summary,
                 key_facts = excluded.key_facts,
                 last_summarized_seq = excluded.last_summarized_seq,
                 updated_at = excluded.updated_at,
                 version = chat_summaries.version + 1`,
        );
        const tx = this.db.transaction((rows: typeof items) => {
            for (const it of rows) {
                stmt.run(
                    ...this.ns,
                    it.chat_id,
                    it.summary,
                    JSON.stringify(it.key_facts || []),
                    it.last_summarized_seq,
                    now,
                );
            }
        });
        tx(items);
    }

    /** Batch fetch email AI cache (for list enrichment without N+1). */
    getEmailAiCacheBatch(messageIds: string[]): Map<string, EmailAiCacheRow> {
        return this.getEmailAiCaches(messageIds);
    }

    // ── agent team memory M1 (handover artifacts, ns-scoped) ───────────────────
    upsertAgentArtifact(input: { artifact_id: string; from_persona: string; to_persona: string; kind?: string; content: string; expires_at?: string | null; strength?: number }): void {
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT INTO agent_artifacts (tenant_id, product, artifact_id, from_persona, to_persona, kind, content, created_at, expires_at, strength)
                 VALUES (?, ?, @artifact_id, @from_persona, @to_persona, @kind, @content, @created_at, @expires_at, @strength)
                 ON CONFLICT (tenant_id, product, artifact_id) DO UPDATE SET
                     content = excluded.content,
                     from_persona = excluded.from_persona,
                     to_persona = excluded.to_persona,
                     strength = excluded.strength,
                     expires_at = excluded.expires_at`,
            )
            .run(...this.ns, {
                artifact_id: input.artifact_id,
                from_persona: input.from_persona,
                to_persona: input.to_persona,
                kind: input.kind ?? "handover",
                content: input.content,
                created_at: now,
                expires_at: input.expires_at ?? null,
                strength: input.strength ?? 1.0,
            });
    }

    /** Recent handovers *to* this persona (for injection into its next turn). */
    listRecentHandovers(toPersona: string, limit = 5): Array<{ from: string; reason: string; note: string; at: string }> {
        const rows = this.db
            .prepare(
                `SELECT from_persona, content, created_at FROM agent_artifacts
                 WHERE tenant_id = ? AND product = ? AND to_persona = ?
                 ORDER BY created_at DESC LIMIT ?`,
            )
            .all(...this.ns, toPersona, limit) as Array<{ from_persona: string; content: string; created_at: string }>;
        return rows.map((r) => {
            // content was stored as the rendered note; for richer we could JSON it, but the appended turn already has it.
            const m = /^⇄ Handover from ([^:]+): ([\s\S]*)$/.exec(r.content || "");
            return {
                from: r.from_persona,
                reason: m ? m[2].split("\n\n")[0].slice(0, 300) : (r.content || "").slice(0, 300),
                note: m && m[2].includes("\n\n") ? m[2].split("\n\n").slice(1).join("\n\n").slice(0, 1500) : "",
                at: r.created_at,
            };
        });
    }

    // ── durable agent runs (DURABLE-RUN-PLAN §1) ───────────────────────────────
    // Every statement binds ...this.ns first, so a foreign run_id is structurally
    // invisible (returns null/[]) — 404-as-separation, sacred invariant #3.
    insertRun(input: { run_id: string; chat_id: string; persona?: string; hermes_run_id?: string }): void {
        this.db
            .prepare(
                `INSERT INTO runs (tenant_id, product, run_id, chat_id, persona, status, hermes_run_id, started_at)
                 VALUES (?, ?, @run_id, @chat_id, @persona, 'active', @hermes_run_id, @started_at)
                 ON CONFLICT (tenant_id, product, run_id) DO NOTHING`,
            )
            .run(...this.ns, {
                run_id: input.run_id,
                chat_id: input.chat_id,
                persona: input.persona ?? "",
                hermes_run_id: input.hermes_run_id ?? input.run_id,
                started_at: new Date().toISOString(),
            });
    }

    updateRunTerminal(runId: string, status: "finished" | "error" | "cancelled", code?: string, message?: string): void {
        this.db
            .prepare(
                `UPDATE runs SET status = @status, finished_at = @finished_at,
                        terminal_code = @code, terminal_message = @message
                 WHERE tenant_id = ? AND product = ? AND run_id = @run_id AND status = 'active'`,
            )
            .run(...this.ns, {
                run_id: runId,
                status,
                finished_at: new Date().toISOString(),
                code: code ?? null,
                message: message ? message.slice(0, 2000) : null,
            });
    }

    getRun(runId: string): RunRow | null {
        return (this.db
            .prepare(`SELECT * FROM runs WHERE tenant_id = ? AND product = ? AND run_id = ?`)
            .get(...this.ns, runId) ?? null) as RunRow | null;
    }

    /** The newest non-terminal run for a chat (for FE reconnect / active-run lookup).
     *  Age-bounded backstop: an 'active' run older than the max turn wall-clock can
     *  only be a zombie (a real run terminates or is reaped); never offer it to a
     *  reconnecting FE (which would arm a dead poll). The boot reaper is the primary
     *  defense; this covers an orphan that somehow escaped a restart. */
    getActiveRunForChat(chatId: string): RunRow | null {
        return (this.db
            .prepare(
                `SELECT * FROM runs
                 WHERE tenant_id = ? AND product = ? AND chat_id = ? AND status = 'active'
                   AND started_at > datetime('now', '-20 minutes')
                 ORDER BY started_at DESC LIMIT 1`,
            )
            .get(...this.ns, chatId) ?? null) as RunRow | null;
    }

    /** Append one event with a DB-assigned run-level seq (race-safe single statement). */
    appendRunEvent(runId: string, eventType: string, payloadJson: string): number {
        const row = this.db
            .prepare(
                `INSERT INTO run_events (tenant_id, product, run_id, seq, event_type, payload_json, created_at)
                 SELECT @tenant_id, @product, @run_id, COALESCE(MAX(seq), 0) + 1, @event_type, @payload_json, @created_at
                 FROM run_events
                 WHERE tenant_id = @tenant_id AND product = @product AND run_id = @run_id
                 RETURNING seq`,
            )
            .get({
                tenant_id: this.tenantId,
                product: this.product,
                run_id: runId,
                event_type: eventType,
                payload_json: payloadJson,
                created_at: new Date().toISOString(),
            }) as { seq: number } | undefined;
        if (!row) throw new Error("appendRunEvent: row vanished after write");
        return row.seq;
    }

    /** Replay buffer: events with seq > afterSeq, in order (the reconnect cursor). */
    getRunEventsSince(runId: string, afterSeq: number): RunEventRow[] {
        return this.db
            .prepare(
                `SELECT tenant_id, product, run_id, seq, event_type, payload_json, created_at
                 FROM run_events
                 WHERE tenant_id = ? AND product = ? AND run_id = ? AND seq > ?
                 ORDER BY seq ASC`,
            )
            .all(...this.ns, runId, afterSeq) as RunEventRow[];
    }

    /** Count events for a run (per-run row-cap enforcement). */
    countRunEvents(runId: string): number {
        const row = this.db
            .prepare(`SELECT COUNT(*) AS n FROM run_events WHERE tenant_id = ? AND product = ? AND run_id = ?`)
            .get(...this.ns, runId) as { n: number };
        return row.n;
    }
}

/** The concrete DB façade. */
class ShinraiDatabase implements ShinraiDB {
    private readonly db: Database.Database;

    constructor(path: string) {
        if (path !== ":memory:") {
            mkdirSync(dirname(path), { recursive: true });
        }
        this.db = new Database(path);
        this.db.pragma("journal_mode = WAL");
        this.db.pragma("foreign_keys = ON");
        // A single synchronous better-sqlite3 connection per process is what makes
        // the COALESCE(MAX(seq))+1 appends race-safe; busy_timeout is a cheap guard
        // if a second reader/WAL checkpoint ever contends.
        this.db.pragma("busy_timeout = 5000");
        ensureSchema(this.db);
        // Apply the one-time public-password revocation and provision exactly
        // one durable operator principal in one startup transaction.
        this.provisionOperatorBootstrap();
        // DURABLE-RUN lifecycle hygiene at boot (the adversarial-review must-fixes):
        // (1) reap orphaned 'active' runs — on a fresh boot the BE owns no in-process
        //     run, so any 'active' row is a zombie from a prior crash/restart (the
        //     deploy ritual pkills the gateway). Left alone it gets offered to every
        //     reconnect and arms a dead poll. (2) prune old terminal runs+events to
        //     bound the per-tenant SQLite (the in-memory row cap resets per process).
        try {
            this.reapOrphanedRuns();
            this.pruneTerminalRuns(24);
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[shinrai-db] durable-run boot hygiene failed (non-fatal):", err);
        }
    }

    /** Flip every still-'active' run to error/orphaned. Safe to call ONLY at boot
     *  (when no run executes in-process). Global across ns — a BE-internal sweep,
     *  no tenant data crosses. */
    private reapOrphanedRuns(): void {
        const n = this.db
            .prepare(
                `UPDATE runs SET status = 'error', terminal_code = 'runtime_orphaned', finished_at = ?
                 WHERE status = 'active'`,
            )
            .run(new Date().toISOString()).changes;
        if (n > 0) {
            // eslint-disable-next-line no-console
            console.log(`[shinrai-db] reaped ${n} orphaned run(s) at boot`);
        }
    }

    /** Retention: drop terminal runs + their journaled events older than N hours
     *  (bounds growth; archive-never-delete applies to source artifacts, not the
     *  ephemeral reconnect journal). ns-keyed tuple match so run_id collisions
     *  across products can never cross-delete. */
    private pruneTerminalRuns(olderThanHours: number): void {
        const cutoff = new Date(Date.now() - olderThanHours * 3600 * 1000).toISOString();
        this.db
            .prepare(
                `DELETE FROM run_events WHERE (tenant_id, product, run_id) IN (
                     SELECT tenant_id, product, run_id FROM runs
                     WHERE status != 'active' AND finished_at IS NOT NULL AND finished_at < ?
                 )`,
            )
            .run(cutoff);
        this.db
            .prepare(`DELETE FROM runs WHERE status != 'active' AND finished_at IS NOT NULL AND finished_at < ?`)
            .run(cutoff);
    }

    /**
     * Product columns predate the two-SKU Core boundary and can contain stale
     * rows injected by older deployments. Enumeration is a read boundary: omit
     * invalid rows without mutating them, so repeated calls are idempotent and
     * valid rows remain available while operators can quarantine the database.
     */
    private coreProductRows<T extends { product: unknown }>(rows: readonly T[]): Array<T & { product: Product }> {
        return rows.filter((row): row is T & { product: Product } => isProduct(row.product));
    }

    listGoogleAccountNamespaces(): { tenant_id: string; product: Product }[] {
        // BE-internal sync enumeration: ns KEYS only, never row data — the
        // poller opens a proper ns handle per pair for everything else. Never
        // cast stale database values back into the Core Product union.
        return this.coreProductRows(this.db
            .prepare(`SELECT tenant_id, product FROM google_accounts ORDER BY tenant_id, product`)
            .all() as Array<{ tenant_id: string; product: unknown }>);
    }

    listImapAccountNamespaces(): { tenant_id: string; product: Product }[] {
        // BE-internal sync enumeration: ns KEYS only, never row data — the
        // poller opens a proper ns handle per pair for everything else.
        return this.coreProductRows(this.db
            .prepare(`SELECT tenant_id, product FROM imap_accounts ORDER BY tenant_id, product`)
            .all() as Array<{ tenant_id: string; product: unknown }>);
    }

    listMemoryObservationNamespaces(): { tenant_id: string; product: Product }[] {
        return this.coreProductRows(this.db
            .prepare(
                `SELECT DISTINCT tenant_id, product FROM memory_observations
                 WHERE state = 'pending' ORDER BY tenant_id, product`,
            )
            .all() as Array<{ tenant_id: string; product: unknown }>);
    }

    open(tenantId: string, product: Product): ShinraiHandle {
        // Defensive default-DENY: even though currentProduct() already validated
        // upstream, the store refuses to mint a handle for a non-product or empty
        // tenant — separation must be airtight even if a caller forgets the gate.
        if (typeof tenantId !== "string" || tenantId.length === 0) {
            throw new Error("ShinraiDB.open: tenantId must be a non-empty string (fail-closed)");
        }
        if (product !== "corporate" && product !== "education") {
            throw new Error(`ShinraiDB.open: invalid product ${JSON.stringify(product)} (fail-closed)`);
        }
        return new Handle(this.db, tenantId, product);
    }

    close(): void {
        this.db.close();
    }

    // ── identity (global, above any ns) ────────────────────────────────────────
    /**
     * Provision the sole password-auth bootstrap principal from operator-only
     * email/path values. Both are required together; absent values mean no
     * account creation. Email handoff accepts only a new principal, atomically
     * revokes every prior enabled principal, and never re-enables a retired
     * pre-boundary account. Only a real password change advances auth_version.
     */
    provisionOperatorBootstrap(): void {
        const rawEmail = process.env[OPERATOR_BOOTSTRAP_EMAIL_ENV] ?? "";
        const rawPasswordFile = process.env[OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV] ?? "";
        const hasEmail = rawEmail.trim().length > 0;
        const hasPasswordFile = rawPasswordFile.trim().length > 0;
        if (hasEmail !== hasPasswordFile) {
            throw new Error(
                `${OPERATOR_BOOTSTRAP_EMAIL_ENV} and ${OPERATOR_BOOTSTRAP_PASSWORD_FILE_ENV} must be set together`,
            );
        }

        // Validate the complete operator contract before mutating the durable
        // migration marker, so a bad secret cannot leave a half-applied boundary.
        const email = hasEmail ? normalizeOperatorEmail(rawEmail) : null;
        const rawPassword = hasPasswordFile ? readOperatorBootstrapPassword(rawPasswordFile) : null;
        const now = new Date().toISOString();
        const revokedHash = disabledPasswordHash();
        const provision = this.db.transaction(() => {
            const migrationApplied = Boolean(this.db
                .prepare(`SELECT 1 FROM auth_boundary_migrations WHERE migration_id = ?`)
                .get(PASSWORD_AUTH_BOUNDARY_MIGRATION));
            if (!migrationApplied) {
                this.db
                    .prepare(
                        `UPDATE users
                         SET password_hash = ?, password_disabled = 1, auth_version = auth_version + 1
                         WHERE password_disabled = 0`,
                    )
                    .run(revokedHash);
                this.db
                    .prepare(`INSERT INTO auth_boundary_migrations (migration_id, applied_at) VALUES (?, ?)`)
                    .run(PASSWORD_AUTH_BOUNDARY_MIGRATION, now);
            }

            if (email === null || rawPassword === null) return;

            const state = this.db
                .prepare(`SELECT user_id FROM operator_principal WHERE singleton_id = 1`)
                .get() as { user_id: string } | undefined;
            let existing = this.getUserByEmail(email);
            if (state) {
                const active = this.getUserById(state.user_id);
                if (!active) {
                    throw new Error("operator principal state references a missing user (fail-closed)");
                }
                if (existing && existing.user_id !== active.user_id) {
                    throw new Error(
                        `${OPERATOR_BOOTSTRAP_EMAIL_ENV} handoff target already exists; refusing to re-enable a retired principal`,
                    );
                }
            } else if (migrationApplied && existing?.password_disabled !== 0) {
                throw new Error(
                    `${OPERATOR_BOOTSTRAP_EMAIL_ENV} identifies a disabled pre-boundary principal; use a new operator email`,
                );
            }

            const userId = existing?.user_id ?? operatorUserId(email);
            this.db
                .prepare(
                    `UPDATE users
                     SET password_hash = ?, password_disabled = 1, auth_version = auth_version + 1
                     WHERE user_id <> ? AND password_disabled = 0`,
                )
                .run(revokedHash, userId);

            existing = this.getUserByEmail(email);
            const passwordUnchanged =
                existing !== null &&
                existing.password_disabled === 0 &&
                bcrypt.compareSync(rawPassword, existing.password_hash);
            const passwordHash = passwordUnchanged ? null : bcrypt.hashSync(rawPassword, 10);
            if (!existing) {
                this.db
                    .prepare(
                        `INSERT INTO users (
                            user_id, email, password_hash, display_name, created_at, auth_version, password_disabled
                         ) VALUES (?, ?, ?, ?, ?, 1, 0)`,
                    )
                    .run(userId, email, passwordHash, "Operator", now);
            } else if (!passwordUnchanged) {
                this.db
                    .prepare(
                        `UPDATE users
                         SET password_hash = ?, password_disabled = 0, auth_version = auth_version + 1
                         WHERE user_id = ?`,
                    )
                    .run(passwordHash, userId);
            }

            this.db
                .prepare(
                    `INSERT INTO operator_principal (singleton_id, user_id, activated_at)
                     VALUES (1, ?, ?)
                     ON CONFLICT(singleton_id) DO UPDATE SET
                       user_id = excluded.user_id,
                       activated_at = excluded.activated_at`,
                )
                .run(userId, now);

            for (const [tenantId, product] of [
                ["tenant-corp-0001", "corporate"],
                ["tenant-edu-0001", "education"],
            ] as const) {
                this.db
                    .prepare(
                        `INSERT OR IGNORE INTO user_tenants (user_id, tenant_id, product, role, created_at)
                         VALUES (?, ?, ?, 'member', ?)`,
                    )
                    .run(userId, tenantId, product, now);
            }
        });
        provision();
    }

    getActiveOperator(): UserRow | null {
        return (
            (this.db
                .prepare(
                    `SELECT u.*
                     FROM operator_principal o
                     JOIN users u ON u.user_id = o.user_id
                     WHERE o.singleton_id = 1 AND u.password_disabled = 0`,
                )
                .get() as UserRow | undefined) ?? null
        );
    }

    getUserByEmail(email: string): UserRow | null {
        return (
            (this.db
                .prepare(`SELECT * FROM users WHERE email = ?`)
                .get(email) as UserRow | undefined) ?? null
        );
    }

    getUserById(userId: string): UserRow | null {
        return (
            (this.db
                .prepare(`SELECT * FROM users WHERE user_id = ?`)
                .get(userId) as UserRow | undefined) ?? null
        );
    }

    verifyUserPassword(email: string, password: string): UserRow | null {
        const user = this.getUserByEmail(email);
        const ok = bcrypt.compareSync(password, user?.password_hash ?? DUMMY_PASSWORD_HASH);
        return user && user.password_disabled === 0 && ok ? user : null;
    }

    listUserMemberships(userId: string): UserTenantRow[] {
        return this.coreProductRows(this.db
            .prepare(`SELECT * FROM user_tenants WHERE user_id = ?`)
            .all(userId) as Array<Omit<UserTenantRow, "product"> & { product: unknown }>);
    }

    getUserMembership(userId: string, tenantId: string, product: Product): UserTenantRow | null {
        if (!isProduct(product)) return null;
        return (
            (this.db
                .prepare(
                    `SELECT * FROM user_tenants
                     WHERE user_id = ? AND tenant_id = ? AND product = ?`,
                )
                .get(userId, tenantId, product) as UserTenantRow | undefined) ?? null
        );
    }

    addUserMembership(userId: string, tenantId: string, product: Product, role = "member"): void {
        if (!isProduct(product)) {
            throw new TypeError("invalid Core product for membership");
        }
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT OR IGNORE INTO user_tenants (user_id, tenant_id, product, role, created_at)
                 VALUES (?, ?, ?, ?, ?)`,
            )
            .run(userId, tenantId, product, role, now);
    }
}

/** Process-wide singleton (one DB file). Lazily constructed so the env var is
 *  read at first use (after dotenv/test setup), not at import. */
let singleton: ShinraiDatabase | null = null;

/** Core DB plane for Corporate and Education namespaces. */
export function getDb(): ShinraiDB {
    if (singleton === null) {
        singleton = new ShinraiDatabase(dbPath());
    }
    return singleton;
}

/** Open a fresh DB at an explicit path (tests/seeds — hermetic, not the singleton). */
export function openDbAt(path: string): ShinraiDB {
    return new ShinraiDatabase(path);
}
