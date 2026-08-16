/**
 * Phase 6.5 — Platform Integration HTTP façade.
 * Aggregates completed products; no new runtime / architecture.
 * Mounted when SHINRAI_PLATFORM_INTEGRATION=1.
 */
import { Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import {
    isPlatformIntegrationEnabled,
    buildNavigation,
    listPlatformFlags,
    validateFlagDependencies,
    validatePlatformConfig,
    listDeployProfiles,
    matchDeployProfile,
    resolveDeployProfile,
    unifiedPlatformSearch,
    pushNotification,
    listNotifications,
    markNotificationRead,
    recordActivity,
    listActivity,
    linkCrossProductRef,
    listCrossProductRefs,
    resolvePermissions,
    buildPlatformDashboard,
    buildHealthDashboard,
    snapshotMetrics,
    runPerformanceProbes,
    runRecoveryValidation,
    runSecurityAudit,
    incMetric,
    structuredLog,
} from "../lib/platformIntegration/index.ts";
import type { Product } from "../lib/product.ts";
import type { ProductModuleId } from "../lib/platformIntegration/types.ts";

function requireFlag(_req: unknown, res: import("express").Response, next: () => void): void {
    if (!isPlatformIntegrationEnabled()) {
        res.status(404).json({ error: "not_found" });
        return;
    }
    next();
}

export function platformIntegrationRouter(): Router {
    const router = Router();
    router.use(requireFlag);

    router.get("/platform/navigation", requireAuth, (_req, res) => {
        res.json({ wave: "phase-6.5", ...buildNavigation() });
    });

    router.get("/platform/flags", requireAuth, (_req, res) => {
        res.json({
            flags: listPlatformFlags(),
            dependencies: validateFlagDependencies(),
        });
    });

    router.get("/platform/config", requireAuth, (_req, res) => {
        res.json(validatePlatformConfig());
    });

    router.get("/platform/profiles", requireAuth, (_req, res) => {
        res.json({
            profiles: listDeployProfiles(),
            matched: matchDeployProfile(),
        });
    });

    router.get("/platform/profiles/:id", requireAuth, (req, res) => {
        const p = resolveDeployProfile(req.params.id);
        if (!p) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ profile: p });
    });

    router.get("/platform/search", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const q = typeof req.query.q === "string" ? req.query.q : "";
        const limit =
            typeof req.query.limit === "string" ? Number(req.query.limit) : 40;
        incMetric("platform.search");
        const out = await unifiedPlatformSearch(tenantOf(res), product as Product, q, {
            limit: Number.isFinite(limit) ? limit : 40,
        });
        res.json(out);
    });

    router.get("/platform/notifications", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        res.json({
            notifications: listNotifications(tenantOf(res), product as Product, {
                unread_only: req.query.unread === "1",
            }),
        });
    });

    router.post("/platform/notifications", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const title = typeof req.body?.title === "string" ? req.body.title : "";
        if (!title) {
            res.status(400).json({ error: "invalid_request" });
            return;
        }
        const n = pushNotification({
            tenant_id: tenantOf(res),
            product: product as Product,
            module: (req.body?.module as ProductModuleId) || "system",
            severity: req.body?.severity,
            title,
            body: typeof req.body?.body === "string" ? req.body.body : "",
            href: typeof req.body?.href === "string" ? req.body.href : null,
        });
        recordActivity({
            tenant_id: tenantOf(res),
            product: product as Product,
            module: n.module,
            kind: "notification",
            summary: n.title,
            ref: n.notification_id,
        });
        res.status(201).json({ notification: n });
    });

    router.post("/platform/notifications/:id/read", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const n = markNotificationRead(tenantOf(res), product as Product, req.params.id);
        if (!n) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ notification: n });
    });

    router.get("/platform/activity", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        res.json({
            events: listActivity(tenantOf(res), product as Product, {
                module: typeof req.query.module === "string" ? (req.query.module as ProductModuleId) : "all",
            }),
        });
    });

    router.post("/platform/activity", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const summary = typeof req.body?.summary === "string" ? req.body.summary : "";
        if (!summary) {
            res.status(400).json({ error: "invalid_request" });
            return;
        }
        const e = recordActivity({
            tenant_id: tenantOf(res),
            product: product as Product,
            module: (req.body?.module as ProductModuleId) || "system",
            kind: typeof req.body?.kind === "string" ? req.body.kind : "event",
            summary,
            ref: typeof req.body?.ref === "string" ? req.body.ref : null,
        });
        res.status(201).json({ event: e });
    });

    router.get("/platform/references", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        res.json({
            references: listCrossProductRefs(tenantOf(res), product as Product),
        });
    });

    router.post("/platform/references", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const from_module = req.body?.from_module as ProductModuleId;
        const to_module = req.body?.to_module as ProductModuleId;
        const from_id = typeof req.body?.from_id === "string" ? req.body.from_id : "";
        const to_id = typeof req.body?.to_id === "string" ? req.body.to_id : "";
        if (!from_module || !to_module || !from_id || !to_id) {
            res.status(400).json({ error: "invalid_request" });
            return;
        }
        const r = linkCrossProductRef({
            tenant_id: tenantOf(res),
            product: product as Product,
            from_module,
            to_module,
            from_id,
            to_id,
            label: typeof req.body?.label === "string" ? req.body.label : undefined,
        });
        recordActivity({
            tenant_id: tenantOf(res),
            product: product as Product,
            module: "system",
            kind: "xref",
            summary: r.label,
            ref: r.ref_id,
        });
        res.status(201).json({ reference: r });
    });

    router.get("/platform/permissions", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        res.json({ permissions: resolvePermissions(product as Product) });
    });

    router.get("/platform/dashboard", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        res.json(buildPlatformDashboard(tenantOf(res), product as Product));
    });

    router.get("/platform/health", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const health = await buildHealthDashboard(product as Product);
        structuredLog("info", "platform.health", { overall: health.overall });
        res.json(health);
    });

    router.get("/platform/metrics", requireAuth, (_req, res) => {
        res.json({ metrics: snapshotMetrics() });
    });

    router.get("/platform/performance", requireAuth, (_req, res) => {
        res.json(runPerformanceProbes());
    });

    router.get("/platform/recovery", requireAuth, (_req, res) => {
        res.json(runRecoveryValidation());
    });

    router.get("/platform/security", requireAuth, (_req, res) => {
        res.json(runSecurityAudit());
    });

    router.get("/platform/readiness", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const [health, perf, recovery, security] = await Promise.all([
            buildHealthDashboard(product as Product),
            Promise.resolve(runPerformanceProbes()),
            Promise.resolve(runRecoveryValidation()),
            Promise.resolve(runSecurityAudit()),
        ]);
        const config = validatePlatformConfig();
        const ready =
            health.overall !== "error" &&
            config.ok &&
            recovery.ok &&
            security.ok &&
            perf.ok;
        res.json({
            ready,
            health: health.overall,
            config_ok: config.ok,
            performance_ok: perf.ok,
            recovery_ok: recovery.ok,
            security_ok: security.ok,
            matched_profile: matchDeployProfile(),
        });
    });

    return router;
}
