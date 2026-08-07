/**
 * WR-1 … WR-8 Workspace Runtime module barrel.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
export { isWorkspaceRuntimeEnabled, WORKSPACE_RUNTIME_ENV } from "./flag.ts";
export {
    WORKSPACE_STATES,
    PROJECT_STATES,
    AGENT_STATES,
    TASK_STATES,
    RECIPE_RUN_STATES,
    TOOL_INVOCATION_STATES,
    PIPELINE_STATES,
    COORDINATOR_STATES,
    ASSIGNMENT_STATES,
    ARTIFACT_KINDS,
    RELATIONSHIP_TYPES,
    WorkspaceError,
    IllegalTransitionError,
    IllegalProjectTransitionError,
    IllegalAgentTransitionError,
    IllegalTaskTransitionError,
    IllegalRecipeRunTransitionError,
    IllegalToolInvocationTransitionError,
    IllegalPipelineTransitionError,
    IllegalCoordinatorTransitionError,
    type WorkspaceState,
    type ProjectState,
    type AgentState,
    type TaskState,
    type RecipeRunState,
    type ToolInvocationState,
    type PipelineState,
    type CoordinatorState,
    type AssignmentState,
    type AssignmentKind,
    type WorkspaceRow,
    type WorkspaceProjectRow,
    type WorkspaceSessionRow,
    type WorkspaceEventType,
    type ArtifactKind,
    type ArtifactRefRow,
    type RelationshipType,
    type RelationshipRow,
    type GraphNodeKind,
    type AgentRow,
    type AgentSessionRow,
    type AgentCheckpointRow,
    type TaskRow,
    type TaskDependencyRow,
    type SchedulerStateRow,
    type RecipeRunRow,
    type ToolInvocationRow,
    type ToolAuditRow,
    type PipelineRow,
    type PipelineAuditRow,
    type CoordinatorRow,
    type CoordinationSessionRow,
    type CoordinationMemberRow,
    type AssignmentRow,
    type CoordinationAuditRow,
} from "./types.ts";
export {
    ensureWorkspaceSchema,
    ensureWr2Schema,
    ensureWr3Schema,
    ensureWr4Schema,
    ensureWr5Schema,
    ensureWr6Schema,
    ensureWr7Schema,
    ensureWr8Schema,
} from "./schema.ts";
export {
    getWorkspaceRegistry,
    ensureWorkspaceStore,
    _resetWorkspaceRegistryForTests,
} from "./registry.ts";
export {
    getWorkspaceLifecycle,
    canTransition,
    assertTransition,
    withWorkspaceLock,
    workspacePublicJson,
    _resetWorkspaceLifecycleForTests,
} from "./lifecycle.ts";
export {
    getWorkspaceSessionManager,
    sessionTtlSec,
    _resetWorkspaceSessionsForTests,
} from "./session.ts";
export {
    getWorkspaceEventBus,
    _resetWorkspaceEventsForTests,
} from "./events.ts";
export { recoverWorkspacesOnBoot, type RecoveryReport } from "./recovery.ts";
export {
    getWorkspaceGraphStore,
    assertArtifactKind,
    assertRelationshipType,
    _resetWorkspaceGraphForTests,
} from "./graph.ts";
export {
    getProjectRegistry,
    getProjectLifecycle,
    projectPublicJson,
    resolveProjectTree,
    canProjectTransition,
    _resetProjectRegistryForTests,
    _resetProjectLifecycleForTests,
} from "./projects.ts";
export {
    getAgentRegistry,
    getAgentLifecycle,
    getAgentSessionManager,
    getAgentCheckpointStore,
    agentPublicJson,
    canAgentTransition,
    sanitizeCheckpointPayload,
    _resetAgentRegistryForTests,
    _resetAgentLifecycleForTests,
    _resetAgentSessionsForTests,
    _resetAgentCheckpointsForTests,
} from "./agents.ts";
export {
    getTaskRegistry,
    getTaskDependencyStore,
    getSchedulerRegistry,
    getWorkspaceScheduler,
    canTaskTransition,
    sanitizeTaskMetadata,
    taskPublicJson,
    DEFAULT_DEAD_TASK_MS,
    _resetTaskRegistryForTests,
    _resetTaskDependencyStoreForTests,
    _resetSchedulerRegistryForTests,
    _resetWorkspaceSchedulerForTests,
} from "./scheduler.ts";
export {
    listRecipes,
    resolveRecipe,
    validateRecipeRequest,
    isRegisteredRecipeId,
    recipePublicJson,
    type RecipeDefinition,
    type RegisteredRecipeId,
} from "./recipes.ts";
export {
    planToolPortInvocation,
    rejectDirectMint,
} from "./toolPort.ts";
export {
    getRecipeRuntime,
    getRecipeRunStore,
    recipeRunPublicJson,
    canRecipeRunTransition,
    recoverRecipeRunsOnBoot,
    _resetRecipeRuntimeForTests,
    _resetRecipeRunStoreForTests,
} from "./recipeRuntime.ts";
export {
    listTools,
    listToolsForProduct,
    resolveToolCapability,
    authorizeToolInvocation,
    isRegisteredToolRef,
    sanitizeToolArgs,
    toolPublicJson,
    type ToolCapability,
    type ToolCapabilityClass,
    type ToolExecutionClass,
} from "./tools.ts";
export {
    getToolRuntime,
    getToolInvocationStore,
    toolInvocationPublicJson,
    toolAuditPublicJson,
    canToolInvocationTransition,
    recoverToolInvocationsOnBoot,
    _resetToolRuntimeForTests,
    _resetToolInvocationStoreForTests,
} from "./toolRuntime.ts";
export {
    getExecutionPipeline,
    getPipelineStore,
    pipelinePublicJson,
    pipelineAuditPublicJson,
    canPipelineTransition,
    recoverPipelinesOnBoot,
    _resetExecutionPipelineForTests,
    _resetPipelineStoreForTests,
} from "./executionPipeline.ts";
export {
    getCoordinatorRuntime,
    getCoordinatorStore,
    coordinatorPublicJson,
    sessionPublicJson,
    memberPublicJson,
    assignmentPublicJson,
    coordinationAuditPublicJson,
    canCoordinatorTransition,
    recoverCoordinatorsOnBoot,
    _resetCoordinatorRuntimeForTests,
    _resetCoordinatorStoreForTests,
} from "./coordinators.ts";

import { _resetWorkspaceRegistryForTests } from "./registry.ts";
import { _resetWorkspaceLifecycleForTests } from "./lifecycle.ts";
import { _resetWorkspaceSessionsForTests } from "./session.ts";
import { _resetWorkspaceEventsForTests } from "./events.ts";
import { _resetWorkspaceGraphForTests } from "./graph.ts";
import {
    _resetProjectRegistryForTests,
    _resetProjectLifecycleForTests,
} from "./projects.ts";
import {
    _resetAgentRegistryForTests,
    _resetAgentLifecycleForTests,
    _resetAgentSessionsForTests,
    _resetAgentCheckpointsForTests,
} from "./agents.ts";
import {
    _resetTaskRegistryForTests,
    _resetTaskDependencyStoreForTests,
    _resetSchedulerRegistryForTests,
    _resetWorkspaceSchedulerForTests,
} from "./scheduler.ts";
import {
    _resetRecipeRuntimeForTests,
    _resetRecipeRunStoreForTests,
} from "./recipeRuntime.ts";
import {
    _resetToolRuntimeForTests,
    _resetToolInvocationStoreForTests,
} from "./toolRuntime.ts";
import {
    _resetExecutionPipelineForTests,
    _resetPipelineStoreForTests,
} from "./executionPipeline.ts";
import {
    _resetCoordinatorRuntimeForTests,
    _resetCoordinatorStoreForTests,
} from "./coordinators.ts";

/** Test reset for all WR singletons. */
export function _resetWorkspaceRuntimeForTests(): void {
    _resetWorkspaceRegistryForTests();
    _resetWorkspaceLifecycleForTests();
    _resetWorkspaceSessionsForTests();
    _resetWorkspaceEventsForTests();
    _resetWorkspaceGraphForTests();
    _resetProjectRegistryForTests();
    _resetProjectLifecycleForTests();
    _resetAgentRegistryForTests();
    _resetAgentLifecycleForTests();
    _resetAgentSessionsForTests();
    _resetAgentCheckpointsForTests();
    _resetTaskRegistryForTests();
    _resetTaskDependencyStoreForTests();
    _resetSchedulerRegistryForTests();
    _resetWorkspaceSchedulerForTests();
    _resetRecipeRunStoreForTests();
    _resetRecipeRuntimeForTests();
    _resetToolInvocationStoreForTests();
    _resetToolRuntimeForTests();
    _resetPipelineStoreForTests();
    _resetExecutionPipelineForTests();
    _resetCoordinatorStoreForTests();
    _resetCoordinatorRuntimeForTests();
}
