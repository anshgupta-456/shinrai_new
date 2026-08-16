/**
 * Phase 6 Wave 1+2 — local sandbox tool executor (outside Workspace Runtime).
 * Invoked only from Tool Runtime after authorize + ToolPort local_sandbox plan.
 */
import { isDevRuntimeEnabled } from "./flag.ts";
import { DevSandboxError } from "./sandbox.ts";
import { fsList, fsRead, fsStat } from "./fs.ts";
import { repoSearch } from "./search.ts";
import { diffFileAgainstText, diffTwoFiles } from "./diff.ts";
import { previewPatch } from "./patch.ts";
import { runReadonlyTerminal } from "./terminalRo.ts";
import { buildCodeIndex } from "./codeIndex.ts";
import { runGitOp, type GitOp } from "./git.ts";
import { applyPatch, rollbackPatch } from "./patchApply.ts";
import { runDiagnostics, type DiagnosticKind } from "./diagnostics.ts";
import { runBuild } from "./buildRunner.ts";
import { runTests, type TestKind } from "./testRunner.ts";
import { runTerminalExecute } from "./terminalExec.ts";

/** Wave 1 foundation tools. */
export const DEV_W1_TOOL_REFS = [
    "dev.fs_read",
    "dev.fs_list",
    "dev.fs_stat",
    "dev.explore",
    "dev.search",
    "dev.diff",
    "dev.patch_preview",
    "dev.terminal_readonly",
    "dev.code_index",
] as const;

/** Wave 2 developer action tools. */
export const DEV_W2_TOOL_REFS = [
    "dev.git_status",
    "dev.git_log",
    "dev.git_branch",
    "dev.git_checkout",
    "dev.git_stage",
    "dev.git_commit",
    "dev.git_revert",
    "dev.patch_apply",
    "dev.patch_rollback",
    "dev.diagnostics",
    "dev.build",
    "dev.test",
    "dev.terminal_exec",
] as const;

export const DEV_LOCAL_TOOL_REFS = [...DEV_W1_TOOL_REFS, ...DEV_W2_TOOL_REFS] as const;

export type DevLocalToolRef = (typeof DEV_LOCAL_TOOL_REFS)[number];

export function isDevLocalToolRef(toolRef: string): toolRef is DevLocalToolRef {
    return (DEV_LOCAL_TOOL_REFS as readonly string[]).includes(toolRef);
}

export type DevLocalExecResult = {
    ok: true;
    tool_ref: string;
    execution: "local_sandbox";
    result: unknown;
};

function requireRoot(args: Record<string, unknown>): string {
    const root =
        typeof args.workspace_root === "string"
            ? args.workspace_root
            : typeof args.root === "string"
              ? args.root
              : "";
    if (!root.trim()) {
        throw new DevSandboxError(
            "workspace_root_required",
            "workspace_root required for local sandbox tools",
            400,
        );
    }
    return root.trim();
}

function gitOpFromTool(toolRef: string): GitOp {
    const map: Record<string, GitOp> = {
        "dev.git_status": "status",
        "dev.git_log": "log",
        "dev.git_branch": "branch",
        "dev.git_checkout": "checkout",
        "dev.git_stage": "stage",
        "dev.git_commit": "commit",
        "dev.git_revert": "revert",
    };
    const op = map[toolRef];
    if (!op) throw new DevSandboxError("git_op_unknown", `not a git tool: ${toolRef}`, 400);
    return op;
}

/**
 * Execute a Wave 1/2 developer tool locally.
 * Returns null when tool_ref is not a local sandbox tool (caller continues SIL path).
 */
export async function tryExecuteDevLocalTool(
    toolRef: string,
    args: Record<string, unknown>,
    env: NodeJS.ProcessEnv = process.env,
): Promise<DevLocalExecResult | null> {
    if (!isDevLocalToolRef(toolRef)) return null;
    if (!isDevRuntimeEnabled(env)) {
        throw new DevSandboxError(
            "dev_runtime_disabled",
            "SHINRAI_DEV_RUNTIME=1 required for developer sandbox tools",
            503,
        );
    }
    const root = requireRoot(args);
    let result: unknown;
    switch (toolRef) {
        case "dev.fs_read": {
            const path = String(args.path ?? "");
            result = fsRead(root, path, {
                maxBytes: typeof args.max_bytes === "number" ? args.max_bytes : undefined,
                asBase64: args.as_base64 === true,
            });
            break;
        }
        case "dev.fs_list":
        case "dev.explore": {
            const path = String(args.path ?? args.prefix ?? ".");
            result = fsList(root, path, {
                maxEntries: typeof args.max_entries === "number" ? args.max_entries : undefined,
            });
            break;
        }
        case "dev.fs_stat": {
            result = fsStat(root, String(args.path ?? ""));
            break;
        }
        case "dev.search": {
            result = repoSearch(root, String(args.query ?? ""), {
                pathPrefix: typeof args.path_prefix === "string" ? args.path_prefix : undefined,
                caseSensitive: args.case_sensitive === true,
                maxHits: typeof args.max_hits === "number" ? args.max_hits : undefined,
            });
            break;
        }
        case "dev.diff": {
            if (typeof args.right_path === "string" && args.right_path) {
                result = diffTwoFiles(root, String(args.path ?? args.left_path ?? ""), args.right_path);
            } else {
                result = diffFileAgainstText(
                    root,
                    String(args.path ?? ""),
                    typeof args.new_text === "string" ? args.new_text : "",
                );
            }
            break;
        }
        case "dev.patch_preview": {
            const files = Array.isArray(args.files) ? args.files : null;
            if (!files) {
                throw new DevSandboxError("files_required", "files[] required for patch preview", 400);
            }
            result = previewPatch(
                root,
                files.map((f) => {
                    const row = f && typeof f === "object" ? (f as Record<string, unknown>) : {};
                    return {
                        path: String(row.path ?? ""),
                        new_text: typeof row.new_text === "string" ? row.new_text : undefined,
                        delete: row.delete === true,
                    };
                }),
            );
            break;
        }
        case "dev.terminal_readonly": {
            result = runReadonlyTerminal(
                root,
                String(args.command ?? args.line ?? ""),
                typeof args.cwd === "string" ? args.cwd : ".",
            );
            break;
        }
        case "dev.code_index": {
            result = buildCodeIndex(root, {
                pathPrefix: typeof args.path_prefix === "string" ? args.path_prefix : undefined,
                maxFiles: typeof args.max_files === "number" ? args.max_files : undefined,
            });
            break;
        }
        // ── Wave 2 ────────────────────────────────────────────────────────
        case "dev.git_status":
        case "dev.git_log":
        case "dev.git_branch":
        case "dev.git_checkout":
        case "dev.git_stage":
        case "dev.git_commit":
        case "dev.git_revert": {
            result = await runGitOp(root, gitOpFromTool(toolRef), args, env);
            break;
        }
        case "dev.patch_apply": {
            const files = Array.isArray(args.files) ? args.files : null;
            if (!files) {
                throw new DevSandboxError("files_required", "files[] required for patch apply", 400);
            }
            const expected =
                args.expected && typeof args.expected === "object" && !Array.isArray(args.expected)
                    ? (args.expected as Record<string, string>)
                    : undefined;
            result = applyPatch(
                root,
                files.map((f) => {
                    const row = f && typeof f === "object" ? (f as Record<string, unknown>) : {};
                    return {
                        path: String(row.path ?? ""),
                        new_text: typeof row.new_text === "string" ? row.new_text : undefined,
                        delete: row.delete === true,
                    };
                }),
                { expected },
            );
            break;
        }
        case "dev.patch_rollback": {
            result = rollbackPatch(root, String(args.rollback_id ?? ""));
            break;
        }
        case "dev.diagnostics": {
            const kind = String(args.kind ?? "typecheck") as DiagnosticKind;
            if (kind !== "lint" && kind !== "typecheck" && kind !== "compile") {
                throw new DevSandboxError("diagnostic_unknown", `unknown kind ${kind}`, 400);
            }
            result = await runDiagnostics(root, kind, args, env);
            break;
        }
        case "dev.build": {
            result = await runBuild(root, args, env);
            break;
        }
        case "dev.test": {
            const kind = String(args.kind ?? "unit") as TestKind;
            if (kind !== "unit" && kind !== "integration" && kind !== "filtered") {
                throw new DevSandboxError("test_kind_unknown", `unknown kind ${kind}`, 400);
            }
            result = await runTests(root, kind, args, env);
            break;
        }
        case "dev.terminal_exec": {
            result = await runTerminalExecute(root, args, env);
            break;
        }
        default: {
            const _exhaustive: never = toolRef;
            throw new DevSandboxError("tool_unknown", `unhandled local tool: ${_exhaustive}`, 404);
        }
    }
    return { ok: true, tool_ref: toolRef, execution: "local_sandbox", result };
}
