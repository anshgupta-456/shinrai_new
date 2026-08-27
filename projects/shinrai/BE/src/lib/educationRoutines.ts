/**
 * educationRoutines.ts — the assistant works while the teacher sleeps (E5.1).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * ROADMAP-P9 P9·5.2: "Grading deadline reminders + overnight batch pre-grade
 * DRAFTS (founder approves in the morning, mint-only)". Its gate is one
 * sentence and the whole design follows from it:
 *
 *     an overnight run produces N pending approvals and ZERO committed writes.
 *
 * So this module never grades. It starts ordinary agent turns — the same turns
 * a teacher would start by typing — and the agent mints a `grading_commit`
 * draft that sits in the approvals queue until a human seals it. Core does not
 * mint, does not sign, does not approve, and does not call an executor. If this
 * file has a bug, the worst it can produce is a queue of suggestions somebody
 * has to read. That is the point of putting a routine behind the moat.
 *
 * WHAT IT DOES NOT NEED, DELIBERATELY: a new table. Education has no domain
 * schema (D-001) and E3 is gated on a founder decision, so "have we already
 * pre-graded this?" is answered from state that already exists — a landed grade
 * record, or an approval draft for that submission. That is stronger than a job
 * ledger anyway: it survives restarts, and it stays correct if a draft is
 * created by a human instead of by this loop.
 *
 * IDEMPOTENCY IS THE HARD PART, and it has a subtlety worth stating. A REJECTED
 * draft also suppresses. A rejection is an answer — the teacher looked and said
 * no — and a routine that re-drafts it every night has converted a decision
 * into a chore. So the check is "does ANY draft exist for this submission", not
 * "any pending draft".
 *
 * Because idempotency comes from durable domain state rather than in-memory
 * bookkeeping, the loop is safe to re-enter: a restart mid-run simply finds the
 * work already done and skips it.
 */
import { getDb } from "../db/shinraiDb.ts";
import { openMirrorStore } from "./localFirst/index.ts";
import { SseEmitter } from "../events/emitter.ts";
import { runChatTurn } from "./agentRuntime.ts";
import { agentParallelism, runBounded } from "./agentParallelism.ts";
import { isolatedAgentChatId } from "./agentSessions.ts";
import { hasEducationStore } from "./educationDomain.ts";
import { parseSourceFileIds } from "./examSource.ts";
import { verifiedDraftBody } from "./moat.ts";
import type { Product } from "./product.ts";

/** The provenance chat every routine writes into — never a silent action. */
export const ROUTINE_CHAT_ID = "dock-grading";

/** Exam auto-draft provenance on the Exams tab. Seal stays exam_publish. */
export const ROUTINE_EXAM_CHAT_ID = "dock-exams";

/** Hermes session for ONE unattended pre-grade. Must not be ROUTINE_CHAT_ID:
 *  that shared session kept deleted-file turns, so later sheets went ungraded. */
export function routineGradeChatId(fileId: string): string {
    return isolatedAgentChatId("grading", fileId);
}

/** Hermes session for ONE unattended exam draft. Must not share dock-exams. */
export function routineExamChatId(fileId: string): string {
    return isolatedAgentChatId("exams", fileId);
}

const TURN_TIMEOUT_MS = 240_000;

/** Only the columns the selection needs — same shape the gradebook reads. */
export interface RoutineFileRow {
    file_id: string;
    name: string;
    kind: string;
    meta: string;
    created_at: string;
}

export interface PreGradeSelection {
    targets: RoutineFileRow[];
    skipped_graded: number;
    skipped_drafted: number;
    skipped_too_new: number;
    /** Eligible submissions left for tomorrow because of the nightly cap. */
    deferred_over_cap: number;
}

function metaOf(raw: string): Record<string, unknown> {
    try {
        const p = JSON.parse(raw || "{}") as unknown;
        return p && typeof p === "object" && !Array.isArray(p) ? (p as Record<string, unknown>) : {};
    } catch {
        return {};
    }
}

/**
 * submission_id → the id of the submission a grade record covers.
 *
 * MIRRORS the cockpit's rule (`gradingStatus.submissionStatus`): a submission
 * is graded when some `kind: "grade"` row's `meta.submission_id` equals its
 * `file_id`. Two readings of "is this graded?" is exactly the D-003 defect, so
 * if that rule ever moves into the shared contract module, this follows it.
 */
export function gradedSubmissionIds(files: readonly RoutineFileRow[]): Set<string> {
    const out = new Set<string>();
    for (const row of files) {
        if (row.kind !== "grade") continue;
        const id = metaOf(row.meta).submission_id;
        if (typeof id === "string" && id) out.add(id);
    }
    return out;
}

/**
 * Which submissions still need a first grading draft.
 *
 * PURE, so the decision is testable without a genius or a database — the part
 * that can silently do the wrong thing at 3am is the part that must be provable
 * at noon.
 */
export function selectPreGradeTargets(opts: {
    files: readonly RoutineFileRow[];
    /** submission_ids that already have a draft, ANY status (see the header). */
    draftedSubmissionIds: ReadonlySet<string>;
    now: Date;
    maxPerRun: number;
    /** Grace period: an upload still being ingested has no text to grade yet. */
    minAgeMinutes: number;
}): PreGradeSelection {
    const { files, draftedSubmissionIds, now, maxPerRun, minAgeMinutes } = opts;
    const graded = gradedSubmissionIds(files);
    let skipped_graded = 0;
    let skipped_drafted = 0;
    let skipped_too_new = 0;
    const eligible: RoutineFileRow[] = [];

    for (const row of files) {
        if (row.kind !== "submission") continue;
        if (graded.has(row.file_id)) {
            skipped_graded += 1;
            continue;
        }
        if (draftedSubmissionIds.has(row.file_id)) {
            skipped_drafted += 1;
            continue;
        }
        const created = Date.parse(row.created_at);
        // An unparseable timestamp is treated as TOO NEW, not as ancient: the
        // fail-closed direction here is "wait a night", not "grade something we
        // know nothing about".
        if (!Number.isFinite(created) || now.getTime() - created < minAgeMinutes * 60_000) {
            skipped_too_new += 1;
            continue;
        }
        eligible.push(row);
    }

    // Oldest first: the sheet that has been waiting longest is the one a
    // teacher is most likely to be asked about.
    eligible.sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at));
    return {
        targets: eligible.slice(0, Math.max(0, maxPerRun)),
        skipped_graded,
        skipped_drafted,
        skipped_too_new,
        deferred_over_cap: Math.max(0, eligible.length - Math.max(0, maxPerRun)),
    };
}

/**
 * Submissions still ungraded after `staleDays` — the deadline reminder.
 *
 * A submission with a draft waiting counts as STALE TOO, because the thing that
 * has not happened is the decision, and a draft nobody sealed is precisely what
 * a reminder is for. `pending_seal` separates the two so the digest can say
 * which is which: "3 need grading, 2 need your seal" is actionable; "5 things
 * are late" is not.
 */
export function staleUngraded(opts: {
    files: readonly RoutineFileRow[];
    draftedSubmissionIds: ReadonlySet<string>;
    now: Date;
    staleDays: number;
}): { ungraded: RoutineFileRow[]; pending_seal: RoutineFileRow[] } {
    const { files, draftedSubmissionIds, now, staleDays } = opts;
    const graded = gradedSubmissionIds(files);
    const cutoff = now.getTime() - staleDays * 86_400_000;
    const ungraded: RoutineFileRow[] = [];
    const pending_seal: RoutineFileRow[] = [];
    for (const row of files) {
        if (row.kind !== "submission") continue;
        if (graded.has(row.file_id)) continue;
        const created = Date.parse(row.created_at);
        if (!Number.isFinite(created) || created > cutoff) continue;
        (draftedSubmissionIds.has(row.file_id) ? pending_seal : ungraded).push(row);
    }
    return { ungraded, pending_seal };
}

/** The digest text. Locale-neutral by construction: counts, names, no prose. */
export function digestText(opts: {
    marker: string;
    ungraded: readonly RoutineFileRow[];
    pending_seal: readonly RoutineFileRow[];
    staleDays: number;
}): string {
    const { marker, ungraded, pending_seal, staleDays } = opts;
    const lines = [
        marker,
        `${ungraded.length + pending_seal.length} submission(s) older than ${staleDays} day(s) are still not finished. / ` +
            `${staleDays}日以上前の提出物が未完了です。`,
    ];
    if (ungraded.length > 0) {
        lines.push(
            `Not graded / 未採点 (${ungraded.length}): ` +
                ungraded.slice(0, 20).map((r) => r.name).join(", ") +
                (ungraded.length > 20 ? ` …+${ungraded.length - 20}` : ""),
        );
    }
    if (pending_seal.length > 0) {
        lines.push(
            `Drafted, awaiting your seal / 承認待ち (${pending_seal.length}): ` +
                pending_seal.slice(0, 20).map((r) => r.name).join(", ") +
                (pending_seal.length > 20 ? ` …+${pending_seal.length - 20}` : ""),
        );
    }
    return lines.join("\n");
}

/** An SseEmitter with nowhere to stream — a routine turn has no client. */
class SilentEmitter extends SseEmitter {
    private readonly onTerminal: () => void;

    constructor(onTerminal: () => void) {
        const sink = {
            writeHead: () => sink,
            write: () => true,
            end: () => sink,
            flushHeaders: () => undefined,
            on: () => sink,
            once: () => sink,
            headersSent: false,
            writableEnded: false,
        };
        super(sink as never);
        this.onTerminal = onTerminal;
    }

    override emit(ev: Parameters<SseEmitter["emit"]>[0]): void {
        super.emit(ev);
        if (ev.type === "run_finished" || ev.type === "run_error") this.onTerminal();
    }
}

/** Every submission_id that already has a draft, whatever its status. */
export function draftedSubmissionIdsOf(
    drafts: readonly { action_kind: string; token: string }[],
): Set<string> {
    const out = new Set<string>();
    for (const d of drafts) {
        if (d.action_kind !== "grading_commit") continue;
        // The VERIFIED body — never a scrape of the display title. A title-regex
        // reading of the same fact is what made the consistency check a silent
        // no-op when `title_of` changed.
        const body = verifiedDraftBody(d.token);
        const id = body?.submission_id;
        if (typeof id === "string" && id) out.add(id);
    }
    return out;
}

/** Source file_ids already covered by an exam_publish draft (any status). */
export function draftedExamSourceIdsOf(
    drafts: readonly { action_kind: string; token: string }[],
): Set<string> {
    const out = new Set<string>();
    for (const d of drafts) {
        if (d.action_kind !== "exam_publish") continue;
        const body = verifiedDraftBody(d.token);
        for (const id of parseSourceFileIds(body?.source_file_ids)) out.add(id);
    }
    return out;
}

/** Source file_ids already linked from a published exam record. */
export function publishedExamSourceIds(
    files: readonly RoutineFileRow[],
    exams: readonly { source_file_ids?: string }[] = [],
): Set<string> {
    const out = new Set<string>();
    for (const row of files) {
        if (row.kind !== "exam") continue;
        const ids = metaOf(row.meta).source_file_ids;
        for (const id of parseSourceFileIds(typeof ids === "string" ? ids : "")) out.add(id);
    }
    for (const exam of exams) {
        for (const id of parseSourceFileIds(exam.source_file_ids)) out.add(id);
    }
    return out;
}

export type QueueOutcome =
    /** A grading turn ran AND minted a grading_commit (teacher still seals). */
    | { status: "queued"; submission_id: string }
    /** Turn ran but the agent never minted — retryable, not a sealed grade. */
    | { status: "no_mint"; submission_id: string }
    /** Already graded, or already drafted — the idempotent no-op. */
    | { status: "duplicate"; submission_id: string; reason: "graded" | "drafted" }
    /** No such submission in THIS namespace. */
    | { status: "unknown_submission"; submission_id: string };

/**
 * Queue ONE grading draft for a submission (E5.2's payload handler, and the
 * same path E5.1 uses per sheet).
 *
 * Exists so the webhook cannot grow a second way to start a grading turn: the
 * prompt, the read-first instruction, the evidence rule and the provenance
 * chat are stated once. A caller supplies a submission id; everything about how
 * a grade gets drafted lives here.
 *
 * The submission must EXIST IN THIS NAMESPACE. That check is the whole defence
 * against a signed-but-hostile payload naming another tenant's file: the handle
 * is opened on the route's own (tenant, product), so a foreign id simply is not
 * there. It never becomes a lookup in someone else's namespace.
 */
export async function queueGradingDraft(
    tenant: string,
    product: Product,
    submissionId: string,
): Promise<QueueOutcome> {
    const h = openMirrorStore(tenant, product);
    const files = h.listFiles() as RoutineFileRow[];
    const submission = files.find(
        (f) => f.file_id === submissionId && f.kind === "submission",
    );
    if (submission === undefined) {
        return { status: "unknown_submission", submission_id: submissionId };
    }
    if (gradedSubmissionIds(files).has(submissionId)) {
        return { status: "duplicate", submission_id: submissionId, reason: "graded" };
    }
    if (draftedSubmissionIdsOf(h.listDrafts()).has(submissionId)) {
        return { status: "duplicate", submission_id: submissionId, reason: "drafted" };
    }
    h.upsertChat({ chat_id: ROUTINE_CHAT_ID, title: "✦ grading" });
    await drivePreGradeTurn(tenant, product, submission, h);
    if (!draftedSubmissionIdsOf(h.listDrafts()).has(submissionId)) {
        return { status: "no_mint", submission_id: submissionId };
    }
    return { status: "queued", submission_id: submissionId };
}

export interface RoutineReport {
    tenant: string;
    product: Product;
    drafted: number;
    selection: PreGradeSelection;
    reminded: number;
    digest_posted: boolean;
}

/**
 * After ingest of an Education submission, start a grade draft (teacher seals).
 * Corporate/Factory and non-submission kinds are no-ops.
 */
export function shouldAutoGradeSubmission(product: Product, kind: string): boolean {
    return product === "education" && kind === "submission";
}

function ingestStillRunning(meta: string | undefined): boolean {
    const status = metaOf(meta ?? "{}").status;
    return status === "processing" || status === "parsing" || status === "embedding";
}

function patchFileAutoGrade(
    tenant: string,
    product: Product,
    fileId: string,
    auto_grade: string,
): void {
    const h = openMirrorStore(tenant, product);
    const row = h.getFile(fileId);
    if (!row) return;
    const meta = { ...metaOf(row.meta), auto_grade };
    h.deleteFile(fileId);
    h.insertFile({ ...row, meta: JSON.stringify(meta) });
}

type AutoGradeJob = { tenant: string; product: Product; fileId: string };
const autoGradeQueue: AutoGradeJob[] = [];
const autoGradeQueued = new Set<string>();
let autoGradeRunning = 0;

/** Same cap as Corporate ingest / Factory jobs. Genius is still one GPU slot. */
export function autoGradeConcurrency(env: NodeJS.ProcessEnv = process.env): number {
    return agentParallelism(env);
}

function autoGradeKey(job: AutoGradeJob): string {
    return `${job.tenant}\0${job.product}\0${job.fileId}`;
}

function drainAutoGradeQueue(): void {
    while (autoGradeRunning < autoGradeConcurrency()) {
        const job = autoGradeQueue.shift();
        if (!job) return;
        autoGradeRunning += 1;
        patchFileAutoGrade(job.tenant, job.product, job.fileId, "running");
        void queueGradingDraft(job.tenant, job.product, job.fileId)
            .then((outcome) => {
                if (outcome.status === "queued" || outcome.status === "duplicate") {
                    patchFileAutoGrade(job.tenant, job.product, job.fileId, "done");
                } else {
                    patchFileAutoGrade(job.tenant, job.product, job.fileId, "failed");
                }
            })
            .catch((err) => {
                // eslint-disable-next-line no-console
                console.warn("[edu-autograde] queueGradingDraft failed:", err);
                patchFileAutoGrade(job.tenant, job.product, job.fileId, "failed");
            })
            .finally(() => {
                autoGradeQueued.delete(autoGradeKey(job));
                autoGradeRunning = Math.max(0, autoGradeRunning - 1);
                drainAutoGradeQueue();
            });
    }
}

/** After a submission ingest finishes: draft a grade. Teacher still seals. */
export function maybeQueueSubmissionGrade(
    tenant: string,
    product: Product,
    kind: string,
    fileId: string,
): boolean {
    if (!shouldAutoGradeSubmission(product, kind) || !fileId) return false;
    const job: AutoGradeJob = { tenant, product, fileId };
    const key = autoGradeKey(job);
    if (autoGradeQueued.has(key)) return false;
    autoGradeQueued.add(key);
    patchFileAutoGrade(tenant, product, fileId, "queued");
    autoGradeQueue.push(job);
    drainAutoGradeQueue();
    return true;
}

/** Pure gate for the upload + backlog queues. Does not start a turn. */
export function isSubmissionReadyToAutoGrade(
    row: RoutineFileRow,
    graded: Set<string>,
    drafted: Set<string>,
): boolean {
    if (row.kind !== "submission") return false;
    if (graded.has(row.file_id) || drafted.has(row.file_id)) return false;
    if (ingestStillRunning(row.meta)) return false;
    const meta = metaOf(row.meta);
    if (meta.status === "failed") return false;
    if (meta.auto_grade === "queued" || meta.auto_grade === "running") return false;
    return true;
}

/** Pick up ungraded sheets already on disk (same bounded queue, same moat). */
export function enqueueUngradedSubmissions(tenant: string, product: Product): number {
    if (product !== "education") return 0;
    const h = openMirrorStore(tenant, product);
    const files = h.listFiles() as RoutineFileRow[];
    const drafted = draftedSubmissionIdsOf(h.listDrafts());
    const graded = gradedSubmissionIds(files);
    let n = 0;
    for (const row of files) {
        if (!isSubmissionReadyToAutoGrade(row, graded, drafted)) continue;
        if (maybeQueueSubmissionGrade(tenant, product, "submission", row.file_id)) n += 1;
    }
    return n;
}

export function shouldAutoDraftExam(product: Product, kind: string): boolean {
    return product === "education" && kind === "exam_source";
}

function patchFileAutoExam(
    tenant: string,
    product: Product,
    fileId: string,
    auto_exam: string,
): void {
    const h = openMirrorStore(tenant, product);
    const row = h.getFile(fileId);
    if (!row) return;
    const meta = { ...metaOf(row.meta), auto_exam };
    h.deleteFile(fileId);
    h.insertFile({ ...row, meta: JSON.stringify(meta) });
}

type AutoExamJob = { tenant: string; product: Product; fileId: string };
const autoExamQueue: AutoExamJob[] = [];
const autoExamQueued = new Set<string>();
let autoExamRunning = 0;

function autoExamKey(job: AutoExamJob): string {
    return `${job.tenant}\0${job.product}\0${job.fileId}`;
}

export type QueueExamOutcome =
    | { status: "queued"; source_file_id: string }
    | { status: "no_mint"; source_file_id: string }
    | { status: "duplicate"; source_file_id: string; reason: "drafted" | "published" }
    | { status: "unknown_source"; source_file_id: string };

export async function queueExamDraft(
    tenant: string,
    product: Product,
    sourceFileId: string,
): Promise<QueueExamOutcome> {
    const h = openMirrorStore(tenant, product);
    const files = h.listFiles() as RoutineFileRow[];
    const source = files.find((f) => f.file_id === sourceFileId && f.kind === "exam_source");
    if (source === undefined) {
        return { status: "unknown_source", source_file_id: sourceFileId };
    }
    const exams = hasEducationStore(h) ? h.listExams() : [];
    if (publishedExamSourceIds(files, exams).has(sourceFileId)) {
        return { status: "duplicate", source_file_id: sourceFileId, reason: "published" };
    }
    if (draftedExamSourceIdsOf(h.listDrafts()).has(sourceFileId)) {
        return { status: "duplicate", source_file_id: sourceFileId, reason: "drafted" };
    }
    h.upsertChat({ chat_id: ROUTINE_EXAM_CHAT_ID, title: "✦ exams" });
    await driveExamDraftTurn(tenant, product, source, h);
    if (!draftedExamSourceIdsOf(h.listDrafts()).has(sourceFileId)) {
        return { status: "no_mint", source_file_id: sourceFileId };
    }
    return { status: "queued", source_file_id: sourceFileId };
}

function drainAutoExamQueue(): void {
    while (autoExamRunning < autoGradeConcurrency()) {
        const job = autoExamQueue.shift();
        if (!job) return;
        autoExamRunning += 1;
        patchFileAutoExam(job.tenant, job.product, job.fileId, "running");
        void queueExamDraft(job.tenant, job.product, job.fileId)
            .then((outcome) => {
                if (outcome.status === "queued" || outcome.status === "duplicate") {
                    patchFileAutoExam(job.tenant, job.product, job.fileId, "done");
                } else {
                    patchFileAutoExam(job.tenant, job.product, job.fileId, "failed");
                }
            })
            .catch((err) => {
                // eslint-disable-next-line no-console
                console.warn("[edu-autoexam] queueExamDraft failed:", err);
                patchFileAutoExam(job.tenant, job.product, job.fileId, "failed");
            })
            .finally(() => {
                autoExamQueued.delete(autoExamKey(job));
                autoExamRunning = Math.max(0, autoExamRunning - 1);
                drainAutoExamQueue();
            });
    }
}

/** After an exam-source ingest finishes: draft a paper. Teacher still seals. */
export function maybeQueueExamDraft(
    tenant: string,
    product: Product,
    kind: string,
    fileId: string,
): boolean {
    if (!shouldAutoDraftExam(product, kind) || !fileId) return false;
    const job: AutoExamJob = { tenant, product, fileId };
    const key = autoExamKey(job);
    if (autoExamQueued.has(key)) return false;
    autoExamQueued.add(key);
    patchFileAutoExam(tenant, product, fileId, "queued");
    autoExamQueue.push(job);
    drainAutoExamQueue();
    return true;
}

export function isExamSourceReadyToAutoDraft(
    row: RoutineFileRow,
    drafted: Set<string>,
    published: Set<string>,
): boolean {
    if (row.kind !== "exam_source") return false;
    if (drafted.has(row.file_id) || published.has(row.file_id)) return false;
    if (ingestStillRunning(row.meta)) return false;
    const meta = metaOf(row.meta);
    if (meta.status === "failed") return false;
    if (meta.auto_exam === "queued" || meta.auto_exam === "running") return false;
    return true;
}

/** Pick up exam sources that never got a paper (same moat, same GPU queue). */
export function enqueueUnpublishedExamSources(tenant: string, product: Product): number {
    if (product !== "education") return 0;
    const h = openMirrorStore(tenant, product);
    const files = h.listFiles() as RoutineFileRow[];
    const drafted = draftedExamSourceIdsOf(h.listDrafts());
    const exams = hasEducationStore(h) ? h.listExams() : [];
    const published = publishedExamSourceIds(files, exams);
    let n = 0;
    for (const row of files) {
        if (!isExamSourceReadyToAutoDraft(row, drafted, published)) continue;
        if (maybeQueueExamDraft(tenant, product, "exam_source", row.file_id)) n += 1;
    }
    return n;
}

function enqueueExamDraftsForAllEducationNs(): void {
    try {
        for (const ns of getDb().listProductNamespaces("education")) {
            try {
                enqueueUnpublishedExamSources(ns.tenant_id, "education");
            } catch (err) {
                log(
                    `${ns.tenant_id}: exam auto-draft pickup failed: ${(err as Error).message?.slice(0, 200)}`,
                );
            }
        }
    } catch (err) {
        log(`exam auto-draft pickup skipped: ${(err as Error).message?.slice(0, 200)}`);
    }
}

export function examDraftUserMessage(source: Pick<RoutineFileRow, "file_id" | "name">): string {
    return (
        `[exam-draft routine]\n` +
        `Author an exam from the source below and mint exam_publish for the ` +
        `teacher's seal on the Exams tab. Do not publish it yourself.\n` +
        `READ IT FIRST: call file_read(file_id="${source.file_id}") and follow ` +
        `next_offset until the file is fully read. You may brain_search with ` +
        `document_id="${source.file_id}" for a topic inside THIS file only.\n` +
        `Every question must be answerable FROM THIS SOURCE.\n` +
        `PAPER SHAPE comes from the source (and any teacher spec in it): item ` +
        `count, question types, and points/weightage. Do not invent a house mix, ` +
        `a default count, or default marks. If the source does not specify a ` +
        `paper, author from the material anyway.\n` +
        `Every item in questions_json MUST include type (the kind of THAT item) ` +
        `and numeric points (THAT item's weight). Put the paper in questions_json ` +
        `as a JSON STRING array of {type, stem, choices?, answer, points}. ` +
        `MCQ-style items carry choices; items without choices omit choices. ` +
        `Free-response answers are VERBATIM spans copied from the source ` +
        `(do not paraphrase keys).\n` +
        `Pass source_file_ids="${source.file_id}". Use exam_id="ex-${source.file_id}". ` +
        `Title the paper from the material. Omit audience unless the source names a class.\n` +
        `Do NOT call the clarify tool. Do NOT call agent_handover. Nobody is awake.\n` +
        `THIS TURN IS ONLY source_file_id=${source.file_id}. Ignore any earlier ` +
        `chat about other file_ids — those sources may be gone.\n` +
        `You MUST call exam_publish before you stop. A chat-only ` +
        `"Blocked" / "Action Required" is a failed turn.\n` +
        `source_file_id: ${source.file_id}\nfile name: ${source.name.slice(0, 200)}`
    );
}

async function driveExamDraftTurn(
    tenant: string,
    product: Product,
    source: RoutineFileRow,
    h: ReturnType<typeof openMirrorStore>,
): Promise<void> {
    const message = examDraftUserMessage(source);
    h.upsertChat({ chat_id: ROUTINE_EXAM_CHAT_ID, title: "✦ exams" });
    h.appendTurn(ROUTINE_EXAM_CHAT_ID, { role: "user", content: message, persona: "exams" });
    await new Promise<void>((resolve) => {
        const timer = setTimeout(() => resolve(), TURN_TIMEOUT_MS);
        const done = () => {
            clearTimeout(timer);
            resolve();
        };
        try {
            runChatTurn({
                product,
                tenant,
                chatId: routineExamChatId(source.file_id),
                conversationHistory: [],
                webEnabled: false,
                message,
                personaKey: "exams",
                emitter: new SilentEmitter(done),
                onAssistantFinal: (content) => {
                    try {
                        h.appendTurn(ROUTINE_EXAM_CHAT_ID, {
                            role: "assistant",
                            content,
                            persona: "exams",
                        });
                    } catch {
                        /* provenance is best-effort; any draft is already stored */
                    }
                },
            });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[edu-routines] exam-draft turn failed to start:", err);
            done();
        }
    });
}

/**
 * The unattended pre-grade prompt (E-018). Exported so the live harness and
 * the unit pin share one string — a copied prompt in the eval would drift.
 *
 * The filename is identification only. A title like "full-marks-student" is
 * not evidence and is not a mark.
 */
export function formatRubricForPreGrade(
    rubrics: {
        title: string;
        source_file_id?: string;
        criteria: { label: string; max_points: string }[];
    }[],
): string {
    const rows = rubrics.slice(0, 6);
    if (rows.length === 0) return "";
    const lines = [
        "RUBRIC (from the teacher's grading cockpit — not a filename):",
        "Do not set no_rubric_criterion on items the rubric covers.",
    ];
    for (const r of rows) {
        const src = r.source_file_id?.trim() ? ` source_file_id=${r.source_file_id.trim()}` : "";
        lines.push(`- ${r.title.slice(0, 120)}${src}`);
        for (const c of r.criteria.slice(0, 12)) {
            const max = c.max_points.trim() ? ` max ${c.max_points.trim()}` : "";
            lines.push(`  · ${c.label.slice(0, 160)}${max}`);
        }
    }
    return lines.join("\n");
}

export function preGradeUserMessage(
    submission: Pick<RoutineFileRow, "file_id" | "name">,
    rubricBlock = "",
): string {
    const rubric =
        rubricBlock.trim() !== ""
            ? `${rubricBlock.trim()}\n`
            : `files_list (no kind filter) for a rubric or answer-key file if one exists and use it. ` +
              `If none does: still grade closed items whose correct answer is determined by the question ` +
              `itself (arithmetic, MCQ). Use max=1 unless the sheet prints a max. Do ` +
              `not invent a 5-point scale. Set clarify_code=no_rubric_criterion only ` +
              `on open items you cannot score without a rubric, with awarded=0.\n`;
    return (
        `[pre-grade routine]\n` +
        `Grade the submission below and draft the result with grading_commit for ` +
        `the teacher's seal. Do not commit the grade yourself.\n` +
        `READ IT FIRST: call file_read(file_id="${submission.file_id}") and grade ` +
        `only what is actually on the sheet. Every per-question item needs an ` +
        `evidence_quote copied VERBATIM from the submission. If the sheet cannot ` +
        `be read, set the item's clarify_code and award nothing for it — never ` +
        `guess a mark. Do NOT call the clarify tool — nobody is awake to answer. ` +
        rubric +
        `The file name is not the work and is not a score. Do not award marks ` +
        `because a filename looks like a good student.\n` +
        `This is an unattended run: do NOT ask a question you cannot get an ` +
        `answer to. Draft what is defensible and flag the rest for the teacher.\n` +
        `THIS TURN IS ONLY submission_id=${submission.file_id}. Ignore any ` +
        `earlier chat about other file_ids — those sheets may be gone.\n` +
        `You MUST call grading_commit before you stop. A chat-only ` +
        `"Blocked" / "Action Required" is a failed turn. No matching rubric ` +
        `is not a stop: mint anyway. Closed items: score from the stem ` +
        `(max=1 unless the sheet prints a max). Open items: awarded=0 with ` +
        `clarify_code=no_rubric_criterion.\n` +
        `submission_id: ${submission.file_id}\nfile name: ${submission.name.slice(0, 200)}`
    );
}

/** Drive ONE pre-grade turn. The agent reads the sheet and mints; we do not. */
async function drivePreGradeTurn(
    tenant: string,
    product: Product,
    submission: RoutineFileRow,
    h: ReturnType<typeof openMirrorStore>,
): Promise<void> {
    const rubricBlock = (() => {
        if (!hasEducationStore(h)) return "";
        const rubrics = h.listRubrics().map((r) => ({
            title: r.title,
            source_file_id: r.source_file_id,
            criteria: h.listRubricCriteria(r.rubric_id).map((c) => ({
                label: c.label,
                max_points: c.max_points,
            })),
        }));
        return formatRubricForPreGrade(rubrics);
    })();
    const message = preGradeUserMessage(submission, rubricBlock);

    h.upsertChat({ chat_id: ROUTINE_CHAT_ID, title: "✦ grading" });
    h.appendTurn(ROUTINE_CHAT_ID, { role: "user", content: message, persona: "grading" });
    await new Promise<void>((resolve) => {
        const timer = setTimeout(() => resolve(), TURN_TIMEOUT_MS);
        const done = () => {
            clearTimeout(timer);
            resolve();
        };
        try {
            runChatTurn({
                product,
                tenant,
                chatId: routineGradeChatId(submission.file_id),
                // Empty list (not omitted): Hermes must not hydrate the shared
                // dock-grading SessionDB that still names deleted sheets.
                conversationHistory: [],
                webEnabled: false,
                message,
                personaKey: "grading",
                emitter: new SilentEmitter(done),
                onAssistantFinal: (content) => {
                    try {
                        h.appendTurn(ROUTINE_CHAT_ID, {
                            role: "assistant",
                            content,
                            persona: "grading",
                        });
                    } catch {
                        /* provenance is best-effort; any draft is already stored */
                    }
                },
            });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[edu-routines] pre-grade turn failed to start:", err);
            done();
        }
    });
}

/**
 * One namespace's overnight pass. Turns fan out up to SHINRAI_AGENT_PARALLEL
 * (default 8). The genius is still one GPU slot — workers overlap file_read /
 * HTTP, then generate one at a time. Teacher still seals every draft.
 */
export async function runEducationRoutinesOnce(
    tenant: string,
    product: Product,
    opts: {
        now?: Date;
        maxPerRun?: number;
        minAgeMinutes?: number;
        staleDays?: number;
        /** Eval/operator pin: drive this submission only, if it is eligible. */
        onlySubmissionId?: string;
    } = {},
): Promise<RoutineReport> {
    const now = opts.now ?? new Date();
    const maxPerRun = opts.maxPerRun ?? (Number(process.env.SHINRAI_ROUTINES_MAX_PER_RUN) || 20);
    const minAgeMinutes =
        opts.minAgeMinutes ?? (Number(process.env.SHINRAI_ROUTINES_MIN_AGE_MIN) || 30);
    const staleDays = opts.staleDays ?? (Number(process.env.SHINRAI_ROUTINES_STALE_DAYS) || 3);

    // Branched store: under local-first the file rows live in the workspace
    // catalog and openNs would report an empty class (D-006).
    const h = openMirrorStore(tenant, product);
    h.upsertChat({ chat_id: ROUTINE_CHAT_ID, title: "✦ grading" });

    const files = h.listFiles() as RoutineFileRow[];
    const drafted = draftedSubmissionIdsOf(h.listDrafts());
    const cap = opts.onlySubmissionId ? Math.max(maxPerRun, 10_000) : maxPerRun;
    const selection = selectPreGradeTargets({
        files,
        draftedSubmissionIds: drafted,
        now,
        maxPerRun: cap,
        minAgeMinutes,
    });
    const targets = opts.onlySubmissionId
        ? selection.targets.filter((t) => t.file_id === opts.onlySubmissionId).slice(0, 1)
        : selection.targets;

    await runBounded(targets, agentParallelism(), async (submission) => {
        await drivePreGradeTurn(tenant, product, submission, h);
    });
    const draftedCount = targets.length;

    // Reminder digest. Recomputed AFTER the pre-grade pass so it reflects the
    // queue the teacher will actually wake up to.
    const after = draftedSubmissionIdsOf(h.listDrafts());
    const stale = staleUngraded({ files, draftedSubmissionIds: after, now, staleDays });
    const total = stale.ungraded.length + stale.pending_seal.length;
    let digest_posted = false;
    if (total > 0) {
        // Durable once-a-day guard: the marker carries the date and lives in the
        // chat itself, so a restart cannot turn a daily reminder into an hourly
        // one. In-memory bookkeeping would not survive the thing most likely to
        // happen to a long-running process.
        const marker = `[grading reminder ${now.toISOString().slice(0, 10)}]`;
        const already = h
            .listTurns(ROUTINE_CHAT_ID)
            .some((t) => t.role === "assistant" && t.content.startsWith(marker));
        if (!already) {
            h.appendTurn(ROUTINE_CHAT_ID, {
                role: "assistant",
                content: digestText({ marker, ...stale, staleDays }),
                persona: "grading",
            });
            digest_posted = true;
        }
    }

    return {
        tenant,
        product,
        drafted: draftedCount,
        selection,
        reminded: total,
        digest_posted,
    };
}

function log(msg: string): void {
    // eslint-disable-next-line no-console
    console.log(`[edu-routines] ${msg}`);
}

/** Is `now` inside the configured overnight window? Handles wrap past midnight. */
export function inWindow(now: Date, startHour: number, endHour: number): boolean {
    const h = now.getHours();
    return startHour <= endHour ? h >= startHour && h < endHour : h >= startHour || h < endHour;
}

let loopStarted = false;

/**
 * Boot-time poller, in the shape of the Google sync loop: env-gated, jittered,
 * per-namespace, fail-soft, `unref`'d so it never holds the process open.
 *
 * OFF unless SHINRAI_ROUTINES_ENABLED=1. A feature that starts agent turns on a
 * schedule is not something a deployment should acquire by upgrading.
 */
export function startEducationRoutinesLoop(): void {
    if (loopStarted) return;
    loopStarted = true;
    const boot = setTimeout(() => enqueueExamDraftsForAllEducationNs(), 20_000);
    boot.unref?.();
    if (process.env.SHINRAI_ROUTINES_ENABLED !== "1") {
        log("overnight disabled — exam auto-draft still runs on ingest + boot pickup");
        return;
    }
    const startHour = Number(process.env.SHINRAI_ROUTINES_HOUR_START ?? 1);
    const endHour = Number(process.env.SHINRAI_ROUTINES_HOUR_END ?? 5);
    const everyS = Math.max(300, Number(process.env.SHINRAI_ROUTINES_INTERVAL_S) || 1800);

    const tick = async () => {
        const now = new Date();
        if (inWindow(now, startHour, endHour)) {
            await runBounded(getDb().listProductNamespaces("education"), agentParallelism(), async (ns) => {
                try {
                    const r = await runEducationRoutinesOnce(ns.tenant_id, "education", { now });
                    enqueueUnpublishedExamSources(ns.tenant_id, "education");
                    if (r.drafted > 0 || r.digest_posted) {
                        log(
                            `${ns.tenant_id}: drafted ${r.drafted}` +
                                (r.selection.deferred_over_cap > 0
                                    ? ` (+${r.selection.deferred_over_cap} deferred to tomorrow)`
                                    : "") +
                                (r.digest_posted ? ` · reminded ${r.reminded}` : ""),
                        );
                    }
                } catch (err) {
                    // One namespace's failure must never stop the others.
                    log(`${ns.tenant_id}: routine failed (isolated): ${(err as Error).message?.slice(0, 200)}`);
                }
            });
        }
        const jitter = everyS * (0.8 + Math.random() * 0.4);
        timer = setTimeout(() => void tick(), jitter * 1000);
        timer.unref?.();
    };
    let timer = setTimeout(() => void tick(), 30_000);
    timer.unref?.();
    log(`enabled — window ${startHour}:00–${endHour}:00, every ~${everyS}s`);
}
