/**
 * Phase 6 Wave 2 — Terminal Execute (sandboxed, allowlisted, timed).
 * Distinct from Wave 1 read-only virtual terminal (no OS spawn).
 */
import { DevSandboxError } from "./sandbox.ts";
import {
    runSandboxedProcess,
    tokenizeCommandLine,
    PROCESS_ALLOWLIST,
    type ProcessRunResult,
} from "./processSandbox.ts";

export type TerminalExecResult = {
    command: string;
    argv: string[];
    process: ProcessRunResult;
    ok: boolean;
};

export async function runTerminalExecute(
    rootPath: string,
    args: Record<string, unknown> = {},
    env: NodeJS.ProcessEnv = process.env,
): Promise<TerminalExecResult> {
    let argv: string[];
    if (Array.isArray(args.argv) && args.argv.every((x) => typeof x === "string")) {
        argv = args.argv as string[];
    } else {
        const line = String(args.command ?? args.line ?? "");
        argv = tokenizeCommandLine(line);
    }
    const cmd = (argv[0] ?? "").toLowerCase();
    // Extra hard rejects beyond allowlist
    for (const bad of ["rm", "sudo", "chmod", "chown", "curl", "wget", "ssh", "powershell", "pwsh", "bash", "sh", "cmd"]) {
        if (cmd === bad || cmd === `${bad}.exe` || cmd === `${bad}.cmd`) {
            throw new DevSandboxError(
                "command_not_allowlisted",
                `command forbidden: ${cmd}`,
                403,
            );
        }
    }
    if (!PROCESS_ALLOWLIST.has(cmd)) {
        throw new DevSandboxError(
            "command_not_allowlisted",
            `command not allowlisted: ${cmd}`,
            403,
        );
    }
    // Reject git network verbs if someone runs `git push` via terminal
    if (cmd === "git" || cmd === "git.exe") {
        const sub = (argv[1] ?? "").toLowerCase();
        const forbidden = new Set([
            "push",
            "pull",
            "fetch",
            "clone",
            "remote",
            "submodule",
            "rebase",
            "reset",
            "clean",
            "config",
            "credential",
        ]);
        if (forbidden.has(sub)) {
            throw new DevSandboxError("git_forbidden", `git ${sub} forbidden via terminal`, 403);
        }
    }

    const processResult = await runSandboxedProcess(
        rootPath,
        {
            argv,
            cwdRel: typeof args.cwd === "string" ? args.cwd : ".",
            timeoutMs: typeof args.timeout_ms === "number" ? args.timeout_ms : 60_000,
            maxStdoutBytes:
                typeof args.max_stdout_bytes === "number" ? args.max_stdout_bytes : undefined,
            maxStderrBytes:
                typeof args.max_stderr_bytes === "number" ? args.max_stderr_bytes : undefined,
        },
        env,
    );
    return {
        command: argv.join(" "),
        argv,
        process: processResult,
        ok: processResult.exit_code === 0 && !processResult.timed_out,
    };
}
