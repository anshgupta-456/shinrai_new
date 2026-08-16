/**
 * localFirst/history.ts — build explicit conversation_history for Hermes/SIL.
 * B4 wedge: when local-first, Core supplies transcript from catalog.db so
 * multi-turn recall does not depend on Hermes SessionDB hydration.
 * SessionDB may still write (Hermes default); local catalog remains SoR for FE.
 */
export type HistoryMessage = {
    role: "user" | "assistant";
    content: string;
};

const DEFAULT_MAX_TURNS = 40;
const DEFAULT_MAX_CHARS = 80_000;

/**
 * Map persisted turns → OpenAI-style history for POST /v1/runs conversation_history.
 * Caller should pass prior turns only (exclude the current user message that rides `input`).
 */
export function buildConversationHistory(
    turns: ReadonlyArray<{ role: string; content: string }>,
    opts?: { maxTurns?: number; maxChars?: number },
): HistoryMessage[] {
    const maxTurns = opts?.maxTurns ?? DEFAULT_MAX_TURNS;
    const maxChars = opts?.maxChars ?? DEFAULT_MAX_CHARS;
    const out: HistoryMessage[] = [];
    for (const t of turns) {
        if (t.role !== "user" && t.role !== "assistant") continue;
        const content = String(t.content ?? "").trim();
        if (!content) continue;
        out.push({ role: t.role, content });
    }
    // Keep the most recent window.
    let window = out.length > maxTurns ? out.slice(out.length - maxTurns) : out;
    let chars = window.reduce((n, m) => n + m.content.length, 0);
    while (window.length > 1 && chars > maxChars) {
        const dropped = window.shift();
        chars -= dropped?.content.length ?? 0;
    }
    return window;
}

/** After appending the current user turn, history = all but the last row. */
export function priorTurnsForHistory<T extends { role: string; content: string }>(
    turnsIncludingCurrentUser: readonly T[],
): T[] {
    if (turnsIncludingCurrentUser.length === 0) return [];
    return turnsIncludingCurrentUser.slice(0, -1) as T[];
}
