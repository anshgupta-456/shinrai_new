/**
 * Workspace context assembly — presentation/request metadata only.
 */

import type { WorkspaceContextInput } from "./types.ts";

export function buildWorkspaceContext(input: WorkspaceContextInput = {}): Record<string, unknown> {
    return {
        workspace_id: input.workspace_id || null,
        project_id: input.project_id || null,
        workspace_root: input.workspace_root || null,
        product: input.product || null,
        locale: input.locale || null,
        path: input.path || null,
        query: input.query || null,
        cwd: input.cwd || null,
        recent_count: Array.isArray(input.recent) ? input.recent.length : 0,
    };
}

/**
 * Extract deterministic args from utterance + context for the mapped intent.
 */
export function extractArgs(
    intentId: string,
    utterance: string,
    context: WorkspaceContextInput = {},
): Record<string, unknown> {
    const args: Record<string, unknown> = {};
    if (context.path) args.path = context.path;
    if (context.query) args.query = context.query;
    if (context.cwd) args.cwd = context.cwd;

    const text = String(utterance || "");

    if (intentId === "intent.dev.search" && !args.query) {
        const m =
            text.match(/\b(?:search|find|grep|look for|where is)\s+["']?(.+?)["']?\s*$/i) ||
            text.match(/検索[：:\s]*(.+)$/i);
        if (m?.[1]) args.query = m[1].trim();
        else args.query = text;
    }

    if (
        (intentId === "intent.dev.read_file" ||
            intentId === "intent.dev.stat" ||
            intentId === "intent.dev.explore") &&
        !args.path
    ) {
        const m = text.match(
            /\b(?:read|open|cat|view|stat)\s+([A-Za-z0-9_./\\-]+(?:\.[A-Za-z0-9]+)?)\b/i,
        );
        if (m?.[1]) args.path = m[1];
        else if (intentId === "intent.dev.explore") args.path = ".";
    }

    if (intentId === "intent.dev.git_commit" && !args.message) {
        const m = text.match(/\bcommit(?:\s+changes)?(?:\s+with)?(?:\s+message)?\s+["'](.+?)["']/i);
        if (m?.[1]) args.message = m[1];
        else if (/\bcommit\b/i.test(text)) args.message = "chore: update";
    }

    if (intentId === "intent.dev.git_checkout") {
        const m = text.match(/\b(?:checkout|switch(?:\s+to)?(?:\s+branch)?)\s+([A-Za-z0-9_./-]+)/i);
        if (m?.[1] && m[1].toLowerCase() !== "branch") {
            args.ref = m[1];
            args.branch = m[1];
        }
    }

    if (intentId === "intent.dev.git_stage" && !args.paths) {
        args.paths = ["."];
    }

    if (intentId === "intent.dev.build" && !args.script) {
        args.script = "build";
    }

    if (intentId === "intent.dev.test") {
        const m = text.match(/\b(?:test|filter)\s+["']?([A-Za-z0-9_*./-]+)["']?/i);
        if (m?.[1] && !/^(tests?|unit)$/i.test(m[1])) args.filter = m[1];
    }

    if (
        (intentId === "intent.dev.terminal_readonly" ||
            intentId === "intent.dev.terminal_exec") &&
        !args.command
    ) {
        const m = text.match(/\b(?:run|execute)\s+(?:command\s+)?["'](.+?)["']/i);
        if (m?.[1]) args.command = m[1];
    }

    return args;
}
