/**
 * Phase 6 Wave 2 — sandboxed process runner (Tool Runtime local_sandbox only).
 * Jail + allowlist + timeout + stdout/stderr caps + env filter + secret scrub.
 * Never a second scheduler — invoked only via Tool Runtime.
 */
import { spawn } from "node:child_process";
import { basename, delimiter, isAbsolute, join } from "node:path";
import { existsSync } from "node:fs";
import { DevSandboxError, openSandboxRoot, resolveSandboxPath } from "./sandbox.ts";

export const DEFAULT_TIMEOUT_MS = 60_000;
export const DEFAULT_MAX_STDOUT_BYTES = 512_000;
export const DEFAULT_MAX_STDERR_BYTES = 256_000;
export const HARD_MAX_TIMEOUT_MS = 300_000;
export const HARD_MAX_OUTPUT_BYTES = 2_000_000;

/** Commands allowed for Wave 2 terminal / build / test / diagnostics. */
export const PROCESS_ALLOWLIST = new Set([
    "git",
    "npm",
    "npx",
    "node",
    "tsc",
    "eslint",
    "prettier",
    "python",
    "python3",
    "pip",
    "uv",
    "cargo",
    "go",
    "make",
    "cmake",
    "dotnet",
    "git.exe",
    "npm.cmd",
    "npx.cmd",
    "node.exe",
]);

const SECRET_ENV_KEYS =
    /^(.*(_)?(SECRET|TOKEN|PASSWORD|PASSWD|API_KEY|PRIVATE_KEY|CREDENTIAL).*|SHINRAI_MOAT_SECRET|SUPABASE_JWT_SECRET|SIL_INTEL_TOKEN|AWS_|AZURE_|GCP_)/i;

const SECRET_SCRUB_RE =
    /(Bearer\s+[A-Za-z0-9\-._~+/]+=*|sk-[A-Za-z0-9]{8,}|ghp_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})/gi;

export type ProcessRunOpts = {
    cwdRel?: string;
    argv: string[];
    timeoutMs?: number;
    maxStdoutBytes?: number;
    maxStderrBytes?: number;
    envExtra?: Record<string, string>;
};

export type ProcessRunResult = {
    argv: string[];
    cwd: string;
    exit_code: number | null;
    signal: string | null;
    timed_out: boolean;
    stdout: string;
    stderr: string;
    stdout_truncated: boolean;
    stderr_truncated: boolean;
    duration_ms: number;
};

function scrubSecrets(text: string): string {
    return text.replace(SECRET_SCRUB_RE, "[REDACTED]");
}

function filterEnv(
    base: NodeJS.ProcessEnv,
    extra?: Record<string, string>,
): NodeJS.ProcessEnv {
    const out: NodeJS.ProcessEnv = {
        PATH: base.PATH ?? base.Path ?? "",
        Path: base.Path ?? base.PATH ?? "",
        LANG: base.LANG ?? "C.UTF-8",
        LC_ALL: base.LC_ALL ?? "C.UTF-8",
        HOME: base.HOME,
        USERPROFILE: base.USERPROFILE,
        SystemRoot: base.SystemRoot,
        TEMP: base.TEMP,
        TMP: base.TMP,
        TMPDIR: base.TMPDIR,
        ComSpec: base.ComSpec,
        PATHEXT: base.PATHEXT,
        NUMBER_OF_PROCESSORS: base.NUMBER_OF_PROCESSORS,
        PROCESSOR_ARCHITECTURE: base.PROCESSOR_ARCHITECTURE,
        OS: base.OS,
        TERM: "dumb",
        CI: "1",
        FORCE_COLOR: "0",
        NO_COLOR: "1",
        CHOKIDAR_USEPOLLING: "0",
    };
    if (base.NODE_ENV) out.NODE_ENV = base.NODE_ENV;
    if (base.TZ) out.TZ = base.TZ;
    if (extra) {
        for (const [k, v] of Object.entries(extra)) {
            if (SECRET_ENV_KEYS.test(k)) continue;
            out[k] = v;
        }
    }
    for (const k of Object.keys(out)) {
        if (SECRET_ENV_KEYS.test(k)) delete out[k];
    }
    return out;
}

export function validateArgv(argv: string[]): void {
    if (!Array.isArray(argv) || argv.length === 0) {
        throw new DevSandboxError("argv_required", "command argv required", 400);
    }
    if (argv.length > 64) {
        throw new DevSandboxError("argv_too_long", "too many argv entries", 400);
    }
    for (const a of argv) {
        if (typeof a !== "string") {
            throw new DevSandboxError("invalid_arg", "argv entries must be strings", 400);
        }
        if (a.length > 4_000) {
            throw new DevSandboxError("invalid_arg", "argv entry too long", 400);
        }
        if (a.includes("\0")) {
            throw new DevSandboxError("invalid_arg", "NUL in argv forbidden", 400);
        }
    }
    const cmd = basename(argv[0]!).toLowerCase();
    if (!PROCESS_ALLOWLIST.has(cmd)) {
        throw new DevSandboxError(
            "command_not_allowlisted",
            `command not allowlisted: ${cmd}`,
            403,
        );
    }
    for (let i = 0; i < argv.length; i++) {
        const a = argv[i]!;
        if (/[;&|`$<>]|\$\(|`|\n|\r/.test(a)) {
            throw new DevSandboxError(
                "shell_meta_forbidden",
                "shell metacharacters forbidden in process argv",
                403,
            );
        }
        if (i > 0 && (a === ".." || a.startsWith("../") || a.startsWith("..\\"))) {
            throw new DevSandboxError("path_traversal", "parent traversal in argv forbidden", 403);
        }
    }
}

function resolveCommand(cmd: string, env: NodeJS.ProcessEnv): string {
    if (isAbsolute(cmd) || /^[a-zA-Z]:[\\/]/.test(cmd)) {
        throw new DevSandboxError(
            "absolute_command_forbidden",
            "absolute command paths forbidden — use allowlisted basename",
            403,
        );
    }
    const base = basename(cmd);
    const pathEnv = env.PATH ?? env.Path ?? "";
    const exts =
        process.platform === "win32"
            ? (env.PATHEXT ?? ".EXE;.CMD;.BAT;.COM").split(";").filter(Boolean)
            : [""];
    for (const dir of pathEnv.split(delimiter)) {
        if (!dir) continue;
        const plain = join(dir, base);
        if (existsSync(plain)) return plain;
        for (const ext of exts) {
            if (!ext) continue;
            const candidate = join(dir, base + ext);
            if (existsSync(candidate)) return candidate;
        }
    }
    return base;
}

/** Run an allowlisted command inside the workspace jail. */
export async function runSandboxedProcess(
    rootPath: string,
    opts: ProcessRunOpts,
    env: NodeJS.ProcessEnv = process.env,
): Promise<ProcessRunResult> {
    const sandbox = openSandboxRoot(rootPath);
    const cwdRel = (opts.cwdRel ?? ".").trim() || ".";
    const cwdAbs = resolveSandboxPath(sandbox, cwdRel);
    validateArgv(opts.argv);

    const timeoutMs = Math.min(
        Math.max(1, opts.timeoutMs ?? DEFAULT_TIMEOUT_MS),
        HARD_MAX_TIMEOUT_MS,
    );
    const maxOut = Math.min(
        Math.max(1, opts.maxStdoutBytes ?? DEFAULT_MAX_STDOUT_BYTES),
        HARD_MAX_OUTPUT_BYTES,
    );
    const maxErr = Math.min(
        Math.max(1, opts.maxStderrBytes ?? DEFAULT_MAX_STDERR_BYTES),
        HARD_MAX_OUTPUT_BYTES,
    );

    const filtered = filterEnv(env, opts.envExtra);
    const cmdPath = resolveCommand(opts.argv[0]!, filtered);
    const args = opts.argv.slice(1);
    const started = Date.now();

    return new Promise((resolvePromise, reject) => {
        let stdout = Buffer.alloc(0);
        let stderr = Buffer.alloc(0);
        let stdoutTrunc = false;
        let stderrTrunc = false;
        let timedOut = false;
        let settled = false;

        let child;
        try {
            child = spawn(cmdPath, args, {
                cwd: cwdAbs,
                env: filtered,
                windowsHide: true,
                shell: false,
                stdio: ["ignore", "pipe", "pipe"],
            });
        } catch (err) {
            reject(
                new DevSandboxError(
                    "spawn_failed",
                    err instanceof Error ? err.message : "spawn failed",
                    500,
                ),
            );
            return;
        }

        const timer = setTimeout(() => {
            timedOut = true;
            try {
                child.kill("SIGTERM");
            } catch {
                /* ignore */
            }
            setTimeout(() => {
                try {
                    child.kill("SIGKILL");
                } catch {
                    /* ignore */
                }
            }, 2_000).unref?.();
        }, timeoutMs);

        child.stdout?.on("data", (chunk: Buffer) => {
            if (stdout.length >= maxOut) {
                stdoutTrunc = true;
                return;
            }
            const room = maxOut - stdout.length;
            stdout = Buffer.concat([stdout, chunk.subarray(0, room)]);
            if (chunk.length > room) stdoutTrunc = true;
        });
        child.stderr?.on("data", (chunk: Buffer) => {
            if (stderr.length >= maxErr) {
                stderrTrunc = true;
                return;
            }
            const room = maxErr - stderr.length;
            stderr = Buffer.concat([stderr, chunk.subarray(0, room)]);
            if (chunk.length > room) stderrTrunc = true;
        });

        child.on("error", (err) => {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            reject(new DevSandboxError("spawn_failed", err.message || "spawn failed", 500));
        });

        child.on("close", (code, signal) => {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            resolvePromise({
                argv: opts.argv,
                cwd: cwdRel.replace(/\\/g, "/"),
                exit_code: timedOut ? null : code,
                signal: signal ?? (timedOut ? "SIGTERM" : null),
                timed_out: timedOut,
                stdout: scrubSecrets(stdout.toString("utf8")),
                stderr: scrubSecrets(stderr.toString("utf8")),
                stdout_truncated: stdoutTrunc,
                stderr_truncated: stderrTrunc,
                duration_ms: Date.now() - started,
            });
        });
    });
}

/** Parse a simple command line into argv without shell (quotes only). */
export function tokenizeCommandLine(line: string): string[] {
    const raw = (line ?? "").trim();
    if (!raw) {
        throw new DevSandboxError("command_required", "command required", 400);
    }
    if (raw.length > 4_000) {
        throw new DevSandboxError("command_too_long", "command exceeds 4000 chars", 400);
    }
    const out: string[] = [];
    let cur = "";
    let quote: "'" | '"' | null = null;
    for (let i = 0; i < raw.length; i++) {
        const ch = raw[i]!;
        if (quote) {
            if (ch === quote) quote = null;
            else cur += ch;
            continue;
        }
        if (ch === "'" || ch === '"') {
            quote = ch;
            continue;
        }
        if (/\s/.test(ch)) {
            if (cur) {
                out.push(cur);
                cur = "";
            }
            continue;
        }
        if ("|&;`$<>(){}".includes(ch) || ch === "\n") {
            throw new DevSandboxError(
                "shell_meta_forbidden",
                "shell metacharacters forbidden",
                403,
            );
        }
        cur += ch;
    }
    if (quote) {
        throw new DevSandboxError("unclosed_quote", "unclosed quote", 400);
    }
    if (cur) out.push(cur);
    return out;
}
