/**
 * routes/spark.ts — Core JWT ↔ Spark identity binding probe (Platform Integration).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Authed seam only: resolves SHINRAI_SPARK_TOKEN_MAP for the verified principal.
 * Never returns the Bearer token. Live gateway calls remain optional / WS-gated.
 */
import { Router } from "express";
import { principalOf, productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import {
    coreSparkIdentityFromAuth,
    describeSparkBinding,
    resolveSparkAuth,
    sparkAuthConfigured,
    sparkSessionId,
    SparkIdentityError,
} from "../lib/sparkIdentity.ts";
import { sparkConfigured, sparkHealthReport } from "../lib/sparkClient.ts";

export function sparkRouter(): Router {
    const router = Router();

    /**
     * GET /agent/spark/binding
     * Prove Core session → Spark TokenIdentity map without leaking secrets.
     */
    router.get("/spark/binding", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");

        const identity = coreSparkIdentityFromAuth({
            tenantId: tenantOf(res),
            userId: principalOf(res),
            product,
        });

        if (!sparkAuthConfigured()) {
            res.status(503).json({
                error: "spark_auth_unconfigured",
                message: "SHINRAI_SPARK_TOKEN or SHINRAI_SPARK_TOKEN_MAP required",
                spark_url_configured: sparkConfigured(),
                identity: {
                    tenant_id: identity.tenantId,
                    product: identity.product,
                    session_id: sparkSessionId(identity),
                },
            });
            return;
        }

        try {
            const bound = resolveSparkAuth(identity);
            res.json({
                ok: true,
                spark_url_configured: sparkConfigured(),
                binding: describeSparkBinding(bound),
                identity: {
                    tenant_id: identity.tenantId,
                    product: identity.product,
                    user_id: identity.userId,
                },
            });
        } catch (err) {
            if (err instanceof SparkIdentityError) {
                res.status(err.code === "spark.identity.unmapped_tenant" ? 403 : 503).json({
                    error: err.code,
                    message: err.message,
                    spark_url_configured: sparkConfigured(),
                });
                return;
            }
            throw err;
        }
    });

    /**
     * GET /agent/spark/status — authed view of gateway report + binding readiness.
     */
    router.get("/spark/status", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const report = await sparkHealthReport();
        let binding: ReturnType<typeof describeSparkBinding> | { error: string } | null = null;
        if (sparkAuthConfigured()) {
            try {
                const identity = coreSparkIdentityFromAuth({
                    tenantId: tenantOf(res),
                    userId: principalOf(res),
                    product,
                });
                binding = describeSparkBinding(resolveSparkAuth(identity));
            } catch (err) {
                binding = {
                    error: err instanceof SparkIdentityError ? err.code : "spark.identity.binding",
                };
            }
        }
        res.json({ spark: report, binding });
    });

    return router;
}
