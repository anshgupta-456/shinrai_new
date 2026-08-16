/**
 * Phase 6 Wave 1 — sandboxed filesystem (read + list only).
 * No shell. No git mutation. No writes outside explicit patch-preview (Wave 2 applies).
 */
import { readFileSync, readdirSync, lstatSync, existsSync } from "node:fs";
import { basename, dirname, extname, join } from "node:path";
import {
    DevSandboxError,
    openSandboxRoot,
    resolveSandboxPath,
    toSandboxRelative,
    type SandboxRoot,
} from "./sandbox.ts";

const DEFAULT_MAX_READ_BYTES = 1_048_576; // 1 MiB
const DEFAULT_MAX_LIST = 2_000;

export type FsReadResult = {
    path: string;
    encoding: "utf8" | "base64";
    content: string;
    bytes: number;
    truncated: boolean;
};

export type FsListEntry = {
    path: string;
    name: string;
    kind: "file" | "directory" | "symlink" | "other";
    size?: number;
};

export type FsListResult = {
    path: string;
    entries: FsListEntry[];
    truncated: boolean;
};

export function fsRead(
    rootPath: string,
    relPath: string,
    opts?: { maxBytes?: number; asBase64?: boolean },
): FsReadResult {
    const sandbox = openSandboxRoot(rootPath);
    const abs = resolveSandboxPath(sandbox, relPath);
    if (!existsSync(abs)) {
        throw new DevSandboxError("not_found", `file not found: ${relPath}`, 404);
    }
    const st = lstatSync(abs);
    if (st.isSymbolicLink()) {
        throw new DevSandboxError("symlink_forbidden", "reading symlinks forbidden", 403);
    }
    if (!st.isFile()) {
        throw new DevSandboxError("not_a_file", "path is not a regular file", 400);
    }
    const maxBytes = opts?.maxBytes ?? DEFAULT_MAX_READ_BYTES;
    const buf = readFileSync(abs);
    const truncated = buf.length > maxBytes;
    const slice = truncated ? buf.subarray(0, maxBytes) : buf;
    if (opts?.asBase64) {
        return {
            path: toSandboxRelative(sandbox, abs),
            encoding: "base64",
            content: slice.toString("base64"),
            bytes: slice.length,
            truncated,
        };
    }
    return {
        path: toSandboxRelative(sandbox, abs),
        encoding: "utf8",
        content: slice.toString("utf8"),
        bytes: slice.length,
        truncated,
    };
}

export function fsList(
    rootPath: string,
    relPath = ".",
    opts?: { maxEntries?: number },
): FsListResult {
    const sandbox = openSandboxRoot(rootPath);
    const abs = resolveSandboxPath(sandbox, relPath || ".");
    if (!existsSync(abs)) {
        throw new DevSandboxError("not_found", `path not found: ${relPath}`, 404);
    }
    const st = lstatSync(abs);
    if (st.isSymbolicLink()) {
        throw new DevSandboxError("symlink_forbidden", "listing through symlink forbidden", 403);
    }
    if (!st.isDirectory()) {
        throw new DevSandboxError("not_a_directory", "path is not a directory", 400);
    }
    const maxEntries = opts?.maxEntries ?? DEFAULT_MAX_LIST;
    const names = readdirSync(abs);
    const entries: FsListEntry[] = [];
    let truncated = false;
    for (const name of names) {
        if (entries.length >= maxEntries) {
            truncated = true;
            break;
        }
        const childAbs = join(abs, name);
        let kind: FsListEntry["kind"] = "other";
        let size: number | undefined;
        try {
            const cst = lstatSync(childAbs);
            if (cst.isSymbolicLink()) kind = "symlink";
            else if (cst.isDirectory()) kind = "directory";
            else if (cst.isFile()) {
                kind = "file";
                size = cst.size;
            }
        } catch {
            kind = "other";
        }
        entries.push({
            path: toSandboxRelative(sandbox, childAbs),
            name,
            kind,
            size,
        });
    }
    return {
        path: toSandboxRelative(sandbox, abs),
        entries,
        truncated,
    };
}

export function fsStat(rootPath: string, relPath: string) {
    const sandbox = openSandboxRoot(rootPath);
    const abs = resolveSandboxPath(sandbox, relPath);
    if (!existsSync(abs)) {
        throw new DevSandboxError("not_found", `path not found: ${relPath}`, 404);
    }
    const st = lstatSync(abs);
    return {
        path: toSandboxRelative(sandbox, abs),
        name: basename(abs),
        kind: st.isSymbolicLink()
            ? ("symlink" as const)
            : st.isDirectory()
              ? ("directory" as const)
              : st.isFile()
                ? ("file" as const)
                : ("other" as const),
        size: st.isFile() ? st.size : undefined,
        ext: st.isFile() ? extname(abs) : undefined,
        parent: toSandboxRelative(sandbox, dirname(abs)),
    };
}

export type { SandboxRoot };
