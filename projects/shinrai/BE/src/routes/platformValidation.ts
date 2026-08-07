/**
 * Phase 6.6 — Pilot & Production Validation HTTP façade.
 * Validation only. Mounted when SHINRAI_PLATFORM_VALIDATION=1.
 */
import { Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import {
    isPlatformValidationEnabled,
    runPilotValidation,
    runE2EWorkflows,
    runCrossProductValidation,
    runMultiUserValidation,
    runDeploymentValidation,
    runFenceValidation,
} from "../lib/platformValidation/index.ts";
import type { Product } from "../lib/product.ts";
import { join } from "node:path";

function requireFlag(_req: unknown, res: import("express").Response, next: () => void): void {
    if (!isPlatformValidationEnabled()) {
        res.status(404).json({ error: "not_found" });
        return;
    }
    next();
}

export function platformValidationRouter(): Router {
    const router = Router();
    router.use(requireFlag);

    router.get("/pilot/status", requireAuth, (_req, res) => {
        res.json({
            phase: "6.6",
            enabled: true,
            purpose: "pilot_production_validation",
            forbidden: ["plugin_runtime", "marketplace", "enterprise_extensions"],
        });
    });

    router.post("/pilot/run", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const report = await runPilotValidation({
            tenantId: tenantOf(res),
            product: product as Product,
            packageRoot: join(process.cwd(), "src/lib/platformValidation"),
        });
        res.status(report.ok ? 200 : 409).json(report);
    });

    router.get("/pilot/e2e", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const checks = await runE2EWorkflows({
            tenantId: tenantOf(res),
            product: product as Product,
        });
        res.json({
            ok: checks.every((c) => c.status !== "fail"),
            checks,
        });
    });

    router.get("/pilot/cross-product", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const checks = await runCrossProductValidation({
            tenantId: tenantOf(res),
            product: product as Product,
        });
        res.json({
            ok: checks.every((c) => c.status !== "fail"),
            checks,
        });
    });

    router.get("/pilot/multi-user", requireAuth, async (_req, res) => {
        const checks = await runMultiUserValidation({});
        res.json({
            ok: checks.every((c) => c.status !== "fail"),
            checks,
        });
    });

    router.get("/pilot/deployment", requireAuth, (_req, res) => {
        const checks = runDeploymentValidation();
        res.json({
            ok: checks.every((c) => c.status !== "fail"),
            checks,
        });
    });

    router.get("/pilot/fences", requireAuth, (_req, res) => {
        const checks = runFenceValidation(join(process.cwd(), "src/lib/platformValidation"));
        res.json({
            ok: checks.every((c) => c.status !== "fail"),
            checks,
        });
    });

    return router;
}
