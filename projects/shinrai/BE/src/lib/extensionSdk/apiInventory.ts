/**
 * Phase 7 — Public vs Internal API inventory (freeze classification).
 */

export type ApiVisibility = "public" | "internal" | "experimental" | "forbidden";

export type ApiInventoryEntry = {
    path_or_prefix: string;
    method?: string;
    visibility: ApiVisibility;
    auth: "none" | "jwt" | "service_key" | "oauth_callback";
    product_header?: boolean;
    flag_env?: string | null;
    notes: string;
};

/** Public + experimental surfaces eligible for SDK documentation. */
export const PUBLIC_API_INVENTORY: readonly ApiInventoryEntry[] = [
    {
        path_or_prefix: "/health",
        method: "GET",
        visibility: "public",
        auth: "none",
        notes: "Liveness; phase/flags/spark summary",
    },
    {
        path_or_prefix: "/auth/login",
        method: "POST",
        visibility: "public",
        auth: "none",
        notes: "Password login",
    },
    {
        path_or_prefix: "/auth/session",
        method: "GET",
        visibility: "public",
        auth: "jwt",
        notes: "Session probe",
    },
    {
        path_or_prefix: "/auth/switch-product",
        method: "POST",
        visibility: "public",
        auth: "jwt",
        notes: "Product switch mint",
    },
    {
        path_or_prefix: "/agent/chats",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        notes: "Chat CRUD + SSE runs",
    },
    {
        path_or_prefix: "/agent/files",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        notes: "Files + content",
    },
    {
        path_or_prefix: "/agent/brain",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        notes: "Core GBrain search/memory",
    },
    {
        path_or_prefix: "/agent/search",
        method: "GET",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        notes: "Omnisearch Spotlight",
    },
    {
        path_or_prefix: "/agent/approvals",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        notes: "Moat list/approve/reject — tokens never on SSE",
    },
    {
        path_or_prefix: "/agent/inbox",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        notes: "Corporate inbox",
    },
    {
        path_or_prefix: "/agent/calendar",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        notes: "Calendar events",
    },
    {
        path_or_prefix: "/agent/meetings",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        notes: "Meetings Runtime",
    },
    {
        path_or_prefix: "/agent/ingest",
        method: "POST",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        notes: "Document ingest",
    },
    {
        path_or_prefix: "/agent/factory",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        notes: "Factory Runtime jobs/cases",
    },
    {
        path_or_prefix: "/agent/spark/status",
        method: "GET",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        notes: "Spark status — never returns tokens",
    },
    {
        path_or_prefix: "/agent/spark/binding",
        method: "GET",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        notes: "Identity binding probe — token never returned",
    },
    {
        path_or_prefix: "/agent/oauth/google/callback",
        visibility: "public",
        auth: "oauth_callback",
        notes: "Browser OAuth redirect",
    },
    // Flag-gated product intelligence — PUBLIC when flag on, else absent
    {
        path_or_prefix: "/agent/meeting-intel",
        visibility: "experimental",
        auth: "jwt",
        product_header: true,
        flag_env: "SHINRAI_MEETING_INTELLIGENCE",
        notes: "Programme B",
    },
    {
        path_or_prefix: "/agent/factory-intel",
        visibility: "experimental",
        auth: "jwt",
        product_header: true,
        flag_env: "SHINRAI_FACTORY_INTELLIGENCE",
        notes: "Programme C",
    },
    {
        path_or_prefix: "/agent/brain-intel",
        visibility: "experimental",
        auth: "jwt",
        product_header: true,
        flag_env: "SHINRAI_BRAIN_INTELLIGENCE",
        notes: "Programme D",
    },
    {
        path_or_prefix: "/agent/workspace",
        visibility: "experimental",
        auth: "jwt",
        product_header: true,
        flag_env: "SHINRAI_WORKSPACE_RUNTIME",
        notes: "WR — Beta; preferred pipeline path",
    },
    {
        path_or_prefix: "/agent/dev",
        visibility: "experimental",
        auth: "jwt",
        product_header: true,
        flag_env: "SHINRAI_DEV_RUNTIME",
        notes: "Developer Runtime + Intelligence",
    },
    {
        path_or_prefix: "/agent/platform",
        visibility: "experimental",
        auth: "jwt",
        product_header: true,
        flag_env: "SHINRAI_PLATFORM_INTEGRATION",
        notes: "Phase 6.5 aggregation",
    },
    {
        path_or_prefix: "/agent/pilot",
        visibility: "experimental",
        auth: "jwt",
        product_header: true,
        flag_env: "SHINRAI_PLATFORM_VALIDATION",
        notes: "Phase 6.6 validation — ops, not third-party",
    },
    {
        path_or_prefix: "/agent/sdk",
        visibility: "public",
        auth: "jwt",
        product_header: true,
        flag_env: "SHINRAI_EXTENSION_SDK",
        notes: "Phase 7 read-only contract manifest",
    },
];

/** Must never become public extension surface. */
export const INTERNAL_API_INVENTORY: readonly ApiInventoryEntry[] = [
    {
        path_or_prefix: "/internal/read",
        visibility: "internal",
        auth: "service_key",
        notes: "Runtime→BE; SHINRAI_RUNTIME_SERVICE_KEY; CF-blocked",
    },
    {
        path_or_prefix: "silClient → SIL /intel/v1/*",
        visibility: "internal",
        auth: "service_key",
        notes: "BE→SIL only; SIL_INTEL_TOKEN",
    },
    {
        path_or_prefix: "sparkClient → Spark gateway",
        visibility: "internal",
        auth: "service_key",
        notes: "BE→Spark; SHINRAI_SPARK_TOKEN(_MAP); tokens never FE",
    },
    {
        path_or_prefix: "moat mint / SHINRAI_MOAT_SECRET",
        visibility: "internal",
        auth: "none",
        notes: "HMAC signing; approval tokens DB-only",
    },
    {
        path_or_prefix: "SUPABASE_JWT_SECRET",
        visibility: "internal",
        auth: "none",
        notes: "JWT HS256 secret",
    },
    {
        path_or_prefix: "SHINRAI_CRED_ENC_KEY",
        visibility: "internal",
        auth: "none",
        notes: "Vault/OAuth encryption",
    },
    {
        path_or_prefix: "workspaceSilSeam",
        visibility: "internal",
        auth: "none",
        notes: "WR→SIL seam — not REST",
    },
    {
        path_or_prefix: "gbrainClient embed vectors",
        visibility: "internal",
        auth: "none",
        notes: "Embeddings never returned to FE/SDK",
    },
];

/** Explicitly forbidden programmes / surfaces. */
export const FORBIDDEN_SURFACES: readonly string[] = [
    "Plugin Runtime",
    "Marketplace",
    "Plugin loading / sandbox / third-party execution",
    "Planner",
    "Execution Graph",
    "Dynamic DAG",
    "Enterprise Extensions (pre-Founder)",
    "Raw SIL / Spark credentials to clients",
    "Approval HMAC tokens on SSE",
    "Raw embedding vectors",
];

export function listPublicApis(): ApiInventoryEntry[] {
    return [...PUBLIC_API_INVENTORY];
}

export function listInternalApis(): ApiInventoryEntry[] {
    return [...INTERNAL_API_INVENTORY];
}

/** Ensure no internal path prefix is classified public. */
export function assertNoInternalLeak(): { ok: boolean; leaks: string[] } {
    const leaks: string[] = [];
    for (const p of PUBLIC_API_INVENTORY) {
        if (p.path_or_prefix.startsWith("/internal")) leaks.push(p.path_or_prefix);
        if (/MOAT_SECRET|JWT_SECRET|SIL_INTEL|SPARK_TOKEN|CRED_ENC/.test(p.path_or_prefix)) {
            leaks.push(p.path_or_prefix);
        }
        if (p.visibility === "internal") leaks.push(p.path_or_prefix);
    }
    return { ok: leaks.length === 0, leaks };
}
