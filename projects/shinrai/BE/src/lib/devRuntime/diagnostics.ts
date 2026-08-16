/**
 * Phase 6 Wave 2 — Diagnostics (lint / typecheck / compile) via process sandbox.
 */
import { DevSandboxError } from "./sandbox.ts";
import { runSandboxedProcess, type ProcessRunResult } from "./processSandbox.ts";

export type DiagnosticKind = "lint" | "typecheck" | "compile";

export type DiagnosticProblem = {
    file?: string;
    line?: number;
    column?: number;
    severity: "error" | "warning" | "info";
    message: string;
    source?: string;
};

export type DiagnosticResult = {
    kind: DiagnosticKind;
    process: ProcessRunResult;
    problems: DiagnosticProblem[];
    ok: boolean;
};

function defaultArgv(kind: DiagnosticKind, args: Record<string, unknown>): string[] {
    if (Array.isArray(args.argv) && args.argv.every((x) => typeof x === "string")) {
        return args.argv as string[];
    }
    switch (kind) {
        case "lint":
            return ["npx", "eslint", ".", "--max-warnings=0"];
        case "typecheck":
            return ["npx", "tsc", "--noEmit", "-p", "tsconfig.json"];
        case "compile":
            return ["npx", "tsc", "-p", "tsconfig.json"];
        default: {
            const _e: never = kind;
            throw new DevSandboxError("diagnostic_unknown", `unknown kind ${_e}`, 400);
        }
    }
}

/** Best-effort parse of tsc/eslint-ish lines into problems. */
export function collectProblems(stdout: string, stderr: string): DiagnosticProblem[] {
    const text = `${stdout}\n${stderr}`;
    const problems: DiagnosticProblem[] = [];
    const re =
        /^(.+?)\((\d+),(\d+)\):\s*(error|warning|info)\s+TS\d+:\s*(.+)$/gm;
    let m: RegExpExecArray | null;
    while ((m = re.exec(text))) {
        problems.push({
            file: m[1],
            line: Number(m[2]),
            column: Number(m[3]),
            severity: (m[4] as "error" | "warning" | "info") ?? "error",
            message: (m[5] ?? "").trim(),
            source: "tsc",
        });
    }
    const eslintRe = /^(.+?):(\d+):(\d+):\s*(error|warning|info)\s+(.+)$/gm;
    while ((m = eslintRe.exec(text))) {
        problems.push({
            file: m[1],
            line: Number(m[2]),
            column: Number(m[3]),
            severity: (m[4] as "error" | "warning" | "info") ?? "error",
            message: (m[5] ?? "").trim(),
            source: "eslint",
        });
    }
    if (problems.length === 0 && /error/i.test(text)) {
        const first = text
            .split(/\r?\n/)
            .map((l) => l.trim())
            .find((l) => /error/i.test(l));
        if (first) {
            problems.push({ severity: "error", message: first.slice(0, 500), source: "raw" });
        }
    }
    return problems.slice(0, 500);
}

export async function runDiagnostics(
    rootPath: string,
    kind: DiagnosticKind,
    args: Record<string, unknown> = {},
    env: NodeJS.ProcessEnv = process.env,
): Promise<DiagnosticResult> {
    const argv = defaultArgv(kind, args);
    const processResult = await runSandboxedProcess(
        rootPath,
        {
            argv,
            cwdRel: typeof args.cwd === "string" ? args.cwd : ".",
            timeoutMs: typeof args.timeout_ms === "number" ? args.timeout_ms : 120_000,
        },
        env,
    );
    return {
        kind,
        process: processResult,
        problems: collectProblems(processResult.stdout, processResult.stderr),
        ok: processResult.exit_code === 0 && !processResult.timed_out,
    };
}
