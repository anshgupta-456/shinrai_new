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
import { factoryDbPath } from "../lib/dbPaths.ts";
import { ensureFactoryCaseSchema } from "../lib/factoryCaseSchema.ts";
import { ensureEducationSchema } from "../lib/educationSchema.ts";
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
} from "../lib/educationDomain.ts";
import { ensureWorkspaceSchema } from "../lib/workspace/schema.ts";
import type {
    ApprovalDraftInsert,
    ChatSummaryRow,
    ChatSummaryUpsert,
    ApprovalDraftRow,
    ApprovalDraftStatus,
    CalendarCalRow,
    ActionEventRow,
    ActionRow,
    CalendarCalUpsert,
    CalendarEventRow,
    CalendarEventUpsert,
    ChatRow,
    ChatUpsert,
    EmailAccountRow,
    EmailAccountUpsert,
    EmailAiCacheRow,
    EmailAiCacheUpsert,
    EmailReplyDraftRow,
    FileInsert,
    FileRow,
    TranscriptSegmentInsert,
    TranscriptSegmentRow,
    MeetingParticipantInsert,
    MeetingParticipantRow,
    MeetingEventInsert,
    MeetingEventRow,
    MeetingSharedFileInsert,
    MeetingSharedFileRow,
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
    ShinraiDB,
    ShinraiHandle,
    TurnInsert,
    TurnRow,
    UserRow,
    UserTenantRow,
} from "../types/shinraiDb.d.ts";

const DEFAULT_DB_PATH = "./.dev-data/shinrai.db";
/**
 * The form of the text the Brain holds for a mail thread (lib/google/emailBrainIndex.ts buildEmailIndexArgs). Raise it when
 * that text changes for mail already indexed: every thread indexed in an older form is then indexed again by the catch-up,
 * newest first, after the new mail.
 */
export const EMAIL_BRAIN_TEXT_FORMAT = 1;
const OPERATOR_BOOTSTRAP_EMAIL_ENV = "SHINRAI_OPERATOR_BOOTSTRAP_EMAIL";
/** The operator's display name: SHINRAI_OPERATOR_DISPLAY_NAME (trimmed, at most 80 characters), else "Operator". */
function operatorDisplayName(): string {
    return (process.env.SHINRAI_OPERATOR_DISPLAY_NAME ?? "").trim().slice(0, 80) || "Operator";
}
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
    // POSIX mode bits are the deployed control (WS/H200 is Linux) and stay
    // strict there. Windows has no POSIX mode: Node synthesises 0666 for any
    // writable file and 0444 for a read-only one, so 0600 is unrepresentable
    // and asserting it only makes local laptop bring-up impossible — it is not
    // a control that can hold on this platform. Every other gate below (regular
    // non-symlink file, size bounds, re-stat after open, content validation)
    // still applies. Confine the file with an ACL on Windows.
    if (process.platform !== "win32" && (before.mode & 0o777) !== 0o600) {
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
        // O_NOFOLLOW does not exist on Windows; `|| 0` keeps the POSIX flag
        // intact everywhere it is defined.
        descriptor = openSync(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
        const opened = fstatSync(descriptor);
        // Identity re-check: same file between lstat and open. On Windows
        // `lstat` reports dev=0 while `fstat` reports the real volume id, so
        // comparing dev there always fails; ino (the NTFS file index) and size
        // do match and still prove identity. POSIX keeps the full triple.
        const sameDevice = process.platform === "win32" || opened.dev === before.dev;
        if (!opened.isFile() || !sameDevice || opened.ino !== before.ino || opened.size !== before.size) {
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

        -- A2 connector framework: GitHub credentials, ns-gated exactly like
        -- google_accounts. encrypted_token is AES-256-GCM at rest
        -- (google/tokenStore.ts): a PAT is NEVER stored in plaintext and never
        -- leaves the deployment. login/scopes are display labels only.
        CREATE TABLE IF NOT EXISTS github_accounts (
            tenant_id          TEXT NOT NULL,
            product            TEXT NOT NULL,
            login              TEXT NOT NULL,
            encrypted_token    TEXT NOT NULL,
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
    // additive migration: approvals.resolved_at — the seal timestamp the §5.3
    // HITL benchmark needs (seconds-from-draft-to-seal was unmeasurable).
    try {
        db.exec(`ALTER TABLE approvals ADD COLUMN resolved_at TEXT NOT NULL DEFAULT ''`);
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
    `);
    // additive migration: chat_turns.thinking — the model's reasoning is KEPT
    // (labelled, referable later in the conversation) but never shown raw in
    // the UI (founder UX directive 2026-06-11).
    try {
        db.exec(`ALTER TABLE chat_turns ADD COLUMN thinking TEXT NOT NULL DEFAULT ''`);
    } catch {
        /* column exists */
    }
    // additive migration: chat_turns.citations / .verifications — the TRUST
    // chain used to live ONLY in the SSE stream, so every [n] chip went dead
    // the moment a chat was reloaded (the FE rebuilt history turns with
    // citations: [], which disables the chip). Persist the turn's resolved
    // sources and their verdicts so the bbox citation survives a refresh.
    for (const col of ["citations", "verifications"]) {
        try {
            db.exec(`ALTER TABLE chat_turns ADD COLUMN ${col} TEXT NOT NULL DEFAULT ''`);
        } catch {
            /* column exists */
        }
    }
    // additive migration: chat_turns.run_stats — what the runtime measured for an
    // answer (tokens in/out, how full the model's window is). Same reason as the
    // TRUST columns above: it lived only in the stream, so a reloaded chat lost its
    // context meter and the answer's token line.
    try {
        db.exec(`ALTER TABLE chat_turns ADD COLUMN run_stats TEXT NOT NULL DEFAULT ''`);
    } catch {
        /* column exists */
    }
    // additive migration: chat_turns.trajectory — what the run did, step by step
    // (shared/trajectory.ts). The run journal that could rebuild it is pruned after
    // a day, so the Trajectory view of an older answer needs it stored with the turn.
    try {
        db.exec(`ALTER TABLE chat_turns ADD COLUMN trajectory TEXT NOT NULL DEFAULT ''`);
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
        -- Newest first per namespace: the header search (searchInboxMessages) reads in this order and stops at its limit.
        CREATE INDEX IF NOT EXISTS inbox_messages_ns_sent
            ON inbox_messages (tenant_id, product, sent_at);

        -- Which version of each thread the Brain holds: the thread's last_message_at when it was last indexed.
        -- A thread whose row is missing or differs is pending (emailBrainIndex.ts catchUpEmailBrainIndex).
        CREATE TABLE IF NOT EXISTS email_brain_index (
            tenant_id       TEXT NOT NULL,
            product         TEXT NOT NULL,
            thread_id       TEXT NOT NULL,
            indexed_through TEXT NOT NULL,
            indexed_at      TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, thread_id)
        );

        -- The Brain document of a thread the inbox forgot (archived, trashed, gone from Gmail), until the Brain confirms it
        -- deleted. Its rows and its email_brain_index mark are gone, so nothing else remembers that the Brain still holds it:
        -- the sync poller tries again (google/sync.ts retryBrainForgets), sooner at first, then at most hourly.
        CREATE TABLE IF NOT EXISTS email_brain_forget (
            tenant_id   TEXT NOT NULL,
            product     TEXT NOT NULL,
            document_id TEXT NOT NULL,
            thread_id   TEXT NOT NULL,
            tries       INTEGER NOT NULL DEFAULT 0,
            next_at     TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, document_id)
        );

        -- The Message-IDs of IMAP threads the inbox forgot (an archive or a trash in SHINRAI deletes the rows). A Message-ID is the
        -- sender's to choose: a new mail under one of these is not that message, so it must not take its key, its thread id or
        -- the place of a later reply's parent (lib/imap/imapClient.ts leftTraces). The newest 50,000 per namespace are kept.
        CREATE TABLE IF NOT EXISTS inbox_forgotten_messages (
            tenant_id    TEXT NOT NULL,
            product      TEXT NOT NULL,
            message_id   TEXT NOT NULL,
            forgotten_at TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, message_id)
        );
        CREATE INDEX IF NOT EXISTS inbox_forgotten_messages_ns_age
            ON inbox_forgotten_messages (tenant_id, product, forgotten_at);

        -- Reply drafts the AI prepared from the thread + the Brain (lib/google/replyDraft.ts). Advisory text only:
        -- nothing is sent from here, a reply still travels mint → approve. Keyed by the message being answered, so
        -- a newer message in the thread leaves the old draft unused by construction.
        CREATE TABLE IF NOT EXISTS email_reply_drafts (
            tenant_id  TEXT NOT NULL,
            product    TEXT NOT NULL,
            message_id TEXT NOT NULL,
            thread_id  TEXT NOT NULL,
            draft      TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, message_id)
        );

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

        /* The model's second opinion on "is this mail waiting on me?" (lib/google/aiOpinion.ts). Its own table: the AI cache
           above exists only for the few newest triaged threads, and an opinion must be keepable for any message. */
        CREATE TABLE IF NOT EXISTS email_opinions (
            tenant_id    TEXT NOT NULL,
            product      TEXT NOT NULL,
            message_id   TEXT NOT NULL,
            needs_reply  INTEGER NOT NULL,
            why          TEXT NOT NULL DEFAULT '',
            updated_at   TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, message_id)
        );

        /* ── A3: the unified Action layer ──────────────────────────────────────
           ns-keyed like every other store, so Edu-Corp separation is the same
           primitive here as everywhere else. The id column is the deterministic
           actionKey (connector:kind:source_id:action_type), which makes
           re-extraction idempotent: the same work merges instead of duplicating.
           evidence and source_reference are JSON TEXT — an Action must be
           readable without joining, because every surface consumes it whole. */
        CREATE TABLE IF NOT EXISTS actions (
            tenant_id        TEXT NOT NULL,
            product          TEXT NOT NULL,
            id               TEXT NOT NULL,
            title            TEXT NOT NULL DEFAULT '',
            description      TEXT NOT NULL DEFAULT '',
            action_type      TEXT NOT NULL,
            source           TEXT NOT NULL DEFAULT '',
            source_connector TEXT NOT NULL,
            source_reference TEXT NOT NULL DEFAULT '{}',
            owner            TEXT NOT NULL DEFAULT '',
            assignee         TEXT NOT NULL DEFAULT '',
            priority         TEXT NOT NULL DEFAULT 'normal',
            deadline         TEXT,
            created_at       TEXT NOT NULL,
            updated_at       TEXT NOT NULL,
            status           TEXT NOT NULL DEFAULT 'suggested',
            confidence       REAL NOT NULL DEFAULT 0,
            evidence         TEXT NOT NULL DEFAULT '[]',
            reasoning        TEXT NOT NULL DEFAULT '',
            suggested_by     TEXT NOT NULL DEFAULT 'deterministic',
            accepted_by      TEXT,
            completed_at     TEXT,
            PRIMARY KEY (tenant_id, product, id)
        );
        CREATE INDEX IF NOT EXISTS actions_ns_status
            ON actions (tenant_id, product, status, updated_at DESC);
        CREATE INDEX IF NOT EXISTS actions_ns_deadline
            ON actions (tenant_id, product, deadline);

        /* Append-only lifecycle history — the audit trail behind "who accepted
           this, and when". Never updated, never deleted with the action. */
        CREATE TABLE IF NOT EXISTS action_events (
            tenant_id  TEXT NOT NULL,
            product    TEXT NOT NULL,
            event_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            action_id  TEXT NOT NULL,
            at         TEXT NOT NULL,
            from_status TEXT NOT NULL DEFAULT '',
            to_status  TEXT NOT NULL DEFAULT '',
            actor      TEXT NOT NULL DEFAULT '',
            note       TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS action_events_ns_action
            ON action_events (tenant_id, product, action_id, event_id DESC);
    `);

    // Additive: body_html for rich email rendering (HTML part from Gmail multipart or IMAP).
    // Existing rows get '' (safe default); new fetches populate it.
    try {
        db.exec(`ALTER TABLE inbox_messages ADD COLUMN body_html TEXT NOT NULL DEFAULT ''`);
    } catch {
        /* column exists */
    }
    // Additive: whether a message's attachments are KNOWN ('' = never fetched in full, '[]' = fetched, none).
    try {
        db.exec(`ALTER TABLE inbox_messages ADD COLUMN attachments TEXT NOT NULL DEFAULT ''`);
    } catch {
        /* column exists */
    }
    // Additive: the sender's signal headers (List-Unsubscribe, Auto-Submitted, Reply-To ...); '' = not read yet.
    try {
        db.exec(`ALTER TABLE inbox_messages ADD COLUMN headers TEXT NOT NULL DEFAULT ''`);
    } catch {
        /* column exists */
    }
    // Additive: the form of the text the Brain holds for each thread (EMAIL_BRAIN_TEXT_FORMAT). A thread indexed in an
    // older form is pending again, so a change to how mail becomes Brain text also reaches the mail indexed before it:
    // a thread was indexed again only when a new message arrived, and most never get one.
    let brainTextFormatAdded = false;
    try {
        db.exec(`ALTER TABLE email_brain_index ADD COLUMN text_format INTEGER NOT NULL DEFAULT ${EMAIL_BRAIN_TEXT_FORMAT}`);
        brainTextFormatAdded = true;
    } catch {
        /* column exists */
    }
    if (brainTextFormatAdded) {
        // Once, when the column arrives. A "plain text" part that is really an HTML page (Reddit's digests, for one) went
        // into the Brain tag for tag — `<!DOCTYPE html PUBLIC …` and a screen of blank lines over the words — until such
        // text was read as HTML. Its threads hold format 0, so the catch-up indexes them again. Measured 2026-11-26 on the
        // operator's mailbox: 1,509 of 6,897 threads, most indexed on 20 Oct.
        db.exec(`
            UPDATE email_brain_index SET text_format = 0
            WHERE EXISTS (SELECT 1 FROM inbox_messages m
                          WHERE m.tenant_id = email_brain_index.tenant_id AND m.product = email_brain_index.product
                            AND m.thread_id = email_brain_index.thread_id
                            AND ltrim(m.body_text, ' ' || char(9, 10, 13)) LIKE '<%')
        `);
    }

    // Global identity layer (users + cross-ns memberships). Not inside any Handle.
    // Password hashes are bcryptjs cost-10 (demo). Real GA will layer OIDC/SAML on top.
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
        -- Meeting transcript: the CANONICAL meeting record (spec §23/§39). Only
        -- FINAL caption segments land here; partials are ephemeral UI state and are
        -- never persisted. Rows are the source of truth that meeting notes and the
        -- context index are derived FROM — if the index is rebuilt, this survives.
        CREATE TABLE IF NOT EXISTS meeting_transcript_segments (
            tenant_id      TEXT NOT NULL,
            product        TEXT NOT NULL,
            meeting_id     TEXT NOT NULL,
            segment_id     TEXT NOT NULL,
            -- Diarization label ("S1"). NULL means genuinely unknown; the UI shows
            -- "Speaker" rather than inventing an identity (§41 no fabrication).
            speaker_id     TEXT,
            -- Resolved SHINRAI participant, ONLY when the mapping is reliable (§20).
            participant_id TEXT,
            text           TEXT NOT NULL,
            -- Seconds from meeting start, so a segment aligns to a recording.
            start_time     REAL NOT NULL,
            end_time       REAL NOT NULL,
            confidence     REAL,
            status         TEXT NOT NULL DEFAULT 'final'
                               CHECK (status IN ('final')),
            engine         TEXT NOT NULL DEFAULT '',
            created_at     TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, meeting_id, segment_id)
        );
        -- Reading a transcript is always "one meeting, in time order".
        CREATE INDEX IF NOT EXISTS meeting_transcript_by_time
            ON meeting_transcript_segments (tenant_id, product, meeting_id, start_time);

        -- Meeting PRESENCE (spec §21/§26/§50). Attendance is recorded from observable
        -- session lifecycle, never inferred from someone being mentioned in the
        -- transcript. user_id is the SHINRAI identity when known; NULL means an
        -- audio session we could not attribute, and it stays unknown.
        CREATE TABLE IF NOT EXISTS meeting_participants (
            tenant_id      TEXT NOT NULL,
            product        TEXT NOT NULL,
            meeting_id     TEXT NOT NULL,
            participant_id TEXT NOT NULL,
            user_id        TEXT,
            display_name   TEXT NOT NULL DEFAULT '',
            joined_at      TEXT NOT NULL,
            left_at        TEXT,
            PRIMARY KEY (tenant_id, product, meeting_id, participant_id)
        );
        CREATE INDEX IF NOT EXISTS meeting_participants_by_meeting
            ON meeting_participants (tenant_id, product, meeting_id, joined_at);

        -- Meeting EVENTS (§22). Only events we can actually observe are recorded —
        -- nothing is fabricated. A caption session opening/closing IS a real
        -- join/leave signal; a file share is an explicit user action.
        CREATE TABLE IF NOT EXISTS meeting_events (
            tenant_id      TEXT NOT NULL,
            product        TEXT NOT NULL,
            meeting_id     TEXT NOT NULL,
            event_id       TEXT NOT NULL,
            kind           TEXT NOT NULL
                               CHECK (kind IN ('meeting_started','meeting_ended',
                                               'participant_joined','participant_left',
                                               'file_shared','link_shared')),
            at             TEXT NOT NULL,
            participant_id TEXT,
            -- Small JSON payload (file_id, url, …). '' when the kind carries none.
            payload        TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (tenant_id, product, meeting_id, event_id)
        );
        CREATE INDEX IF NOT EXISTS meeting_events_by_time
            ON meeting_events (tenant_id, product, meeting_id, at);

        -- Meeting ↔ FILE relationship (§32/§34/§36). The file itself stays in the
        -- existing files document system - this table holds ONLY the relationship,
        -- so a shared file is never duplicated and "what did we discuss when
        -- architecture.pdf was shared" can be answered from shared_at.
        CREATE TABLE IF NOT EXISTS meeting_shared_files (
            tenant_id      TEXT NOT NULL,
            product        TEXT NOT NULL,
            meeting_id     TEXT NOT NULL,
            file_id        TEXT NOT NULL,
            participant_id TEXT,
            shared_at      TEXT NOT NULL,
            -- Seconds from meeting start: lets notes tie a file to the conversation.
            at_time        REAL,
            PRIMARY KEY (tenant_id, product, meeting_id, file_id)
        );
        CREATE INDEX IF NOT EXISTS meeting_shared_files_by_meeting
            ON meeting_shared_files (tenant_id, product, meeting_id, shared_at);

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
    // ── the password boundary (additive migrations on `users`) ────────────────
    //
    // `auth_version` is the revocation counter. Every minted JWT carries the value
    // the principal had at mint time and requireAuth re-reads the row on each
    // request, so bumping it invalidates every outstanding token for that
    // principal without a deny-list to maintain. Default 1 means a row written
    // before this column existed is version 1, and the boundary migration in
    // provisionOperatorBootstrap moves it to 2 — which is what retires any token
    // minted against the pre-boundary schema.
    //
    // `password_disabled` retires an account without deleting it. Deleting would
    // cascade its memberships and destroy the audit trail of who once had access;
    // disabling keeps the row and makes verifyUserPassword refuse it.
    //
    // Column-existence is probed, not caught: swallowing the ALTER exception would
    // also swallow a genuine schema fault (locked db, corrupt table) as "already
    // applied", which is the failure you least want to be silent.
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

/** Forgotten IMAP Message-IDs kept per namespace, newest first (inbox_forgotten_messages; the same bound in localFirst/chats.ts). */
const FORGOTTEN_MESSAGES_KEPT = 50_000;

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
                `INSERT INTO chat_turns (tenant_id, product, chat_id, seq, role, content, persona, created_at, thinking, citations, verifications, run_stats, trajectory)
                 SELECT @tenant_id, @product, @chat_id,
                        COALESCE(MAX(seq), 0) + 1, @role, @content, @persona, @created_at, @thinking,
                        @citations, @verifications, @run_stats, @trajectory
                 FROM chat_turns
                 WHERE tenant_id = @tenant_id AND product = @product AND chat_id = @chat_id
                 RETURNING tenant_id, product, chat_id, seq, role, content, persona, created_at, thinking, citations, verifications, run_stats, trajectory`,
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
                citations: input.citations ?? "",
                verifications: input.verifications ?? "",
                run_stats: input.run_stats ?? "",
                trajectory: input.trajectory ?? "",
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

    listTurns(chatId: string): TurnRow[] {
        return this.db
            .prepare(
                `SELECT tenant_id, product, chat_id, seq, role, content, persona, created_at, thinking,
                        citations, verifications, run_stats, trajectory
                 FROM chat_turns
                 WHERE tenant_id = ? AND product = ? AND chat_id = ?
                 ORDER BY seq ASC`,
            )
            .all(...this.ns, chatId) as TurnRow[];
    }

    // ── meeting presence, events, shared files ───────────────────────────────
    /** Record or update presence. Idempotent per participant: re-joining updates
     *  `left_at` back to NULL rather than creating a second attendance row. */
    upsertMeetingParticipant(input: MeetingParticipantInsert): MeetingParticipantRow {
        this.db
            .prepare(
                `INSERT INTO meeting_participants
                     (tenant_id, product, meeting_id, participant_id, user_id, display_name, joined_at, left_at)
                 VALUES (@tenant_id, @product, @meeting_id, @participant_id, @user_id, @display_name, @joined_at, @left_at)
                 ON CONFLICT (tenant_id, product, meeting_id, participant_id) DO UPDATE SET
                     left_at = excluded.left_at,
                     user_id = COALESCE(excluded.user_id, meeting_participants.user_id),
                     display_name = CASE WHEN excluded.display_name <> ''
                                         THEN excluded.display_name
                                         ELSE meeting_participants.display_name END`,
            )
            .run({
                tenant_id: this.tenantId,
                product: this.product,
                meeting_id: input.meeting_id,
                participant_id: input.participant_id,
                user_id: input.user_id ?? null,
                display_name: input.display_name ?? "",
                joined_at: input.joined_at ?? new Date().toISOString(),
                left_at: input.left_at ?? null,
            });
        const row = this.db
            .prepare(
                `SELECT * FROM meeting_participants
                 WHERE tenant_id = ? AND product = ? AND meeting_id = ? AND participant_id = ?`,
            )
            .get(...this.ns, input.meeting_id, input.participant_id) as MeetingParticipantRow;
        return row;
    }

    listMeetingParticipants(meetingId: string): MeetingParticipantRow[] {
        return this.db
            .prepare(
                `SELECT * FROM meeting_participants
                 WHERE tenant_id = ? AND product = ? AND meeting_id = ?
                 ORDER BY joined_at ASC`,
            )
            .all(...this.ns, meetingId) as MeetingParticipantRow[];
    }

    recordMeetingEvent(input: MeetingEventInsert): MeetingEventRow {
        this.db
            .prepare(
                `INSERT OR REPLACE INTO meeting_events
                     (tenant_id, product, meeting_id, event_id, kind, at, participant_id, payload)
                 VALUES (@tenant_id, @product, @meeting_id, @event_id, @kind, @at, @participant_id, @payload)`,
            )
            .run({
                tenant_id: this.tenantId,
                product: this.product,
                meeting_id: input.meeting_id,
                event_id: input.event_id,
                kind: input.kind,
                at: input.at ?? new Date().toISOString(),
                participant_id: input.participant_id ?? null,
                payload: input.payload ?? "",
            });
        return this.db
            .prepare(
                `SELECT * FROM meeting_events
                 WHERE tenant_id = ? AND product = ? AND meeting_id = ? AND event_id = ?`,
            )
            .get(...this.ns, input.meeting_id, input.event_id) as MeetingEventRow;
    }

    listMeetingEvents(meetingId: string): MeetingEventRow[] {
        return this.db
            .prepare(
                `SELECT * FROM meeting_events
                 WHERE tenant_id = ? AND product = ? AND meeting_id = ?
                 ORDER BY at ASC`,
            )
            .all(...this.ns, meetingId) as MeetingEventRow[];
    }

    /** Link an EXISTING file to a meeting. The file is never copied (§33). */
    linkMeetingFile(input: MeetingSharedFileInsert): MeetingSharedFileRow {
        this.db
            .prepare(
                `INSERT OR REPLACE INTO meeting_shared_files
                     (tenant_id, product, meeting_id, file_id, participant_id, shared_at, at_time)
                 VALUES (@tenant_id, @product, @meeting_id, @file_id, @participant_id, @shared_at, @at_time)`,
            )
            .run({
                tenant_id: this.tenantId,
                product: this.product,
                meeting_id: input.meeting_id,
                file_id: input.file_id,
                participant_id: input.participant_id ?? null,
                shared_at: input.shared_at ?? new Date().toISOString(),
                at_time: input.at_time ?? null,
            });
        return this.db
            .prepare(
                `SELECT * FROM meeting_shared_files
                 WHERE tenant_id = ? AND product = ? AND meeting_id = ? AND file_id = ?`,
            )
            .get(...this.ns, input.meeting_id, input.file_id) as MeetingSharedFileRow;
    }

    listMeetingSharedFiles(meetingId: string): MeetingSharedFileRow[] {
        return this.db
            .prepare(
                `SELECT * FROM meeting_shared_files
                 WHERE tenant_id = ? AND product = ? AND meeting_id = ?
                 ORDER BY shared_at ASC`,
            )
            .all(...this.ns, meetingId) as MeetingSharedFileRow[];
    }

    /** Which meetings a file was shared in — answers "where did we discuss this?" */
    listMeetingsForFile(fileId: string): MeetingSharedFileRow[] {
        return this.db
            .prepare(
                `SELECT * FROM meeting_shared_files
                 WHERE tenant_id = ? AND product = ? AND file_id = ?
                 ORDER BY shared_at DESC`,
            )
            .all(...this.ns, fileId) as MeetingSharedFileRow[];
    }

    // ── meeting transcript (the canonical meeting record) ────────────────────
    /**
     * Append one FINAL transcript segment. Idempotent on `segment_id`: a caption
     * loop that retries (or a reconnect that replays a final) must not duplicate a
     * line, and the segment id is exactly the stable identity the wire already uses.
     */
    insertTranscriptSegment(input: TranscriptSegmentInsert): TranscriptSegmentRow {
        this.db
            .prepare(
                `INSERT INTO meeting_transcript_segments
                     (tenant_id, product, meeting_id, segment_id, speaker_id, participant_id,
                      text, start_time, end_time, confidence, status, engine, created_at)
                 VALUES (@tenant_id, @product, @meeting_id, @segment_id, @speaker_id, @participant_id,
                         @text, @start_time, @end_time, @confidence, 'final', @engine, @created_at)
                 ON CONFLICT (tenant_id, product, meeting_id, segment_id) DO UPDATE SET
                     text = excluded.text,
                     end_time = excluded.end_time,
                     speaker_id = COALESCE(excluded.speaker_id, meeting_transcript_segments.speaker_id),
                     participant_id = COALESCE(excluded.participant_id, meeting_transcript_segments.participant_id)`,
            )
            .run({
                tenant_id: this.tenantId,
                product: this.product,
                meeting_id: input.meeting_id,
                segment_id: input.segment_id,
                speaker_id: input.speaker_id ?? null,
                participant_id: input.participant_id ?? null,
                text: input.text,
                start_time: input.start_time,
                end_time: input.end_time,
                confidence: input.confidence ?? null,
                engine: input.engine ?? "",
                created_at: input.created_at ?? new Date().toISOString(),
            });
        const row = this.getTranscriptSegment(input.meeting_id, input.segment_id);
        if (row === null) throw new Error("insertTranscriptSegment: row vanished after write");
        return row;
    }

    getTranscriptSegment(meetingId: string, segmentId: string): TranscriptSegmentRow | null {
        const row = this.db
            .prepare(
                `SELECT * FROM meeting_transcript_segments
                 WHERE tenant_id = ? AND product = ? AND meeting_id = ? AND segment_id = ?`,
            )
            .get(...this.ns, meetingId, segmentId) as TranscriptSegmentRow | undefined;
        return row ?? null;
    }

    /** One meeting's transcript in time order — the shape every reader wants. */
    listTranscriptSegments(meetingId: string, limit = 5000): TranscriptSegmentRow[] {
        return this.db
            .prepare(
                `SELECT * FROM meeting_transcript_segments
                 WHERE tenant_id = ? AND product = ? AND meeting_id = ?
                 ORDER BY start_time ASC
                 LIMIT ?`,
            )
            .all(...this.ns, meetingId, limit) as TranscriptSegmentRow[];
    }

    /** Remove a meeting's live-caption record (the person deleted the transcript built from it). */
    deleteTranscriptSegments(meetingId: string): number {
        return this.db
            .prepare(`DELETE FROM meeting_transcript_segments WHERE tenant_id = ? AND product = ? AND meeting_id = ?`)
            .run(...this.ns, meetingId).changes;
    }

    /** Meetings that have transcript rows, most recent first. */
    listTranscribedMeetings(limit = 200): Array<{ meeting_id: string; segments: number; last_at: string }> {
        return this.db
            .prepare(
                `SELECT meeting_id, COUNT(*) AS segments, MAX(created_at) AS last_at
                 FROM meeting_transcript_segments
                 WHERE tenant_id = ? AND product = ?
                 GROUP BY meeting_id
                 ORDER BY last_at DESC
                 LIMIT ?`,
            )
            .all(...this.ns, limit) as Array<{ meeting_id: string; segments: number; last_at: string }>;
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
                        title, summary, expires_at, created_at, resolved_at, meta
                 FROM approvals
                 WHERE tenant_id = ? AND product = ? AND draft_id = ?`,
            )
            .get(...this.ns, draftId) as ApprovalDraftRow | undefined;
        return row ?? null;
    }

    listDrafts(status?: ApprovalDraftStatus): ApprovalDraftRow[] {
        const base = `SELECT draft_id, tenant_id, product, action_kind, token, status,
                             title, summary, expires_at, created_at, resolved_at, meta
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
                `UPDATE approvals SET status = ?, resolved_at = ?
                 WHERE tenant_id = ? AND product = ? AND draft_id = ?`,
            )
            .run(status, new Date().toISOString(), ...this.ns, draftId);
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

    // ── github_accounts (A2 connector framework, ns-gated) ───────────────────
    // Same shape/guarantees as google_accounts: the token is stored ENCRYPTED
    // (tokenStore.encryptSecret) and is only ever decrypted inside the GitHub
    // connector. It is never returned by a route and never reaches the LLM.
    getGithubAccount(): GithubAccountRow | null {
        const row = this.db
            .prepare(
                `SELECT tenant_id, product, login, encrypted_token, scopes, connected_at
                 FROM github_accounts
                 WHERE tenant_id = ? AND product = ?`,
            )
            .get(...this.ns) as GithubAccountRow | undefined;
        return row ?? null;
    }

    upsertGithubAccount(input: GithubAccountUpsert): GithubAccountRow {
        const now = new Date().toISOString();
        this.db
            .prepare(
                `INSERT INTO github_accounts (tenant_id, product, login, encrypted_token, scopes, connected_at)
                 VALUES (@tenant_id, @product, @login, @encrypted_token, @scopes, @connected_at)
                 ON CONFLICT (tenant_id, product) DO UPDATE SET
                     login = excluded.login,
                     encrypted_token = excluded.encrypted_token,
                     scopes = excluded.scopes,
                     connected_at = excluded.connected_at`,
            )
            .run({
                tenant_id: this.ns[0],
                product: this.ns[1],
                login: input.login,
                encrypted_token: input.encrypted_token,
                scopes: input.scopes ?? "",
                connected_at: now,
            });
        const row = this.getGithubAccount();
        if (row === null) throw new Error("upsertGithubAccount: row vanished after write");
        return row;
    }

    deleteGithubAccount(): number {
        const info = this.db
            .prepare(`DELETE FROM github_accounts WHERE tenant_id = ? AND product = ?`)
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

    // thread_id breaks ties so a page boundary never repeats or skips a thread between two requests.
    listInboxThreads(limit = 50, offset = 0): InboxThreadRow[] {
        return this.db
            .prepare(
                `SELECT * FROM inbox_threads WHERE tenant_id = ? AND product = ?
                 ORDER BY last_message_at DESC, thread_id DESC LIMIT ? OFFSET ?`,
            )
            .all(...this.ns, limit, Math.max(0, Math.floor(offset) || 0)) as InboxThreadRow[];
    }

    countInboxThreads(): number {
        const row = this.db
            .prepare(`SELECT COUNT(*) AS n FROM inbox_threads WHERE tenant_id = ? AND product = ?`)
            .get(...this.ns) as { n: number };
        return row.n;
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
        // ...and the record of what the Brain holds for it: a thread that comes back (moved back to the inbox, or rewritten
        // without a message that left) is indexed again, rather than counted as indexed under its old date.
        this.db
            .prepare(`DELETE FROM email_brain_index WHERE tenant_id = ? AND product = ? AND thread_id = ?`)
            .run(...this.ns, threadId);
    }

    /** One stored message by its id, or null (IMAP keys mail by Message-ID: a reply names its parent that way). */
    getInboxMessage(messageId: string): InboxMessageRow | null {
        return (this.db
            .prepare(`SELECT * FROM inbox_messages WHERE tenant_id = ? AND product = ? AND message_id = ?`)
            .get(...this.ns, messageId) ?? null) as InboxMessageRow | null;
    }

    upsertInboxMessage(input: InboxMessageUpsert): InboxMessageRow {
        this.db
            .prepare(
                `INSERT INTO inbox_messages (tenant_id, product, message_id, thread_id, from_addr,
                                             to_addrs, cc_addrs, sent_at, snippet, body_text, body_html, labels, attachments, headers)
                 VALUES (?, ?, @message_id, @thread_id, @from_addr, @to_addrs, @cc_addrs,
                         @sent_at, @snippet, @body_text, @body_html, @labels, @attachments, @headers)
                 ON CONFLICT (tenant_id, product, message_id) DO UPDATE SET
                     thread_id = excluded.thread_id, from_addr = excluded.from_addr,
                     to_addrs = excluded.to_addrs, cc_addrs = excluded.cc_addrs,
                     sent_at = excluded.sent_at, snippet = excluded.snippet,
                     body_text = excluded.body_text, body_html = excluded.body_html,
                     labels = excluded.labels,
                     attachments = CASE WHEN excluded.attachments = '' THEN inbox_messages.attachments ELSE excluded.attachments END,
                     headers = CASE WHEN excluded.headers = '' THEN inbox_messages.headers ELSE excluded.headers END,
                     cc_addrs = CASE WHEN excluded.headers = '' AND excluded.cc_addrs = '[]' THEN inbox_messages.cc_addrs ELSE excluded.cc_addrs END`,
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
                attachments: input.attachments ?? "",
                headers: input.headers ?? "",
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

    listThreadMessagesLite(threadId: string): InboxMessageRow[] {
        return this.db
            .prepare(
                `SELECT tenant_id, product, message_id, thread_id, from_addr, to_addrs, cc_addrs, sent_at, snippet,
                        substr(body_text, 1, 80000) AS body_text, '' AS body_html, labels, attachments, headers
                 FROM inbox_messages WHERE tenant_id = ? AND product = ? AND thread_id = ?
                 ORDER BY sent_at`,
            )
            .all(...this.ns, threadId) as InboxMessageRow[];
    }

    setInboxMessageSignals(messageId: string, ccAddrs: string, headers: string): number {
        return this.db
            .prepare(
                `UPDATE inbox_messages SET cc_addrs = ?, headers = ?
                 WHERE tenant_id = ? AND product = ? AND message_id = ?`,
            )
            .run(ccAddrs, headers, ...this.ns, messageId).changes;
    }

    listThreadsMissingSignals(limit: number): string[] {
        return (
            this.db
                .prepare(
                    `SELECT t.thread_id FROM inbox_threads t
                     WHERE t.tenant_id = ? AND t.product = ?
                       AND EXISTS (SELECT 1 FROM inbox_messages m
                                   WHERE m.tenant_id = t.tenant_id AND m.product = t.product
                                     AND m.thread_id = t.thread_id AND m.headers = '')
                     ORDER BY t.last_message_at DESC LIMIT ?`,
                )
                .all(...this.ns, Math.max(1, Math.floor(limit))) as { thread_id: string }[]
        ).map((r) => r.thread_id);
    }

    listThreadsMaybeOutsideInbox(afterThreadId: string, limit: number): string[] {
        // `instr` on the JSON text, not json_each: one malformed legacy row must not stop the pass for the whole mailbox.
        return (
            this.db
                .prepare(
                    `SELECT t.thread_id FROM inbox_threads t
                     WHERE t.tenant_id = ? AND t.product = ? AND t.account_id = 'google-primary' AND t.thread_id > ?
                       AND EXISTS (SELECT 1 FROM inbox_messages m
                                   WHERE m.tenant_id = t.tenant_id AND m.product = t.product AND m.thread_id = t.thread_id)
                       AND (instr(t.labels, '"INBOX"') = 0 OR instr(t.labels, '"SPAM"') > 0 OR instr(t.labels, '"TRASH"') > 0
                            OR EXISTS (SELECT 1 FROM inbox_messages m
                                       WHERE m.tenant_id = t.tenant_id AND m.product = t.product AND m.thread_id = t.thread_id
                                         AND (instr(m.labels, '"SPAM"') > 0 OR instr(m.labels, '"TRASH"') > 0)))
                     ORDER BY t.thread_id LIMIT ?`,
                )
                .all(...this.ns, afterThreadId, Math.max(1, Math.floor(limit))) as { thread_id: string }[]
        ).map((r) => r.thread_id);
    }

    /**
     * Only mail the owner SENT, because a From line is whatever the sender wrote: on Gmail a message counts when it carries the
     * SENT label. A Gmail thread stored before message labels were kept (every row '[]') counts on the sender check alone; once
     * a thread is stored with labels, a '[]' row in it is a message with no label at all (inbound, archived), never the owner's.
     * An IMAP INBOX holds no sent mail, so its rows never count: Gmail threads are told by their account ('google-primary', the
     * one the Gmail sync writes), not by an id prefix that some IMAP threads were stored without. `instr` only narrows the scan:
     * `isOwner` (the owner's bare address, correspondents.ts) decides, so `owner@acme.co.jp.evil.example` or a display name
     * holding the address is not the owner — and without it no row counts.
     */
    listRecipientsOfMessagesFrom(address: string, isOwner: (fromAddr: string) => boolean): string[] {
        const a = address.trim().toLowerCase();
        if (a === "") return [];
        const rows = this.db
            .prepare(
                `SELECT m.from_addr, m.to_addrs, m.cc_addrs FROM inbox_messages m
                 WHERE m.tenant_id = ? AND m.product = ? AND instr(lower(m.from_addr), ?) > 0
                   AND (instr(m.labels, '"SENT"') > 0
                        OR (m.labels = '[]'
                            AND EXISTS (SELECT 1 FROM inbox_threads t
                                        WHERE t.tenant_id = m.tenant_id AND t.product = m.product
                                          AND t.thread_id = m.thread_id AND t.account_id = 'google-primary')
                            AND NOT EXISTS (SELECT 1 FROM inbox_messages o
                                            WHERE o.tenant_id = m.tenant_id AND o.product = m.product
                                              AND o.thread_id = m.thread_id AND o.labels <> '[]')))`,
            )
            .all(...this.ns, a) as Array<{ from_addr: string; to_addrs: string; cc_addrs: string }>;
        return rows.filter((r) => isOwner?.(r.from_addr) === true).flatMap((r) => [r.to_addrs, r.cc_addrs]);
    }

    listThreadsPendingBrainIndex(limit = 25): Array<{ thread_id: string; subject: string; last_message_at: string }> {
        // "Differs", not "older": last_message_at is stored in whatever form its source gave, so only equality
        // with the version the Brain holds is meaningful. A thread with no message yet is not pending: Gmail's
        // bootstrap writes a metadata row for every listed thread before fetching any, and treating that row as
        // "nothing to index" would hide the thread once its messages arrived under the same date.
        return this.db
            .prepare(
                `SELECT t.thread_id, t.subject, t.last_message_at
                 FROM inbox_threads t
                 LEFT JOIN email_brain_index s
                   ON s.tenant_id = t.tenant_id AND s.product = t.product AND s.thread_id = t.thread_id
                 WHERE t.tenant_id = ? AND t.product = ?
                   AND (s.thread_id IS NULL OR s.indexed_through <> t.last_message_at OR s.text_format < ?)
                   AND EXISTS (SELECT 1 FROM inbox_messages m
                               WHERE m.tenant_id = t.tenant_id AND m.product = t.product AND m.thread_id = t.thread_id)
                 ORDER BY t.last_message_at DESC
                 LIMIT ?`,
            )
            .all(...this.ns, EMAIL_BRAIN_TEXT_FORMAT, limit) as Array<{ thread_id: string; subject: string; last_message_at: string }>;
    }

    markThreadBrainIndexed(threadId: string, indexedThrough: string): void {
        this.db
            .prepare(
                `INSERT INTO email_brain_index (tenant_id, product, thread_id, indexed_through, indexed_at, text_format)
                 VALUES (?, ?, ?, ?, ?, ?)
                 ON CONFLICT (tenant_id, product, thread_id) DO UPDATE SET
                     indexed_through = excluded.indexed_through, indexed_at = excluded.indexed_at,
                     text_format = excluded.text_format`,
            )
            .run(...this.ns, threadId, indexedThrough, new Date().toISOString(), EMAIL_BRAIN_TEXT_FORMAT);
    }

    queueBrainForget(threadId: string, documentId: string, dueAt: string): void {
        this.db
            .prepare(
                `INSERT INTO email_brain_forget (tenant_id, product, document_id, thread_id, tries, next_at)
                 VALUES (?, ?, ?, ?, 0, ?)
                 ON CONFLICT (tenant_id, product, document_id) DO UPDATE SET
                     thread_id = excluded.thread_id, next_at = excluded.next_at`,
            )
            .run(...this.ns, documentId, threadId, dueAt);
    }

    listBrainForgetsDue(nowIso: string, limit = 25): Array<{ document_id: string; thread_id: string; tries: number }> {
        return this.db
            .prepare(
                `SELECT document_id, thread_id, tries FROM email_brain_forget
                 WHERE tenant_id = ? AND product = ? AND next_at <= ?
                 ORDER BY next_at LIMIT ?`,
            )
            .all(...this.ns, nowIso, Math.max(1, Math.floor(limit))) as Array<{ document_id: string; thread_id: string; tries: number }>;
    }

    noteBrainForgetFailed(documentId: string, nextAt: string): void {
        // An UPDATE only: a tombstone a confirmed delete cleared meanwhile stays cleared.
        this.db
            .prepare(
                `UPDATE email_brain_forget SET tries = tries + 1, next_at = ?
                 WHERE tenant_id = ? AND product = ? AND document_id = ?`,
            )
            .run(nextAt, ...this.ns, documentId);
    }

    clearBrainForget(documentId: string): void {
        // The Brain holds nothing for the thread now, so no mark may say it does: a thread stored again meanwhile (moved back to
        // the inbox) may have been indexed before the delete landed, and is indexed again rather than counted as held.
        this.db.transaction(() => {
            this.db
                .prepare(
                    `DELETE FROM email_brain_index
                     WHERE tenant_id = ? AND product = ? AND thread_id IN
                           (SELECT thread_id FROM email_brain_forget WHERE tenant_id = ? AND product = ? AND document_id = ?)`,
                )
                .run(...this.ns, ...this.ns, documentId);
            this.db
                .prepare(`DELETE FROM email_brain_forget WHERE tenant_id = ? AND product = ? AND document_id = ?`)
                .run(...this.ns, documentId);
        })();
    }

    rememberForgottenMessages(messageIds: readonly string[], keep = FORGOTTEN_MESSAGES_KEPT): void {
        if (messageIds.length === 0) return;
        const now = new Date().toISOString();
        // REPLACE, not an update: an id forgotten again is the newest, ties within one millisecond included (rowid breaks them).
        const put = this.db.prepare(
            `INSERT OR REPLACE INTO inbox_forgotten_messages (tenant_id, product, message_id, forgotten_at) VALUES (?, ?, ?, ?)`,
        );
        this.db.transaction(() => {
            for (const id of messageIds) put.run(...this.ns, id, now);
            // Bounded, the oldest out first. An id that drops out is still held by any trace it left (its triage, opinion, draft).
            this.db
                .prepare(
                    `DELETE FROM inbox_forgotten_messages WHERE tenant_id = ? AND product = ? AND rowid IN
                         (SELECT rowid FROM inbox_forgotten_messages WHERE tenant_id = ? AND product = ?
                          ORDER BY forgotten_at DESC, rowid DESC LIMIT -1 OFFSET ?)`,
                )
                .run(...this.ns, ...this.ns, Math.max(0, Math.floor(keep)));
        })();
    }

    isForgottenMessage(messageId: string): boolean {
        return (
            this.db
                .prepare(`SELECT 1 FROM inbox_forgotten_messages WHERE tenant_id = ? AND product = ? AND message_id = ?`)
                .get(...this.ns, messageId) !== undefined
        );
    }

    searchInboxMessages(query: string, limit = 20): InboxMessageRow[] {
        // Substring match (LIKE, wildcards escaped) over the sender, snippet and the TEXT body, newest first through
        // inbox_messages_ns_sent so a common word stops at the limit. Not body_html: measured 2026-11-26 on the operator's
        // mailbox (7,370 messages) it was 283 MB against 35 MB of text, the search took 2–6 s on Core's event loop (every
        // other request waited), and of 244 messages that matched "interview" only there, 237 had it only in markup (links,
        // tracking codes). Every stored message has a text body (the HTML's text when it came without one).
        const escaped = query.replace(/[\\%_]/g, (m) => `\\${m}`);
        const like = `%${escaped}%`;
        return this.db
            .prepare(
                `SELECT * FROM inbox_messages WHERE tenant_id = ? AND product = ?
                 AND (from_addr LIKE ? ESCAPE '\\' OR snippet LIKE ? ESCAPE '\\' OR body_text LIKE ? ESCAPE '\\')
                 ORDER BY sent_at DESC LIMIT ?`,
            )
            .all(...this.ns, like, like, like, limit) as InboxMessageRow[];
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

    /* ── A3: Action store ─────────────────────────────────────────────────── */

    /**
     * Insert or MERGE an Action. Merge, not overwrite: a human decision always
     * wins over re-extraction. If the row is already accepted/scheduled/completed/
     * dismissed, its status, accepted_by and completed_at are preserved while the
     * freshly-extracted facts (title, deadline, evidence, priority) are refreshed.
     * `created_at` is preserved so "since when has this been waiting" stays true.
     */
    upsertAction(row: ActionRow): ActionRow {
        const existing = this.getAction(row.id);
        const merged: ActionRow = existing
            ? {
                  ...row,
                  created_at: existing.created_at,
                  status: existing.status,
                  accepted_by: existing.accepted_by,
                  completed_at: existing.completed_at,
              }
            : row;
        this.db
            .prepare(
                `INSERT INTO actions (
                    tenant_id, product, id, title, description, action_type, source,
                    source_connector, source_reference, owner, assignee, priority, deadline,
                    created_at, updated_at, status, confidence, evidence, reasoning,
                    suggested_by, accepted_by, completed_at
                 ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                 ON CONFLICT (tenant_id, product, id) DO UPDATE SET
                    title=excluded.title, description=excluded.description,
                    action_type=excluded.action_type, source=excluded.source,
                    source_connector=excluded.source_connector,
                    source_reference=excluded.source_reference,
                    owner=excluded.owner, assignee=excluded.assignee,
                    priority=excluded.priority, deadline=excluded.deadline,
                    updated_at=excluded.updated_at, confidence=excluded.confidence,
                    evidence=excluded.evidence, reasoning=excluded.reasoning,
                    suggested_by=excluded.suggested_by`,
            )
            .run(
                ...this.ns,
                merged.id,
                merged.title,
                merged.description,
                merged.action_type,
                merged.source,
                merged.source_connector,
                merged.source_reference,
                merged.owner,
                merged.assignee,
                merged.priority,
                merged.deadline,
                merged.created_at,
                merged.updated_at,
                merged.status,
                merged.confidence,
                merged.evidence,
                merged.reasoning,
                merged.suggested_by,
                merged.accepted_by,
                merged.completed_at,
            );
        return this.getAction(merged.id) as ActionRow;
    }

    getAction(id: string): ActionRow | null {
        return (this.db
            .prepare(`SELECT * FROM actions WHERE tenant_id = ? AND product = ? AND id = ?`)
            .get(...this.ns, id) ?? null) as ActionRow | null;
    }

    /** Newest-updated first. Filtering/sorting beyond this happens in the service. */
    listActions(limit = 200): ActionRow[] {
        return this.db
            .prepare(
                `SELECT * FROM actions WHERE tenant_id = ? AND product = ?
                 ORDER BY updated_at DESC LIMIT ?`,
            )
            .all(...this.ns, Math.min(Math.max(limit, 1), 1000)) as ActionRow[];
    }

    /** Lifecycle write + audit row in ONE transaction — never one without the other. */
    setActionStatus(input: {
        id: string;
        to_status: string;
        actor: string;
        at: string;
        note?: string;
        accepted_by?: string | null;
        completed_at?: string | null;
    }): ActionRow | null {
        const tx = this.db.transaction(() => {
            const current = this.getAction(input.id);
            if (!current) return null;
            this.db
                .prepare(
                    `UPDATE actions SET status = ?, updated_at = ?, accepted_by = ?, completed_at = ?
                     WHERE tenant_id = ? AND product = ? AND id = ?`,
                )
                .run(
                    input.to_status,
                    input.at,
                    input.accepted_by === undefined ? current.accepted_by : input.accepted_by,
                    input.completed_at === undefined ? current.completed_at : input.completed_at,
                    ...this.ns,
                    input.id,
                );
            this.db
                .prepare(
                    `INSERT INTO action_events (tenant_id, product, action_id, at, from_status, to_status, actor, note)
                     VALUES (?,?,?,?,?,?,?,?)`,
                )
                .run(
                    ...this.ns,
                    input.id,
                    input.at,
                    current.status,
                    input.to_status,
                    input.actor,
                    input.note ?? "",
                );
            return this.getAction(input.id);
        });
        return tx();
    }

    listActionEvents(actionId: string, limit = 50): ActionEventRow[] {
        return this.db
            .prepare(
                `SELECT * FROM action_events WHERE tenant_id = ? AND product = ? AND action_id = ?
                 ORDER BY event_id DESC LIMIT ?`,
            )
            .all(...this.ns, actionId, Math.min(Math.max(limit, 1), 200)) as ActionEventRow[];
    }

    getEmailAiCache(messageId: string): EmailAiCacheRow | null {
        return (this.db
            .prepare(`SELECT * FROM email_ai_cache WHERE tenant_id = ? AND product = ? AND message_id = ?`)
            .get(...this.ns, messageId) ?? null) as EmailAiCacheRow | null;
    }

    getEmailReplyDraft(messageId: string): EmailReplyDraftRow | null {
        return (this.db
            .prepare(`SELECT * FROM email_reply_drafts WHERE tenant_id = ? AND product = ? AND message_id = ?`)
            .get(...this.ns, messageId) ?? null) as EmailReplyDraftRow | null;
    }

    upsertEmailReplyDraft(input: { message_id: string; thread_id: string; draft: string }): void {
        this.db
            .prepare(
                `INSERT INTO email_reply_drafts (tenant_id, product, message_id, thread_id, draft, created_at)
                 VALUES (?, ?, ?, ?, ?, ?)
                 ON CONFLICT (tenant_id, product, message_id) DO UPDATE SET
                     thread_id = excluded.thread_id, draft = excluded.draft, created_at = excluded.created_at`,
            )
            .run(...this.ns, input.message_id, input.thread_id, input.draft, new Date().toISOString());
    }

    deleteEmailReplyDraft(messageId: string): number {
        return this.db
            .prepare(`DELETE FROM email_reply_drafts WHERE tenant_id = ? AND product = ? AND message_id = ?`)
            .run(...this.ns, messageId).changes;
    }

    /** Latest message_id per thread — one round-trip for inbox list triage enrichment. */
    // Each thread's newest message, looked up through (tenant, product, thread_id, sent_at). CROSS JOIN keeps `latest` the
    // outer loop: as an INNER JOIN SQLite read every message of the namespace (bodies included) and matched them against
    // `latest` — 110 ms per 100 threads on 7,376 messages, ~70 calls in each warm-up after a sync: 15 s of Core's loop
    // every 3 minutes (2026-11-26). Now 2 ms per 100.
    mapLatestMessageIdsForThreads(threadIds: string[]): Map<string, string> {
        if (threadIds.length === 0) return new Map();
        const placeholders = threadIds.map(() => "?").join(",");
        const rows = this.db
            .prepare(
                `SELECT latest.thread_id, im.message_id
                 FROM (
                     SELECT thread_id, MAX(sent_at) AS max_sent
                     FROM inbox_messages
                     WHERE tenant_id = ? AND product = ? AND thread_id IN (${placeholders})
                     GROUP BY thread_id
                 ) latest
                 CROSS JOIN inbox_messages im
                     ON im.tenant_id = ? AND im.product = ? AND im.thread_id = latest.thread_id AND im.sent_at = latest.max_sent`,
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

    setEmailOpinion(messageId: string, needsReply: boolean, why: string): void {
        this.db
            .prepare(
                `INSERT INTO email_opinions (tenant_id, product, message_id, needs_reply, why, updated_at)
                 VALUES (?, ?, ?, ?, ?, ?)
                 ON CONFLICT (tenant_id, product, message_id) DO UPDATE SET
                     needs_reply = excluded.needs_reply, why = excluded.why, updated_at = excluded.updated_at`,
            )
            .run(...this.ns, messageId, needsReply ? 1 : 0, why.slice(0, 200), new Date().toISOString());
    }

    getEmailOpinions(messageIds: string[]): Map<string, { needs_reply: boolean; why: string }> {
        if (messageIds.length === 0) return new Map();
        const placeholders = messageIds.map(() => "?").join(",");
        const rows = this.db
            .prepare(
                `SELECT message_id, needs_reply, why FROM email_opinions
                 WHERE tenant_id = ? AND product = ? AND message_id IN (${placeholders})`,
            )
            .all(...this.ns, ...messageIds) as Array<{ message_id: string; needs_reply: number; why: string }>;
        return new Map(rows.map((r) => [r.message_id, { needs_reply: r.needs_reply === 1, why: r.why }]));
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

    // ── Education domain (E3) ────────────────────────────────────────────────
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

/** The concrete DB façade. */
class ShinraiDatabase implements ShinraiDB {
    private readonly db: Database.Database;
    private readonly plane: "core" | "factory";

    constructor(path: string, plane: "core" | "factory" = "core") {
        this.plane = plane;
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
        // WR-1 additive tables (harmless when flag off; routes stay unmounted).
        ensureWorkspaceSchema(this.db);
        // E3 Education tables: Core is the SKU home. Also created on the factory
        // plane so a shared Handle never hits "no such table" if a test opens
        // the wrong plane — empty, unused, ns-gated the same way.
        ensureEducationSchema(this.db);
        if (plane === "factory") {
            ensureFactoryCaseSchema(this.db);
        }
        // Apply the one-time public-password revocation and provision exactly
        // one durable operator principal in one startup transaction. Identity is
        // global and lives only in the Core plane; the Factory plane carries
        // product data and never owns a password principal.
        if (plane === "core") {
            this.provisionOperatorBootstrap();
        }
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
     * Product columns predate the current product boundary and can contain stale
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
        // cast stale database values back into the Product union.
        return this.coreProductRows(this.db
            .prepare(`SELECT tenant_id, product FROM google_accounts ORDER BY tenant_id, product`)
            .all() as Array<{ tenant_id: string; product: unknown }>);
    }

    /**
     * Every namespace that exists for one product, from the membership table
     * (E5.1). The Google/IMAP enumerations above only see namespaces with a
     * connected mailbox; Education has none, so the overnight routines need the
     * authoritative list of who actually has an Education workspace.
     *
     * BE-internal enumeration: ns KEYS only, never row data. The caller opens a
     * proper ns handle per pair, so the SQL wall applies as everywhere else.
     */
    listProductNamespaces(product: Product): { tenant_id: string; product: Product }[] {
        return this.coreProductRows(this.db
            .prepare(
                `SELECT DISTINCT tenant_id, product FROM user_tenants
                  WHERE product = ? ORDER BY tenant_id`,
            )
            .all(product) as Array<{ tenant_id: string; product: unknown }>);
    }

    listImapAccountNamespaces(): { tenant_id: string; product: Product }[] {
        // BE-internal sync enumeration: ns KEYS only, never row data — the
        // poller opens a proper ns handle per pair for everything else.
        return this.coreProductRows(this.db
            .prepare(`SELECT tenant_id, product FROM imap_accounts ORDER BY tenant_id, product`)
            .all() as Array<{ tenant_id: string; product: unknown }>);
    }

    listFilesWithStatus(statuses: readonly string[]): FileRow[] {
        // BE-internal startup recovery (lib/interruptedJobs.ts): the rows a parse or transcription job
        // marks until it finishes. Filtered in SQL — meta can carry 100k chars of extracted text, so
        // the table is never pulled into memory to look. CASE, not AND: SQLite does not promise to
        // evaluate json_valid before json_extract, and json_extract throws on malformed JSON.
        if (statuses.length === 0) return [];
        const marks = statuses.map(() => "?").join(", ");
        const rows = this.coreProductRows(this.db
            .prepare(
                `SELECT file_id, tenant_id, product, name, kind, folder, size_bytes, created_at, meta
                 FROM files
                 WHERE CASE WHEN json_valid(meta) THEN json_extract(meta, '$.status') END IN (${marks})
                 ORDER BY created_at`,
            )
            .all(...statuses) as Array<Omit<FileRow, "product"> & { product: unknown }>);
        // A plane answers only for its own products, as open() does.
        return rows.filter((row) => (row.product === "factory") === (this.plane === "factory"));
    }

    listTranscriptRows(): FileRow[] {
        // BE-internal transcript Brain catch-up (lib/transcriptBrainIndex.ts): rows that hold a transcript and whose
        // Brain copy is missing or pending. A missing field is a transcript from before the field existed.
        const rows = this.coreProductRows(this.db
            .prepare(
                `SELECT file_id, tenant_id, product, name, kind, folder, size_bytes, created_at, meta
                 FROM files
                 WHERE kind IN ('transcript', 'recording')
                   AND COALESCE(CASE WHEN json_valid(meta) THEN json_extract(meta, '$.brain') END, '') IN ('', 'pending')
                 ORDER BY created_at`,
            )
            .all() as Array<Omit<FileRow, "product"> & { product: unknown }>);
        return rows.filter((row) => (row.product === "factory") === (this.plane === "factory"));
    }

    listTranscriptRowsWithoutFollowUp(since: string): FileRow[] {
        // BE-internal (lib/transcriptBrainIndex.ts catch-up -> lib/meetingFollowUp.ts): meeting transcripts made since
        // `since` that were never looked at for a next meeting (no `follow_up`), whatever their Brain copy says.
        const rows = this.coreProductRows(this.db
            .prepare(
                `SELECT file_id, tenant_id, product, name, kind, folder, size_bytes, created_at, meta
                 FROM files
                 WHERE kind = 'transcript'
                   AND created_at >= ?
                   AND (CASE WHEN json_valid(meta) THEN json_type(meta, '$.follow_up') END) IS NULL
                   AND COALESCE(CASE WHEN json_valid(meta) THEN json_extract(meta, '$.superseded') END, 0) <> 1
                 ORDER BY created_at`,
            )
            .all(since) as Array<Omit<FileRow, "product"> & { product: unknown }>);
        return rows.filter((row) => (row.product === "factory") === (this.plane === "factory"));
    }

    listTranscriptRowsWithoutDocument(docVersion: number): FileRow[] {
        // BE-internal (lib/transcriptBrainIndex.ts catch-up): a meeting transcript that has no Markdown document in Files
        // yet (lib/transcriptDocument.ts), or one written under an older `doc_version` than `docVersion`, whatever its Brain
        // copy says (a document from before versions counts as 1); one set aside for a fuller transcript is left alone.
        const rows = this.coreProductRows(this.db
            .prepare(
                `SELECT file_id, tenant_id, product, name, kind, folder, size_bytes, created_at, meta
                 FROM files
                 WHERE kind = 'transcript'
                   AND (COALESCE(CASE WHEN json_valid(meta) THEN json_extract(meta, '$.blob_ext') END, '') <> '.md'
                        OR COALESCE(CASE WHEN json_valid(meta) THEN json_extract(meta, '$.doc_version') END, 1) < ?)
                   AND COALESCE(CASE WHEN json_valid(meta) THEN json_extract(meta, '$.superseded') END, 0) <> 1
                 ORDER BY created_at`,
            )
            .all(docVersion) as Array<Omit<FileRow, "product"> & { product: unknown }>);
        return rows.filter((row) => (row.product === "factory") === (this.plane === "factory"));
    }

    listRetryableFailedFiles(): FileRow[] {
        // BE-internal retry sweep (lib/interruptedJobs.ts): documents that failed on an unavailable service, and documents
        // that were read while OCR was down (`done` and searchable, but `ocr_pending`: their image pages are read again).
        const rows = this.coreProductRows(this.db
            .prepare(
                `SELECT file_id, tenant_id, product, name, kind, folder, size_bytes, created_at, meta
                 FROM files
                 WHERE (CASE WHEN json_valid(meta) THEN json_extract(meta, '$.status') END = 'failed'
                        AND CASE WHEN json_valid(meta) THEN json_extract(meta, '$.retryable') END = 1)
                    OR (CASE WHEN json_valid(meta) THEN json_extract(meta, '$.status') END = 'done'
                        AND CASE WHEN json_valid(meta) THEN json_extract(meta, '$.ocr_pending') END = 1)
                 ORDER BY created_at`,
            )
            .all() as Array<Omit<FileRow, "product"> & { product: unknown }>);
        return rows.filter((row) => (row.product === "factory") === (this.plane === "factory"));
    }

    open(tenantId: string, product: Product): ShinraiHandle {
        // Defensive default-DENY: even though currentProduct() already validated
        // upstream, the store refuses to mint a handle for a non-product or empty
        // tenant — separation must be airtight even if a caller forgets the gate.
        if (typeof tenantId !== "string" || tenantId.length === 0) {
            throw new Error("ShinraiDB.open: tenantId must be a non-empty string (fail-closed)");
        }
        if (this.plane === "core" && product === "factory") {
            throw new Error("ShinraiDB: factory namespaces must use getFactoryDb() (fail-closed)");
        }
        if (this.plane === "factory" && product !== "factory") {
            throw new Error(`ShinraiDB factory plane refuses product ${JSON.stringify(product)} (fail-closed)`);
        }
        if (product !== "corporate" && product !== "education" && product !== "factory") {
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
            } else if (migrationApplied && existing !== null && existing.password_disabled !== 0) {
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
                    .run(userId, email, passwordHash, operatorDisplayName(), now);
            } else if (!passwordUnchanged) {
                this.db
                    .prepare(
                        `UPDATE users
                         SET password_hash = ?, password_disabled = 0, auth_version = auth_version + 1
                         WHERE user_id = ?`,
                    )
                    .run(passwordHash, userId);
            }

            // The name the Home greeting uses. Set SHINRAI_OPERATOR_DISPLAY_NAME; it never changes the password or the token version.
            if (process.env.SHINRAI_OPERATOR_DISPLAY_NAME?.trim()) {
                this.db
                    .prepare(`UPDATE users SET display_name = ? WHERE user_id = ? AND display_name <> ?`)
                    .run(operatorDisplayName(), userId, operatorDisplayName());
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

            // One membership per shipped SKU. Factory is a Core product on this
            // branch (its own data plane, but its identity lives here), so the
            // operator must hold a factory membership or /auth/switch-product —
            // which is membership-bound and no longer auto-provisions — would
            // lock the Factory cockpit out.
            for (const [tenantId, product] of [
                ["tenant-corp-0001", "corporate"],
                ["tenant-edu-0001", "education"],
                ["tenant-factory-0001", "factory"],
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
        // Ordered, because login resolves a product to a tenant by taking the first
        // match. Without an ORDER BY that is SQLite's row order, so a leftover
        // membership under a different tenant could decide which workspace a
        // principal lands in — silently, and differently after a vacuum. Sorting
        // makes the answer a property of the data. (Found the hard way on the
        // Factory split-tenant bug: a derived `tenant-fac-u-…` sorted ahead of
        // `tenant-factory-0001`, so password login and the dev lane landed in
        // different workspaces.)
        return this.coreProductRows(this.db
            .prepare(`SELECT * FROM user_tenants WHERE user_id = ? ORDER BY product, tenant_id`)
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
let factorySingleton: ShinraiDatabase | null = null;

/** Core DB plane — corporate + education namespaces only. */
export function getDb(): ShinraiDB {
    if (singleton === null) {
        singleton = new ShinraiDatabase(dbPath(), "core");
    }
    return singleton;
}

/** Factory DB plane — factory namespaces only (separate SQLite file). */
export function getFactoryDb(): ShinraiDB {
    if (factorySingleton === null) {
        factorySingleton = new ShinraiDatabase(factoryDbPath(), "factory");
    }
    return factorySingleton;
}

/** Open a fresh DB at an explicit path (tests/seeds — hermetic, not the singleton). */
export function openDbAt(path: string, plane: "core" | "factory" = "core"): ShinraiDB {
    return new ShinraiDatabase(path, plane);
}
