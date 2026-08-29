/**
 * inferenceSeam.ts — the ONLY way an intelligence runtime reaches the Spark plane.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Lives outside `lib/meetingIntelligence/` and `lib/google/` for the same reason
 * `workspaceSilSeam.ts` lives outside `lib/workspace/`: the architecture fence bans
 * those trees from importing `sparkClient` directly, and a seam is what makes the
 * ban survivable. Runtimes ask for a completion; they never learn a gateway exists.
 *
 * WHAT THIS IS FOR
 * ----------------
 * Email triage/overview, meeting minutes/notes, and Education's advisory
 * exam/grading consistency checks have always bottomed out in `llmComplete()`,
 * which posts to a llama-server `/chat/completions` directly. That works, but it
 * bypasses everything the Spark plane exists to provide: admission control, the
 * KV budget, per-tenant identity, and request accounting. This routes those same
 * calls through the gateway instead — and falls back to the legacy lane whenever
 * the plane is absent, declines the work, or answers unusably.
 *
 * TWO GAPS IN THE GATEWAY, HANDLED HERE RATHER THAN PAPERED OVER
 * -------------------------------------------------------------
 * 1. NO CHAT TEMPLATE. `/v1/generate` takes a raw `prompt`, and the engine forwards
 *    it to llama.cpp `/v1/completions` — the completion endpoint, which applies no
 *    chat template. `llmComplete()` posts to `/chat/completions`, where the server
 *    applies it. Sending our chat-shaped messages through unchanged would hand Gemma
 *    an un-framed prompt and quietly cost output quality — the exact silent-regression
 *    shape AGENTS.md warns about for JA. So the seam RENDERS the template itself, and
 *    only for a model family it recognises. An unrecognised model is not guessed at:
 *    it declines, and the caller gets the legacy lane.
 *
 * 2. NO `response_format`. `/v1/generate` cannot constrain output to JSON, and email
 *    triage/overview depend on `json: true`. The seam asks for JSON in the prompt and
 *    then VERIFIES the answer parses. Unparseable output is treated as a seam failure,
 *    not returned to the caller — a malformed triage verdict is worse than a slower one.
 *
 * FAIL-SOFT IS THE WHOLE CONTRACT. Every path out of here either returns a usable
 * completion or returns null, and null means "use the lane you were using before".
 * Nothing in this module may become a new way for an email to fail to triage.
 */

import {
    sparkConfigured,
    sparkGenerate,
    SparkProductError,
    SparkUnavailable,
    type CoreSparkIdentity,
} from "./sparkClient.ts";
import { coreSparkIdentityFromAuth, SparkIdentityError } from "./sparkIdentity.ts";
import type { LlmMessage, LlmOpts } from "./llm.ts";
import type { Product } from "./product.ts";

/** Surfaces allowed to cross this seam. Named so logs and metrics stay legible. */
export type InferenceSurface =
    | "email.triage"
    | "email.overview"
    | "meeting.minutes"
    | "meeting.notes"
    | "exam.consistency"
    | "exam.answerability"
    | "grading.consistency";

/** Spark WorkloadClass values the seam is allowed to send. */
export type SeamWorkloadClass = "interactive" | "bulk";

/**
 * The namespace a completion belongs to, threaded from the route that already
 * proved it. Optional at every call site on purpose: a caller that cannot supply
 * one gets the legacy lane rather than a shared identity on someone's budget.
 */
export type SeamNs = {
    tenantId: string;
    product?: Product;
    userId?: string;
};

export type SeamRequest = {
    surface: InferenceSurface;
    messages: LlmMessage[];
    /** Mirrors LlmOpts so a call site can pass what it already had. */
    opts?: Pick<LlmOpts, "json" | "maxTokens" | "temperature" | "timeoutMs">;
    /** Namespace of the work. Absent tenant → the seam declines (never a shared identity). */
    tenantId?: string;
    product?: Product;
    userId?: string;
    signal?: AbortSignal;
};

/** Why a call did not run on the plane. Reported, never thrown at a product path. */
export type SeamSkipReason =
    | "disabled"
    | "unconfigured"
    | "no_tenant"
    | "unknown_model_family"
    | "identity_error"
    | "gateway_error"
    | "empty_completion"
    | "json_unparseable";

export type SeamResult =
    | { ok: true; text: string; model: string; requestId: string; tokens: number }
    | { ok: false; reason: SeamSkipReason; detail?: string };

const SPARK_MODEL_ENV = "SHINRAI_SPARK_GENIUS_MODEL";
const ENABLE_ENV = "SHINRAI_INFERENCE_SEAM";

/**
 * Per-surface opt-in, on top of the global flag. Email triage is cheap and
 * high-volume; meeting minutes is correctness-critical JA keigo; Education
 * consistency is fire-and-forget advisory work. Each family has its own
 * switch so a deployment can put one on the plane and hold the others back.
 */
const SURFACE_ENV: Record<InferenceSurface, string> = {
    "email.triage": "SHINRAI_INFERENCE_SEAM_EMAIL",
    "email.overview": "SHINRAI_INFERENCE_SEAM_EMAIL",
    "meeting.minutes": "SHINRAI_INFERENCE_SEAM_MEETINGS",
    "meeting.notes": "SHINRAI_INFERENCE_SEAM_MEETINGS",
    "exam.consistency": "SHINRAI_INFERENCE_SEAM_EDUCATION",
    "exam.answerability": "SHINRAI_INFERENCE_SEAM_EDUCATION",
    "grading.consistency": "SHINRAI_INFERENCE_SEAM_EDUCATION",
};

/**
 * Scheduling class for a surface. User-waiting work (triage, minutes) stays
 * interactive so a stress run cannot starve an inbox render. Fire-and-forget
 * Education checks are bulk: Spark has no "batch" class, and putting 3 exam
 * passes on interactive would be D-010 unfixed.
 */
export function seamWorkloadClass(surface: InferenceSurface): SeamWorkloadClass {
    switch (surface) {
        case "exam.consistency":
        case "exam.answerability":
        case "grading.consistency":
            return "bulk";
        case "email.triage":
        case "email.overview":
        case "meeting.minutes":
        case "meeting.notes":
            return "interactive";
    }
}

function flagOn(name: string, env: NodeJS.ProcessEnv): boolean {
    return (env[name] || "").trim() === "1";
}

/** The Spark alias to generate against. `genius` is what the topology pins. */
export function seamModel(env: NodeJS.ProcessEnv = process.env): string {
    return (env[SPARK_MODEL_ENV] || "").trim() || "genius";
}

/**
 * Whether this surface may cross the seam right now.
 * Global flag AND surface flag AND a configured gateway — all three, fail-closed.
 */
export function seamEnabled(
    surface: InferenceSurface,
    env: NodeJS.ProcessEnv = process.env,
): boolean {
    if (!flagOn(ENABLE_ENV, env)) return false;
    if (!flagOn(SURFACE_ENV[surface], env)) return false;
    return sparkConfigured();
}

// ── chat templates ───────────────────────────────────────────────────────────
//
// Rendered here because the gateway's completion path applies none. Keyed by model
// FAMILY, not alias, so renaming an alias cannot silently change the framing.

type TemplateName = "gemma" | "chatml";

/**
 * Resolve a model reference to a template family, or null when unrecognised.
 *
 * Deliberately conservative: matching is on explicit family markers, and anything
 * unmatched declines rather than defaulting. A wrong template does not error — it
 * degrades output in a way no test would catch, which is the worst failure available
 * here, so "I do not know this model" must stay a first-class answer.
 */
export function templateFor(model: string): TemplateName | null {
    const m = model.trim().toLowerCase();
    if (!m) return null;
    // The topology's `genius` alias pins gemma-4-26b-a4b-qat.
    if (m === "genius" || m.includes("gemma")) return "gemma";
    if (m.includes("qwen") || m.includes("qwopus")) return "chatml";
    return null;
}

/**
 * Gemma has NO system role. The upstream template folds a system prompt into the
 * first user turn; doing anything else (inventing a `<start_of_turn>system`) puts a
 * token sequence in front of the model that it never saw in training.
 */
function renderGemma(messages: LlmMessage[]): string {
    const systems = messages.filter((m) => m.role === "system").map((m) => m.content.trim());
    const rest = messages.filter((m) => m.role !== "system");
    const preamble = systems.filter(Boolean).join("\n\n");

    let out = "";
    let firstUser = true;
    for (const msg of rest) {
        if (msg.role === "user") {
            const body = firstUser && preamble ? `${preamble}\n\n${msg.content}` : msg.content;
            firstUser = false;
            out += `<start_of_turn>user\n${body}<end_of_turn>\n`;
        } else {
            out += `<start_of_turn>model\n${msg.content}<end_of_turn>\n`;
        }
    }
    // A system-only conversation still has to reach the model as a user turn.
    if (rest.length === 0 && preamble) {
        out += `<start_of_turn>user\n${preamble}<end_of_turn>\n`;
    }
    out += "<start_of_turn>model\n";
    return out;
}

function renderChatml(messages: LlmMessage[]): string {
    let out = "";
    for (const msg of messages) {
        out += `<|im_start|>${msg.role}\n${msg.content}<|im_end|>\n`;
    }
    out += "<|im_start|>assistant\n";
    return out;
}

const STOP: Record<TemplateName, string[]> = {
    gemma: ["<end_of_turn>"],
    chatml: ["<|im_end|>"],
};

export function renderPrompt(template: TemplateName, messages: LlmMessage[]): string {
    return template === "gemma" ? renderGemma(messages) : renderChatml(messages);
}

/**
 * The instruction that stands in for `response_format: json_object`.
 *
 * Appended as its own trailing user turn rather than merged into the caller's
 * prompt, so a caller's own wording is never rewritten by the seam.
 */
const JSON_DIRECTIVE =
    "Respond with a single valid JSON object and nothing else. " +
    "No prose, no explanation, no markdown code fence.";

/**
 * Extract a JSON object from a completion, tolerating a stray fence or a leading
 * sentence. Returns null when nothing parses — the caller treats that as a miss and
 * falls back, rather than handing a half-parsed verdict to the product.
 */
export function extractJson(text: string): string | null {
    const trimmed = text.trim();
    if (!trimmed) return null;
    const candidates: string[] = [trimmed];

    const fenced = trimmed.match(/```(?:json)?\s*([\s\S]*?)```/i);
    if (fenced?.[1]) candidates.push(fenced[1].trim());

    const first = trimmed.indexOf("{");
    const last = trimmed.lastIndexOf("}");
    if (first !== -1 && last > first) candidates.push(trimmed.slice(first, last + 1));

    for (const c of candidates) {
        try {
            const parsed: unknown = JSON.parse(c);
            if (parsed && typeof parsed === "object") return c;
        } catch {
            /* try the next shape */
        }
    }
    return null;
}

/**
 * Run one completion on the Spark plane.
 *
 * Returns `{ok:false}` — never throws — for every reason the plane might not serve
 * this call. Callers pair it with their existing `llmComplete()` path:
 *
 *     const viaSeam = await seamComplete({...});
 *     const content = viaSeam.ok ? viaSeam.text : await llmComplete(msgs, opts);
 */
export async function seamComplete(req: SeamRequest): Promise<SeamResult> {
    if (!seamEnabled(req.surface)) {
        return { ok: false, reason: sparkConfigured() ? "disabled" : "unconfigured" };
    }

    // Tenant is the namespace the work belongs to. Spark's token map is keyed by it,
    // and a shared/absent identity would put one tenant's email on another's budget.
    const tenantId = (req.tenantId || "").trim();
    if (!tenantId) return { ok: false, reason: "no_tenant" };

    const model = seamModel();
    const template = templateFor(model);
    if (!template) {
        return { ok: false, reason: "unknown_model_family", detail: model };
    }

    let identity: CoreSparkIdentity;
    try {
        identity = coreSparkIdentityFromAuth({
            tenantId,
            ...(req.userId ? { userId: req.userId } : {}),
            ...(req.product ? { product: req.product } : {}),
        });
    } catch (err) {
        return {
            ok: false,
            reason: "identity_error",
            detail: err instanceof SparkIdentityError ? err.message : "identity rejected",
        };
    }

    const wantJson = req.opts?.json === true;
    const messages = wantJson
        ? [...req.messages, { role: "user" as const, content: JSON_DIRECTIVE }]
        : req.messages;

    const prompt = renderPrompt(template, messages);

    const timeoutMs = req.opts?.timeoutMs;
    const signal =
        req.signal ??
        (typeof timeoutMs === "number" && timeoutMs > 0 ? AbortSignal.timeout(timeoutMs) : undefined);

    let result: Awaited<ReturnType<typeof sparkGenerate>>;
    try {
        result = await sparkGenerate({
            model,
            prompt,
            max_tokens: req.opts?.maxTokens ?? 1024,
            workload_class: seamWorkloadClass(req.surface),
            identity,
            stop: STOP[template],
            ...(signal ? { signal } : {}),
        });
    } catch (err) {
        const detail =
            err instanceof SparkProductError || err instanceof SparkUnavailable
                ? err.message
                : err instanceof Error
                  ? err.message
                  : "spark generate failed";
        return { ok: false, reason: "gateway_error", detail };
    }

    const text = (result.text || "").trim();
    if (!text) return { ok: false, reason: "empty_completion" };

    if (wantJson) {
        const json = extractJson(text);
        if (!json) return { ok: false, reason: "json_unparseable" };
        return {
            ok: true,
            text: json,
            model: result.model,
            requestId: result.request_id,
            tokens: result.tokens,
        };
    }

    return {
        ok: true,
        text,
        model: result.model,
        requestId: result.request_id,
        tokens: result.tokens,
    };
}
