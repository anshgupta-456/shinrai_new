/**
 * Phase 6.6 — Pilot & Production Validation barrel.
 */
export { isPlatformValidationEnabled, PLATFORM_VALIDATION_ENV } from "./flag.ts";
export { runE2EWorkflows } from "./workflows.ts";
export { runCrossProductValidation } from "./crossProduct.ts";
export { runMultiUserValidation } from "./multiUser.ts";
export { runDeploymentValidation } from "./deployment.ts";
export { runFenceValidation } from "./fences.ts";
export { runPilotValidation } from "./runner.ts";
export type { RunPilotInput } from "./runner.ts";
export type * from "./types.ts";
