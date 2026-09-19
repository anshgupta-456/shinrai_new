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
    if (!baseUrl) return false;
    try {
        const res = await fetch(`${baseUrl}/health`, { signal: AbortSignal.timeout(2_500) });
        return res.ok;
    } catch {
        return false;
    }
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
    if (await healthy(baseUrl)) return;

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
