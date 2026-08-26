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
import { verifiedDraftBody } from "./moat.ts";
import type { Product } from "./product.ts";

/** The provenance chat every routine writes into — never a silent action. */
export const ROUTINE_CHAT_ID = "dock-grading";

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
 * MIRRORS the cockpit's rule (`GradingCockpit.submissionStatus`): a submission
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

export type QueueOutcome =
    /** A grading turn was started; a draft will appear if the agent mints one. */
    | { status: "queued"; submission_id: string }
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
 * The unattended overnight prompt (E-018). Exported so the live harness and
 * the unit pin share one string — a copied prompt in the eval would drift.
 *
 * The filename is identification only. A title like "full-marks-student" is
 * not evidence and is not a mark.
 */
export function preGradeUserMessage(submission: Pick<RoutineFileRow, "file_id" | "name">): string {
    return (
        `[overnight pre-grade routine]\n` +
        `Grade the submission below and draft the result with grading_commit for ` +
        `the teacher's approval in the morning.\n` +
        `READ IT FIRST: call file_read(file_id="${submission.file_id}") and grade ` +
        `only what is actually on the sheet. Every per-question item needs an ` +
        `evidence_quote copied VERBATIM from the submission. If the sheet cannot ` +
        `be read, or no rubric applies, set the item's clarify_code and award ` +
        `nothing for it — never guess a mark. Do NOT call the clarify tool — ` +
        `nobody is awake to answer. files_list for a rubric if one exists; if ` +
        `none does, mint with clarify_code and awarded=0 rather than inventing ` +
        `criteria.\n` +
        `The file name is not the work and is not a score. Do not award marks ` +
        `because a filename looks like a good student.\n` +
        `This is an unattended run: do NOT ask a question you cannot get an ` +
        `answer to. Draft what is defensible and flag the rest for the teacher.\n` +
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
    const message = preGradeUserMessage(submission);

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
                chatId: ROUTINE_CHAT_ID,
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
 * One namespace's overnight pass. SEQUENTIAL by design: the genius runs `-np 2`
 * and a fan-out here would queue behind itself while contending with any human
 * still working. Nothing is waiting on this — it is the middle of the night.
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

    let draftedCount = 0;
    for (const submission of targets) {
        await drivePreGradeTurn(tenant, product, submission, h);
        draftedCount += 1;
    }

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
    if (process.env.SHINRAI_ROUTINES_ENABLED !== "1") {
        log("disabled (SHINRAI_ROUTINES_ENABLED != 1)");
        return;
    }
    const startHour = Number(process.env.SHINRAI_ROUTINES_HOUR_START ?? 1);
    const endHour = Number(process.env.SHINRAI_ROUTINES_HOUR_END ?? 5);
    const everyS = Math.max(300, Number(process.env.SHINRAI_ROUTINES_INTERVAL_S) || 1800);

    const tick = async () => {
        const now = new Date();
        if (inWindow(now, startHour, endHour)) {
            for (const ns of getDb().listProductNamespaces("education")) {
                try {
                    const r = await runEducationRoutinesOnce(ns.tenant_id, "education", { now });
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
            }
        }
        const jitter = everyS * (0.8 + Math.random() * 0.4);
        timer = setTimeout(() => void tick(), jitter * 1000);
        timer.unref?.();
    };
    let timer = setTimeout(() => void tick(), 30_000);
    timer.unref?.();
    log(`enabled — window ${startHour}:00–${endHour}:00, every ~${everyS}s`);
}
