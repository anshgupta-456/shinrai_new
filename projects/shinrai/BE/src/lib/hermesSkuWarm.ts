/**
 * Demand-start the product's Hermes gateway when unused SKUs stay cold.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Opt-in via SHINRAI_HERMES_WARM_URL (H200 :8899 via SSH tunnel). Unset → no-op,
 * so client sites that keep every licensed SKU hot are unchanged. Never falls
 * back to a sibling product's runtime (Edu⟂Corp).
 */
import type { Product } from "./product.ts";

const PRODUCTS: ReadonlySet<string> = new Set(["corporate", "education", "factory"]);

export class HermesSkuWarmError extends Error {
    readonly product: Product;
    constructor(product: Product, message: string) {
        super(message);
        this.name = "HermesSkuWarmError";
        this.product = product;
    }
}

export function hermesWarmUrl(env: NodeJS.ProcessEnv = process.env): string {
    return (env.SHINRAI_HERMES_WARM_URL || "").trim().replace(/\/+$/, "");
}

function runtimeUrl(product: Product, env: NodeJS.ProcessEnv): string {
    const suffix = product.toUpperCase();
    return (env[`SHINRAI_AGENT_RUNTIME_URL_${suffix}`] || "").trim().replace(/\/+$/, "");
}

async function healthy(baseUrl: string): Promise<boolean> {
    return (await probe(baseUrl, 2_500)) === "up";
}

/**
 * "up" answered OK; "down" answered not-OK or refused the connection; "slow" did not answer in time. A slow runtime is
 * a BUSY one — it answers /health in milliseconds, but not while it finishes a run (saving the session) — and must not
 * be mistaken for a cold one: measured 2026-11-06, 12 of 60 Assistant turns were refused with 503 that way.
 */
async function probe(baseUrl: string, timeoutMs: number): Promise<"up" | "down" | "slow"> {
    if (!baseUrl) return "down";
    try {
        const res = await fetch(`${baseUrl}/health`, { signal: AbortSignal.timeout(timeoutMs) });
        return res.ok ? "up" : "down";
    } catch (err) {
        const name = (err as { name?: unknown } | null)?.name;
        return name === "TimeoutError" || name === "AbortError" ? "slow" : "down";
    }
}

/** The runtime's state after giving a slow answer two more, longer chances. */
async function settledState(baseUrl: string): Promise<"up" | "down" | "slow"> {
    let state = await probe(baseUrl, 2_500);
    for (let i = 0; state === "slow" && i < 2; i++) {
        await sleep(1_000);
        state = await probe(baseUrl, 10_000);
    }
    return state;
}

function sleep(ms: number): Promise<void> {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

/** No-op unless SHINRAI_HERMES_WARM_URL is set. Fail-closed if warm cannot bring the SKU up. */
export async function ensureHermesRuntime(
    product: Product,
    env: NodeJS.ProcessEnv = process.env,
): Promise<void> {
    if (!PRODUCTS.has(product)) {
        throw new HermesSkuWarmError(product, `unknown product ${product}`);
    }
    const warm = hermesWarmUrl(env);
    if (!warm) return;
    const baseUrl = runtimeUrl(product, env);
    if (!baseUrl) {
        throw new HermesSkuWarmError(product, "runtime URL not configured");
    }
    // Only a runtime that is DOWN is warmed; a busy one is let through (the run request has its own admission and timeouts).
    if ((await settledState(baseUrl)) !== "down") return;

    const token = (env.SHINRAI_HERMES_WARM_TOKEN || env.SHINRAI_SPARK_TOKEN || "").trim();
    if (!token) {
        throw new HermesSkuWarmError(product, "hermes sku warm token missing");
    }
    let res: Response;
    try {
        res = await fetch(`${warm}/v1/runtime/warm`, {
            method: "POST",
            headers: {
                Authorization: `Bearer ${token}`,
                "Content-Type": "application/json",
            },
            body: JSON.stringify({ product }),
            signal: AbortSignal.timeout(90_000),
        });
    } catch (err) {
        // The warm service is gone (a retired machine's tunnel, a restart). If the runtime answers now, it was only
        // between runs: go on. Still down → fail closed, as before.
        if ((await probe(baseUrl, 10_000)) === "up") return;
        throw new HermesSkuWarmError(
            product,
            `hermes sku warm unreachable: ${err instanceof Error ? err.message : String(err)}`,
        );
    }
    if (!res.ok) {
        const body = await res.text().catch(() => "");
        throw new HermesSkuWarmError(
            product,
            `hermes sku warm failed (${res.status}) ${body.slice(0, 200)}`,
        );
    }
    for (let i = 0; i < 45; i++) {
        if (await healthy(baseUrl)) return;
        await sleep(1_000);
    }
    throw new HermesSkuWarmError(product, "hermes sku still cold after warm");
}
