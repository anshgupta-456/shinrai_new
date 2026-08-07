/**
 * Phase 6 Wave 2 — Build Runner (allowlisted, sandboxed, no watch).
 */
import { DevSandboxError } from "./sandbox.ts";
import { runSandboxedProcess, type ProcessRunResult } from "./processSandbox.ts";

export type BuildResult = {
    process: ProcessRunResult;
    status: "succeeded" | "failed" | "timed_out";
    logs: { stdout: string; stderr: string };
};

function buildArgv(args: Record<string, unknown>): string[] {
    if (Array.isArray(args.argv) && args.argv.every((x) => typeof x === "string")) {
        const argv = args.argv as string[];
        // Reject watch flags
        if (argv.some((a) => /^(--watch|-w)$/i.test(a))) {
            throw new DevSandboxError("watch_forbidden", "watch mode forbidden in build runner", 403);
        }
        return argv;
    }
    const script = typeof args.script === "string" && args.script.trim() ? args.script.trim() : "build";
    if (!/^[A-Za-z0-9:_.-]+$/.test(script)) {
        throw new DevSandboxError("invalid_script", "unsafe npm script name", 403);
    }
    return ["npm", "run", script, "--", "--no-watch"];
}

export async function runBuild(
    rootPath: string,
    args: Record<string, unknown> = {},
    env: NodeJS.ProcessEnv = process.env,
): Promise<BuildResult> {
    const argv = buildArgv(args);
    const processResult = await runSandboxedProcess(
        rootPath,
        {
            argv,
            cwdRel: typeof args.cwd === "string" ? args.cwd : ".",
            timeoutMs: typeof args.timeout_ms === "number" ? args.timeout_ms : 180_000,
            maxStdoutBytes: typeof args.max_stdout_bytes === "number" ? args.max_stdout_bytes : 1_000_000,
            maxStderrBytes: typeof args.max_stderr_bytes === "number" ? args.max_stderr_bytes : 512_000,
            envExtra: { npm_config_yes: "true" },
        },
        env,
    );
    const status = processResult.timed_out
        ? "timed_out"
        : processResult.exit_code === 0
          ? "succeeded"
          : "failed";
    return {
        process: processResult,
        status,
        logs: { stdout: processResult.stdout, stderr: processResult.stderr },
    };
}
