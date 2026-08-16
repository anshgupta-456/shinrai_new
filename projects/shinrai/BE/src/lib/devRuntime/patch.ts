/**
 * Phase 6 Wave 1 — patch preview engine (generate unified diffs; NEVER apply).
 * Apply is Wave 2.
 */
import { readFileSync, existsSync, lstatSync } from "node:fs";
import { DevSandboxError, openSandboxRoot, resolveSandboxPath, toSandboxRelative } from "./sandbox.ts";
import { diffTexts, type DiffResult } from "./diff.ts";

export type PatchPreviewFile = {
    path: string;
    operation: "modify" | "create" | "delete";
    unified: string;
    identical: boolean;
};

export type PatchPreviewResult = {
    files: PatchPreviewFile[];
    combined_unified: string;
    /** Always false in Wave 1 — apply forbidden. */
    applied: false;
};

export type PatchFileSpec = {
    path: string;
    /** New file contents. Omit + delete=true to delete preview. */
    new_text?: string;
    delete?: boolean;
};

/**
 * Build a preview patch for one or more files against the sandbox tree.
 * Does not write anything to disk.
 */
export function previewPatch(
    rootPath: string,
    specs: PatchFileSpec[],
): PatchPreviewResult {
    if (!Array.isArray(specs) || specs.length === 0) {
        throw new DevSandboxError("specs_required", "at least one patch file spec required", 400);
    }
    if (specs.length > 50) {
        throw new DevSandboxError("too_many_files", "max 50 files per patch preview", 400);
    }
    const sandbox = openSandboxRoot(rootPath);
    const files: PatchPreviewFile[] = [];
    const combined: string[] = [];

    for (const spec of specs) {
        const path = (spec.path ?? "").trim().replace(/\\/g, "/");
        if (!path || path.includes("\0")) {
            throw new DevSandboxError("invalid_path", "invalid patch path", 400);
        }
        const abs = resolveSandboxPath(sandbox, path);
        const exists = existsSync(abs);

        if (spec.delete === true) {
            if (!exists) {
                throw new DevSandboxError("not_found", `cannot delete missing file: ${path}`, 404);
            }
            const st = lstatSync(abs);
            if (st.isSymbolicLink() || !st.isFile()) {
                throw new DevSandboxError("not_a_file", "delete preview requires regular file", 400);
            }
            const oldText = readFileSync(abs, "utf8");
            const d = diffTexts(toSandboxRelative(sandbox, abs), oldText, "");
            const unified =
                d.unified ||
                `--- a/${path}\n+++ /dev/null\n@@ -1,${oldText.split(/\r?\n/).length} +0,0 @@\n` +
                    oldText
                        .replace(/\r\n/g, "\n")
                        .split("\n")
                        .map((l) => `-${l}`)
                        .join("\n") +
                    "\n";
            files.push({
                path: toSandboxRelative(sandbox, abs),
                operation: "delete",
                unified,
                identical: false,
            });
            combined.push(unified);
            continue;
        }

        const newText = spec.new_text ?? "";
        if (!exists) {
            const d = diffTexts(path, "", newText);
            files.push({
                path,
                operation: "create",
                unified: d.unified,
                identical: d.identical,
            });
            if (d.unified) combined.push(d.unified);
            continue;
        }
        const st = lstatSync(abs);
        if (st.isSymbolicLink() || !st.isFile()) {
            throw new DevSandboxError("not_a_file", "modify preview requires regular file", 400);
        }
        const oldText = readFileSync(abs, "utf8");
        const rel = toSandboxRelative(sandbox, abs);
        const d: DiffResult = diffTexts(rel, oldText, newText);
        files.push({
            path: rel,
            operation: "modify",
            unified: d.unified,
            identical: d.identical,
        });
        if (d.unified) combined.push(d.unified);
    }

    return {
        files,
        combined_unified: combined.join("\n"),
        applied: false,
    };
}
