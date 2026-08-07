/**
 * Phase 6 Wave 1 — lightweight code index (path + extension inventory).
 * No embeddings. No writes outside process memory / returned payload.
 */
import { readdirSync, lstatSync } from "node:fs";
import { join, extname } from "node:path";
import {
    DevSandboxError,
    openSandboxRoot,
    resolveSandboxPath,
    toSandboxRelative,
} from "./sandbox.ts";

const SKIP_DIRS = new Set([
    ".git",
    "node_modules",
    ".next",
    "dist",
    "build",
    "coverage",
    ".venv",
    "venv",
    "__pycache__",
    ".turbo",
    "site",
]);

const DEFAULT_MAX_FILES = 10_000;

export type CodeIndexEntry = {
    path: string;
    ext: string;
    size: number;
};

export type CodeIndexResult = {
    root: string;
    files: CodeIndexEntry[];
    by_extension: Record<string, number>;
    file_count: number;
    truncated: boolean;
};

export function buildCodeIndex(
    rootPath: string,
    opts?: { pathPrefix?: string; maxFiles?: number },
): CodeIndexResult {
    const sandbox = openSandboxRoot(rootPath);
    const startRel = opts?.pathPrefix?.trim() || ".";
    const startAbs = resolveSandboxPath(sandbox, startRel);
    const st0 = lstatSync(startAbs);
    if (st0.isSymbolicLink()) {
        throw new DevSandboxError("symlink_forbidden", "index through symlink forbidden", 403);
    }
    if (!st0.isDirectory()) {
        throw new DevSandboxError("not_a_directory", "index start must be a directory", 400);
    }
    const maxFiles = opts?.maxFiles ?? DEFAULT_MAX_FILES;
    const files: CodeIndexEntry[] = [];
    const byExt: Record<string, number> = {};
    let truncated = false;

    const walk = (dirAbs: string) => {
        if (truncated) return;
        let names: string[];
        try {
            names = readdirSync(dirAbs);
        } catch {
            return;
        }
        for (const name of names) {
            if (truncated) return;
            if (SKIP_DIRS.has(name)) continue;
            const child = join(dirAbs, name);
            let st;
            try {
                st = lstatSync(child);
            } catch {
                continue;
            }
            if (st.isSymbolicLink()) continue;
            if (st.isDirectory()) {
                walk(child);
                continue;
            }
            if (!st.isFile()) continue;
            if (files.length >= maxFiles) {
                truncated = true;
                return;
            }
            const rel = toSandboxRelative(sandbox, child);
            const ext = extname(rel).toLowerCase() || "(none)";
            byExt[ext] = (byExt[ext] ?? 0) + 1;
            files.push({ path: rel, ext, size: st.size });
        }
    };
    walk(startAbs);

    return {
        root: toSandboxRelative(sandbox, startAbs),
        files,
        by_extension: byExt,
        file_count: files.length,
        truncated,
    };
}
