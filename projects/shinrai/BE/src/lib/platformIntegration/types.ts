/**
 * Phase 6.5 — Platform Integration types.
 * Aggregation / readiness only — no new runtime or architecture.
 */

export type ProductModuleId =
    | "developer"
    | "meetings"
    | "factory"
    | "brain"
    | "workspace_runtime"
    | "desktop";

export type DeployProfileId = "development" | "single_user" | "enterprise";

export type NavNode = {
    id: ProductModuleId;
    label: string;
    path: string;
    api_prefix: string;
    flag_env: string | null;
    enabled: boolean;
    next: ProductModuleId | null;
};

export type UnifiedSearchHit = {
    module: ProductModuleId | "core" | "omnisearch";
    kind: string;
    score: number;
    title: string;
    snippet: string;
    href: string | null;
    meta?: Record<string, unknown>;
};

export type PlatformNotification = {
    notification_id: string;
    tenant_id: string;
    product: string;
    module: ProductModuleId | "system";
    severity: "info" | "warn" | "error";
    title: string;
    body: string;
    href: string | null;
    created_at: string;
    read: boolean;
};

export type ActivityEvent = {
    event_id: string;
    tenant_id: string;
    product: string;
    module: ProductModuleId | "system";
    kind: string;
    summary: string;
    at: string;
    ref?: string | null;
};

export type CrossProductRef = {
    ref_id: string;
    from_module: ProductModuleId;
    to_module: ProductModuleId;
    from_id: string;
    to_id: string;
    label: string;
    created_at: string;
};

export type FlagStatus = {
    env: string;
    enabled: boolean;
    module: string;
    depends_on: string[];
};

export type ConfigIssue = {
    severity: "error" | "warn" | "info";
    code: string;
    message: string;
};

export type HealthComponent = {
    id: string;
    status: "ok" | "degraded" | "off" | "error" | "unknown";
    detail: string;
    meta?: Record<string, unknown>;
};

export type PermissionGrant = {
    module: ProductModuleId;
    actions: string[];
    reason: string;
};

export type DashboardCard = {
    id: string;
    module: ProductModuleId | "platform";
    title: string;
    status: string;
    metrics: Record<string, number | string | boolean>;
    href: string | null;
};

export type DeployProfile = {
    profile_id: DeployProfileId;
    description: string;
    recommended_flags: Record<string, "0" | "1">;
    notes: string[];
};

export type MetricSnapshot = {
    name: string;
    value: number;
    unit: string;
    at: string;
};

export type SecurityCheck = {
    id: string;
    ok: boolean;
    severity: "info" | "warn" | "critical";
    message: string;
};

export type RecoveryCheck = {
    id: string;
    ok: boolean;
    message: string;
};

export type PerformanceProbe = {
    id: string;
    latency_ms: number;
    ok: boolean;
    detail: string;
};
