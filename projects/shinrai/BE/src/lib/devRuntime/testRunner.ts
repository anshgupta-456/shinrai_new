/**
 * Phase 6 Wave 2 — Test Runner (unit/integration/filtered; watch disabled).
 */
import { DevSandboxError } from "./sandbox.ts";
import { runSandboxedProcess, type ProcessRunResult } from "./processSandbox.ts";

export type TestKind = "unit" | "integration" | "filtered";

export type TestResult = {
    kind: TestKind;
    process: ProcessRunResult;
    status: "passed" | "failed" | "timed_out";
    logs: { stdout: string; stderr: string };
};

function testArgv(kind: TestKind, args: Record<string, unknown>): string[] {
    if (Array.isArray(args.argv) && args.argv.every((x) => typeof x === "string")) {
        const argv = args.argv as string[];
        if (argv.some((a) => /^(--watch|-w|--watchAll)$/i.test(a))) {
            throw new DevSandboxError("watch_forbidden", "watch mode forbidden in test runner", 403);
        }
        return argv;
    }
    switch (kind) {
        case "unit":
            return ["npm", "run", "test:unit", "--", "--watch=false"];
        case "integration":
            return ["npm", "run", "test:integration", "--", "--watch=false"];
        case "filtered": {
            const filter = String(args.filter ?? args.grep ?? "").trim();
            if (!filter) {
                throw new DevSandboxError("filter_required", "filter required for filtered tests", 400);
            }
            if (filter.length > 200 || /[;&|`$<>]/.test(filter)) {
                throw new DevSandboxError("invalid_filter", "unsafe test filter", 403);
            }
            // node:test style -t / vitest -t
            return ["npm", "run", "test:unit", "--", "--test-name-pattern", filter];
        }
        default: {
            const _e: never = kind;
            throw new DevSandboxError("test_kind_unknown", `unknown ${_e}`, 400);
        }
    }
}

export async function runTests(
    rootPath: string,
    kind: TestKind,
    args: Record<string, unknown> = {},
    env: NodeJS.ProcessEnv = process.env,
): Promise<TestResult> {
    const argv = testArgv(kind, args);
    const processResult = await runSandboxedProcess(
        rootPath,
        {
            argv,
            cwdRel: typeof args.cwd === "string" ? args.cwd : ".",
            timeoutMs: typeof args.timeout_ms === "number" ? args.timeout_ms : 180_000,
            maxStdoutBytes: 1_000_000,
            maxStderrBytes: 512_000,
            envExtra: { CI: "1" },
        },
        env,
    );
    const status = processResult.timed_out
        ? "timed_out"
        : processResult.exit_code === 0
          ? "passed"
          : "failed";
    return {
        kind,
        process: processResult,
        status,
        logs: { stdout: processResult.stdout, stderr: processResult.stderr },
    };
}
