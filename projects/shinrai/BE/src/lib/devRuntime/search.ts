/**
 * Phase 6 Wave 1 — repository text search (sandboxed, no shell).
 */
import { readFileSync, readdirSync, lstatSync } from "node:fs";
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

const TEXT_EXTS = new Set([
    ".ts",
    ".tsx",
    ".mts",
    ".cts",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".json",
    ".md",
    ".mdx",
    ".txt",
    ".yml",
    ".yaml",
    ".toml",
    ".py",
    ".rs",
    ".go",
    ".java",
    ".kt",
    ".css",
    ".scss",
    ".html",
    ".svg",
    ".sql",
    ".sh",
    ".bash",
    ".zsh",
    ".env.example",
    ".gitignore",
    ".dockerignore",
]);

const DEFAULT_MAX_HITS = 200;
const DEFAULT_MAX_FILE_BYTES = 512_000;
const DEFAULT_MAX_FILES_SCANNED = 5_000;

export type SearchHit = {
    path: string;
    line: number;
    column: number;
    text: string;
};

export type SearchResult = {
    query: string;
    hits: SearchHit[];
    files_scanned: number;
    truncated: boolean;
};

function isProbablyText(rel: string, buf: Buffer): boolean {
    const ext = extname(rel).toLowerCase();
    if (TEXT_EXTS.has(ext)) return true;
    // basename patterns without ext
    const base = rel.split("/").pop() ?? "";
    if (base === "Dockerfile" || base === "Makefile" || base.startsWith(".")) {
        // peek for NUL
        return !buf.includes(0);
    }
    if (buf.includes(0)) return false;
    return buf.length < 64_000;
}

export function repoSearch(
    rootPath: string,
    query: string,
    opts?: {
        pathPrefix?: string;
        caseSensitive?: boolean;
        maxHits?: number;
        maxFiles?: number;
        maxFileBytes?: number;
    },
): SearchResult {
    const q = (query ?? "").trim();
    if (!q) {
        throw new DevSandboxError("query_required", "search query required", 400);
    }
    if (q.length > 500) {
        throw new DevSandboxError("query_too_long", "query exceeds 500 chars", 400);
    }
    const sandbox = openSandboxRoot(rootPath);
    const startRel = opts?.pathPrefix?.trim() || ".";
    const startAbs = resolveSandboxPath(sandbox, startRel);
    const maxHits = opts?.maxHits ?? DEFAULT_MAX_HITS;
    const maxFiles = opts?.maxFiles ?? DEFAULT_MAX_FILES_SCANNED;
    const maxFileBytes = opts?.maxFileBytes ?? DEFAULT_MAX_FILE_BYTES;
    const caseSensitive = opts?.caseSensitive === true;
    const needle = caseSensitive ? q : q.toLowerCase();

    const hits: SearchHit[] = [];
    let filesScanned = 0;
    let truncated = false;

    const walk = (dirAbs: string) => {
        if (truncated || hits.length >= maxHits) return;
        let names: string[];
        try {
            names = readdirSync(dirAbs);
        } catch {
            return;
        }
        for (const name of names) {
            if (truncated || hits.length >= maxHits) return;
            if (SKIP_DIRS.has(name)) continue;
            const child = join(dirAbs, name);
            let st;
            try {
                st = lstatSync(child);
            } catch {
                continue;
            }
            if (st.isSymbolicLink()) continue; // never follow
            if (st.isDirectory()) {
                walk(child);
                continue;
            }
            if (!st.isFile()) continue;
            if (filesScanned >= maxFiles) {
                truncated = true;
                return;
            }
            filesScanned += 1;
            if (st.size > maxFileBytes) continue;
            let buf: Buffer;
            try {
                buf = readFileSync(child);
            } catch {
                continue;
            }
            const rel = toSandboxRelative(sandbox, child);
            if (!isProbablyText(rel, buf)) continue;
            const text = buf.toString("utf8");
            const lines = text.split(/\r?\n/);
            for (let i = 0; i < lines.length; i++) {
                if (hits.length >= maxHits) {
                    truncated = true;
                    return;
                }
                const line = lines[i]!;
                const hay = caseSensitive ? line : line.toLowerCase();
                const idx = hay.indexOf(needle);
                if (idx >= 0) {
                    hits.push({
                        path: rel,
                        line: i + 1,
                        column: idx + 1,
                        text: line.length > 400 ? line.slice(0, 400) + "…" : line,
                    });
                }
            }
        }
    };

    const st = lstatSync(startAbs);
    if (st.isSymbolicLink()) {
        throw new DevSandboxError("symlink_forbidden", "search through symlink forbidden", 403);
    }
    if (st.isFile()) {
        // single file
        filesScanned = 1;
        const buf = readFileSync(startAbs);
        const rel = toSandboxRelative(sandbox, startAbs);
        if (isProbablyText(rel, buf) && buf.length <= maxFileBytes) {
            const text = buf.toString("utf8");
            const lines = text.split(/\r?\n/);
            for (let i = 0; i < lines.length; i++) {
                const line = lines[i]!;
                const hay = caseSensitive ? line : line.toLowerCase();
                const idx = hay.indexOf(needle);
                if (idx >= 0) {
                    hits.push({
                        path: rel,
                        line: i + 1,
                        column: idx + 1,
                        text: line.length > 400 ? line.slice(0, 400) + "…" : line,
                    });
                    if (hits.length >= maxHits) {
                        truncated = true;
                        break;
                    }
                }
            }
        }
    } else if (st.isDirectory()) {
        walk(startAbs);
    } else {
        throw new DevSandboxError("invalid_start", "search start must be file or directory", 400);
    }

    return { query: q, hits, files_scanned: filesScanned, truncated };
}
