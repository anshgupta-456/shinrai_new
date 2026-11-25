/**
 * runtimeStateless.ts — the agent runtime keeps no conversation; Core sends it with every run.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * SHINRAI_RUNTIME_STATELESS=1 (2026-11-08): the runtimes run on a shared GPU server that must store none of the user's data,
 * so the chat history lives only in Core. Every run then carries `conversation_history` — the chat so far, or an empty list for
 * a run with none — and Hermes, which attaches its session store only when that key is absent, keeps nothing between runs.
 * Read when used (BE/.env is loaded after module load in some entry points).
 */
export function runtimeStateless(env: NodeJS.ProcessEnv = process.env): boolean {
    const v = (env.SHINRAI_RUNTIME_STATELESS ?? "").trim().toLowerCase();
    return v === "1" || v === "true" || v === "yes" || v === "on";
}
