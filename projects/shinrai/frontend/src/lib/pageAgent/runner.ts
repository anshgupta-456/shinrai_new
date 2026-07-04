/**
 * runner.ts — PageAgent turn loop (DOM snapshot → BE plan → execute).
 */
import type { ApiOptions } from "@/lib/coreClient";
import { planUiStep, type UiPlanResponse } from "@/lib/coreClient";
import { captureDomSnapshot } from "./domSnapshot";
import { executeUiPlan } from "./executor";
import type { UiPlanResult, UiActionKind } from "./types";

const ALLOWED: UiActionKind[] = ["click", "fill", "scroll", "navigate", "done", "moat_handoff"];

function normalizePlan(plan: UiPlanResponse): UiPlanResult {
    const action = ALLOWED.includes(plan.action as UiActionKind)
        ? (plan.action as UiActionKind)
        : "done";
    return {
        action,
        target_id: plan.target_id,
        value: plan.value,
        reason: plan.reason,
        moat_kind: plan.moat_kind,
    };
}

const MAX_STEPS = 10;

export interface RunPageAgentOpts {
    instruction: string;
    page: string;
    api: ApiOptions;
    navigate: (path: string) => void;
    onStep?: (step: number, plan: UiPlanResult, outcome: string) => void;
}

export async function runPageAgent(opts: RunPageAgentOpts): Promise<{ ok: boolean; summary: string }> {
    const history: string[] = [];
    const locale = opts.api.locale ?? "en";

    for (let step = 1; step <= MAX_STEPS; step += 1) {
        const elements = captureDomSnapshot();
        if (!elements.length) {
            return { ok: false, summary: "empty_dom" };
        }

        const plan = normalizePlan(
            await planUiStep(opts.api, {
                instruction: opts.instruction,
                page: opts.page,
                locale,
                elements,
                history,
            }),
        );

        const outcome = executeUiPlan(plan, {
            page: opts.page,
            locale,
            instruction: opts.instruction,
            navigate: opts.navigate,
        });

        const line = `${plan.action}:${outcome.summary}`;
        history.push(line);
        opts.onStep?.(step, plan, outcome.summary);

        if (plan.action === "done" || outcome.summary.startsWith("moat_handoff") || outcome.summary.startsWith("blocked_moat")) {
            return { ok: true, summary: outcome.summary };
        }
        if (!outcome.ok && "stop" in outcome && outcome.stop) {
            return { ok: false, summary: outcome.summary };
        }

        await new Promise((r) => setTimeout(r, 350));
    }

    return { ok: false, summary: "max_steps" };
}
