/**
 * Phase 7 — Extension SDK (API Freeze). Specifications only.
 * NEVER loads, sandboxes, or executes plugins.
 */

export {
    EXTENSION_SDK_ENV,
    SDK_API_VERSION,
    SDK_CONTRACT_VERSION,
    isExtensionSdkEnabled,
} from "./flag.ts";
export {
    CAPABILITIES,
    listCapabilities,
    resolveCapability,
    type CapabilityDef,
    type CapabilityId,
} from "./capabilities.ts";
export {
    FORBIDDEN_SURFACES,
    INTERNAL_API_INVENTORY,
    PUBLIC_API_INVENTORY,
    assertNoInternalLeak,
    listInternalApis,
    listPublicApis,
    type ApiInventoryEntry,
    type ApiVisibility,
} from "./apiInventory.ts";
export {
    DESKTOP_SSE_PREFIXES,
    INTERNAL_EVENT_RULES,
    PUBLIC_SSE_EVENTS,
    WR_SSE_PREFIXES,
    classifyEventType,
} from "./events.ts";
export {
    PERMISSION_MATRIX,
    assertNoExtensionExecution,
    listPermissionMatrix,
} from "./permissions.ts";
export { versioningPolicy } from "./versioning.ts";
export { AUTH_MODEL, ERROR_MODEL, PAGINATION, STREAMING } from "./conventions.ts";
export { PUBLIC_RECIPE_CATALOGUES, PUBLIC_TOOL_REFERENCES } from "./recipes.ts";
export { buildSdkManifest, type SdkManifest } from "./manifest.ts";
