/**
 * Phase 6 Wave 1 — Developer Runtime sandbox path resolver.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Fail-closed path jail: no traversal, no absolute escape, no symlink escape.
 * Outside Workspace Runtime (WR frozen).
 */
import { realpathSync, existsSync, lstatSync, Stats } from "node:fs";
import { resolve, normalize, relative, isAbsolute, sep, join } from "node:path";

export class DevSandboxError extends Error {
    readonly code: string;
    readonly httpStatus: number;
    constructor(code: string, message: string, httpStatus = 400) {
        super(message);
        this.name = "DevSandboxError";
        this.code = code;
        this.httpStatus = httpStatus;
    }
}

export type SandboxRoot = {
    /** Absolute real path of the jail root. */
    root: string;
};

/** Normalize and enforce root is an absolute existing directory. */
export function openSandboxRoot(rootPath: string): SandboxRoot {
    const trimmed = (rootPath ?? "").trim();
    if (!trimmed) {
        throw new DevSandboxError("sandbox_root_required", "workspace root required", 400);
    }
    if (!existsSync(trimmed)) {
        throw new DevSandboxError("sandbox_root_missing", "workspace root does not exist", 404);
    }
    let st: Stats;
    try {
        st = lstatSync(trimmed);
    } catch {
        throw new DevSandboxError("sandbox_root_unreadable", "workspace root unreadable", 403);
    }
    if (st.isSymbolicLink()) {
        throw new DevSandboxError(
            "sandbox_root_symlink",
            "workspace root must not be a symlink",
            403,
        );
    }
    if (!st.isDirectory()) {
        throw new DevSandboxError("sandbox_root_not_dir", "workspace root must be a directory", 400);
    }
    const root = realpathSync(resolve(trimmed));
    return { root };
}

/**
 * Resolve a user-relative path inside the sandbox.
 * Rejects absolute paths, .. escapes, NUL, and symlink escapes outside root.
 */
export function resolveSandboxPath(sandbox: SandboxRoot, userPath: string): string {
    const raw = userPath ?? "";
    if (typeof raw !== "string") {
        throw new DevSandboxError("invalid_path", "path must be a string", 400);
    }
    if (raw.includes("\0")) {
        throw new DevSandboxError("invalid_path", "NUL in path forbidden", 400);
    }
    // Windows + POSIX absolute / drive / UNC
    if (isAbsolute(raw) || /^[a-zA-Z]:[\\/]/.test(raw) || raw.startsWith("\\\\")) {
        throw new DevSandboxError("path_traversal", "absolute paths forbidden", 403);
    }
    const normalized = normalize(raw.replace(/\\/g, "/"));
    if (normalized.split(/[/\\]/).some((p) => p === "..")) {
        throw new DevSandboxError("path_traversal", "parent traversal forbidden", 403);
    }
    const candidate = resolve(sandbox.root, normalized === "." ? "" : normalized);
    const rel = relative(sandbox.root, candidate);
    if (rel.startsWith("..") || isAbsolute(rel)) {
        throw new DevSandboxError("path_traversal", "path escapes sandbox root", 403);
    }
    // If exists, realpath must stay inside root (symlink jail).
    if (existsSync(candidate)) {
        let real: string;
        try {
            real = realpathSync(candidate);
        } catch {
            throw new DevSandboxError("path_unreadable", "path unreadable", 403);
        }
        const relReal = relative(sandbox.root, real);
        if (relReal.startsWith("..") || isAbsolute(relReal)) {
            throw new DevSandboxError("path_traversal", "symlink escapes sandbox root", 403);
        }
        return real;
    }
    // Non-existent: ensure parent chain cannot escape via .. already checked;
    // verify normalized candidate still under root string prefix.
    const rootWithSep = sandbox.root.endsWith(sep) ? sandbox.root : sandbox.root + sep;
    if (candidate !== sandbox.root && !candidate.startsWith(rootWithSep)) {
        throw new DevSandboxError("path_traversal", "path escapes sandbox root", 403);
    }
    return candidate;
}

export function toSandboxRelative(sandbox: SandboxRoot, absPath: string): string {
    const rel = relative(sandbox.root, absPath);
    if (rel.startsWith("..") || isAbsolute(rel)) {
        throw new DevSandboxError("path_traversal", "path outside sandbox", 403);
    }
    return rel.split(sep).join("/") || ".";
}

export function joinSandbox(sandbox: SandboxRoot, ...parts: string[]): string {
    return resolveSandboxPath(sandbox, join(...parts));
}
