/**
 * Phase 6 Wave 2 — Patch apply + rollback (extends Wave 1 preview).
 * Applies only via Tool Runtime. Journals prior bytes for rollback.
 */
import {
    existsSync,
    mkdirSync,
    readFileSync,
    writeFileSync,
    unlinkSync,
    lstatSync,
} from "node:fs";
import { dirname, join } from "node:path";
import { randomUUID } from "node:crypto";
import {
    DevSandboxError,
    openSandboxRoot,
    resolveSandboxPath,
    toSandboxRelative,
} from "./sandbox.ts";
import { previewPatch, type PatchFileSpec } from "./patch.ts";

const ROLLBACK_DIR = ".shinrai/dev-rollback";

export type PatchConflict = {
    path: string;
    reason: string;
};

export type RollbackEntry = {
    path: string;
    /** Prior utf8 contents; null means file did not exist (created by apply). */
    prior_text: string | null;
    /** True if apply deleted the file. */
    was_deleted: boolean;
};

export type PatchApplyResult = {
    applied: true;
    rollback_id: string;
    files: Array<{ path: string; operation: "modify" | "create" | "delete" }>;
    conflicts: PatchConflict[];
    preview_unified: string;
};

export type PatchRollbackResult = {
    rolled_back: true;
    rollback_id: string;
    restored: string[];
};

type Journal = {
    rollback_id: string;
    created_at: string;
    entries: RollbackEntry[];
};

function journalPath(sandboxRoot: string, id: string): string {
    return join(sandboxRoot, ROLLBACK_DIR, `${id}.json`);
}

function ensureParent(abs: string): void {
    mkdirSync(dirname(abs), { recursive: true });
}

/**
 * Apply a patch (same specs as preview). Fail-closed on conflicts when
 * expected prior hash/content mismatches if provided.
 */
export function applyPatch(
    rootPath: string,
    specs: PatchFileSpec[],
    opts?: { expected?: Record<string, string> },
): PatchApplyResult {
    const preview = previewPatch(rootPath, specs);
    const sandbox = openSandboxRoot(rootPath);
    const conflicts: PatchConflict[] = [];
    const entries: RollbackEntry[] = [];
    const appliedFiles: PatchApplyResult["files"] = [];

    // Preflight conflicts
    for (const spec of specs) {
        const path = (spec.path ?? "").trim().replace(/\\/g, "/");
        const abs = resolveSandboxPath(sandbox, path);
        const expected = opts?.expected?.[path];
        if (expected !== undefined) {
            const current = existsSync(abs) && lstatSync(abs).isFile()
                ? readFileSync(abs, "utf8")
                : "";
            if (current !== expected) {
                conflicts.push({
                    path,
                    reason: "expected_content_mismatch",
                });
            }
        }
        if (spec.delete === true && !existsSync(abs)) {
            conflicts.push({ path, reason: "delete_missing" });
        }
        if (existsSync(abs)) {
            const st = lstatSync(abs);
            if (st.isSymbolicLink()) {
                conflicts.push({ path, reason: "symlink_forbidden" });
            } else if (!st.isFile() && !st.isDirectory()) {
                conflicts.push({ path, reason: "not_a_file" });
            } else if (st.isDirectory() && spec.delete !== true) {
                conflicts.push({ path, reason: "path_is_directory" });
            }
        }
    }
    if (conflicts.length > 0) {
        throw new DevSandboxError(
            "patch_conflict",
            `patch conflicts: ${conflicts.map((c) => `${c.path}:${c.reason}`).join(", ")}`,
            409,
        );
    }

    for (const spec of specs) {
        const path = (spec.path ?? "").trim().replace(/\\/g, "/");
        const abs = resolveSandboxPath(sandbox, path);
        const existed = existsSync(abs) && lstatSync(abs).isFile();
        const prior = existed ? readFileSync(abs, "utf8") : null;

        if (spec.delete === true) {
            entries.push({ path: toSandboxRelative(sandbox, abs), prior_text: prior, was_deleted: true });
            unlinkSync(abs);
            appliedFiles.push({ path: toSandboxRelative(sandbox, abs), operation: "delete" });
            continue;
        }

        const newText = spec.new_text ?? "";
        entries.push({
            path: existed ? toSandboxRelative(sandbox, abs) : path,
            prior_text: prior,
            was_deleted: false,
        });
        ensureParent(abs);
        writeFileSync(abs, newText, "utf8");
        appliedFiles.push({
            path: existed ? toSandboxRelative(sandbox, abs) : path,
            operation: existed ? "modify" : "create",
        });
    }

    const rollbackId = `rb_${randomUUID().replace(/-/g, "").slice(0, 20)}`;
    const journal: Journal = {
        rollback_id: rollbackId,
        created_at: new Date().toISOString(),
        entries,
    };
    const jp = journalPath(sandbox.root, rollbackId);
    ensureParent(jp);
    writeFileSync(jp, JSON.stringify(journal), "utf8");

    return {
        applied: true,
        rollback_id: rollbackId,
        files: appliedFiles,
        conflicts: [],
        preview_unified: preview.combined_unified,
    };
}

export function rollbackPatch(rootPath: string, rollbackId: string): PatchRollbackResult {
    const id = (rollbackId ?? "").trim();
    if (!/^rb_[a-f0-9]{16,32}$/.test(id)) {
        throw new DevSandboxError("invalid_rollback_id", "invalid rollback_id", 400);
    }
    const sandbox = openSandboxRoot(rootPath);
    const jp = journalPath(sandbox.root, id);
    if (!existsSync(jp)) {
        throw new DevSandboxError("rollback_not_found", "rollback journal not found", 404);
    }
    let journal: Journal;
    try {
        journal = JSON.parse(readFileSync(jp, "utf8")) as Journal;
    } catch {
        throw new DevSandboxError("rollback_corrupt", "rollback journal corrupt", 500);
    }
    const restored: string[] = [];
    // Reverse order
    for (const entry of [...journal.entries].reverse()) {
        const abs = resolveSandboxPath(sandbox, entry.path);
        if (entry.was_deleted) {
            // recreate deleted file
            ensureParent(abs);
            writeFileSync(abs, entry.prior_text ?? "", "utf8");
            restored.push(entry.path);
            continue;
        }
        if (entry.prior_text === null) {
            // was created by apply — delete
            if (existsSync(abs) && lstatSync(abs).isFile()) unlinkSync(abs);
            restored.push(entry.path);
            continue;
        }
        ensureParent(abs);
        writeFileSync(abs, entry.prior_text, "utf8");
        restored.push(entry.path);
    }
    try {
        unlinkSync(jp);
    } catch {
        /* ignore */
    }
    return { rolled_back: true, rollback_id: id, restored };
}
