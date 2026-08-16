/**
 * Phase 6 Wave 1 — Developer Runtime HTTP façade.
 * Mounted only when SHINRAI_WORKSPACE_RUNTIME=1 AND SHINRAI_DEV_RUNTIME=1.
 * All paths go through WR Scheduler → Pipeline → Tool Runtime → local sandbox.
 */
import { Router, type Request, type Response } from "express";
import { productOf, principalOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { isWorkspaceRuntimeEnabled } from "../lib/workspace/flag.ts";
import { isDevRuntimeEnabled } from "../lib/devRuntime/flag.ts";
import {
    runDevViaPipeline,
    runDevViaToolInvoke,
    mapDevError,
} from "../lib/devRuntime/facade.ts";
import { pipelinePublicJson, toolInvocationPublicJson } from "../lib/workspace/index.ts";
import { DEV_LOCAL_TOOL_REFS } from "../lib/devRuntime/executor.ts";

const TOOL_TO_RECIPE: Record<string, string> = {
    "dev.fs_read": "code.fs_read_v1",
    "dev.fs_list": "code.explore_v1",
    "dev.fs_stat": "code.explore_v1",
    "dev.explore": "code.explore_v1",
    "dev.search": "code.search_v1",
    "dev.diff": "code.diff_v1",
    "dev.patch_preview": "code.patch_preview_v1",
    "dev.terminal_readonly": "code.terminal_readonly_v1",
    "dev.code_index": "code.index_v1",
    "dev.git_status": "code.git_status_v1",
    "dev.git_log": "code.git_log_v1",
    "dev.git_branch": "code.git_branch_v1",
    "dev.git_checkout": "code.git_checkout_v1",
    "dev.git_stage": "code.git_stage_v1",
    "dev.git_commit": "code.git_commit_v1",
    "dev.git_revert": "code.git_revert_v1",
    "dev.patch_apply": "code.patch_apply_v1",
    "dev.patch_rollback": "code.patch_rollback_v1",
    "dev.diagnostics": "code.diagnostics_v1",
    "dev.build": "code.build_v1",
    "dev.test": "code.test_v1",
    "dev.terminal_exec": "code.terminal_exec_v1",
};

function requireFlags(_req: Request, res: Response, next: () => void): void {
    if (!isWorkspaceRuntimeEnabled() || !isDevRuntimeEnabled()) {
        res.status(404).json({ error: "not_found" });
        return;
    }
    next();
}

export function devRuntimeRouter(): Router {
    const router = Router();
    router.use(requireFlags);

    router.get("/dev/tools", requireAuth, (_req, res) => {
        res.json({
            tools: [...DEV_LOCAL_TOOL_REFS],
            recipes: Object.values(TOOL_TO_RECIPE),
            execution: "local_sandbox",
            wave: "p6-w2",
            waves: ["p6-w1", "p6-w2"],
        });
    });

    /** Preferred: Pipeline path. */
    router.post("/dev/run", requireAuth, async (req, res) => {
        try {
            const projectId = typeof req.body?.project_id === "string" ? req.body.project_id : "";
            const toolRef = typeof req.body?.tool_ref === "string" ? req.body.tool_ref : "";
            const workspaceRoot =
                typeof req.body?.workspace_root === "string" ? req.body.workspace_root : "";
            const recipeRef =
                typeof req.body?.recipe_ref === "string" && req.body.recipe_ref
                    ? req.body.recipe_ref
                    : TOOL_TO_RECIPE[toolRef];
            if (!projectId || !toolRef || !workspaceRoot || !recipeRef) {
                res.status(400).json({
                    error: "invalid_request",
                    message: "project_id, tool_ref, workspace_root required",
                });
                return;
            }
            const args =
                req.body?.args && typeof req.body.args === "object" && !Array.isArray(req.body.args)
                    ? (req.body.args as Record<string, unknown>)
                    : {};
            // Flatten common top-level args into tool args for convenience endpoints.
            for (const k of [
                "path",
                "query",
                "command",
                "new_text",
                "files",
                "path_prefix",
                "left_path",
                "right_path",
                "cwd",
                "message",
                "ref",
                "branch",
                "paths",
                "rollback_id",
                "kind",
                "script",
                "filter",
                "argv",
                "timeout_ms",
                "expected",
            ]) {
                if (req.body?.[k] !== undefined && args[k] === undefined) {
                    args[k] = req.body[k];
                }
            }
            const product = productOf(req, res);
            if (!product) return;
            const out = await runDevViaPipeline({
                tenantId: tenantOf(res),
                product,
                projectId,
                principalId: principalOf(res),
                recipeRef,
                toolRef,
                workspaceRoot,
                message: typeof req.body?.message === "string" ? req.body.message : undefined,
                args,
                locale: typeof req.body?.locale === "string" ? req.body.locale : undefined,
            });
            res.status(200).json({
                pipeline: pipelinePublicJson(out.pipeline),
                recipe_run_id: out.recipe_run_id,
                tool_invocation_id: out.tool_invocation_id,
                local_run_id: out.sil_run_id,
            });
        } catch (err) {
            const mapped = mapDevError(err);
            res.status(mapped.status).json(mapped.body);
        }
    });

    /** Convenience: Tool Runtime invoke (still WR — not a second engine). */
    router.post("/dev/invoke", requireAuth, async (req, res) => {
        try {
            const projectId = typeof req.body?.project_id === "string" ? req.body.project_id : "";
            const toolRef = typeof req.body?.tool_ref === "string" ? req.body.tool_ref : "";
            const workspaceRoot =
                typeof req.body?.workspace_root === "string" ? req.body.workspace_root : "";
            if (!projectId || !toolRef || !workspaceRoot) {
                res.status(400).json({
                    error: "invalid_request",
                    message: "project_id, tool_ref, workspace_root required",
                });
                return;
            }
            const args =
                req.body?.args && typeof req.body.args === "object" && !Array.isArray(req.body.args)
                    ? (req.body.args as Record<string, unknown>)
                    : {};
            for (const k of [
                "path",
                "query",
                "command",
                "new_text",
                "files",
                "path_prefix",
                "left_path",
                "right_path",
                "cwd",
                "message",
                "ref",
                "branch",
                "paths",
                "rollback_id",
                "kind",
                "script",
                "filter",
                "argv",
                "timeout_ms",
                "expected",
            ]) {
                if (req.body?.[k] !== undefined && args[k] === undefined) {
                    args[k] = req.body[k];
                }
            }
            const product = productOf(req, res);
            if (!product) return;
            const out = await runDevViaToolInvoke({
                tenantId: tenantOf(res),
                product,
                projectId,
                principalId: principalOf(res),
                toolRef,
                workspaceRoot,
                message: typeof req.body?.message === "string" ? req.body.message : undefined,
                args,
                locale: typeof req.body?.locale === "string" ? req.body.locale : undefined,
            });
            res.status(200).json({
                invocation: toolInvocationPublicJson(out.invocation),
                result: (() => {
                    try {
                        return JSON.parse(out.invocation.result_json);
                    } catch {
                        return {};
                    }
                })(),
            });
        } catch (err) {
            const mapped = mapDevError(err);
            res.status(mapped.status).json(mapped.body);
        }
    });

    return router;
}
