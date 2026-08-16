/**
 * silClient.ts — Core BE → SIL HTTP seam (P5-M4).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Talks ONLY to SIL public HTTP (`/intel/v1/*`). Never imports Hermes.
 *   SIL_BASE_URL     — e.g. http://127.0.0.1:8700 ; unset → OFF
 *   SIL_INTEL_TOKEN  — Bearer for authorize_intel
 *   SIL_TIMEOUT_MS   — default 120000
 *
 * Moat land remains Core POST /agent/approve — SIL is mint-only if tools fire.
 */

import type { SseEmitter } from "../events/emitter.ts";

export class SilUnavailable extends Error {
    readonly status?: number;
    readonly code?: string;

    constructor(message: string, opts?: { status?: number; code?: string }) {
        super(message);
        this.name = "SilUnavailable";
        this.status = opts?.status;
        this.code = opts?.code;
    }
}

export function silConfigured(env: NodeJS.ProcessEnv = process.env): boolean {
    const base = (env.SIL_BASE_URL || "").trim();
    const token = (env.SIL_INTEL_TOKEN || "").trim();
    return Boolean(base && token);
}

function baseUrl(env: NodeJS.ProcessEnv = process.env): string {
    const raw = (env.SIL_BASE_URL || "").trim().replace(/\/+$/, "");
    if (!raw) {
        throw new SilUnavailable("SIL_BASE_URL unset", { code: "sil.config.missing" });
    }
    return raw;
}

function token(env: NodeJS.ProcessEnv = process.env): string {
    const t = (env.SIL_INTEL_TOKEN || "").trim();
    if (!t) {
        throw new SilUnavailable("SIL_INTEL_TOKEN unset", { code: "sil.config.missing" });
    }
    return t;
}

function timeoutMs(env: NodeJS.ProcessEnv = process.env): number {
    const n = Number(env.SIL_TIMEOUT_MS || "120000");
    return Number.isFinite(n) && n > 0 ? n : 120_000;
}

export type SilRunRequest = {
    tenantId: string;
    product: string;
    userId: string;
    message: string;
    locale?: string;
    authScopes?: string[];
    /** Optional pin hint for WR-5 / SIL-X.1 — passed as mode_flags only (SIL may ignore). */
    recipeId?: string;
    /** Optional tool_ref hint for WR-6 Tool Runtime — mode_flags only (SIL may ignore). */
    toolRef?: string;
};

export type SilRunResult = {
    runId: string;
    status: string;
    recipeId?: string;
    intent?: string;
    text: string;
};

/** Create a SIL run (synchronous execute path on SIL side). */
export async function createSilRun(
    req: SilRunRequest,
    env: NodeJS.ProcessEnv = process.env,
    fetchImpl: typeof fetch = fetch,
): Promise<SilRunResult> {
    const url = `${baseUrl(env)}/intel/v1/runs`;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs(env));
    try {
        const res = await fetchImpl(url, {
            method: "POST",
            headers: {
                Authorization: `Bearer ${token(env)}`,
                "Content-Type": "application/json",
                Accept: "application/json",
                ...silNsHeaders(req.tenantId, req.product),
            },
            body: JSON.stringify({
                session: {
                    tenant_id: req.tenantId,
                    product: req.product,
                    user_id: req.userId,
                    auth_scopes: req.authScopes ?? ["chat:write"],
                },
                ingress: {
                    message: req.message,
                    locale: req.locale === "ja" ? "ja" : "en",
                    attachments: [],
                    ui_surface: req.recipeId || req.toolRef ? "workspace" : "chat",
                    mode_flags: {
                        ...(req.recipeId ? { recipe_id: req.recipeId, recipe_pin: true } : {}),
                        ...(req.recipeId || req.toolRef ? { workspace_runtime: true } : {}),
                        ...(req.toolRef ? { tool_ref: req.toolRef, toolport: true } : {}),
                    },
                    budget_hints: {},
                },
            }),
            signal: ctrl.signal,
        });
        const body = (await res.json().catch(() => ({}))) as Record<string, unknown>;
        if (!res.ok || body.ok === false) {
            const err = (body.error as { code?: string; message?: string } | undefined) ?? {};
            throw new SilUnavailable(err.message || `SIL HTTP ${res.status}`, {
                status: res.status,
                code: err.code || "sil.http.error",
            });
        }
        const runId = String(body.run_id || "");
        if (!runId) {
            throw new SilUnavailable("SIL run missing run_id", { code: "sil.run.missing_id" });
        }
        // Fetch events for token text (SIL execute is sync; events are buffered).
        const text = await collectSilText(runId, env, fetchImpl, req.tenantId, req.product);
        return {
            runId,
            status: String(body.status || "completed"),
            recipeId: body.recipe_id ? String(body.recipe_id) : undefined,
            intent: body.intent ? String(body.intent) : undefined,
            text,
        };
    } finally {
        clearTimeout(timer);
    }
}

/**
 * Bind a SIL run lookup to the caller's namespace.
 *
 * The shared SIL_INTEL_TOKEN authenticates Core, not a tenant — without these
 * headers any holder of it can read or cancel any run. Sent as headers, never
 * query params, so tenant ids stay out of URLs and access logs. Required by SIL
 * when SIL_REQUIRE_RUN_NS=1 (GA default).
 */
function silNsHeaders(tenantId: string, product: string): Record<string, string> {
    return {
        "X-SIL-Tenant-Id": tenantId,
        "X-SIL-Product": product,
    };
}

async function collectSilText(
    runId: string,
    env: NodeJS.ProcessEnv,
    fetchImpl: typeof fetch,
    tenantId: string,
    product: string,
): Promise<string> {
    const url = `${baseUrl(env)}/intel/v1/runs/${encodeURIComponent(runId)}/events`;
    const res = await fetchImpl(url, {
        headers: {
            Authorization: `Bearer ${token(env)}`,
            Accept: "application/json",
            ...silNsHeaders(tenantId, product),
        },
    });
    if (!res.ok) return "";
    const body = (await res.json().catch(() => ({}))) as {
        events?: Array<Record<string, unknown>>;
    };
    const events = Array.isArray(body.events) ? body.events : [];
    let acc = "";
    for (const ev of events) {
        if (ev.type === "token" && typeof ev.text === "string") {
            acc += ev.text;
        }
        if (ev.type === "token" && typeof ev.delta === "string") {
            acc += ev.delta;
        }
    }
    return acc;
}

/**
 * Drive a SIL turn onto the Core SSE emitter (FE-compatible frames).
 * Does not touch Hermes. Caller must already have armed the SIL orchestrator.
 */
export async function runSilChatTurn(opts: {
    tenantId: string;
    product: string;
    userId: string;
    chatId: string;
    message: string;
    locale?: string;
    emitter: SseEmitter;
    onAssistantFinal?: (content: string) => void;
    env?: NodeJS.ProcessEnv;
    fetchImpl?: typeof fetch;
}): Promise<SilRunResult> {
    const env = opts.env ?? process.env;
    try {
        const result = await createSilRun(
            {
                tenantId: opts.tenantId,
                product: opts.product,
                userId: opts.userId,
                message: opts.message,
                locale: opts.locale,
            },
            env,
            opts.fetchImpl ?? fetch,
        );
        opts.emitter.emit({
            type: "run_started",
            run_id: result.runId,
        });
        if (result.text) {
            const chunk = 48;
            for (let i = 0; i < result.text.length; i += chunk) {
                opts.emitter.emit({
                    type: "text_delta",
                    delta: result.text.slice(i, i + chunk),
                });
            }
            opts.emitter.emit({
                type: "message",
                role: "assistant",
                content: result.text,
            });
        }
        opts.onAssistantFinal?.(result.text);
        opts.emitter.emit({
            type: "run_finished",
            run_id: result.runId,
        });
        opts.emitter.close();
        return result;
    } catch (err) {
        const message = err instanceof Error ? err.message : "SIL turn failed";
        opts.emitter.emit({
            type: "run_error",
            code: err instanceof SilUnavailable ? err.code || "sil_unavailable" : "internal",
            message,
        });
        opts.emitter.close();
        throw err;
    }
}
