/**
 * Intent Resolver façade — deterministic only.
 *
 * NEVER: inference · model selection · Spark · SIL · tool execution · task scheduling.
 * ONLY: recipe_id · tool requirements · workspace context · execution metadata.
 */

import type { Product } from "../product.ts";
import { classifyUtterance } from "./classify.ts";
import { mapIntentToRecipe } from "./recipeMap.ts";
import { validateMapping } from "./validate.ts";
import { buildWorkspaceContext } from "./context.ts";
import { buildExecutionRequest } from "./requestBuilder.ts";
import { suggestFromHistory } from "./suggestions.ts";
import { planRecovery } from "./recovery.ts";
import { emitIntentEvent } from "./events.ts";
import { resolveIntentDef, isRegisteredIntentId } from "./intentRegistry.ts";
import { discoverCapabilities } from "./capabilities.ts";
import type {
    IntentId,
    ResolveResult,
    WorkspaceContextInput,
} from "./types.ts";

export type ResolveInput = {
    utterance: string;
    tenantId: string;
    product?: Product;
    context?: WorkspaceContextInput;
    /** Force a registered intent (skip classification). */
    intent_id?: string | null;
    /** When true, accept low-confidence primary without blocking ok. */
    accept_low_confidence?: boolean;
};

export function resolveDeveloperIntent(input: ResolveInput): ResolveResult {
    const product = input.product || "corporate";
    const context = input.context || {};
    const workspaceContext = buildWorkspaceContext(context);
    const events = [];

    let classification = classifyUtterance(input.utterance);
    if (input.intent_id && isRegisteredIntentId(input.intent_id)) {
        classification = {
            utterance: input.utterance,
            primary: {
                intent_id: input.intent_id as IntentId,
                score: 100,
                matched: ["forced"],
            },
            candidates: [
                {
                    intent_id: input.intent_id as IntentId,
                    score: 100,
                    matched: ["forced"],
                },
            ],
            ambiguous: false,
            confidence: "high",
        };
    }

    events.push(
        emitIntentEvent(input.tenantId, context.workspace_id, "developer_intent_classified", {
            intent_id: classification.primary?.intent_id ?? null,
            payload: {
                confidence: classification.confidence,
                ambiguous: classification.ambiguous,
                candidates: classification.candidates.map((c) => c.intent_id),
            },
        }),
    );

    const needsRecovery =
        !classification.primary ||
        classification.ambiguous ||
        classification.confidence === "low" ||
        classification.confidence === "none";

    let intentId: IntentId | null = classification.primary?.intent_id ?? null;
    let recovery = null;
    let suggestions = suggestFromHistory(context, 6);

    if (needsRecovery && !input.accept_low_confidence) {
        const rec = planRecovery({
            classification,
            validationOk: true,
            context,
        });
        recovery = rec.plan;
        suggestions = rec.suggestions;
        if (!intentId && rec.recoveredIntentId) {
            intentId = rec.recoveredIntentId;
        }
        events.push(
            emitIntentEvent(input.tenantId, context.workspace_id, "developer_intent_ambiguous", {
                intent_id: intentId,
                payload: { reason: recovery.reason },
            }),
        );
        events.push(
            emitIntentEvent(input.tenantId, context.workspace_id, "developer_intent_recovered", {
                intent_id: intentId,
                payload: { actions: recovery.actions },
            }),
        );
        // Ambiguous / unknown: do not produce executable request unless accept_low_confidence
        if (classification.ambiguous || !classification.primary) {
            events.push(
                emitIntentEvent(input.tenantId, context.workspace_id, "developer_intent_failed", {
                    intent_id: intentId,
                    payload: { reason: recovery.reason },
                }),
            );
            return {
                ok: false,
                intent_id: intentId,
                recipe_id: intentId ? resolveIntentDef(intentId)?.recipe_id ?? null : null,
                tool_requirements: intentId
                    ? mapIntentToRecipe(intentId)?.tool_requirements || []
                    : [],
                workspace_context: workspaceContext,
                execution: null,
                classification,
                validation: { ok: false, errors: [`recovery:${recovery.reason}`] },
                events,
                suggestions,
                recovery,
            };
        }
    }

    if (!intentId) {
        events.push(
            emitIntentEvent(input.tenantId, context.workspace_id, "developer_intent_failed", {
                payload: { reason: "no_intent" },
            }),
        );
        return {
            ok: false,
            intent_id: null,
            recipe_id: null,
            tool_requirements: [],
            workspace_context: workspaceContext,
            execution: null,
            classification,
            validation: { ok: false, errors: ["no_intent"] },
            events,
            suggestions,
            recovery,
        };
    }

    const mapping = mapIntentToRecipe(intentId);
    if (!mapping) {
        return {
            ok: false,
            intent_id: intentId,
            recipe_id: null,
            tool_requirements: [],
            workspace_context: workspaceContext,
            execution: null,
            classification,
            validation: { ok: false, errors: ["unmapped_intent"] },
            events,
            suggestions,
            recovery,
        };
    }

    events.push(
        emitIntentEvent(input.tenantId, context.workspace_id, "developer_intent_mapped", {
            intent_id: intentId,
            recipe_id: mapping.recipe_id,
            payload: { tool_ref: mapping.tool_ref },
        }),
    );

    const validation = validateMapping(mapping, product);
    events.push(
        emitIntentEvent(input.tenantId, context.workspace_id, "developer_intent_validated", {
            intent_id: intentId,
            recipe_id: mapping.recipe_id,
            payload: { ok: validation.ok, errors: validation.errors },
        }),
    );

    if (!validation.ok) {
        const rec = planRecovery({
            classification,
            validationOk: false,
            validationErrors: validation.errors,
            context,
        });
        events.push(
            emitIntentEvent(input.tenantId, context.workspace_id, "developer_intent_failed", {
                intent_id: intentId,
                recipe_id: mapping.recipe_id,
                payload: { errors: validation.errors },
            }),
        );
        return {
            ok: false,
            intent_id: intentId,
            recipe_id: mapping.recipe_id,
            tool_requirements: mapping.tool_requirements,
            workspace_context: workspaceContext,
            execution: null,
            classification,
            validation,
            events,
            suggestions: rec.suggestions,
            recovery: rec.plan,
        };
    }

    const execution = buildExecutionRequest({
        mapping,
        utterance: input.utterance,
        context,
        classification,
        recovery: recovery?.reason || null,
    });

    events.push(
        emitIntentEvent(input.tenantId, context.workspace_id, "developer_intent_resolved", {
            intent_id: intentId,
            recipe_id: mapping.recipe_id,
            payload: {
                tool_ref: mapping.tool_ref,
                confidence: classification.confidence,
            },
        }),
    );

    return {
        ok: true,
        intent_id: intentId,
        recipe_id: mapping.recipe_id,
        tool_requirements: mapping.tool_requirements,
        workspace_context: workspaceContext,
        execution,
        classification,
        validation,
        events,
        suggestions,
        recovery,
    };
}

export { discoverCapabilities };
