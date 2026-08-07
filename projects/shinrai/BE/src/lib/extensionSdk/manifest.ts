/**
 * Phase 7 — Read-only SDK manifest builder. No plugin load/execute.
 */

import { listCapabilities } from "./capabilities.ts";
import {
    FORBIDDEN_SURFACES,
    listInternalApis,
    listPublicApis,
    assertNoInternalLeak,
} from "./apiInventory.ts";
import { DESKTOP_SSE_PREFIXES, INTERNAL_EVENT_RULES, PUBLIC_SSE_EVENTS } from "./events.ts";
import { assertNoExtensionExecution, listPermissionMatrix } from "./permissions.ts";
import { versioningPolicy } from "./versioning.ts";
import { AUTH_MODEL, ERROR_MODEL, PAGINATION, STREAMING } from "./conventions.ts";
import { PUBLIC_RECIPE_CATALOGUES, PUBLIC_TOOL_REFERENCES } from "./recipes.ts";
import { SDK_API_VERSION, SDK_CONTRACT_VERSION } from "./flag.ts";

export type SdkManifest = {
    phase: "7";
    programme: "api_freeze_extension_sdk";
    contract_version: string;
    api_version: string;
    plugin_runtime: false;
    marketplace: false;
    extension_execution: false;
    freeze: {
        spark: true;
        sil: true;
        workspace_runtime: true;
        developer_runtime: true;
        desktop_experience: true;
        product_intelligence: true;
        platform_integration: true;
        platform_validation: true;
    };
    authentication: typeof AUTH_MODEL;
    error_model: typeof ERROR_MODEL;
    pagination: typeof PAGINATION;
    streaming: typeof STREAMING;
    versioning: ReturnType<typeof versioningPolicy>;
    capabilities: ReturnType<typeof listCapabilities>;
    permissions: ReturnType<typeof listPermissionMatrix>;
    public_apis: ReturnType<typeof listPublicApis>;
    internal_apis: ReturnType<typeof listInternalApis>;
    forbidden_surfaces: readonly string[];
    recipes: typeof PUBLIC_RECIPE_CATALOGUES;
    tool_references: readonly string[];
    events: {
        public_sse: readonly string[];
        desktop_prefixes: readonly string[];
        internal_rules: readonly string[];
    };
    integrity: {
        no_internal_leak: boolean;
        no_extension_execution: boolean;
        leaks: string[];
        extension_violations: string[];
    };
};

export function buildSdkManifest(): SdkManifest {
    const leak = assertNoInternalLeak();
    const ext = assertNoExtensionExecution();
    return {
        phase: "7",
        programme: "api_freeze_extension_sdk",
        contract_version: SDK_CONTRACT_VERSION,
        api_version: SDK_API_VERSION,
        plugin_runtime: false,
        marketplace: false,
        extension_execution: false,
        freeze: {
            spark: true,
            sil: true,
            workspace_runtime: true,
            developer_runtime: true,
            desktop_experience: true,
            product_intelligence: true,
            platform_integration: true,
            platform_validation: true,
        },
        authentication: AUTH_MODEL,
        error_model: ERROR_MODEL,
        pagination: PAGINATION,
        streaming: STREAMING,
        versioning: versioningPolicy(),
        capabilities: listCapabilities(),
        permissions: listPermissionMatrix(),
        public_apis: listPublicApis(),
        internal_apis: listInternalApis(),
        forbidden_surfaces: FORBIDDEN_SURFACES,
        recipes: PUBLIC_RECIPE_CATALOGUES,
        tool_references: PUBLIC_TOOL_REFERENCES,
        events: {
            public_sse: PUBLIC_SSE_EVENTS,
            desktop_prefixes: DESKTOP_SSE_PREFIXES,
            internal_rules: INTERNAL_EVENT_RULES,
        },
        integrity: {
            no_internal_leak: leak.ok,
            no_extension_execution: ext.ok,
            leaks: leak.leaks,
            extension_violations: ext.violations,
        },
    };
}
