/**
 * Phase 6.5 — Platform Integration barrel.
 */
export { isPlatformIntegrationEnabled, PLATFORM_INTEGRATION_ENV } from "./flag.ts";
export { listPlatformFlags, validateFlagDependencies, flagSummary } from "./flags.ts";
export { validatePlatformConfig } from "./config.ts";
export { listDeployProfiles, resolveDeployProfile, matchDeployProfile } from "./profiles.ts";
export { buildNavigation } from "./navigation.ts";
export { unifiedPlatformSearch } from "./search.ts";
export {
    pushNotification,
    listNotifications,
    markNotificationRead,
    _resetNotificationsForTests,
} from "./notifications.ts";
export {
    recordActivity,
    listActivity,
    _resetActivityForTests,
} from "./activity.ts";
export {
    linkCrossProductRef,
    listCrossProductRefs,
    _resetRefsForTests,
} from "./references.ts";
export { resolvePermissions, canAccessModule } from "./permissions.ts";
export { buildPlatformDashboard } from "./dashboard.ts";
export { buildHealthDashboard } from "./health.ts";
export {
    incMetric,
    observeLatency,
    snapshotMetrics,
    structuredLog,
    _resetObservabilityForTests,
} from "./observability.ts";
export { runPerformanceProbes } from "./performance.ts";
export { runRecoveryValidation } from "./recovery.ts";
export { runSecurityAudit } from "./security.ts";
export type * from "./types.ts";
