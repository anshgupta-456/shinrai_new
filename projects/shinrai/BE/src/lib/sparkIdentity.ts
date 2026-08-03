/**
 * sparkIdentity.ts — Core JWT / session identity → Spark TokenIdentity binding.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Spark TokenIdentityProvider maps Bearer token → TenantId (see spark gateway).
 * Core JWTs are NOT Spark tokens. This module is the product-side bridge:
 *
 *   SHINRAI_SPARK_TOKEN           — single service token (legacy / single-tenant)
 *   SHINRAI_SPARK_TOKEN_MAP       — JSON map coreTenantId → token | {token, spark_tenant}
 *   SHINRAI_SPARK_REQUIRE_MAP=1   — fail-closed when tenant missing from map
 *
 * session_id on Spark calls is correlation only (not auth): core:{tenant}:{product}:{user}
 */
export type CoreSparkIdentity = {
    tenantId: string;
    userId?: string;
    product?: string;
};

export type SparkAuthBinding = {
    /** Bearer token for Spark Authorization header (no "Bearer " prefix). */
    token: string;
    /** Spark TenantId the token is expected to resolve to (ops bookkeeping). */
    sparkTenantId: string;
    /** Correlation id for Spark request bodies — never used as auth. */
    sessionId: string;
    source: "map" | "default_token";
};

export class SparkIdentityError extends Error {
    readonly code: string;
    constructor(message: string, code = "spark.identity.binding") {
        super(message);
        this.name = "SparkIdentityError";
        this.code = code;
    }
}

type MapEntry = { token: string; spark_tenant?: string };

function parseTokenMap(raw: string): Map<string, MapEntry> {
    const out = new Map<string, MapEntry>();
    if (!raw.trim()) return out;
    let parsed: unknown;
    try {
        parsed = JSON.parse(raw);
    } catch {
        throw new SparkIdentityError("SHINRAI_SPARK_TOKEN_MAP is not valid JSON");
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new SparkIdentityError("SHINRAI_SPARK_TOKEN_MAP must be a JSON object");
    }
    for (const [tenant, val] of Object.entries(parsed as Record<string, unknown>)) {
        const key = tenant.trim();
        if (!key) continue;
        if (typeof val === "string" && val.trim()) {
            out.set(key, { token: val.trim(), spark_tenant: key });
            continue;
        }
        if (val && typeof val === "object" && !Array.isArray(val)) {
            const o = val as Record<string, unknown>;
            const token = typeof o.token === "string" ? o.token.trim() : "";
            if (!token) {
                throw new SparkIdentityError(`SHINRAI_SPARK_TOKEN_MAP[${key}] missing token`);
            }
            const sparkTenant =
                typeof o.spark_tenant === "string" && o.spark_tenant.trim()
                    ? o.spark_tenant.trim()
                    : key;
            out.set(key, { token, spark_tenant: sparkTenant });
            continue;
        }
        throw new SparkIdentityError(`SHINRAI_SPARK_TOKEN_MAP[${key}] must be string or {token}`);
    }
    return out;
}

export function sparkSessionId(identity: CoreSparkIdentity): string {
    const t = (identity.tenantId || "").trim() || "unknown";
    const p = (identity.product || "corporate").trim() || "corporate";
    const u = (identity.userId || "anon").trim() || "anon";
    // Keep compact + ASCII for gateway logs; no raw JWT.
    return `core:${t}:${p}:${u}`.slice(0, 200);
}

/**
 * Resolve Spark Bearer + session binding for a Core identity.
 * Fail-closed when REQUIRE_MAP is set and the tenant is absent.
 */
export function resolveSparkAuth(
    identity: CoreSparkIdentity,
    env: NodeJS.ProcessEnv = process.env,
): SparkAuthBinding {
    const tenantId = (identity.tenantId || "").trim();
    if (!tenantId) {
        throw new SparkIdentityError("Core tenantId required for Spark binding");
    }

    const map = parseTokenMap(env.SHINRAI_SPARK_TOKEN_MAP || "");
    const requireMap = (env.SHINRAI_SPARK_REQUIRE_MAP || "").trim() === "1";
    const sessionId = sparkSessionId(identity);

    if (map.has(tenantId)) {
        const entry = map.get(tenantId)!;
        return {
            token: entry.token,
            sparkTenantId: entry.spark_tenant || tenantId,
            sessionId,
            source: "map",
        };
    }

    if (requireMap) {
        throw new SparkIdentityError(
            `no Spark token mapped for tenant ${tenantId}`,
            "spark.identity.unmapped_tenant",
        );
    }

    const fallback = (env.SHINRAI_SPARK_TOKEN || "").trim();
    if (!fallback) {
        throw new SparkIdentityError(
            "SHINRAI_SPARK_TOKEN unset and tenant not in SHINRAI_SPARK_TOKEN_MAP",
            "spark.identity.no_token",
        );
    }

    return {
        token: fallback,
        sparkTenantId: tenantId,
        sessionId,
        source: "default_token",
    };
}

/** True when any Spark auth material is configured (map or default token). */
export function sparkAuthConfigured(env: NodeJS.ProcessEnv = process.env): boolean {
    if ((env.SHINRAI_SPARK_TOKEN || "").trim()) return true;
    try {
        return parseTokenMap(env.SHINRAI_SPARK_TOKEN_MAP || "").size > 0;
    } catch {
        return false;
    }
}

/**
 * Build Core→Spark identity from verified auth locals (tenant from JWT, never body).
 */
export function coreSparkIdentityFromAuth(opts: {
    tenantId: string;
    userId?: string;
    product?: string;
}): CoreSparkIdentity {
    const tenantId = (opts.tenantId || "").trim();
    if (!tenantId) {
        throw new SparkIdentityError("Core tenantId required for Spark binding");
    }
    return {
        tenantId,
        ...(opts.userId ? { userId: String(opts.userId).trim() } : {}),
        ...(opts.product ? { product: String(opts.product).trim() } : {}),
    };
}

/**
 * Safe binding descriptor for operators / FE — never includes the Bearer token.
 */
export function describeSparkBinding(binding: SparkAuthBinding): {
    source: SparkAuthBinding["source"];
    spark_tenant: string;
    session_id: string;
    token_present: true;
} {
    return {
        source: binding.source,
        spark_tenant: binding.sparkTenantId,
        session_id: binding.sessionId,
        token_present: true,
    };
}
