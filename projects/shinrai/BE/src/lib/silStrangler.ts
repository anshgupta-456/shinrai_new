/**
 * silStrangler.ts — P5-M4 / P5-C7 one-turn → one-orchestrator fence.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * OAD-P5-3 Ruled (A): per-recipe flag matrix. When SIL_ORCHESTRATOR=1, cutover
 * recipes route to SIL — including agent.tool_loop_v1 after Phase 6 Stage 8
 * transcript/mint parity (sil-phase6-exit-arb-2026-08-03).
 * Dual-start for the same turn is fail-closed (fatal).
 *
 * Moat approve / mint byte-parity are NOT owned here — leave approvals.ts alone.
 */

export type OrchestratorOwner = "sil" | "hermes";

/** SIL recipe ids (must match shinrai-sil plan compiler). */
export type SilRecipeId =
    | "chat.simple"
    | "rag.hybrid_v1"
    | "ocr.extract_v1"
    | "search.federated_v1"
    | "agent.tool_loop_v1";

/**
 * Cutover matrix when SIL_ORCHESTRATOR=1.
 * Rows with "sil" must never call Hermes runChatTurn for that turn.
 */
export const SIL_CUTOVER_MATRIX: Readonly<Record<SilRecipeId, OrchestratorOwner>> = {
    "chat.simple": "sil",
    "rag.hybrid_v1": "sil",
    "ocr.extract_v1": "sil",
    "search.federated_v1": "sil",
    "agent.tool_loop_v1": "sil",
};

export class DualOrchestratorError extends Error {
    readonly code = "sil.strangler.dual_orchestrator";

    constructor(message = "one turn must not start both SIL and Hermes") {
        super(message);
        this.name = "DualOrchestratorError";
    }
}

export function silOrchestratorEnabled(
    env: NodeJS.ProcessEnv = process.env,
): boolean {
    return (env.SIL_ORCHESTRATOR || "").trim() === "1";
}

export function ownerForRecipe(
    recipeId: string,
    env: NodeJS.ProcessEnv = process.env,
): OrchestratorOwner {
    if (!silOrchestratorEnabled(env)) return "hermes";
    const mapped = SIL_CUTOVER_MATRIX[recipeId as SilRecipeId];
    return mapped ?? "hermes";
}

/** Heuristic recipe pick for Core chat turns (OAD-P5-3 matrix). */
export function selectRecipeForChatTurn(input: {
    message: string;
    ground?: boolean;
    hasOcrAttachment?: boolean;
    searchIntent?: boolean;
    toolHeavy?: boolean;
}): SilRecipeId {
    if (input.toolHeavy) return "agent.tool_loop_v1";
    if (input.hasOcrAttachment) return "ocr.extract_v1";
    if (input.searchIntent) return "search.federated_v1";
    if (input.ground) return "rag.hybrid_v1";
    return "chat.simple";
}

/** Detect mint-heavy email/calendar/approve asks that route to agent.tool_loop_v1. */
export function detectToolHeavyIntent(message: string): boolean {
    const m = message.toLowerCase();
    if (
        /\b(send|draft|compose|reply|forward)\b.*\b(email|mail|inbox)\b/.test(m) ||
        /\b(email|mail)\b.*\b(send|draft|compose|reply)\b/.test(m)
    ) {
        return true;
    }
    if (/\b(schedule|create|book|cancel)\b.*\b(meeting|calendar|event)\b/.test(m)) {
        return true;
    }
    if (/メール.*(送|下書き|返信)|予定.*(作成|追加|キャンセル)/.test(message)) {
        return true;
    }
    if (/\b(approve|approval|hanko|seal)\b/.test(m) || /承認|ハンコ|捺印/.test(message)) {
        return true;
    }
    return false;
}

export function detectSearchIntent(message: string): boolean {
    const m = message.toLowerCase();
    if (/\b(search|find|look up|omnisearch)\b/.test(m)) return true;
    if (/検索|探して|調べて/.test(message)) return true;
    return false;
}

/**
 * Arm exactly one orchestrator for a turn. Calling startSil then startHermes
 * (or twice) throws DualOrchestratorError — mutation-proven fence.
 */
export function armTurn(owner: OrchestratorOwner): {
    owner: OrchestratorOwner;
    startSil: () => void;
    startHermes: () => void;
    started: () => OrchestratorOwner | null;
} {
    let started: OrchestratorOwner | null = null;

    function start(which: OrchestratorOwner): void {
        if (started !== null) {
            // eslint-disable-next-line no-console
            console.error(
                `[sil-strangler] FATAL dual orchestrator: already=${started} attempted=${which}`,
            );
            throw new DualOrchestratorError(
                `orchestrator already started (${started}); refused ${which}`,
            );
        }
        if (which !== owner) {
            // eslint-disable-next-line no-console
            console.error(
                `[sil-strangler] FATAL wrong arm: owner=${owner} attempted=${which}`,
            );
            throw new DualOrchestratorError(
                `turn owner is ${owner}; refused to start ${which}`,
            );
        }
        started = which;
    }

    return {
        owner,
        startSil: () => start("sil"),
        startHermes: () => start("hermes"),
        started: () => started,
    };
}
