/**
 * Phase 6 Wave 1 — unified diff engine (in-memory / sandboxed file vs text).
 * No git. No apply (Wave 2).
 */
import { readFileSync, existsSync, lstatSync } from "node:fs";
import { DevSandboxError, openSandboxRoot, resolveSandboxPath, toSandboxRelative } from "./sandbox.ts";

export type DiffHunk = {
    old_start: number;
    old_lines: number;
    new_start: number;
    new_lines: number;
    lines: string[]; // prefixed with ' ' | '+' | '-'
};

export type DiffResult = {
    path: string;
    old_path: string;
    new_path: string;
    identical: boolean;
    hunks: DiffHunk[];
    unified: string;
};

function splitLines(text: string): string[] {
    if (text.length === 0) return [];
    return text.replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
}

/** Myers-lite LCS table for small files; O(nm) — capped inputs. */
function diffLines(a: string[], b: string[]): DiffHunk[] {
    const n = a.length;
    const m = b.length;
    const dp: Int32Array[] = Array.from({ length: n + 1 }, () => new Int32Array(m + 1));
    for (let i = n - 1; i >= 0; i--) {
        for (let j = m - 1; j >= 0; j--) {
            dp[i]![j] = a[i] === b[j] ? dp[i + 1]![j + 1]! + 1 : Math.max(dp[i + 1]![j]!, dp[i]![j + 1]!);
        }
    }
    const ops: Array<{ t: "eq" | "del" | "ins"; line: string }> = [];
    let i = 0;
    let j = 0;
    while (i < n && j < m) {
        if (a[i] === b[j]) {
            ops.push({ t: "eq", line: a[i]! });
            i++;
            j++;
        } else if (dp[i + 1]![j]! >= dp[i]![j + 1]!) {
            ops.push({ t: "del", line: a[i]! });
            i++;
        } else {
            ops.push({ t: "ins", line: b[j]! });
            j++;
        }
    }
    while (i < n) {
        ops.push({ t: "del", line: a[i++]! });
    }
    while (j < m) {
        ops.push({ t: "ins", line: b[j++]! });
    }

    // Group into hunks with 3 lines context
    const CONTEXT = 3;
    const hunks: DiffHunk[] = [];
    let idx = 0;
    while (idx < ops.length) {
        while (idx < ops.length && ops[idx]!.t === "eq") idx++;
        if (idx >= ops.length) break;
        const changeStart = idx;
        let changeEnd = idx;
        while (changeEnd < ops.length) {
            if (ops[changeEnd]!.t !== "eq") {
                changeEnd++;
                continue;
            }
            // peek ahead for more changes within 2*CONTEXT
            let look = changeEnd;
            let eqRun = 0;
            while (look < ops.length && ops[look]!.t === "eq" && eqRun < CONTEXT * 2) {
                look++;
                eqRun++;
            }
            if (look < ops.length && ops[look]!.t !== "eq" && eqRun < CONTEXT * 2) {
                changeEnd = look;
                continue;
            }
            break;
        }
        const hunkStart = Math.max(0, changeStart - CONTEXT);
        const hunkEnd = Math.min(ops.length, changeEnd + CONTEXT);
        const lines: string[] = [];
        let oldStart = 1;
        let newStart = 1;
        let oi = 0;
        let nj = 0;
        for (let k = 0; k < hunkStart; k++) {
            const op = ops[k]!;
            if (op.t === "eq" || op.t === "del") oi++;
            if (op.t === "eq" || op.t === "ins") nj++;
        }
        oldStart = oi + 1;
        newStart = nj + 1;
        let oldCount = 0;
        let newCount = 0;
        for (let k = hunkStart; k < hunkEnd; k++) {
            const op = ops[k]!;
            if (op.t === "eq") {
                lines.push(" " + op.line);
                oldCount++;
                newCount++;
            } else if (op.t === "del") {
                lines.push("-" + op.line);
                oldCount++;
            } else {
                lines.push("+" + op.line);
                newCount++;
            }
        }
        hunks.push({
            old_start: oldStart,
            old_lines: oldCount,
            new_start: newStart,
            new_lines: newCount,
            lines,
        });
        idx = changeEnd;
    }
    return hunks;
}

function formatUnified(
    oldPath: string,
    newPath: string,
    hunks: DiffHunk[],
): string {
    if (hunks.length === 0) return "";
    const out: string[] = [`--- a/${oldPath}`, `+++ b/${newPath}`];
    for (const h of hunks) {
        out.push(`@@ -${h.old_start},${h.old_lines} +${h.new_start},${h.new_lines} @@`);
        out.push(...h.lines);
    }
    return out.join("\n") + "\n";
}

const MAX_DIFF_LINES = 20_000;

export function diffTexts(
    path: string,
    oldText: string,
    newText: string,
): DiffResult {
    const a = splitLines(oldText);
    const b = splitLines(newText);
    if (a.length + b.length > MAX_DIFF_LINES) {
        throw new DevSandboxError("diff_too_large", "diff input exceeds line cap", 413);
    }
    const identical = oldText === newText;
    const hunks = identical ? [] : diffLines(a, b);
    const unified = identical ? "" : formatUnified(path, path, hunks);
    return {
        path,
        old_path: path,
        new_path: path,
        identical,
        hunks,
        unified,
    };
}

/** Diff sandboxed file against provided new_text (Wave 1 preview). */
export function diffFileAgainstText(
    rootPath: string,
    relPath: string,
    newText: string,
): DiffResult {
    const sandbox = openSandboxRoot(rootPath);
    const abs = resolveSandboxPath(sandbox, relPath);
    let oldText = "";
    if (existsSync(abs)) {
        const st = lstatSync(abs);
        if (st.isSymbolicLink()) {
            throw new DevSandboxError("symlink_forbidden", "diff through symlink forbidden", 403);
        }
        if (!st.isFile()) {
            throw new DevSandboxError("not_a_file", "path is not a regular file", 400);
        }
        oldText = readFileSync(abs, "utf8");
    }
    const path = existsSync(abs) ? toSandboxRelative(sandbox, abs) : relPath.replace(/\\/g, "/");
    return diffTexts(path, oldText, newText ?? "");
}

/** Diff two sandboxed files. */
export function diffTwoFiles(
    rootPath: string,
    leftRel: string,
    rightRel: string,
): DiffResult {
    const sandbox = openSandboxRoot(rootPath);
    const leftAbs = resolveSandboxPath(sandbox, leftRel);
    const rightAbs = resolveSandboxPath(sandbox, rightRel);
    for (const abs of [leftAbs, rightAbs]) {
        if (!existsSync(abs)) {
            throw new DevSandboxError("not_found", "diff file not found", 404);
        }
        const st = lstatSync(abs);
        if (st.isSymbolicLink() || !st.isFile()) {
            throw new DevSandboxError("not_a_file", "diff paths must be regular files", 400);
        }
    }
    const leftPath = toSandboxRelative(sandbox, leftAbs);
    const rightPath = toSandboxRelative(sandbox, rightAbs);
    const a = readFileSync(leftAbs, "utf8");
    const b = readFileSync(rightAbs, "utf8");
    const result = diffTexts(leftPath, a, b);
    return {
        ...result,
        path: rightPath,
        old_path: leftPath,
        new_path: rightPath,
        unified: result.identical
            ? ""
            : formatUnified(leftPath, rightPath, result.hunks),
    };
}
