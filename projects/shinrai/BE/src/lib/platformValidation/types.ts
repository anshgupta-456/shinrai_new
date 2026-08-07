/**
 * Phase 6.6 — Pilot validation types.
 */

export type ValidationStatus = "pass" | "fail" | "skip" | "warn";

export type ValidationCheck = {
    id: string;
    suite:
        | "e2e"
        | "cross_product"
        | "multi_user"
        | "deployment"
        | "pipeline"
        | "desktop"
        | "fence";
    status: ValidationStatus;
    message: string;
    detail?: Record<string, unknown>;
    latency_ms?: number;
};

export type ValidationSuiteResult = {
    suite: ValidationCheck["suite"];
    ok: boolean;
    passed: number;
    failed: number;
    skipped: number;
    warned: number;
    checks: ValidationCheck[];
};

export type PilotReport = {
    phase: "6.6";
    ok: boolean;
    at: string;
    suites: ValidationSuiteResult[];
    summary: {
        passed: number;
        failed: number;
        skipped: number;
        warned: number;
        total: number;
    };
};

export type DeploymentTopology =
    | "local_workstation"
    | "laptop_spark_server"
    | "enterprise"
    | "gpu_appliance";
