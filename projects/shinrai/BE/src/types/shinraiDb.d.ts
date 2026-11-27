/**
 * shinraiDb.d.ts — the ambient type surface of the ns-gated data plane.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Row types + the `ShinraiHandle` contract. A handle is opened for exactly one
 * (tenant_id, product) pair; EVERY method on it is hard-scoped to that namespace
 * — the caller cannot address another (tenant, product). The handle never
 * accepts a tenant or product argument: those are baked in at `open()` time.
 */
import type { Product } from "../lib/product.ts";
import type {
    EduCriterionInput,
    EduExamInsert,
    EduExamQuestionRow,
    EduExamRow,
    EduGradeInsert,
    EduGradeItemRow,
    EduGradeRow,
    EduRubricAdjustmentInsert,
    EduRubricAdjustmentRow,
    EduRubricCriterionRow,
    EduRubricRow,
    EduStudentInsert,
    EduStudentRow,
    RosterImportResult,
} from "../lib/educationDomain.ts";

/** A persisted chat row, always carrying its ns columns. */
export interface ChatRow {
    chat_id: string;
    tenant_id: string;
    product: Product;
    title: string;
    /** ISO-8601; last activity, drives recency ordering. */
    updated_at: string;
    /** Short preview of the last turn for the sidebar; may be empty. */
    last_turn_preview: string;
}

/** Observed presence in a meeting (§21). Absence of `user_id` means we could not
 *  attribute the session — it stays unknown rather than guessed. */
export interface MeetingParticipantRow {
    tenant_id: string;
    product: Product;
    meeting_id: string;
    participant_id: string;
    user_id: string | null;
    display_name: string;
    joined_at: string;
    left_at: string | null;
}
export interface MeetingParticipantInsert {
    meeting_id: string;
    participant_id: string;
    user_id?: string | null;
    display_name?: string;
    joined_at?: string;
    left_at?: string | null;
}

/** An observable meeting event (§22) — never a fabricated one. */
export type MeetingEventKind =
    | "meeting_started"
    | "meeting_ended"
    | "participant_joined"
    | "participant_left"
    | "file_shared"
    | "link_shared";
export interface MeetingEventRow {
    tenant_id: string;
    product: Product;
    meeting_id: string;
    event_id: string;
    kind: MeetingEventKind;
    at: string;
    participant_id: string | null;
    payload: string;
}
export interface MeetingEventInsert {
    meeting_id: string;
    event_id: string;
    kind: MeetingEventKind;
    at?: string;
    participant_id?: string | null;
    payload?: string;
}

/** The meeting↔file RELATIONSHIP only — the file lives in `files` (§33/§34). */
export interface MeetingSharedFileRow {
    tenant_id: string;
    product: Product;
    meeting_id: string;
    file_id: string;
    participant_id: string | null;
    shared_at: string;
    at_time: number | null;
}
export interface MeetingSharedFileInsert {
    meeting_id: string;
    file_id: string;
    participant_id?: string | null;
    shared_at?: string;
    at_time?: number | null;
}

/** One FINAL transcript segment — the canonical meeting record (spec §23).
 *  Partial captions are never persisted, so every row here is stable text. */
export interface TranscriptSegmentRow {
    tenant_id: string;
    product: Product;
    meeting_id: string;
    /** Stable id shared with the caption wire frames, so UI and store agree. */
    segment_id: string;
    /** Diarization label ("S1"); null when genuinely unknown — never invented. */
    speaker_id: string | null;
    /** Resolved SHINRAI participant; null unless the mapping is reliable. */
    participant_id: string | null;
    text: string;
    /** Seconds from meeting start. */
    start_time: number;
    end_time: number;
    confidence: number | null;
    status: "final";
    /** Which ASR engine produced it — observability only. */
    engine: string;
    created_at: string;
}

/** Fields a caller may set when appending a transcript segment (ns columns are
 *  fixed by the handle and are NOT accepted). */
export interface TranscriptSegmentInsert {
    meeting_id: string;
    segment_id: string;
    text: string;
    start_time: number;
    end_time: number;
    speaker_id?: string | null;
    participant_id?: string | null;
    confidence?: number | null;
    engine?: string;
    created_at?: string;
}

/** A persisted file row, always carrying its ns columns. */
export interface FileRow {
    file_id: string;
    tenant_id: string;
    product: Product;
    name: string;
    /** Coarse kind: "doc" | "image" | "audio" | "pdf" | … (opaque to the store). */
    kind: string;
    /** Folder path; "/" for root. */
    folder: string;
    size_bytes: number;
    /** Optional JSON payload (grade/exam/minutes records); '' when unused. */
    meta: string;
    /** ISO-8601 creation time. */
    created_at: string;
}

/** Fields a caller may set when upserting a chat (ns columns are NOT accepted —
 *  they are fixed by the handle). */
/** A persisted transcript row (the chat's message history, ns-gated). */
export interface TurnRow {
    tenant_id: string;
    product: Product;
    chat_id: string;
    /** 1-based monotone sequence within (ns, chat). */
    seq: number;
    role: "user" | "assistant";
    content: string;
    /** Persona key for assistant turns; '' otherwise. */
    persona: string;
    created_at: string;
    /** The model's reasoning — stored labelled, NEVER rendered raw in the UI. */
    thinking: string;
    /** JSON AnswerCitation[] — the turn's resolved sources, '' when ungrounded.
     *  Persisted so a [n] chip stays clickable after the chat is reloaded. */
    citations: string;
    /** JSON CitationVerification[] — the verdicts as computed AT TURN TIME.
     *  Stored rather than recomputed: without the chunk numbers a rerun could
     *  silently upgrade a `partial` to `supported`, which would overstate trust. */
    verifications: string;
    /** JSON `{usage?, context?}` — what the runtime measured for this answer (tokens, context
     *  use), '' when it reported nothing. Stored so the context meter and the answer's token
     *  line survive a reload; read back through `storedRunStats`, never trusted raw. */
    run_stats: string;
    /** JSON trajectory (shared/trajectory.ts) — what the run did, step by step, '' when there is
     *  none. Read back through `storedTrajectory`, never trusted raw. */
    trajectory: string;
}

/** Episodic memory: one rolling budgeted summary per chat (P8·8 memory v1). */
export interface ChatSummaryRow {
    tenant_id: string;
    product: Product;
    chat_id: string;
    version: number;
    /** ≤1200 chars — holistic regeneration keeps it O(1) forever. */
    summary: string;
    /** JSON array, ≤12 short strings. */
    key_facts: string;
    last_summarized_seq: number;
    updated_at: string;
}

export interface ChatSummaryUpsert {
    summary: string;
    key_facts: string[];
    last_summarized_seq: number;
}

/** Global user identity (above ns). Password auth principal for GA login. */
export interface UserRow {
    user_id: string;
    email: string;
    password_hash: string;
    display_name: string;
    created_at: string;
    auth_version: number;
    password_disabled: number;
}

/** Mapping: one user may have membership in one or more (tenant, product) workspaces. */
export interface UserTenantRow {
    user_id: string;
    tenant_id: string;
    product: Product;
    role: string;
    created_at: string;
}

export interface TurnInsert {
    role: "user" | "assistant";
    content: string;
    persona?: string;
    created_at?: string;
    thinking?: string;
    /** JSON AnswerCitation[] (see TurnRow.citations). */
    citations?: string;
    /** JSON CitationVerification[] (see TurnRow.verifications). */
    verifications?: string;
    /** JSON run stats (see TurnRow.run_stats); build it with `runStatsJson`. */
    run_stats?: string;
    /** JSON trajectory (see TurnRow.trajectory); build it with `trajectoryJson`. */
    trajectory?: string;
}

export interface ChatUpsert {
    chat_id: string;
    title: string;
    updated_at?: string;
    last_turn_preview?: string;
}

/** Fields a caller may set when inserting a file (ns columns are NOT accepted). */
export interface FileInsert {
    file_id: string;
    name: string;
    kind: string;
    folder?: string;
    size_bytes: number;
    created_at?: string;
    meta?: string;
}

/** Lifecycle of an approval draft. `approving` is the transient CAS-claimed
 *  state between claimDraft and resolveDraft (a crash there leaves the draft
 *  un-landable — fail-closed; an operator can inspect and reject). */
export type ApprovalDraftStatus = "pending" | "approving" | "approved" | "rejected";

/** A persisted approval draft (THE MOAT's pending unit). The token is stored
 *  BYTE-INTACT — its HMAC signature is the only authorization. */
export interface ApprovalDraftRow {
    draft_id: string;
    tenant_id: string;
    product: Product;
    action_kind: string;
    token: string;
    status: ApprovalDraftStatus;
    title: string;
    summary: string;
    /** ISO-8601; mirrors the token payload (display only — verify re-checks). */
    expires_at: string;
    created_at: string;
    /** ISO-8601 seal/reject time; '' while pending. §5.3 HITL benchmark —
     *  seconds-from-draft-to-seal is teacher review time. */
    resolved_at: string;
    /** Advisory JSON (consistency verdicts etc., P9·3) — display only. */
    meta: string;
}

/** Fields a caller may set when persisting a draft (ns columns are NOT
 *  accepted; status always starts 'pending'). */
export interface ApprovalDraftInsert {
    draft_id: string;
    action_kind: string;
    token: string;
    title: string;
    summary: string;
    expires_at: string;
    created_at?: string;
}

/** A connected Google account row (refresh token encrypted at rest). */
export interface GoogleAccountRow {
    tenant_id: string;
    product: Product;
    email: string;
    encrypted_refresh: string;
    scopes: string;
    connected_at: string;
}

/** Upsert a Google account (ns columns fixed by the handle). */
export interface GoogleAccountUpsert {
    email: string;
    encrypted_refresh: string;
    scopes: string;
    connected_at?: string;
}

/**
 * GitHub account (A2 connector framework) — ns-gated, same guarantees as
 * google_accounts: `encrypted_token` is AES-256-GCM at rest and is decrypted
 * ONLY inside the GitHub connector. `login`/`scopes` are display labels.
 */
export interface GithubAccountRow {
    tenant_id: string;
    product: Product;
    login: string;
    encrypted_token: string;
    scopes: string;
    connected_at: string;
}

export interface GithubAccountUpsert {
    login: string;
    encrypted_token: string;
    scopes?: string;
    connected_at?: string;
}

/**
 * IMAP/SMTP account vault — the on-prem alternative to Google OAuth.
 * One connected mailbox per ns (a JP enterprise running its own mail server).
 * The SMTP password is stored AES-256-GCM encrypted (encrypted_password),
 * exactly like google_accounts.encrypted_refresh. Sends still route through the
 * HMAC approve-then-send moat (the SMTP executor), never directly.
 */
export interface ImapAccountRow {
    tenant_id: string;
    product: Product;
    address: string; // the mailbox email address (also the SMTP From)
    imap_host: string;
    imap_port: number;
    imap_secure: number; // 1 = implicit TLS (993), 0 = STARTTLS/plain
    smtp_host: string;
    smtp_port: number;
    smtp_secure: number; // 1 = implicit TLS (465), 0 = STARTTLS (587)
    username: string; // login user (often == address)
    encrypted_password: string; // AES-256-GCM, key = SHINRAI_MOAT_SECRET
    sync_state: string; // provider cursor JSON (last-seen UID per folder)
    connected_at: string;
}

/** Upsert an IMAP account (ns columns fixed by the handle). */
export interface ImapAccountUpsert {
    address: string;
    imap_host: string;
    imap_port: number;
    imap_secure: number;
    smtp_host: string;
    smtp_port: number;
    smtp_secure: number;
    username: string;
    encrypted_password: string;
    sync_state?: string;
    connected_at?: string;
}

// ── P9·4 task 1: email/calendar read plane (sync target + triage cache) ─────
export interface EmailAccountRow {
    tenant_id: string;
    product: Product;
    account_id: string;
    address: string;
    provider: string; // 'google' | 'imap' (caldav later)
    sync_state: string; // provider cursor JSON (Gmail historyId etc.)
    created_at: string;
}
export interface EmailAccountUpsert {
    account_id: string;
    address: string;
    provider: string;
    sync_state?: string;
}

export interface InboxThreadRow {
    tenant_id: string;
    product: Product;
    thread_id: string;
    account_id: string;
    subject: string;
    snippet: string;
    participants: string; // JSON array of addresses
    labels: string; // JSON array
    unread: number;
    message_count: number;
    last_message_at: string;
}
export interface InboxThreadUpsert {
    thread_id: string;
    account_id: string;
    subject: string;
    snippet?: string;
    participants?: string;
    labels?: string;
    unread?: number;
    message_count?: number;
    last_message_at: string;
}

export interface InboxMessageRow {
    tenant_id: string;
    product: Product;
    message_id: string;
    thread_id: string;
    from_addr: string;
    to_addrs: string; // JSON array
    cc_addrs: string; // JSON array
    sent_at: string;
    snippet: string;
    body_text: string;
    body_html: string;
    labels: string; // JSON array
    /**
     * The message's attachments as a JSON array, or '' when it has never been fetched IN FULL. '[]' means "fetched, none":
     * the difference lets the reader skip a live Gmail call for a message already known to have no attachments.
     */
    attachments: string;
    /**
     * What the message's headers say about the sender (lib/google/mailSignals.ts) as a JSON object, or '' when the message was
     * stored before they were kept. '' also means its `cc_addrs` is not known yet.
     */
    headers: string;
}
export interface InboxMessageUpsert {
    message_id: string;
    thread_id: string;
    from_addr: string;
    to_addrs?: string;
    cc_addrs?: string;
    sent_at: string;
    snippet?: string;
    body_text?: string;
    body_html?: string;
    labels?: string;
    /** JSON array of attachments; omit when this write did not fetch the full message (an existing known value is kept). */
    attachments?: string;
    /** The signal headers as JSON; omit when this write did not read them (an existing known value is kept). */
    headers?: string;
}

/**
 * A3 — the persisted Action. JSON-bearing columns (`source_reference`,
 * `evidence`) are TEXT so an Action reads whole without a join: every surface
 * consumes the complete object, evidence included.
 */
export interface ActionRow {
    tenant_id: string;
    product: Product;
    id: string;
    title: string;
    description: string;
    action_type: string;
    source: string;
    source_connector: string;
    source_reference: string; // JSON SourceReference
    owner: string;
    assignee: string;
    priority: string;
    deadline: string | null;
    created_at: string;
    updated_at: string;
    status: string;
    confidence: number;
    evidence: string; // JSON ActionEvidence[]
    reasoning: string;
    suggested_by: string;
    accepted_by: string | null;
    completed_at: string | null;
}

/** Append-only lifecycle audit row. */
export interface ActionEventRow {
    tenant_id: string;
    product: Product;
    event_id: number;
    action_id: string;
    at: string;
    from_status: string;
    to_status: string;
    actor: string;
    note: string;
}

export interface CalendarCalRow {
    tenant_id: string;
    product: Product;
    cal_id: string;
    title: string;
    source: string; // 'local' | 'google' | 'caldav'
    sync_token: string;
    created_at: string;
}
export interface CalendarCalUpsert {
    cal_id: string;
    title: string;
    source: string;
    sync_token?: string;
}

export interface CalendarEventRow {
    tenant_id: string;
    product: Product;
    event_id: string;
    cal_id: string;
    uid: string;
    title: string;
    starts_at: string;
    ends_at: string;
    rrule: string;
    location: string;
    origin: string; // 'local' | 'google' | 'caldav'
    meta: string;
}
export interface CalendarEventUpsert {
    event_id: string;
    cal_id: string;
    uid?: string;
    title: string;
    starts_at: string;
    ends_at: string;
    rrule?: string;
    location?: string;
    origin?: string;
    meta?: string;
}

export interface EmailAiCacheRow {
    tenant_id: string;
    product: Product;
    message_id: string;
    summary: string;
    urgency: string; // 'urgent' | 'normal' | 'low' | ''
    is_spam: number;
    suggested_reply: string;
    model_meta: string;
    updated_at: string;
}
export interface EmailAiCacheUpsert {
    message_id: string;
    summary?: string;
    urgency?: string;
    is_spam?: number;
    suggested_reply?: string;
    model_meta?: string;
}

/** An AI reply draft for one message (lib/google/replyDraft.ts). `draft` is the ReplyDraft JSON. */
export interface EmailReplyDraftRow {
    tenant_id: string;
    product: Product;
    message_id: string;
    thread_id: string;
    draft: string;
    created_at: string;
}

/**
 * ShinraiHandle — every method is implicitly scoped by the (tenant_id, product)
 * baked in at `open()`. There is no method that crosses the namespace; a getX
 * for an id outside this ns returns null (404-as-separation — never confirms
 * existence across the wall). Delete/rename for a foreign id affect 0 rows.
 */
export interface ShinraiHandle {
    /** The namespace this handle is locked to (read-only, for assertions/logs). */
    readonly tenantId: string;
    readonly product: Product;

    // ── chats ────────────────────────────────────────────────────────────────
    /** Insert-or-update a chat IN THIS NS. Returns the resulting row. */
    upsertChat(input: ChatUpsert): ChatRow;
    /** All chats in this ns, newest-updated first. */
    listChats(): ChatRow[];
    /** Substring search over chat title, preview, and turn content in this ns. */
    searchChats(
        query: string,
        limit?: number,
    ): { chat_id: string; title: string; snippet: string; updated_at: string }[];
    appendTurn(chatId: string, input: TurnInsert): TurnRow;
    listTurns(chatId: string): TurnRow[];
    getChatSummary(chatId: string): ChatSummaryRow | null;
    upsertChatSummary(chatId: string, input: ChatSummaryUpsert): ChatSummaryRow;
    /** The chat by id IN THIS NS, or null (a foreign id is indistinguishable
     *  from a missing id). */
    getChat(chatId: string): ChatRow | null;
    /** Rename a chat in this ns; returns the updated row or null if not in ns. */
    renameChat(chatId: string, title: string): ChatRow | null;
    /** Delete a chat in this ns; returns the number of rows removed (0 if the id
     *  is not in this ns). */
    deleteChat(chatId: string): number;

    // ── files ────────────────────────────────────────────────────────────────
    /** Insert a file IN THIS NS. Returns the inserted row. */
    upsertMeetingParticipant(input: MeetingParticipantInsert): MeetingParticipantRow;
    listMeetingParticipants(meetingId: string): MeetingParticipantRow[];
    recordMeetingEvent(input: MeetingEventInsert): MeetingEventRow;
    listMeetingEvents(meetingId: string): MeetingEventRow[];
    linkMeetingFile(input: MeetingSharedFileInsert): MeetingSharedFileRow;
    listMeetingSharedFiles(meetingId: string): MeetingSharedFileRow[];
    listMeetingsForFile(fileId: string): MeetingSharedFileRow[];

    insertTranscriptSegment(input: TranscriptSegmentInsert): TranscriptSegmentRow;
    getTranscriptSegment(meetingId: string, segmentId: string): TranscriptSegmentRow | null;
    listTranscriptSegments(meetingId: string, limit?: number): TranscriptSegmentRow[];
    /** Remove a meeting's live-caption record (the person deleted its transcript). Returns how many lines went. */
    deleteTranscriptSegments(meetingId: string): number;
    listTranscribedMeetings(limit?: number): Array<{ meeting_id: string; segments: number; last_at: string }>;

    insertFile(input: FileInsert): FileRow;
    /** All files in this ns, newest-created first. */
    listFiles(): FileRow[];
    /** Substring search over file names in this ns. */
    searchFiles(query: string, limit?: number): FileRow[];
    /** The file by id IN THIS NS, or null. */
    getFile(fileId: string): FileRow | null;
    /** Delete a file in this ns; returns rows removed (0 if not in ns). */
    deleteFile(fileId: string): number;

    // ── approvals (THE MOAT's draft store) ───────────────────────────────────
    /** Persist a draft IN THIS NS, token byte-intact, status 'pending'. */
    insertDraft(input: ApprovalDraftInsert): ApprovalDraftRow;
    /** The atomic one-shot CAS pending→approving. True exactly once per draft;
     *  a replay, foreign-ns id, or non-pending draft returns false. */
    claimDraft(draftId: string): boolean;
    /** The inverse CAS approving→pending (ONLY for the executor-unavailable
     *  landing path, where provably nothing fired). */
    releaseClaim(draftId: string): boolean;
    /** The draft by id IN THIS NS, or null (404-as-separation). */
    getDraft(draftId: string): ApprovalDraftRow | null;
    /** Drafts in this ns, newest first; optionally filtered by status. */
    listDrafts(status?: ApprovalDraftStatus): ApprovalDraftRow[];
    /** Terminal transition (approved|rejected); null if not in this ns. */
    setApprovalMeta(draftId: string, meta: string): number;
    resolveDraft(draftId: string, status: "approved" | "rejected"): ApprovalDraftRow | null;

    // ── google_accounts ──────────────────────────────────────────────────────
    /** Connected Google account in this ns, or null. */
    getGithubAccount(): GithubAccountRow | null;

    upsertGithubAccount(input: GithubAccountUpsert): GithubAccountRow;

    deleteGithubAccount(): number;

    getGoogleAccount(): GoogleAccountRow | null;
    /** Insert-or-update Google OAuth credentials in this ns. */
    upsertGoogleAccount(input: GoogleAccountUpsert): GoogleAccountRow;
    /** Remove Google connection; rows removed (0 if none). */
    deleteGoogleAccount(): number;

    // ── imap_accounts (on-prem IMAP/SMTP vault, ns-gated) ────────────────────
    /** Connected IMAP account in this ns, or null. */
    getImapAccount(): ImapAccountRow | null;
    /** Insert-or-update IMAP/SMTP credentials in this ns. */
    upsertImapAccount(input: ImapAccountUpsert): ImapAccountRow;
    /** Persist the sync cursor JSON for the IMAP account in this ns. */
    setImapSyncState(syncState: string): void;
    /** Remove the IMAP connection; rows removed (0 if none). */
    deleteImapAccount(): number;

    // ── P9·4 email/calendar read plane (all IN THIS NS) ─────────────────────
    upsertEmailAccount(input: EmailAccountUpsert): EmailAccountRow;
    listEmailAccounts(): EmailAccountRow[];
    getEmailAccount(accountId: string): EmailAccountRow | null;

    upsertInboxThread(input: InboxThreadUpsert): InboxThreadRow;
    /** Threads in this ns, newest activity first. */
    listInboxThreads(limit?: number, offset?: number): InboxThreadRow[];
    /** How many threads this ns holds (the "of N" of the inbox pager). */
    countInboxThreads(): number;
    /** Threads whose persisted labels JSON array contains `label` (e.g. SENT). */
    listInboxThreadsByLabel(label: string, limit?: number): InboxThreadRow[];
    getInboxThread(threadId: string): InboxThreadRow | null;
    setInboxThreadUnread(threadId: string, unread: number): void;
    deleteInboxThread(threadId: string): void;

    /** One stored message by its id, or null (IMAP keys mail by Message-ID: a reply names its parent that way). */
    getInboxMessage(messageId: string): InboxMessageRow | null;
    upsertInboxMessage(input: InboxMessageUpsert): InboxMessageRow;
    /** Messages of one thread in this ns, oldest first. */
    listThreadMessages(threadId: string): InboxMessageRow[];
    /**
     * The same messages WITHOUT the HTML body and with the text capped at 80,000 characters: what classification reads. On a real
     * mailbox the HTML was 200 MB against 24 MB of text, and reading it was most of the cost of classifying the inbox.
     */
    listThreadMessagesLite(threadId: string): InboxMessageRow[];
    /** Write a message's Cc and signal headers (the header backfill). Returns the rows changed (0 = no such message). */
    setInboxMessageSignals(messageId: string, ccAddrs: string, headers: string): number;
    /** Threads with a message whose headers were never read, newest first (the header backfill's queue). */
    listThreadsMissingSignals(limit: number): string[];
    /**
     * Gmail threads (the account the Gmail sync writes) holding stored messages whose labels say they may have left the inbox — the
     * thread or one of its messages in Spam or Trash, or the thread without INBOX — after `afterThreadId`, in thread-id order: the
     * one-time pass over mail stored before such threads were kept out (google/sync.ts sweepLeftMailOnce).
     */
    listThreadsMaybeOutsideInbox(afterThreadId: string, limit: number): string[];
    /**
     * The `to_addrs` / `cc_addrs` JSON of every message the owner SENT from `address` — who this mailbox's owner writes to. Only
     * rows whose From line `isOwner` accepts count (the match on `address` is a substring one); a caller that leaves it out (an
     * untyped one) gets none.
     */
    listRecipientsOfMessagesFrom(address: string, isOwner: (fromAddr: string) => boolean): string[];
    /** Threads whose Brain entry is missing or behind their newest message, newest first
     *  (emailBrainIndex.ts catchUpEmailBrainIndex). */
    listThreadsPendingBrainIndex(limit?: number): Array<{ thread_id: string; subject: string; last_message_at: string }>;
    /** Record that the Brain now holds the thread as of `indexedThrough` (its last_message_at then). */
    markThreadBrainIndexed(threadId: string, indexedThrough: string): void;
    /** A forgotten thread's Brain document still to delete, first tried at `dueAt` (google/sync.ts forgetInboxThread). */
    queueBrainForget(threadId: string, documentId: string, dueAt: string): void;
    /** The forgotten documents whose next delete try is due at `nowIso`, the longest-waiting first. */
    listBrainForgetsDue(nowIso: string, limit?: number): Array<{ document_id: string; thread_id: string; tries: number }>;
    /** The Brain did not confirm the delete: one more try counted, the next at `nextAt`. */
    noteBrainForgetFailed(documentId: string, nextAt: string): void;
    /** The Brain confirmed the delete: the document leaves the queue, and its thread's Brain mark goes with it. */
    clearBrainForget(documentId: string): void;
    /**
     * Record the Message-IDs of an IMAP thread the inbox forgot (google/sync.ts forgetInboxThread), before its rows go. A Message-ID
     * is the sender's to choose, so a new mail under one of these is not that message: it takes neither its key, nor its thread id,
     * nor its place as a later reply's parent (imap/imapClient.ts). The newest `keep` (default 50,000) per namespace are kept.
     */
    rememberForgottenMessages(messageIds: readonly string[], keep?: number): void;
    /** Whether `messageId` was recorded by rememberForgottenMessages (and not yet dropped by its bound). */
    isForgottenMessage(messageId: string): boolean;
    /** Substring search over subject/from/snippet/body in this ns. */
    searchInboxMessages(query: string, limit?: number): InboxMessageRow[];

    upsertCalendarCal(input: CalendarCalUpsert): CalendarCalRow;
    listCalendarCals(): CalendarCalRow[];

    upsertCalendarEvent(input: CalendarEventUpsert): CalendarEventRow;
    /** Events overlapping [fromIso, toIso) in this ns, soonest first. */
    listCalendarEvents(fromIso: string, toIso: string): CalendarEventRow[];
    /** Substring search over event titles in this ns. */
    searchCalendarEventsByTitle(query: string, limit?: number): CalendarEventRow[];

    // ── A3: unified Action layer ──────────────────────────────────────────────
    /** Insert or MERGE. A human lifecycle decision always survives re-extraction. */
    upsertAction(row: ActionRow): ActionRow;
    getAction(id: string): ActionRow | null;
    listActions(limit?: number): ActionRow[];
    /** Lifecycle write + audit row in one transaction. Null when the id is unknown. */
    setActionStatus(input: {
        id: string;
        to_status: string;
        actor: string;
        at: string;
        note?: string;
        accepted_by?: string | null;
        completed_at?: string | null;
    }): ActionRow | null;
    listActionEvents(actionId: string, limit?: number): ActionEventRow[];

    upsertEmailAiCache(input: EmailAiCacheUpsert): EmailAiCacheRow;
    getEmailAiCache(messageId: string): EmailAiCacheRow | null;
    /** The AI reply draft prepared for this message, or null. */
    getEmailReplyDraft(messageId: string): EmailReplyDraftRow | null;
    /** Store (or replace) the AI reply draft for one message. */
    upsertEmailReplyDraft(input: { message_id: string; thread_id: string; draft: string }): void;
    /** Remove the AI reply draft prepared for one message (a draft the mail no longer deserves). Rows removed. */
    deleteEmailReplyDraft(messageId: string): number;
    mapLatestMessageIdsForThreads(threadIds: string[]): Map<string, string>;
    getEmailAiCaches(messageIds: string[]): Map<string, EmailAiCacheRow>;
    /** The model's second opinion on "is this message waiting on the owner?" (aiOpinion.ts). Keyed by message id. */
    setEmailOpinion(messageId: string, needsReply: boolean, why: string): void;
    getEmailOpinions(messageIds: string[]): Map<string, { needs_reply: boolean; why: string }>;

    // Agent team memory M1 artifacts (handover bus, ns-scoped)
    upsertAgentArtifact(input: { artifact_id: string; from_persona: string; to_persona: string; kind?: string; content: string; expires_at?: string | null; strength?: number }): void;
    listRecentHandovers(toPersona: string, limit?: number): Array<{ from: string; reason: string; note: string; at: string }>;

    // ── durable agent runs (DURABLE-RUN-PLAN §1) ──────────────────────────────
    /** Record a run as active IN THIS NS (idempotent on run_id). */
    insertRun(input: { run_id: string; chat_id: string; persona?: string; hermes_run_id?: string }): void;
    /** Flip an active run to a terminal status (no-op if not active / not in ns). */
    updateRunTerminal(runId: string, status: "finished" | "error" | "cancelled", code?: string, message?: string): void;
    /** The run by id IN THIS NS, or null (foreign id indistinguishable from missing). */
    getRun(runId: string): RunRow | null;
    /** Newest active run for a chat in this ns, or null. */
    getActiveRunForChat(chatId: string): RunRow | null;
    /** Append one event with a DB-assigned run-level seq; returns that seq. */
    appendRunEvent(runId: string, eventType: string, payloadJson: string): number;
    /** Replay buffer: events with seq > afterSeq, ascending (the reconnect cursor). */
    getRunEventsSince(runId: string, afterSeq: number): RunEventRow[];
    /** Count events for a run (per-run row-cap enforcement). */
    countRunEvents(runId: string): number;

    // ── Education domain (E3) — IN THIS NS; student_id never auto-bound ───────
    insertStudent(input: EduStudentInsert): EduStudentRow;
    getStudent(studentId: string): EduStudentRow | null;
    listStudents(): EduStudentRow[];
    importRosterCsv(csv: string): RosterImportResult;
    proposeStudentsForName(nameHint: string, limit?: number): EduStudentRow[];

    insertGrade(input: EduGradeInsert): EduGradeRow;
    getGrade(gradeId: string): EduGradeRow | null;
    listGrades(): EduGradeRow[];
    listGradeItems(gradeId: string): EduGradeItemRow[];
    bindGradeStudent(gradeId: string, studentId: string): EduGradeRow | null;

    insertExam(input: EduExamInsert): EduExamRow;
    getExam(examId: string): EduExamRow | null;
    listExams(): EduExamRow[];
    listExamQuestions(examId: string): EduExamQuestionRow[];

    insertRubric(input: { rubric_id?: string; title: string; source_file_id?: string }): EduRubricRow;
    upsertRubric(input: {
        rubric_id?: string;
        title: string;
        source_file_id?: string;
        criteria?: readonly EduCriterionInput[];
    }): EduRubricRow;
    listRubrics(): EduRubricRow[];
    listRubricCriteria(rubricId: string): EduRubricCriterionRow[];
    /** Rubric-learning adjustments. `class Handle` has implemented both since the
     *  feature landed; this interface did not declare them, so every caller outside the
     *  class saw a handle without them. Nothing failed at runtime — the methods are
     *  there — which is why the drift survived: only a typechecker looking at a caller
     *  would ever have said so, and the tests were not being typechecked. */
    insertRubricAdjustments(rows: readonly EduRubricAdjustmentInsert[]): EduRubricAdjustmentRow[];
    listRecentRubricAdjustments(limit?: number): EduRubricAdjustmentRow[];
    promoteRubricFromFile(fileId: string): EduRubricRow | null;
    bindGradeRubric(gradeId: string, rubricId: string): EduGradeRow | null;
    /** First claim of this (route, delivery) in this ns; false on replay. */
    claimWebhookDelivery(routeId: string, deliveryId: string): boolean;
    /** Idempotent copy of pre-table grade/exam file rows into edu_* tables. */
    backfillEducationRecords(): { grades: number; exams: number };
}

export interface RunRow {
    tenant_id: string;
    product: Product;
    run_id: string;
    chat_id: string;
    persona: string;
    status: "active" | "finished" | "error" | "cancelled";
    hermes_run_id: string;
    started_at: string;
    finished_at: string | null;
    terminal_code: string | null;
    terminal_message: string | null;
}

export interface RunEventRow {
    tenant_id: string;
    product: Product;
    run_id: string;
    seq: number;
    event_type: string;
    payload_json: string;
    created_at: string;
}

/** The DB façade: the only way to obtain a handle is `open(tenantId, product)`. */
export interface ShinraiDB {
    /** Open a namespace-locked handle. Both args are required; there is no
     *  default product (default-DENY happens upstream in currentProduct). */
    open(tenantId: string, product: Product): ShinraiHandle;
    /** ns KEYS of every connected Google account (BE-internal sync poller). */
    listGoogleAccountNamespaces(): { tenant_id: string; product: Product }[];
    /** ns KEYS of every connected IMAP account (BE-internal sync poller). */
    listImapAccountNamespaces(): { tenant_id: string; product: Product }[];
    /** ns KEYS of every namespace that exists for one product, from memberships
     *  (E5.1 routines — Education has no mailbox, so the account tables above
     *  cannot enumerate it). BE-internal: keys only, never row data. */
    listProductNamespaces(product: Product): { tenant_id: string; product: Product }[];
    /** File rows on this plane whose meta.status is one of `statuses` — BE-internal startup
     *  recovery of the parse/transcribe jobs a restart cut off (lib/interruptedJobs.ts). */
    listFilesWithStatus(statuses: readonly string[]): FileRow[];
    /** File rows on this plane that failed on an unavailable service (meta.retryable) — the retry sweep. */
    listRetryableFailedFiles(): FileRow[];
    /** Transcript-bearing rows (meeting transcripts, audio recordings) whose meta.brain is missing or "pending" —
     *  the transcript Brain catch-up (lib/transcriptBrainIndex.ts). Oldest first. */
    listTranscriptRows(): FileRow[];
    listTranscriptRowsWithoutFollowUp(since: string): FileRow[];
    listTranscriptRowsWithoutDocument(docVersion: number): FileRow[];
    /** Close the underlying database (tests/shutdown). */
    close(): void;

    // ── global identity (auth, memory per-user) ───────────────────────────────
    /** Establish or replay the operator principal from the bounded secret file, and close the
     *  password boundary against every other account. Idempotent by secret: replay preserves
     *  `auth_version`, rotation increments it. */
    provisionOperatorBootstrap(): void;
    /** The single principal permitted to hold a password session, or null when unconfigured. */
    getActiveOperator(): UserRow | null;
    /** Lookup by email (for login). */
    getUserByEmail(email: string): UserRow | null;
    /** Lookup by durable user id (for server-checked JWT session versions). */
    getUserById(userId: string): UserRow | null;
    /** Verify password for a user (returns the user row on success, null on bad creds or missing). */
    verifyUserPassword(email: string, password: string): UserRow | null;
    /** All (tenant,product,role) memberships for a principal. */
    listUserMemberships(userId: string): UserTenantRow[];
    /** Exact current membership bound into a password-auth JWT. */
    getUserMembership(userId: string, tenantId: string, product: Product): UserTenantRow | null;
    /** Grant a membership for an operator-controlled provisioning workflow. */
    addUserMembership(userId: string, tenantId: string, product: Product, role?: string): void;
    /** Emails for users with membership in a tenant×product (cross-product handoff). */
}
