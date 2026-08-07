/**
 * Phase 6 Wave 2 — Git Runtime (Tool Runtime local_sandbox only).
 * Allowlisted subcommands via process sandbox. No push/pull/fetch/clone.
 */
import { DevSandboxError } from "./sandbox.ts";
import { runSandboxedProcess, type ProcessRunResult } from "./processSandbox.ts";

const ALLOWED_SUBCOMMANDS = new Set([
    "status",
    "log",
    "branch",
    "checkout",
    "add",
    "stage", // alias → add
    "commit",
    "revert",
    "diff",
    "show",
    "rev-parse",
]);

/** Hard-forbidden git verbs (network / rewrite history / config mutation). */
const FORBIDDEN_SUBCOMMANDS = new Set([
    "push",
    "pull",
    "fetch",
    "clone",
    "remote",
    "submodule",
    "filter-branch",
    "rebase",
    "reset",
    "clean",
    "gc",
    "config",
    "credential",
    "send-email",
    "request-pull",
    "daemon",
]);

export type GitOp =
    | "status"
    | "log"
    | "branch"
    | "checkout"
    | "stage"
    | "commit"
    | "revert";

export type GitRunResult = {
    op: GitOp;
    argv: string[];
    process: ProcessRunResult;
    ok: boolean;
};

function assertSafeRef(name: string, label: string): string {
    const n = (name ?? "").trim();
    if (!n) throw new DevSandboxError("invalid_ref", `${label} required`, 400);
    if (n.length > 200) throw new DevSandboxError("invalid_ref", `${label} too long`, 400);
    if (!/^[A-Za-z0-9._\/@+-]+$/.test(n) || n.includes("..")) {
        throw new DevSandboxError("invalid_ref", `unsafe ${label}`, 403);
    }
    return n;
}

function assertSafePathArg(p: string): string {
    const s = (p ?? "").trim().replace(/\\/g, "/");
    if (!s) throw new DevSandboxError("invalid_path", "path required", 400);
    if (s.startsWith("/") || /^[a-zA-Z]:/.test(s) || s.includes("..") || s.includes("\0")) {
        throw new DevSandboxError("path_traversal", "unsafe git path", 403);
    }
    return s;
}

function buildArgv(op: GitOp, args: Record<string, unknown>): string[] {
    switch (op) {
        case "status":
            return ["git", "status", "--porcelain=v1", "-b"];
        case "log": {
            const n =
                typeof args.limit === "number" && args.limit > 0 && args.limit <= 100
                    ? Math.trunc(args.limit)
                    : 20;
            return ["git", "log", `-n${n}`, "--oneline", "--no-color"];
        }
        case "branch": {
            if (args.list === false && typeof args.name === "string") {
                // create branch (no checkout)
                const name = assertSafeRef(args.name, "branch");
                return ["git", "branch", name];
            }
            return ["git", "branch", "--list", "--no-color"];
        }
        case "checkout": {
            const ref = assertSafeRef(String(args.ref ?? args.branch ?? ""), "ref");
            const argv = ["git", "checkout"];
            if (args.create === true) argv.push("-b");
            argv.push(ref);
            return argv;
        }
        case "stage": {
            const paths = Array.isArray(args.paths)
                ? args.paths.map((p) => assertSafePathArg(String(p)))
                : typeof args.path === "string"
                  ? [assertSafePathArg(args.path)]
                  : ["."];
            if (paths.length === 1 && paths[0] === ".") {
                return ["git", "add", "-A", "--", "."];
            }
            return ["git", "add", "--", ...paths];
        }
        case "commit": {
            const message = String(args.message ?? "").trim();
            if (!message) {
                throw new DevSandboxError("commit_message_required", "commit message required", 400);
            }
            if (message.length > 2_000) {
                throw new DevSandboxError("commit_message_too_long", "commit message too long", 400);
            }
            if (/[;&|`$<>]|\$\(|`|\n|\r/.test(message) && !args.allow_multiline) {
                // allow newlines only via explicit flag; default reject shell meta
                if (/[;&|`$<>]|\$\(|`/.test(message)) {
                    throw new DevSandboxError(
                        "shell_meta_forbidden",
                        "unsafe characters in commit message",
                        403,
                    );
                }
            }
            return ["git", "commit", "-m", message.replace(/\r?\n/g, " ").slice(0, 2_000)];
        }
        case "revert": {
            const ref = assertSafeRef(String(args.ref ?? args.commit ?? "HEAD"), "ref");
            // --no-edit to avoid editor; never network
            return ["git", "revert", "--no-edit", ref];
        }
        default: {
            const _e: never = op;
            throw new DevSandboxError("git_op_unknown", `unknown git op: ${_e}`, 400);
        }
    }
}

export async function runGitOp(
    rootPath: string,
    op: GitOp,
    args: Record<string, unknown> = {},
    env: NodeJS.ProcessEnv = process.env,
): Promise<GitRunResult> {
    const argv = buildArgv(op, args);
    const sub = argv[1] ?? "";
    if (FORBIDDEN_SUBCOMMANDS.has(sub)) {
        throw new DevSandboxError("git_forbidden", `git ${sub} forbidden`, 403);
    }
    if (!ALLOWED_SUBCOMMANDS.has(sub) && sub !== "add") {
        // stage maps to add
        if (!(op === "stage" && sub === "add")) {
            throw new DevSandboxError("git_forbidden", `git ${sub} not allowlisted`, 403);
        }
    }
    const processResult = await runSandboxedProcess(
        rootPath,
        {
            argv,
            cwdRel: typeof args.cwd === "string" ? args.cwd : ".",
            timeoutMs: typeof args.timeout_ms === "number" ? args.timeout_ms : 60_000,
        },
        env,
    );
    return {
        op,
        argv,
        process: processResult,
        ok: processResult.exit_code === 0 && !processResult.timed_out,
    };
}
