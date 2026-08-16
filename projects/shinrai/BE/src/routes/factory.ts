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
const FACTORY_TIMEOUT_MS = Number.parseInt(process.env.SHINRAI_FACTORY_PROXY_TIMEOUT_MS || "180000", 10);
const FACTORY_READ_TIMEOUT_MS = Number.parseInt(
    process.env.SHINRAI_FACTORY_READ_TIMEOUT_MS || String(FACTORY_TIMEOUT_MS),
    10,
);
const RENDER_TIMEOUT_MS = 60_000;
const MAX_SOURCE_PREVIEW_PAGES = Number.parseInt(process.env.SHINRAI_FACTORY_SOURCE_PREVIEW_PAGES || "50", 10);
const SOURCE_PREVIEW_DPI = Number.parseInt(process.env.SHINRAI_FACTORY_SOURCE_PREVIEW_DPI || "300", 10);

function factoryUrl(): string {
    // Host-side default (:8420). Compose overrides to http://factory:8420 on shinrai-net.
    return (process.env.SHINRAI_FACTORY_URL || "http://127.0.0.1:8420").replace(/\/+$/, "");
}

function ingestUrl(): string {
    return (process.env.SHINRAI_INGEST_URL || "http://127.0.0.1:8209").replace(/\/+$/, "");
}

async function renderPdfPage(
    bytes: Buffer,
    filename: string,
    page: number,
): Promise<{ bytes: Buffer; widthPts: number; heightPts: number; pageCount: number }> {
    const form = new FormData();
    form.set("page", String(page));
    form.set("dpi", String(SOURCE_PREVIEW_DPI));
    form.set("file", new Blob([new Uint8Array(bytes)]), filename);
    const rendered = await fetch(`${ingestUrl()}/render`, {
        method: "POST",
        body: form,
        signal: AbortSignal.timeout(RENDER_TIMEOUT_MS),
    });
    if (!rendered.ok) {
        const detail = await rendered.text();
        throw new Error(`pdf render ${rendered.status}: ${detail.slice(0, 200)}`);
    }
    return {
        bytes: Buffer.from(await rendered.arrayBuffer()),
        widthPts: Number.parseFloat(rendered.headers.get("x-page-width-pts") || "0"),
        heightPts: Number.parseFloat(rendered.headers.get("x-page-height-pts") || "0"),
        pageCount: Number.parseInt(rendered.headers.get("x-page-count") || "1", 10),
    };
}

async function renderSourcePages(bytes: Buffer, filename: string) {
    const first = await renderPdfPage(bytes, filename, 1);
    const total = Math.max(1, first.pageCount || 1);
    const limit = Math.max(1, MAX_SOURCE_PREVIEW_PAGES);
    const pageTotal = Math.min(total, limit);
    const pages = [
        {
            page: 1,
            widthPts: first.widthPts,
            heightPts: first.heightPts,
            dataUrl: `data:image/png;base64,${first.bytes.toString("base64")}`,
        },
    ];
    for (let page = 2; page <= pageTotal; page += 1) {
        const rendered = await renderPdfPage(bytes, filename, page);
        pages.push({
            page,
            widthPts: rendered.widthPts,
            heightPts: rendered.heightPts,
            dataUrl: `data:image/png;base64,${rendered.bytes.toString("base64")}`,
        });
    }
    return { pageCount: total, truncated: total > pageTotal, pages };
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

/** Job IDs are sidecar-minted uuid4 hex (32 lowercase hex). Validate BEFORE
 *  interpolating into the sidecar URL so a crafted `:id` can never traverse
 *  paths or reach an unintended sidecar endpoint (SSRF/path-traversal guard). */
const JOB_ID_RE = /^[0-9a-f]{32}$/;
const SAMPLE_ID_RE = /^[a-z0-9_]+$/;
function validJobId(req: Request, res: Response): string | null {
    const id = req.params.id ?? "";
    if (!JOB_ID_RE.test(id)) {
        res.status(400).json({ error: "bad_request", message: "invalid job id" });
        return null;
    }
    return id;
}

function validSampleId(req: Request, res: Response): string | null {
    const id = req.params.id ?? "";
    if (!SAMPLE_ID_RE.test(id)) {
        res.status(400).json({ error: "bad_request", message: "invalid sample id" });
        return null;
    }
    return id;
}

export function factoryRouter(): Router {
    const router = Router();

    router.post(
        "/factory/source-pages",
        requireAuth,
        raw({ type: () => true, limit: MAX_UPLOAD_BYTES }),
        async (req, res) => {
            if (!requireFactoryProduct(req, res)) return;
            const filename =
                typeof req.query.filename === "string" && req.query.filename.trim()
                    ? req.query.filename.trim()
                    : "sketch.pdf";
            const bytes = req.body as Buffer;
            if (!bytes?.length) {
                res.status(400).json({ error: "bad_request", message: "empty upload" });
                return;
            }
            if (!filename.toLowerCase().endsWith(".pdf")) {
                res.status(415).json({ error: "unsupported_media_type", message: "source preview pages require PDF" });
                return;
            }
            try {
                res.json(await renderSourcePages(bytes, filename));
            } catch (err) {
                console.error("[factory-source-preview]", err);
                res.status(502).json({ error: "source_preview_failed" });
            }
        },
    );

    const CORPUS_SLUG_RE = /^c[0-9]{3}$/;
    function validCorpusSlug(req: Request, res: Response): string | null {
        const slug = String(req.params.slug || "");
        if (!CORPUS_SLUG_RE.test(slug)) {
            res.status(400).json({ error: "invalid corpus slug" });
            return null;
        }
        return slug;
    }

    router.get("/factory/corpus", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        await proxyGet(req, res, "/corpus", "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS);
    });

    // Corpus-wide capability + root-cause aggregation (ADR-0008). Read-only;
    // tenant-scoped upstream so a foreign job is never counted.
    router.get("/factory/corpus/capability", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        await proxyGet(
            req, res, "/corpus/capability",
            "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS,
        );
    });

    router.get("/factory/corpus/:slug/source", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const slug = validCorpusSlug(req, res);
        if (!slug) return;
        try {
            const upstream = await fetch(`${factoryUrl()}/corpus/${slug}/source`, {
                headers: { "X-Shinrai-Tenant": tenantOf(res), "X-Shinrai-Product": "factory" },
                signal: AbortSignal.timeout(FACTORY_READ_TIMEOUT_MS),
            });
            const buf = Buffer.from(await upstream.arrayBuffer());
            res.status(upstream.status).type(upstream.headers.get("content-type") || "application/pdf").send(buf);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

    router.post("/factory/corpus/:slug/job", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const slug = validCorpusSlug(req, res);
        if (!slug) return;
        await proxyJsonMutation(req, res, `/corpus/${slug}/job`, tenantOf(res));
    });

    router.get("/factory/samples", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        await proxyGet(req, res, "/samples", "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS);
    });

    router.get("/factory/samples/:id/image", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const sampleId = validSampleId(req, res);
        if (!sampleId) return;
        try {
            const upstream = await fetch(`${factoryUrl()}/samples/${sampleId}/image`, {
                signal: AbortSignal.timeout(60_000),
            });
            const buf = Buffer.from(await upstream.arrayBuffer());
            res.status(upstream.status).type(upstream.headers.get("content-type") || "image/png").send(buf);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

    router.post("/factory/samples/:id/job", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const sampleId = validSampleId(req, res);
        if (!sampleId) return;
        const tenantId = tenantOf(res);
        try {
            const upstream = await fetch(`${factoryUrl()}/samples/${sampleId}/job`, {
                method: "POST",
                headers: {
                    "X-Shinrai-Tenant": tenantId,
                    "X-Shinrai-Product": "factory",
                    "X-Idempotency-Key": req.header("x-idempotency-key") || "",
                },
                signal: AbortSignal.timeout(FACTORY_TIMEOUT_MS),
            });
            const body = await upstream.text();
            res.status(upstream.status).type(upstream.headers.get("content-type") || "application/json").send(body);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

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
                    "X-Idempotency-Key": req.header("x-idempotency-key") || "",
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
        const jobId = validJobId(req, res);
        if (!jobId) return;
        const tenantId = tenantOf(res);
        try {
            const upstream = await fetch(`${factoryUrl()}/jobs/${jobId}/ir`, {
                method: "PATCH",
                headers: {
                    "Content-Type": "application/json",
                    "X-Shinrai-Tenant": tenantId,
                    "X-Shinrai-Product": "factory",
                    "X-Idempotency-Key": req.header("x-idempotency-key") || "",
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

    router.post("/factory/jobs/:id/instruct", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        const tenantId = tenantOf(res);
        try {
            const upstream = await fetch(`${factoryUrl()}/jobs/${jobId}/instruct`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Shinrai-Tenant": tenantId,
                    "X-Shinrai-Product": "factory",
                    "X-Idempotency-Key": req.header("x-idempotency-key") || "",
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

    router.get("/factory/jobs/:id/source", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        try {
            const upstream = await fetch(`${factoryUrl()}/jobs/${jobId}/source`, {
                headers: { "X-Shinrai-Tenant": tenantOf(res), "X-Shinrai-Product": "factory" },
                signal: AbortSignal.timeout(60_000),
            });
            const buf = Buffer.from(await upstream.arrayBuffer());
            res.status(upstream.status).type(upstream.headers.get("content-type") || "application/octet-stream").send(buf);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

    router.get("/factory/jobs/:id", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        await proxyGet(req, res, `/jobs/${jobId}`, "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS);
    });

    router.get("/factory/jobs/:id/parts", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        await proxyGet(req, res, `/jobs/${jobId}/parts`, "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS);
    });

    router.post("/factory/jobs/:id/select-part", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        await proxyJsonMutation(req, res, `/jobs/${jobId}/select-part`, tenantOf(res));
    });

    router.post("/factory/jobs/:id/split", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        await proxyJsonMutation(req, res, `/jobs/${jobId}/split`, tenantOf(res));
    });

    // ── HITL v2 validation layer (hitl-v2-design §6) ────────────────────────
    const ELEMENT_ID_RE = /^(entity|feature|dimension|op):[A-Za-z0-9_.-]{1,80}$/;
    function validElementId(req: Request, res: Response): string | null {
        const id = String(req.params.eid || "");
        if (!ELEMENT_ID_RE.test(id)) {
            res.status(400).json({ error: "invalid element id" });
            return null;
        }
        return id;
    }

    router.get("/factory/jobs/:id/engineering-ir", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        await proxyGet(req, res, `/jobs/${jobId}/engineering-ir`, "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS);
    });

    router.patch("/factory/jobs/:id/elements/:eid", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        const elementId = validElementId(req, res);
        if (!elementId) return;
        try {
            const upstream = await fetch(
                `${factoryUrl()}/jobs/${jobId}/elements/${encodeURIComponent(elementId)}`,
                {
                    method: "PATCH",
                    headers: {
                        "Content-Type": "application/json",
                        "X-Shinrai-Tenant": tenantOf(res),
                        "X-Shinrai-Product": "factory",
                    },
                    body: JSON.stringify(req.body ?? {}),
                    signal: AbortSignal.timeout(FACTORY_TIMEOUT_MS),
                },
            );
            const body = await upstream.text();
            res.status(upstream.status).type(upstream.headers.get("content-type") || "application/json").send(body);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

    router.post("/factory/jobs/:id/elements", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        await proxyJsonMutation(req, res, `/jobs/${jobId}/elements`, tenantOf(res));
    });

    router.post("/factory/jobs/:id/validate", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        await proxyJsonMutation(req, res, `/jobs/${jobId}/validate`, tenantOf(res));
    });

    router.get("/factory/jobs/:id/audit", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        await proxyGet(req, res, `/jobs/${jobId}/audit`, "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS);
    });

    // ── Engineering Trace (ADR-0007) ─────────────────────────────────────────
    // Read-only observability. Same tenant wall as every other factory read: the
    // sidecar re-checks X-Shinrai-Tenant, so a foreign tenant gets 404 upstream.
    router.get("/factory/jobs/:id/trace", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        const verbosity = req.query.verbosity === "full" ? "full" : "summary";
        await proxyGet(
            req, res, `/jobs/${jobId}/trace?verbosity=${verbosity}`,
            "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS,
        );
    });

    router.get("/factory/jobs/:id/trace/report", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        const refresh = req.query.refresh === "1" ? "?refresh=1" : "";
        await proxyGet(
            req, res, `/jobs/${jobId}/trace/report${refresh}`,
            "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS,
        );
    });

    router.get("/factory/jobs/:id/trace/ir/:version", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        const version = Number.parseInt(String(req.params.version), 10);
        if (!Number.isInteger(version) || version < 1 || version > 999) {
            res.status(400).json({ error: "invalid ir version" });
            return;
        }
        await proxyGet(
            req, res, `/jobs/${jobId}/trace/ir/${version}`,
            "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS,
        );
    });

    router.get("/factory/jobs/:id/trace/rerun-plan", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        // Stage ids are a closed vocabulary upstream; keep the proxied value to a
        // safe shape so nothing arbitrary reaches the sidecar's query string.
        const stage = String(req.query.stage || "");
        if (!/^[a-z_]{1,40}$/.test(stage)) {
            res.status(400).json({ error: "invalid stage" });
            return;
        }
        await proxyGet(
            req, res, `/jobs/${jobId}/trace/rerun-plan?stage=${stage}`,
            "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS,
        );
    });

    // ADR-0008 dual path: Expected Understanding, Comparator, Coverage,
    // capability samples and Information Loss. Read-only like the trace routes.
    router.get("/factory/jobs/:id/dual-path", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        await proxyGet(
            req, res, `/jobs/${jobId}/dual-path`,
            "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS,
        );
    });

    // ADR-0009 Engineering Review: the post-processing engineering auditor.
    // Read-only like the trace and dual-path routes it sits beside.
    router.get("/factory/jobs/:id/review", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        const refresh = req.query.refresh === "1" ? "?refresh=1" : "";
        await proxyGet(
            req, res, `/jobs/${jobId}/review${refresh}`,
            "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS,
        );
    });

    router.get("/factory/corpus/review", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        // Filters are a closed set upstream; keep every proxied value to a safe
        // shape so nothing arbitrary reaches the sidecar's query string.
        const allowed = [
            "drawing_type", "difficulty", "failure_category", "pipeline_sha", "part_family",
        ] as const;
        const params = new URLSearchParams();
        for (const key of allowed) {
            const raw = req.query[key];
            if (raw === undefined) continue;
            const value = String(raw);
            if (!/^[A-Za-z0-9 _.-]{1,64}$/.test(value)) {
                res.status(400).json({ error: `invalid ${key}` });
                return;
            }
            params.set(key, value);
        }
        const query = params.toString();
        await proxyGet(
            req, res, `/corpus/review${query ? `?${query}` : ""}`,
            "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS,
        );
    });

    router.get("/factory/jobs/:id/scad", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        await proxyGet(req, res, `/jobs/${jobId}/scad`, "text/plain", tenantOf(res), FACTORY_READ_TIMEOUT_MS);
    });

    router.get("/factory/jobs/:id/ir", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        await proxyGet(req, res, `/jobs/${jobId}/ir`, "application/json", tenantOf(res), FACTORY_READ_TIMEOUT_MS);
    });

    router.get("/factory/jobs/:id/preview", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        try {
            const upstream = await fetch(`${factoryUrl()}/jobs/${jobId}/preview`, {
                headers: { "X-Shinrai-Tenant": tenantOf(res), "X-Shinrai-Product": "factory" },
                signal: AbortSignal.timeout(60_000),
            });
            const buf = Buffer.from(await upstream.arrayBuffer());
            res.status(upstream.status).type(upstream.headers.get("content-type") || "image/png").send(buf);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

    router.get("/factory/jobs/:id/mesh", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        try {
            const upstream = await fetch(`${factoryUrl()}/jobs/${jobId}/mesh`, {
                headers: { "X-Shinrai-Tenant": tenantOf(res), "X-Shinrai-Product": "factory" },
                signal: AbortSignal.timeout(120_000),
            });
            const buf = Buffer.from(await upstream.arrayBuffer());
            res.status(upstream.status).type(upstream.headers.get("content-type") || "model/gltf-binary").send(buf);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

    router.get("/factory/jobs/:id/stl", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        try {
            const upstream = await fetch(`${factoryUrl()}/jobs/${jobId}/stl`, {
                headers: { "X-Shinrai-Tenant": tenantOf(res), "X-Shinrai-Product": "factory" },
                signal: AbortSignal.timeout(120_000),
            });
            const buf = Buffer.from(await upstream.arrayBuffer());
            res.status(upstream.status).type(upstream.headers.get("content-type") || "model/stl").send(buf);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

    router.get("/factory/jobs/:id/step", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        try {
            const upstream = await fetch(`${factoryUrl()}/jobs/${jobId}/step`, {
                headers: { "X-Shinrai-Tenant": tenantOf(res), "X-Shinrai-Product": "factory" },
                signal: AbortSignal.timeout(180_000),
            });
            const buf = Buffer.from(await upstream.arrayBuffer());
            res.status(upstream.status).type(upstream.headers.get("content-type") || "application/step").send(buf);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

    router.get("/factory/jobs/:id/dxf", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        try {
            const upstream = await fetch(`${factoryUrl()}/jobs/${jobId}/dxf`, {
                headers: { "X-Shinrai-Tenant": tenantOf(res), "X-Shinrai-Product": "factory" },
                signal: AbortSignal.timeout(120_000),
            });
            const buf = Buffer.from(await upstream.arrayBuffer());
            res.status(upstream.status).type(upstream.headers.get("content-type") || "application/dxf").send(buf);
        } catch (err) {
            console.error("[factory-proxy]", err);
            res.status(502).json({ error: "factory_failed" });
        }
    });

    router.get("/factory/jobs/:id/cadquery", requireAuth, async (req, res) => {
        if (!requireFactoryProduct(req, res)) return;
        const jobId = validJobId(req, res);
        if (!jobId) return;
        await proxyGet(req, res, `/jobs/${jobId}/cadquery`, "text/plain", tenantOf(res), FACTORY_READ_TIMEOUT_MS);
    });

    return router;
}

async function proxyGet(
    req: Request,
    res: Response,
    path: string,
    type = "application/json",
    tenantId?: string,
    timeoutMs = 60_000,
) {
    try {
        const headers: Record<string, string> = tenantId
            ? { "X-Shinrai-Tenant": tenantId, "X-Shinrai-Product": "factory" }
            : {};
        const upstream = await fetch(`${factoryUrl()}${path}`, {
            headers,
            signal: AbortSignal.timeout(timeoutMs),
        });
        const body = await upstream.text();
        res.status(upstream.status).type(upstream.headers.get("content-type") || type).send(body);
    } catch (err) {
        console.error("[factory-proxy]", err);
        res.status(502).json({ error: "factory_failed" });
    }
}

async function proxyJsonMutation(req: Request, res: Response, path: string, tenantId: string) {
    try {
        const upstream = await fetch(`${factoryUrl()}${path}`, {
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
}
