/**
 * routes/factory.ts — FACTORY sketch → OpenSCAD jobs (product=factory only).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Proxies to the FACTORY sidecar (:8420). Hybrid pipeline inside sidecar:
 * ingest OCR (deterministic dimension text) + Gemma vision (topology).
 */
import { raw, Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";

const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
const FACTORY_TIMEOUT_MS = 180_000;

function factoryUrl(): string {
    return (process.env.SHINRAI_FACTORY_URL || "http://factory:8420").replace(/\/+$/, "");
}

function requireFactoryProduct(req: Request, res: Response): boolean {
    const product = productOf(req, res);
    if (!product) return false;
    if (product !== "factory") {
        res.status(403).json({ error: "product_mismatch", message: "FACTORY routes require product=factory" });
        return false;
    }
    return true;
}

export function factoryRouter(): Router {
    const router = Router();

    router.post(
        "/factory/jobs",
        requireAuth,
        raw({ type: () => true, limit: MAX_UPLOAD_BYTES }),
        async (req, res) => {
            if (!requireFactoryProduct(req, res)) return;
            const tenantId = tenantOf(res);
            const filename =
                typeof req.query.filename === "string" && req.query.filename.trim()
                    ? req.query.filename.trim()
                    : "sketch.png";
            const bytes = req.body as Buffer;
            if (!bytes?.length) {
                res.status(400).json({ error: "bad_request", message: "empty upload" });
                return;
            }
            try {
                const form = new FormData();
                form.set("file", new Blob([new Uint8Array(bytes)]), filename);
                const upstream = await fetch(`${factoryUrl()}/jobs`, {
                    method: "POST",
                    headers: {
                        "X-Shinrai-Tenant": tenantId,
                        "X-Shinrai-Product": "factory",
                    },
                    body: form,
                    signal: AbortSignal.timeout(FACTORY_TIMEOUT_MS),
                });
                const body = await upstream.text();
                res.status(upstream.status).type(upstream.headers.get("content-type") || "application/json").send(body);
            } catch (err) {
                // eslint-disable-next-line no-console
                console.error("[factory-proxy] sidecar failed:", err);
                res.status(502).json({ error: "factory_failed" });
            }
        },
    );

    router.post("/factory/jobs/from-ir", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const tenantId = tenantOf(res);
        try {
            const upstream = await fetch(`${factoryUrl()}/jobs/from-ir`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Shinrai-Tenant": tenantId,
                    "X-Shinrai-Product": "factory",
                },
                body: JSON.stringify(req.body ?? {}),
                signal: AbortSignal.timeout(FACTORY_TIMEOUT_MS),
            });
            const body = await upstream.text();
            res.status(upstream.status).type(upstream.headers.get("content-type") || "application/json").send(body);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

    router.patch("/factory/jobs/:id/ir", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const tenantId = tenantOf(res);
        try {
            const upstream = await fetch(`${factoryUrl()}/jobs/${req.params.id}/ir`, {
                method: "PATCH",
                headers: {
                    "Content-Type": "application/json",
                    "X-Shinrai-Tenant": tenantId,
                    "X-Shinrai-Product": "factory",
                },
                body: JSON.stringify(req.body ?? {}),
                signal: AbortSignal.timeout(FACTORY_TIMEOUT_MS),
            });
            const body = await upstream.text();
            res.status(upstream.status).type(upstream.headers.get("content-type") || "application/json").send(body);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

    router.get("/factory/jobs/:id", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        await proxyGet(req, res, `/jobs/${req.params.id}`);
    });

    router.get("/factory/jobs/:id/scad", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        await proxyGet(req, res, `/jobs/${req.params.id}/scad`, "text/plain");
    });

    router.get("/factory/jobs/:id/ir", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        await proxyGet(req, res, `/jobs/${req.params.id}/ir`);
    });

    router.get("/factory/jobs/:id/preview", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        try {
            const upstream = await fetch(`${factoryUrl()}/jobs/${req.params.id}/preview`, {
                signal: AbortSignal.timeout(60_000),
            });
            const buf = Buffer.from(await upstream.arrayBuffer());
            res.status(upstream.status).type(upstream.headers.get("content-type") || "image/png").send(buf);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

    return router;
}

async function proxyGet(req: Request, res: Response, path: string, type = "application/json") {
    try {
        const upstream = await fetch(`${factoryUrl()}${path}`, { signal: AbortSignal.timeout(60_000) });
        const body = await upstream.text();
        res.status(upstream.status).type(upstream.headers.get("content-type") || type).send(body);
    } catch (err) {
        console.error("[factory-proxy]", err);
        res.status(502).json({ error: "factory_failed" });
    }
}
