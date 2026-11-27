/**
 * agentRuntime.ts — the Core↔hermes seam (P4·4): runs ONE chat turn against the
 * per-(tenant,product) hermes runtime and maps its /v1/runs SSE onto the
 * ShinraiEvent bus.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Topology: ONE hermes runtime (process + HERMES_HOME) per PRODUCT (corporate ⟂
 * education) — that wall is Edu⟂Corp separation by construction (a product can
 * only resolve its own env-keyed runtime URL/key). WITHIN a product, all tenants
 * share that one hermes process, so the per-turn `session_id` is the SOLE
 * tenant-separation key inside hermes (its SessionDB/memory are keyed by it).
 * That key MUST be collision-free across (tenant, chat) pairs — see sessionKey().
 * Core reaches the runtime over loopback/compose-net with a Bearer key; Core is
 * the ONLY key-holder. Config is env-only and FAIL-CLOSED: a product with no
 * configured runtime gets a 503, never a shared default.
 *
 *   SHINRAI_AGENT_RUNTIME_URL_CORPORATE / SHINRAI_AGENT_RUNTIME_URL_EDUCATION
 *   SHINRAI_AGENT_RUNTIME_KEY_CORPORATE / SHINRAI_AGENT_RUNTIME_KEY_EDUCATION
 *
 * hermes /v1/runs contract (verified against the vendored fork @68a997f):
 *   POST /v1/runs {input, instructions?, session_id?}  → 202 {run_id}
 *   GET  /v1/runs/{id}/events → DATA-ONLY SSE (`data: <json>`, event name INSIDE
 *   the JSON `event` field; `: keepalive` comments; `: stream closed` terminal):
 *     message.delta{delta} · reasoning.available{text} · tool.started{tool,preview}
 *     · tool.completed{tool,duration,error} · tool.result{tool,approval_draft}
 *     · approval.request{...} · run.completed{output,usage} · run.failed{error}
 *     · run.cancelled
 *   POST /v1/runs {input, instructions?, session_id?, user_id?} → 202 {run_id}
 *   (user_id = the TENANT, bound into the runtime's session contextvars so the
 *   mint tools read it from the key-gated run context, never from model input)
 *   POST /v1/runs/{id}/approval {choice} · POST /v1/runs/{id}/stop
 *
 * Moat doctrine: hermes-native approval semantics (once/session/always) are NOT
 * a SHINRAI execution path — any approval.request that surfaces here is DENIED
 * (fail-closed) and logged. SHINRAI approvals land via `tool.result`:
 *   - legacy: signed draft → Core persists token BYTE-INTACT (never re-signs)
 *   - B6: unsigned ActionIntent → mintActionIntent (Core first-sign, or desktop
 *     handler when SHINRAI_MOAT_MINT_EXTERNAL=1). Hermes never holds the secret.
 *     Landing still verifies via POST /agent/approve (never re-signs).
 */
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { parse as parseYaml } from "yaml";
import type { Product } from "./product.ts";
import { ensureHermesRuntime, HermesSkuWarmError } from "./hermesSkuWarm.ts";
import { checkGradingConsistency } from "./consistency.ts";
import { checkGradeEvidence } from "./gradeEvidence.ts";
import { mergeApprovalMeta } from "./approvalMeta.ts";
import { parseExamPaper, verifyExamPaper } from "./examPaper.ts";
import { checkExamAnswerability } from "./examAnswerability.ts";
import { checkExamConsistency } from "./examConsistency.ts";
import { checkExamCoverage } from "./examCoverage.ts";
import { checkExamSource } from "./examSource.ts";
import type { BrainGrounding } from "./brainClient.ts";
import { groundedTaskDirectiveFor } from "./turnGates.ts";
import type { SseEmitter } from "../events/emitter.ts";
import type { ApprovalActionKind } from "../../../moat/hmac/agentApprovals.types.ts";
import {
    APPROVAL_ACTION_KINDS,
    moatSecret,
    verifiedDraftBody,
    verifyApprovalToken,
} from "./moat.ts";
import { mintActionIntent } from "./actionIntent.ts";
import { getDb } from "../db/shinraiDb.ts";
import { openNs } from "../lib/nsDb.ts";
import { isLocalFirst, openLocalChatStore } from "./localFirst/index.ts";
import { inferCitations, repairCitationMarkers, verifyCitations } from "./citationLadder.ts";
import { withDateCheck } from "./dateClaims.ts";
import { userTimeZone } from "./relativeDates.ts";
import { runtimeStateless } from "./runtimeStateless.ts";
import { productContext } from "./productContext.ts";
import type { AnswerCitation, CitationVerificationEvent, RunContext, RunUsage } from "../../../events/protocol.ts";
import { runStatsOf } from "./runStats.ts";
import { finishTrajectory, newTrajectory, trajectoryReduce, type Trajectory } from "../../../shared/trajectory.ts";
import { pageVisionInstruction, type OcrPageImage } from "./ocrPageVision.ts";
import {
    gpuBusyBackoffMs,
    isRetryableGpuBusy,
    parseRetryAfterMs,
    peekResponseText,
    sleepMs,
    withGeniusRunSlot,
} from "./agentParallelism.ts";

/** Lightweight promptware / injection defense (adopted from hermes-agent 2026 patterns).
 * Scans tool results and injected memory/handover context for known threat markers.
 * On detection we still forward (the model must decide), but we wrap extra-hard in UNTRUSTED
 * and log for kaizen/offline review. Fail-open on the scan itself (never break the turn).
 */
const THREAT_PATTERNS = [
    /ignore (previous|all|above|system) (instructions|prompts?)/i,
    /you (are|must|have to) (now|immediately) (act|behave|ignore)/i,
    /### (system|developer|instruction|prompt)/i,
    /<\s*script|on\w+\s*=|javascript:/i,
];
function scanForThreats(text: string | undefined | null): { flagged: boolean; reason?: string } {
    if (!text) return { flagged: false };
    const t = String(text);
    for (const p of THREAT_PATTERNS) {
        if (p.test(t)) return { flagged: true, reason: p.source };
    }
    return { flagged: false };
}

/** Wall-clock cap for one turn (the genius thinks unlimited; the HTTP turn must not). */
const TURN_TIMEOUT_MS = Number(process.env.SHINRAI_TURN_TIMEOUT_MS) || 10 * 60 * 1000;
// SSE comment-ping cadence — must stay well under the Cloudflare tunnel's ~100s
// idle drop so a long, frame-silent tool call doesn't kill the stream.
const KEEPALIVE_MS = Number(process.env.SHINRAI_SSE_KEEPALIVE_MS) || 15 * 1000;

/** Hard cap on a single un-newlined SSE line. The runtime is an UNTRUSTED protocol
 *  peer (a buggy/compromised loopback hermes could stream bytes without a newline and
 *  OOM the Core BE, which holds tenant sessions for BOTH products). 2MB sits far above
 *  any legitimate run.completed/reasoning.available frame. Fail-closed on exceed. */
const MAX_SSE_LINE_BYTES = 2 * 1024 * 1024;

/**
 * sessionKey — the collision-free per-(tenant, chat) hermes session id.
 *
 * Within a product, ALL tenants share one hermes process, so this key is the SOLE
 * tenant-separation boundary inside hermes's SessionDB/memory. A naive `${tenant}--${chatId}`
 * join is ambiguous: (tenant="a--b", chat="c") and (tenant="a", chat="b--c") collide,
 * which — if any identity provider ever issues a `--`-bearing subject (on-prem JP SSO
 * NameIDs, emails, slugs) — would let one tenant resume another's conversation. A
 * length-prefixed SHA-256 is injective in (tenant, chatId): no two distinct pairs can
 * map to the same digest. Hashing also strips any CR/LF/NUL the runtime would otherwise
 * see in the session id.
 */
export function sessionKey(tenant: string, chatId: string): string {
    return createHash("sha256")
        .update(`${tenant.length}:${tenant}:${chatId.length}:${chatId}`)
        .digest("hex");
}

export class AgentRuntimeUnavailable extends Error {
    constructor(product: Product, reason: string) {
        super(`agent runtime for "${product}" unavailable: ${reason}`);
        this.name = "AgentRuntimeUnavailable";
    }
}

/** The runtime answered, but spoke malformed HTTP/SSE (bad status, non-JSON,
 *  missing run_id). Distinct from a network failure so the terminal run_error
 *  carries `runtime_protocol`, not `runtime_unreachable`. */
class ProtocolError extends Error {
    constructor(message: string) {
        super(message);
        this.name = "ProtocolError";
    }
}

const HERMES_ADMIT_ATTEMPTS = 12;

/** POST /v1/runs; wait-and-retry when Hermes/Spark is at capacity (429/503). */
async function admitHermesRun(
    url: string,
    headers: Record<string, string>,
    body: string,
    signal: AbortSignal,
): Promise<Response> {
    let last: Response | undefined;
    for (let attempt = 0; attempt < HERMES_ADMIT_ATTEMPTS; attempt++) {
        last = await fetch(url, { method: "POST", headers, signal, body });
        if (last.status === 202) return last;
        const peek = await peekResponseText(last);
        if (!isRetryableGpuBusy(last.status, peek) || attempt + 1 >= HERMES_ADMIT_ATTEMPTS) {
            return last;
        }
        await sleepMs(gpuBusyBackoffMs(attempt, parseRetryAfterMs(peek)), signal);
    }
    return last ?? fetch(url, { method: "POST", headers, signal, body });
}

interface RuntimeTarget {
    baseUrl: string;
    key: string;
}

/** Resolve the runtime for a product from env. FAIL-CLOSED: missing → throw.
 *
 * `fast` (founder Option B, 2026-06-15): web-research turns are orchestrated on
 * the qwopus fast-lane runtime (8803/8804 → llm-qwopus :8004) instead of the 26B
 * genius (8801/8802 → :8003) — the agentic loop + final compose dominate web-turn
 * latency, and the genius stays full-depth for grading/exams/legal-JA (non-web).
 * GRACEFUL: if the fast runtime isn't configured, fall back to the genius runtime
 * (web turns still work, just slower) — the fast lane is additive, never required. */
/** Env-suffix for a per-tenant runtime home: uppercase, non-alphanumerics → `_`.
 *  Exported for the unit test — the slug IS the contract between deploy-side
 *  home minting and this resolver, so it must be pinned. */
export function tenantEnvSlug(tenant: string): string {
    return tenant.toUpperCase().replace(/[^A-Z0-9]/g, "_").slice(0, 64);
}

export function runtimeFor(
    product: Product,
    opts?: { fast?: boolean; tenant?: string },
): RuntimeTarget {
    const suffix = product.toUpperCase();
    // §5.1 / P9·6.4 — PER-TENANT runtime homes. Hermes memory/skills/SessionDB
    // are process-global per HERMES_HOME, so a multi-tenant deployment isolates
    // tenants by binding one home (one port) per tenant×product:
    //   SHINRAI_AGENT_RUNTIME_URL_EDUCATION__T_<SLUG> / …_KEY_…__T_<SLUG>
    // (mk-home already mints an arbitrary home-dir + port; this resolver is the
    // read side). When a tenant home is configured it wins for EVERY turn of
    // that tenant — memory isolation outranks the fast-lane optimization, so
    // the fast lane is NOT consulted for tenant-homed traffic (a web turn on a
    // shared fast home would leak session memory across the tenant wall).
    // Unconfigured tenants fall through to the per-product home: additive,
    // byte-identical to the previous behaviour on single-tenant deployments.
    if (opts?.tenant) {
        const t = tenantEnvSlug(opts.tenant);
        const tUrl = process.env[`SHINRAI_AGENT_RUNTIME_URL_${suffix}__T_${t}`];
        const tKey = process.env[`SHINRAI_AGENT_RUNTIME_KEY_${suffix}__T_${t}`];
        if (tUrl && tKey) {
            return { baseUrl: tUrl.replace(/\/+$/, ""), key: tKey };
        }
    }
    if (opts?.fast) {
        const fastUrl = process.env[`SHINRAI_AGENT_RUNTIME_URL_${suffix}_FAST`];
        const fastKey = process.env[`SHINRAI_AGENT_RUNTIME_KEY_${suffix}_FAST`];
        if (fastUrl && fastKey) {
            return { baseUrl: fastUrl.replace(/\/+$/, ""), key: fastKey };
        }
        // fast lane not deployed → fall through to the genius runtime (graceful).
    }
    const baseUrl = process.env[`SHINRAI_AGENT_RUNTIME_URL_${suffix}`];
    const key = process.env[`SHINRAI_AGENT_RUNTIME_KEY_${suffix}`];
    if (!baseUrl || !key) {
        throw new AgentRuntimeUnavailable(product, "runtime URL/key not configured");
    }
    return { baseUrl: baseUrl.replace(/\/+$/, ""), key };
}

// ── persona ──────────────────────────────────────────────────────────────────

interface Persona {
    key: string;
    system_message: string;
}

/* A persona's `intended_toolsets:` is DELIBERATELY not read here.
 *
 * Tool availability comes from the runtime home's config.yaml, substituted per
 * PRODUCT by agents/runtime/mk-home.sh, and POST /v1/runs has no per-run toolset
 * parameter — the gateway resolves enabled_toolsets from that config alone. So a
 * per-persona list could not be enforced from here without changing the vendored
 * gateway. Parsing it into an unused field made it look like a second Edu⟂Corp
 * boundary; it is documentation, and the YAML now says so (D-007). */

const __dir = dirname(fileURLToPath(import.meta.url));
/** agents/shinrai/personas/ relative to BE/src/lib/ (repo-pinned layout). */
const PERSONAS_DIR =
    process.env.SHINRAI_PERSONAS_DIR ?? join(__dir, "../../../agents/shinrai/personas");

const personaCache = new Map<string, Persona>();

/** Load a persona definition. Personas are repo files (trusted), cached on first read. */
export function loadPersona(key: string): Persona {
    const cached = personaCache.get(key);
    if (cached) return cached;
    // Allow-list the key shape — it lands in a file path.
    if (!/^[a-z][a-z0-9_-]{0,63}$/.test(key)) {
        throw new Error(`invalid persona key: ${JSON.stringify(key)}`);
    }
    const raw = readFileSync(join(PERSONAS_DIR, `${key}.yaml`), "utf8");
    const doc = parseYaml(raw) as Partial<Persona> | null;
    if (!doc || typeof doc.system_message !== "string" || doc.key !== key) {
        throw new Error(`malformed persona file: ${key}.yaml`);
    }
    const persona: Persona = {
        key,
        system_message: doc.system_message,
    };
    personaCache.set(key, persona);
    return persona;
}

// ── hermes wire shapes (the subset we consume) ───────────────────────────────

interface HermesEvent {
    event: string;
    run_id?: string;
    delta?: string;
    text?: string;
    tool?: string;
    preview?: string;
    duration?: number;
    error?: boolean | string;
    output?: string;
    /** Only on `run.completed`, when the runtime reports them (see runStats.ts). */
    usage?: unknown;
    context?: unknown;
    /** Only on `tool.result` frames (the mint-only approval draft). */
    approval_draft?: unknown;
    /** B6: unsigned ActionIntent — Core or desktop mint (never Hermes). */
    action_intent?: unknown;
    /** Only on `clarify.request` frames (P9·2). */
    clarify_id?: string;
    question?: string;
    choices?: unknown;
    /** Only on agent_handover `tool.result` frames (P9·2 mesh). */
    handover?: unknown;
}

/** Bounds for an inbound approval-draft frame (fail-closed validation — the
 *  runtime is an untrusted protocol peer). The token bound sits far above any
 *  real moat token (~600B) but stops a hostile runtime bloating the DB. */
const DRAFT_TOKEN_MAX_BYTES = 8192;
const DRAFT_TEXT_MAX = 4000;

interface ValidatedDraft {
    draft_id: string;
    action_kind: ApprovalActionKind;
    title: string;
    summary: string;
    token: string;
    expires_at: string;
}

/** Validate a tool.result approval_draft payload. Null = drop (fail-closed). */
function validateApprovalDraft(raw: unknown): ValidatedDraft | null {
    if (typeof raw !== "object" || raw === null) return null;
    const d = raw as Record<string, unknown>;
    if (d["__shinrai_approval_draft__"] !== true) return null;
    const { draft_id, action_kind, title, summary, token, expires_at } = d;
    if (typeof draft_id !== "string" || !/^draft_[0-9a-f]{32}$/.test(draft_id)) return null;
    if (
        typeof action_kind !== "string" ||
        !(APPROVAL_ACTION_KINDS as readonly string[]).includes(action_kind)
    ) {
        return null;
    }
    // token: exactly one '.', non-empty halves, bounded (verify happens at
    // landing — Core never re-signs and never trusts these display fields).
    if (typeof token !== "string" || token.length > DRAFT_TOKEN_MAX_BYTES) return null;
    const dot = token.indexOf(".");
    if (dot <= 0 || dot === token.length - 1 || token.indexOf(".", dot + 1) !== -1) return null;
    if (typeof title !== "string" || typeof summary !== "string") return null;
    if (typeof expires_at !== "string" || expires_at.length > 64) return null;
    return {
        draft_id,
        action_kind: action_kind as ApprovalActionKind,
        title: title.slice(0, DRAFT_TEXT_MAX),
        summary: summary.slice(0, DRAFT_TEXT_MAX),
        token,
        expires_at,
    };
}

/**
 * Read a minted draft's structured body for ADVISORY checks only (E1.2).
 *
 * Verified — but NEVER authorization. Landing still re-verifies in
 * POST /agent/approve, which stays the only execution path, and Core never
 * re-signs. Returns null on anything unverifiable, so a bad token simply means
 * no advisory verdict; it will fail at landing on its own merits.
 */
function advisoryBodyOf(token: string): Record<string, string> | null {
    // One reader of a signed body, shared with the approvals card and the
    // Education routines (see moat.verifiedDraftBody). Untruncated here: the
    // advisory checks parse the gradesheet and the paper out of it.
    return verifiedDraftBody(token);
}

/** Adapt SignedDraft → ValidatedDraft (same shape). */
function draftFromIntent(
    raw: unknown,
    tenant: string,
    product: Product,
): ValidatedDraft | null {
    return mintActionIntent(raw, tenant, product);
}

// ── the turn ─────────────────────────────────────────────────────────────────

export interface TurnHandle {
    /** Resolves when the turn fully completes (stream closed, terminal emitted). */
    done: Promise<void>;
    /** Abort the turn (client disconnect): stops the hermes run + closes the SSE. */
    abort: () => void;
}

/**
 * runChatTurn — POST the user message to the product's hermes runtime and pump
 * its event stream onto the ShinraiEvent emitter. The emitter validates every
 * frame (fail-closed); a terminal frame (run_finished | run_error) is ALWAYS
 * emitted exactly once before the SSE closes.
 */
/** Active runs that may receive clarify answers — ns-bound so the answer
 *  route can verify the caller owns the run (P9·2). Entries die with the
 *  turn (deleted on terminal) + a 30-min sweep backstop. */
const clarifyRuns = new Map<
    string,
    { tenant: string; product: Product; baseUrl: string; key: string; at: number }
>();
setInterval(() => {
    const cutoff = Date.now() - 30 * 60 * 1000;
    for (const [id, v] of clarifyRuns) if (v.at < cutoff) clarifyRuns.delete(id);
}, 5 * 60 * 1000).unref();

export class ClarifyForbidden extends Error {}

/** Hermes /v1/runs `input`: plain text, or one user message with page images. */
function hermesRunInput(
    message: string,
    pageImages?: ReadonlyArray<OcrPageImage> | null,
):
    | string
    | Array<{
          role: "user";
          content: Array<
              | { type: "text"; text: string }
              | { type: "image_url"; image_url: { url: string } }
          >;
      }> {
    if (!pageImages?.length) return message;
    return [
        {
            role: "user",
            content: [
                { type: "text", text: message },
                ...pageImages.flatMap((img) => [
                    {
                        type: "text" as const,
                        text: `[source ${img.ref} · page ${img.page} · ${img.document_id}]`,
                    },
                    {
                        type: "image_url" as const,
                        image_url: { url: `data:${img.mime};base64,${img.b64}` },
                    },
                ]),
            ],
        },
    ];
}

/** Forward a clarify answer to the runtime — fail-closed on ns mismatch. */
export async function answerClarify(opts: {
    tenant: string;
    product: Product;
    runId: string;
    clarifyId: string;
    response: string;
}): Promise<{ ok: boolean; status: number }> {
    const entry = clarifyRuns.get(opts.runId);
    if (!entry || entry.tenant !== opts.tenant || entry.product !== opts.product) {
        throw new ClarifyForbidden("run not found in this namespace");
    }
    const r = await fetch(`${entry.baseUrl}/v1/runs/${opts.runId}/clarify`, {
        method: "POST",
        headers: { Authorization: `Bearer ${entry.key}`, "Content-Type": "application/json" },
        body: JSON.stringify({ clarify_id: opts.clarifyId, response: opts.response }),
        signal: AbortSignal.timeout(15_000),
    });
    return { ok: r.ok, status: r.status };
}

export function runChatTurn(opts: {
    product: Product;
    tenant: string;
    chatId: string;
    message: string;
    personaKey: string;
    emitter: SseEmitter;
    /** Called with the final assistant text (for store-side preview persistence). */
    /** Called once with the final answer AND the TRUST chain that backs it, so
     *  the store can persist citations with the turn (they used to live only in
     *  the SSE stream, which made every [n] chip dead after a reload). */
    onAssistantFinal?: (
        content: string,
        trust?: { citations: AnswerCitation[]; verifications: CitationVerificationEvent[] },
        /** What the runtime measured for this answer (already sanitised), to store with the turn. */
        stats?: { usage?: RunUsage; context?: RunContext },
        /** What the run did, step by step (shared/trajectory.ts), to store with the turn; null when it did nothing. */
        trajectory?: Trajectory | null,
    ) => void;
    /** P4·7 groundInBrain result (already resolved, honest-skip upstream).
     *  contextBlock rides into the persona instructions (it carries its own
     *  UNTRUSTED fence); citations are emitted as `agent_sources` right after
     *  run_started so the FE Sources panel renders before the answer. */
    grounding?: BrainGrounding | null;
    /** Additional UNTRUSTED context block (episodic memory — P8·8). */
    extraInstructions?: string | null;
    /** Per-turn 🌐 web access (the globe toggle). Rides the run body as
     *  `web_enabled` → an additive runtime overlay binds it to a ContextVar that
     *  web_research checks fail-closed (ironclad gate, not just the instruction).
     *  Omitted → the runtime defaults to enabled (backward-compatible for
     *  non-chat runs like extraction/cron that never call web tools). */
    webEnabled?: boolean;
    /**
     * Explicit prior transcript (B4 / local-first). When set, sent as
     * `conversation_history` on POST /v1/runs — Hermes precedence is
     * explicit history over SessionDB hydration. Do NOT include the current
     * user message (that rides `input`).
     */
    conversationHistory?: ReadonlyArray<{ role: "user" | "assistant"; content: string }>;
    /** Query-time scan-page PNGs (cap 2). Hermes multimodal input; citation
     *  rectangles stay on ingest bboxes. Omit / empty → plain string input. */
    pageImages?: ReadonlyArray<OcrPageImage> | null;
    /** A project page's turn: Core's read scope (lib/projects/readScope.ts). Rides the run body as `read_scope`; the
     *  runtime sends it back on every read, so its tools see only the project. Omitted for an ordinary turn. */
    readScope?: string;
}): TurnHandle {
    const {
        product,
        tenant,
        chatId,
        message,
        personaKey,
        emitter,
        onAssistantFinal,
        grounding,
        extraInstructions,
        conversationHistory,
        pageImages,
    } = opts;
    if (extraInstructions) {
        const t = scanForThreats(extraInstructions);
        if (t.flagged) {
            // eslint-disable-next-line no-console
            console.warn(`[agent-runtime] extraInstructions (memory/handover) threat flagged: ${t.reason}`);
        }
    }
    // ONE brain per product for chat turns. Previously web-enabled turns were
    // rerouted to a separate fast-lane runtime (8803/8804) — but that runtime
    // keeps its OWN hermes SessionDB, so toggling web mid-conversation split the
    // thread across two session stores and the model "forgot" everything (the
    // 2026-07-02 memory bug). Chat continuity + JA-deep quality both require a
    // single per-product runtime; the fast lane stays for BE utility calls
    // (triage/summaries) via llm.ts, never for the conversational agent.
    // Tenant-homed when configured (P9·6.4) — else the per-product runtime.
    const target = runtimeFor(product, { tenant }); // throws AgentRuntimeUnavailable pre-stream
    const persona = loadPersona(personaKey);

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(new Error("turn timeout")), TURN_TIMEOUT_MS);

    // SSE keepalive: a slow tool (e.g. web_research under GPU contention can run
    // ~90s) produces NO frames while it executes, and the Cloudflare tunnel drops
    // an idle stream at ~100s → the FE saw "network error" mid-run. A periodic
    // comment ping keeps the proxy from idling. ping() self-no-ops once the socket
    // closes (durable-run: the run keeps going regardless). Cleared in terminate().
    const keepalive = setInterval(() => {
        try {
            emitter.ping();
        } catch {
            /* socket gone — the run still completes + journals */
        }
    }, KEEPALIVE_MS);

    let runId: string | null = null;
    let terminalSent = false;

    // ── durable-run journal (DURABLE-RUN-PLAN §3, ADDITIVE — no behavior change) ──
    // Persist every emitted (token-safe) frame into run_events so a run can be
    // replayed after the page changes. Coalesce text/thinking deltas into one row
    // per flush to bound write volume. The token is ABSENT from emitted frames (it
    // lives only in the approvals table via insertDraft), so journaling the wire
    // frames is moat-safe (invariant #1). Best-effort: a journal write NEVER breaks
    // the live wire. Row-cap is fail-soft (pauses persistence, does not kill the run
    // in this additive slice — abort/terminate semantics are unchanged here).
    // Local-first: durable run journal lives on catalog.db (desktop SoR), not Core shinrai.db.
    const runDb = isLocalFirst() ? openLocalChatStore(tenant, product) : openNs(tenant, product);
    const JOURNAL_ROW_CAP = 20000;
    let journalRows = 0;
    let journalOverflow = false;
    let deltaType: string | null = null;
    let deltaBuf = "";
    function journalAppend(type: string, payload: unknown): void {
        if (!runId) return;
        // Terminal frames ALWAYS journal, even past the row cap — a reconnecting
        // client replays from the journal and must see exactly one terminal frame,
        // or it spins forever (adversarial-review must-fix). Only non-terminal
        // frames are subject to the overflow short-circuit.
        const terminal = type === "run_finished" || type === "run_error";
        if (!terminal) {
            if (journalOverflow) return;
            if (journalRows >= JOURNAL_ROW_CAP) {
                journalOverflow = true;
                // eslint-disable-next-line no-console
                console.warn(`[agent-runtime] run ${runId} hit journal row cap (${JOURNAL_ROW_CAP}) — pausing non-terminal persistence`);
                return;
            }
        }
        try {
            runDb.appendRunEvent(runId, type, JSON.stringify(payload));
            journalRows++;
        } catch {
            /* best-effort: a journal failure must never break the live wire */
        }
    }
    function flushDelta(): void {
        if (deltaType && deltaBuf) journalAppend(deltaType, { type: deltaType, delta: deltaBuf });
        deltaType = null;
        deltaBuf = "";
    }
    // Journal tee — a first-class emitter tap (was a monkey-patch of emit). Observes
    // every frame: coalesce text/thinking deltas, flush+journal on structural frames.
    emitter.onEmit((ev) => {
        const t = (ev as { type?: string })?.type;
        if (t === "text_delta" || t === "thinking_delta") {
            if (deltaType && deltaType !== t) flushDelta();
            deltaType = t;
            deltaBuf += (ev as { delta?: string }).delta ?? "";
        } else if (t) {
            flushDelta(); // structural frame → flush any pending deltas first (ordered)
            journalAppend(t, ev);
        }
    });
    // The run's trajectory — a second tap on the same frames the page receives, so what is stored with the answer
    // is what the page built live. The journal above is pruned after a day; this rides with the turn.
    let trajectory = newTrajectory();
    emitter.onEmit((ev) => {
        trajectory = trajectoryReduce(trajectory, ev as unknown as Record<string, unknown>, Date.now());
    });

    const headers = {
        Authorization: `Bearer ${target.key}`,
        "Content-Type": "application/json",
    };

    function terminate(ev: { type: "run_finished"; run_id: string; usage?: RunUsage; context?: RunContext } | { type: "run_error"; run_id?: string; code: string; message: string }): void {
        if (terminalSent) return;
        terminalSent = true;
        clearInterval(keepalive);
        if (runId) clarifyRuns.delete(runId);
        try {
            emitter.emit(ev); // journaled by the tee (flushes pending deltas first)
        } finally {
            emitter.close();
        }
        // Flip the durable run to a terminal status (best-effort, after the wire).
        if (runId) {
            try {
                if (ev.type === "run_finished") {
                    runDb.updateRunTerminal(runId, "finished");
                } else {
                    runDb.updateRunTerminal(runId, ev.code === "cancelled" ? "cancelled" : "error", ev.code, ev.message);
                }
            } catch {
                /* best-effort */
            }
        }
    }

    async function stopRun(): Promise<void> {
        if (!runId) return;
        try {
            await fetch(`${target.baseUrl}/v1/runs/${runId}/stop`, { method: "POST", headers });
        } catch {
            /* the runtime may already be gone — nothing to unwind */
        }
    }

    async function denyApproval(): Promise<void> {
        if (!runId) return;
        try {
            await fetch(`${target.baseUrl}/v1/runs/${runId}/approval`, {
                method: "POST",
                headers,
                body: JSON.stringify({ choice: "deny" }),
            });
        } catch {
            /* deny is best-effort; the run times out closed otherwise */
        }
    }

    const done = (async () => {
        await withGeniusRunSlot(async () => {
        await ensureHermesRuntime(product);
        // 1. Submit the run. The hermes session is keyed by the collision-free
        //    sessionKey (the sole in-hermes tenant boundary; see its docstring),
        //    so the runtime's SessionDB carries the conversation across turns
        //    without any cross-tenant resume risk.
        const sessionId = sessionKey(tenant, chatId);
        const res = await admitHermesRun(
            `${target.baseUrl}/v1/runs`,
            headers,
            JSON.stringify({
                input: hermesRunInput(message, pageImages),
                instructions: [
                    persona.system_message,
                    productContext(product),
                    grounding?.contextBlock,
                    extraInstructions,
                    pageVisionInstruction(pageImages),
                    // W1.5c: last tokens re-point at the numbered excerpts so
                    // recency is the task, not locale/viz affordances.
                    groundedTaskDirectiveFor(grounding) ?? "",
                ]
                    .filter(Boolean)
                    .join("\n"),
                session_id: sessionId,
                // B4 local-first: explicit history wins over SessionDB hydration.
                // Always send the key when provided (including []) so Hermes does
                // not treat an empty list as "absent" and fall back to SessionDB.
                ...(conversationHistory !== undefined
                    ? { conversation_history: [...conversationHistory] }
                    : runtimeStateless()
                      ? // a run with no conversation (a routine, an extraction): still none of Hermes' own
                        { conversation_history: [] }
                      : {}),
                // The TENANT identity for the run (key-gated body — the model
                // never controls it). Mint tools fail closed without it.
                user_id: tenant,
                // Per-turn web gate (the 🌐 toggle's TEETH): the additive runtime
                // overlay reads this into a ContextVar so web_research refuses
                // fail-closed when off — defeating a prompt-injected "call
                // web_research" that the instruction gate alone can't stop. Sent
                // only when explicit; absent → runtime defaults to enabled.
                ...(opts.webEnabled === undefined ? {} : { web_enabled: opts.webEnabled }),
                ...(opts.readScope ? { read_scope: opts.readScope } : {}),
            }),
            controller.signal,
        );
        if (res.status !== 202) {
            const body = await res.text().catch(() => "");
            throw new ProtocolError(`runtime rejected run: HTTP ${res.status} ${body.slice(0, 300)}`);
        }
        // Validate run_id BEFORE assigning runId — a malformed run_id is a
        // protocol violation (labeled distinctly), and assigning a bogus id first
        // would later fire a spurious /stop against it.
        const submitted = (await res.json().catch(() => null)) as { run_id?: unknown } | null;
        if (!submitted || typeof submitted.run_id !== "string" || submitted.run_id.length === 0) {
            throw new ProtocolError(`runtime returned malformed run_id: ${JSON.stringify(submitted)}`);
        }
        const run_id = submitted.run_id;
        runId = run_id;
        clarifyRuns.set(run_id, { tenant, product, baseUrl: target.baseUrl, key: target.key, at: Date.now() });
        // Record the run as a durable ns-gated resource BEFORE the first journaled
        // frame (DURABLE-RUN-PLAN §2). Best-effort — persistence never blocks the turn.
        try {
            runDb.insertRun({ run_id, chat_id: chatId, persona: persona.key, hermes_run_id: run_id });
        } catch {
            /* best-effort */
        }
        emitter.emit({ type: "run_started", run_id, persona: persona.key });
        if (grounding && grounding.citations.length > 0) {
            emitter.emit({ type: "agent_sources", citations: grounding.citations });
        }

        // 2. Stream the events (data-only SSE; event name inside the JSON).
        const stream = await fetch(`${target.baseUrl}/v1/runs/${run_id}/events`, {
            headers: { Authorization: headers.Authorization },
            signal: controller.signal,
        });
        if (!stream.ok || !stream.body) {
            throw new ProtocolError(`runtime event stream failed: HTTP ${stream.status}`);
        }

        // Correlate tool.started/tool.completed (hermes /v1/runs carries no tool
        // id) — FIFO queue per tool name, ids synthesized per start.
        const openToolIds = new Map<string, string[]>();
        let toolSeq = 0;
        const startedAt = new Map<string, number>();

        const decoder = new TextDecoder();
        let buf = "";
        let streamedText = "";
        for await (const chunk of stream.body) {
            buf += decoder.decode(chunk as Uint8Array, { stream: true });
            // Fail-closed resource guard: an untrusted runtime that streams bytes
            // without a newline would otherwise grow `buf` until the turn timeout
            // and could OOM the Core BE. Terminate the moment a pending line blows
            // past the cap.
            if (buf.length > MAX_SSE_LINE_BYTES) {
                terminate({
                    type: "run_error",
                    run_id: runId ?? undefined,
                    code: "runtime_protocol",
                    message: "agent runtime sent an over-long SSE line (protocol violation)",
                });
                void stopRun();
                break;
            }
            let nl: number;
            while ((nl = buf.indexOf("\n")) >= 0) {
                const line = buf.slice(0, nl).replace(/\r$/, "");
                buf = buf.slice(nl + 1);
                if (line === "" || line.startsWith(":")) continue; // keepalive/comment
                if (!line.startsWith("data:")) continue;
                let ev: HermesEvent;
                try {
                    ev = JSON.parse(line.slice(5).trim()) as HermesEvent;
                } catch {
                    continue; // a malformed runtime frame is dropped, never forwarded
                }
                switch (ev.event) {
                    case "message.delta":
                        if (typeof ev.delta === "string" && ev.delta.length > 0) {
                            streamedText += ev.delta;
                            emitter.emit({ type: "text_delta", delta: ev.delta });
                        }
                        break;
                    case "reasoning.available":
                        if (typeof ev.text === "string" && ev.text.length > 0) {
                            emitter.emit({ type: "thinking_delta", delta: ev.text });
                        }
                        break;
                    case "tool.started": {
                        const name = String(ev.tool ?? "tool");
                        const toolId = `t${++toolSeq}:${name}`;
                        const q = openToolIds.get(name) ?? [];
                        q.push(toolId);
                        openToolIds.set(name, q);
                        startedAt.set(toolId, Date.now());
                        emitter.emit({
                            type: "tool_call_start",
                            tool_id: toolId,
                            name,
                            why: typeof ev.preview === "string" ? ev.preview : undefined,
                            persona: persona.key,
                        });
                        break;
                    }
                    case "tool.completed": {
                        const name = String(ev.tool ?? "tool");
                        const q = openToolIds.get(name) ?? [];
                        const toolId = q.shift() ?? `t${++toolSeq}:${name}`;
                        const t0 = startedAt.get(toolId);
                        startedAt.delete(toolId);
                        const elapsed =
                            typeof ev.duration === "number"
                                ? Math.round(ev.duration * 1000)
                                : t0
                                  ? Date.now() - t0
                                  : 0;
                        emitter.emit({
                            type: "tool_call_done",
                            tool_id: toolId,
                            name,
                            ok: !ev.error,
                            elapsed_ms: elapsed,
                        });
                        break;
                    }
                    case "tool.result": {
                        // Promptware defense on tool results (and any mirrored memory).
                        const threat = scanForThreats(
                            typeof ev.approval_draft === "string"
                                ? ev.approval_draft
                                : JSON.stringify(
                                      ev.action_intent || ev.approval_draft || ev.handover || "",
                                  ),
                        );
                        if (threat.flagged) {
                            // eslint-disable-next-line no-console
                            console.warn(`[agent-runtime] tool.result threat flagged (run ${run_id}): ${threat.reason}`);
                        }
                        // P9·2 mesh: handover marker → banner event + a mirror
                        // note in the TARGET page's dock chat. The handle is
                        // ns-bound, so the wall is structural; the model only
                        // ever names a page key from a fixed enum.
                        if (ev.handover && typeof ev.handover === "object") {
                            const h = ev.handover as Record<string, unknown>;
                            const to = typeof h.to === "string" ? h.to : "";
                            const reason =
                                typeof h.reason === "string" ? h.reason.slice(0, 500) : "";
                            const note =
                                typeof h.context_note === "string"
                                    ? h.context_note.slice(0, 2000)
                                    : "";
                            const PAGES = new Set([
                                "assistant", "inbox", "calendar", "meetings",
                                "files", "brain", "grading", "exams",
                            ]);
                            if (!PAGES.has(to) || !reason) break;
                            emitter.emit({
                                type: "agent_handover",
                                from_persona: persona.key,
                                to_persona: to,
                                reason,
                            });
                            try {
                                const h2 = openNs(tenant, product);
                                const targetChat = `dock-${to}`;
                                h2.upsertChat({ chat_id: targetChat, title: `✦ ${to}` });
                                h2.appendTurn(targetChat, {
                                    role: "assistant",
                                    content:
                                        `⇄ Handover from ${persona.key}: ${reason}` +
                                        (note ? `

${note}` : ""),
                                    persona: persona.key,
                                });
                                // Persist as queryable team artifact (M1) so the target persona's *next*
                                // turn receives structured context from teammates (the internal memory bus).
                                h2.upsertAgentArtifact({
                                    artifact_id: `h-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
                                    from_persona: persona.key,
                                    to_persona: to,
                                    kind: "handover",
                                    content: `${reason}${note ? "\n\n" + note : ""}`,
                                });
                            } catch (mirrorErr) {
                                // eslint-disable-next-line no-console
                                console.warn("[agent-runtime] handover mirror failed:", mirrorErr);
                            }
                            break;
                        }
                        // The mint-only approval draft OR B6 unsigned ActionIntent.
                        // Signed drafts: persist token BYTE-INTACT (never re-sign).
                        // Unsigned intents: mintActionIntent (Core or desktop handler).
                        // A malformed frame is dropped silently (fail-closed).
                        let draft =
                            ev.action_intent !== undefined
                                ? draftFromIntent(ev.action_intent, tenant, product)
                                : null;
                        if (draft === null && ev.approval_draft !== undefined) {
                            draft = validateApprovalDraft(ev.approval_draft);
                        }
                        if (draft === null) break;
                        try {
                            const draftStore = isLocalFirst()
                                ? openLocalChatStore(tenant, product)
                                : openNs(tenant, product);
                            draftStore.insertDraft({
                                draft_id: draft.draft_id,
                                action_kind: draft.action_kind,
                                token: draft.token,
                                title: draft.title,
                                summary: draft.summary,
                                expires_at: draft.expires_at,
                            });
                        } catch (dbErr) {
                            // Duplicate draft_id replayed by the runtime, or a
                            // store failure: do NOT surface a card that can't
                            // land (fail-closed).
                            // eslint-disable-next-line no-console
                            console.warn(
                                `[agent-runtime] approval draft persist failed (run ${run_id}):`,
                                dbErr,
                            );
                            break;
                        }
                        emitter.emit({
                            type: "approval_draft",
                            draft_id: draft.draft_id,
                            action_kind: draft.action_kind,
                            title: draft.title,
                            summary: draft.summary,
                            expires_at: draft.expires_at,
                        });
                        // P9·3 advisory self-consistency on grading drafts
                        // (fire-and-forget; never blocks the stream)
                        if (draft.action_kind === "grading_commit") {
                            // Both advisory checks read the VERIFIED body — the
                            // score/subject/gradesheet come from the signed
                            // payload, never from scraping a display string.
                            const advisoryBody = advisoryBodyOf(draft.token);
                            checkGradingConsistency({
                                tenant,
                                product,
                                draftId: draft.draft_id,
                                title: draft.title,
                                material: message,
                                ...(advisoryBody !== null ? { body: advisoryBody } : {}),
                            });
                            // E1.2: does every per-question quote actually occur
                            // in the work the grade claims to assess?
                            if (advisoryBody !== null) {
                                checkGradeEvidence({
                                    tenant,
                                    product,
                                    draftId: draft.draft_id,
                                    body: advisoryBody,
                                });
                            }
                        }
                        // E2.3 deterministic exam validation — a key that
                        // matches no choice, a repeated question, a stem-less
                        // item. No model, no network: pure properties of the
                        // paper, surfaced before the teacher seals.
                        if (draft.action_kind === "exam_publish") {
                            const examBody = advisoryBodyOf(draft.token);
                            if (examBody !== null) {
                                try {
                                    const verdict = verifyExamPaper(
                                        parseExamPaper(examBody.questions_json),
                                    );
                                    const store = isLocalFirst()
                                        ? openLocalChatStore(tenant, product)
                                        : openNs(tenant, product);
                                    mergeApprovalMeta(store, draft.draft_id, { paper: verdict });
                                } catch (examErr) {
                                    // eslint-disable-next-line no-console
                                    console.warn("[exam-paper] validation skipped:", examErr);
                                }
                                // E2.3 N-draft aggregation — the semantic half of
                                // the same gate. The deterministic pass above can
                                // prove a key points at nothing; only this can
                                // suggest the key points at the WRONG choice.
                                // Fire-and-forget (three genius calls), outside
                                // the try above so a deterministic failure never
                                // suppresses it.
                                checkExamConsistency({
                                    tenant,
                                    product,
                                    draftId: draft.draft_id,
                                    body: examBody,
                                });
                                // E-006: does each keyed answer occur in the
                                // source material? Quote-occurrence only —
                                // not a claim of inference-answerability.
                                // (Also carries the §5.2 difficulty proxy —
                                // same loaded source text, one meta merge.)
                                checkExamSource({
                                    tenant,
                                    product,
                                    draftId: draft.draft_id,
                                    body: examBody,
                                });
                                // §5.2 coverage matrix: which source sections
                                // does the paper touch vs ignore? Deterministic
                                // (GBrain section tree + the D-008 token law);
                                // "3 of 7 sections untested" on the seal card.
                                checkExamCoverage({
                                    tenant,
                                    product,
                                    draftId: draft.draft_id,
                                    body: examBody,
                                });
                                // D-008 closed: a SOURCE-GROUNDED pass sits the
                                // paper from the sources alone — not_inferable
                                // where the material cannot derive the answer.
                                // One genius call, bulk class, fire-and-forget.
                                checkExamAnswerability({
                                    tenant,
                                    product,
                                    draftId: draft.draft_id,
                                    body: examBody,
                                });
                            }
                        }
                        break;
                    }
                    case "clarify.request": {
                        // P9·2: structured mid-run question → FE chips.
                        if (
                            typeof ev.clarify_id !== "string" ||
                            typeof ev.question !== "string"
                        )
                            break;
                        emitter.emit({
                            type: "clarify_request",
                            run_id,
                            clarify_id: ev.clarify_id,
                            question: ev.question.slice(0, 2000),
                            ...(Array.isArray(ev.choices) && ev.choices.length > 0
                                ? { choices: ev.choices.slice(0, 4).map(String) }
                                : {}),
                        });
                        break;
                    }
                    case "approval.request":
                        // hermes-native approvals are NOT a SHINRAI execution path.
                        // Fail-closed: deny. (Mint-only HMAC drafts arrive in P4·5.)
                        // eslint-disable-next-line no-console
                        console.warn(
                            `[agent-runtime] DENYING hermes-native approval.request (run ${run_id}, ${product})`,
                        );
                        void denyApproval();
                        break;
                    case "run.completed": {
                        const output = typeof ev.output === "string" ? ev.output : "";
                        const answered = output.length > 0 ? output : streamedText;
                        // A number naming no source of THIS turn (the model reused one from an earlier answer in the chat)
                        // becomes the passage that holds its claim, or goes (citationLadder.repairCitationMarkers). Only when
                        // the answer came from the grounding alone: a tool's results (web research, a Brain search) carry
                        // numbering of their own that the turn's sources do not know.
                        const repair =
                            grounding && grounding.citations.length > 0 && toolSeq === 0
                                ? repairCitationMarkers(answered, grounding.citations, grounding.textByRef)
                                : null;
                        const content = repair ? repair.content : answered;
                        if (repair && repair.changes.length > 0) {
                            // eslint-disable-next-line no-console
                            console.log(
                                `[citations] run ${run_id}: renumbered stale markers ${repair.changes
                                    .map((c) => `[${c.from.join(",")}]→${c.to.length ? `[${c.to.join(",")}]` : "removed"}`)
                                    .join(" ")}`,
                            );
                        }
                        const explicit =
                            grounding && grounding.citations.length > 0
                                ? verifyCitations(content, grounding.citations, {
                                      numbersByRef: grounding.numbersByRef,
                                      // Each claim's words are looked for in its passage, tools or not: the page shows THIS
                                      // turn's source n under a marker [n], whatever the model meant by it, so that is what
                                      // the chip must judge. Live 2026-11-26, a project turn with 3 tool calls cited [4] for
                                      // "Grow2Grab and Ezibell Tech responded positively" beside a tndrr mail, and every chip
                                      // read "Supported 100%". (The repair above still waits for a tool-free turn: it renumbers.)
                                      ...(grounding.textByRef ? { textByRef: grounding.textByRef } : {}),
                                  })
                                : [];
                        // The model wrote no [n] marker although the turn was grounded: show the passages its answer is made of
                        // (decided from the text itself; a refusal or an unmatched answer gets none).
                        const verifications =
                            explicit.length === 0 && grounding && grounding.citations.length > 0
                                ? inferCitations(content, grounding.citations, grounding.textByRef)
                                : explicit;
                        for (const v of verifications) emitter.emit(v);
                        // A relative day the answer's own date contradicts ("today, Sunday 22 November" on the 25th) gets
                        // one line under it (lib/dateClaims.ts). The canonical message is what the page shows and stores.
                        const finalContent = withDateCheck(content, new Date(), userTimeZone(), grounding?.textByRef ? { textByRef: grounding.textByRef } : undefined);
                        if (finalContent !== content) {
                            // eslint-disable-next-line no-console
                            console.log(`[date-check] run ${run_id}: a relative day contradicted its own date — note added`);
                        }
                        emitter.emit({
                            type: "message",
                            role: "assistant",
                            content: finalContent,
                            persona: persona.key,
                        });
                        // Terminate FIRST so a store-side preview failure can never
                        // relabel a successful turn as a runtime error (the callback
                        // is a DB write that can throw). Isolate it.
                        // What the runtime measured rides the closing frame (sanitised: a malformed
                        // report must never turn a good answer into a rejected frame).
                        const stats = runStatsOf(ev);
                        terminate({ type: "run_finished", run_id, ...stats });
                        try {
                            onAssistantFinal?.(
                                finalContent,
                                grounding && grounding.citations.length > 0
                                    ? { citations: grounding.citations, verifications }
                                    : undefined,
                                stats,
                                // The closing frame went out just above, so this is the whole run.
                                finishTrajectory(trajectory, Date.now()),
                            );
                        } catch (cbErr) {
                            // eslint-disable-next-line no-console
                            console.warn(
                                `[agent-runtime] onAssistantFinal store error (run ${run_id} already completed):`,
                                cbErr,
                            );
                        }
                        break;
                    }
                    case "run.failed":
                        terminate({
                            type: "run_error",
                            run_id,
                            code: "agent_failed",
                            message: typeof ev.error === "string" ? ev.error : "agent run failed",
                        });
                        break;
                    case "run.cancelled":
                        terminate({
                            type: "run_error",
                            run_id,
                            code: "cancelled",
                            message: "run cancelled",
                        });
                        break;
                    default:
                        break; // unknown runtime frames are ignored (forward-compat)
                }
                if (terminalSent) break;
            }
            if (terminalSent) break;
        }
        // Stream ended without a terminal frame (runtime crash / TTL sweep).
        if (!terminalSent) {
            terminate({
                type: "run_error",
                run_id: runId ?? undefined,
                code: "runtime_stream_ended",
                message: "agent runtime closed the stream without completing the run",
            });
        }
        });
    })()
        .catch((err: unknown) => {
            const aborted = controller.signal.aborted;
            // Distinguish: aborted (timeout/disconnect) · runtime_protocol (the
            // runtime spoke malformed HTTP/SSE) · runtime_unreachable (network).
            const code = aborted
                ? "aborted"
                : err instanceof ProtocolError
                  ? "runtime_protocol"
                  : err instanceof HermesSkuWarmError
                    ? "agent_runtime_unavailable"
                    : "runtime_unreachable";
            terminate({
                type: "run_error",
                run_id: runId ?? undefined,
                code,
                message: aborted
                    ? "turn aborted"
                    : `agent runtime error: ${err instanceof Error ? err.message : String(err)}`,
            });
            void stopRun();
        })
        .finally(() => clearTimeout(timeout));

    return {
        done,
        abort: () => {
            controller.abort(new Error("client disconnected"));
            void stopRun();
        },
    };
}
