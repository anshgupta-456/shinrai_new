/**
 * app.ts — the SHINRAI BE Express app (auth gate, ns-gated stores, CORS
 * allow-list).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * CORS is an explicit allow-list of the FE origin ONLY (env CORS_ORIGIN). Every
 * non-GET verb the API uses MUST be in Access-Control-Allow-Methods or the
 * browser preflight blocks it (a server-side smoke won't catch that). The
 * X-Shinrai-Product + Authorization headers are allow-listed so the FE can send
 * the namespace + the bearer token.
 */
import express, { type NextFunction, type Request, type Response } from "express";
import { approvalsRouter } from "./routes/approvals.ts";
import { authRouter } from "./routes/auth.ts";
import { clarifyRouter } from "./routes/clarify.ts";
import { calendarRouter } from "./routes/calendar.ts";
import { chatsRouter } from "./routes/chats.ts";
import { filesRouter } from "./routes/files.ts";
import { gradebookRouter } from "./routes/gradebook.ts";
import { rosterRouter } from "./routes/roster.ts";
import { inboxRouter } from "./routes/inbox.ts";
import { actionsRouter } from "./routes/actions.ts";
import { brainRouter } from "./routes/brain.ts";
import { connectorsRouter } from "./routes/connectors.ts";
import { ingestRouter } from "./routes/ingest.ts";
import { internalReadRouter } from "./routes/internalRead.ts";
import { hooksRouter } from "./routes/hooks.ts";
import { meetingsRouter } from "./routes/meetings.ts";
import { transcribeRouter } from "./routes/transcribe.ts";
import { omnisearchRouter } from "./routes/omnisearch.ts";
import { oauthRouter } from "./routes/oauth.ts";
import { imapRouter } from "./routes/imap.ts";
import { factoryRouter } from "./routes/factory.ts";
import { factoryCasesRouter } from "./routes/factoryCases.ts";
import { quotesRouter } from "./routes/quotes.ts";
import { drawingsRouter } from "./routes/drawings.ts";
import { pageAgentRouter } from "./routes/pageAgent.ts";
import { PRODUCT_HEADER } from "./lib/product.ts";
import { sparkHealthReport } from "./lib/sparkClient.ts";
import { productSidecarHealth } from "./lib/sidecarHealth.ts";
import { sparkRouter } from "./routes/spark.ts";
import { workspaceRouter } from "./routes/workspace.ts";
import { isWorkspaceRuntimeEnabled } from "./lib/workspace/flag.ts";
import { isDevRuntimeEnabled } from "./lib/devRuntime/flag.ts";
import { devRuntimeRouter } from "./routes/devRuntime.ts";
import { isDevIntelligenceEnabled } from "./lib/devIntelligence/flag.ts";
import { devIntelligenceRouter } from "./routes/devIntelligence.ts";
import { isMeetingIntelligenceEnabled } from "./lib/meetingIntelligence/flag.ts";
import { meetingIntelligenceRouter } from "./routes/meetingIntelligence.ts";
import { isFactoryIntelligenceEnabled } from "./lib/factoryIntelligence/flag.ts";
import { factoryIntelligenceRouter } from "./routes/factoryIntelligence.ts";
import { isBrainIntelligenceEnabled } from "./lib/brainIntelligence/flag.ts";
import { brainIntelligenceRouter } from "./routes/brainIntelligence.ts";
import { isPlatformIntegrationEnabled } from "./lib/platformIntegration/flag.ts";
import { platformIntegrationRouter } from "./routes/platformIntegration.ts";
import { flagSummary } from "./lib/platformIntegration/flags.ts";
import { isPlatformValidationEnabled } from "./lib/platformValidation/flag.ts";
import { platformValidationRouter } from "./routes/platformValidation.ts";
import { isExtensionSdkEnabled } from "./lib/extensionSdk/flag.ts";
import { extensionSdkRouter } from "./routes/extensionSdk.ts";
import { clientErrorOf } from "./lib/bodyErrors.ts";
import { createRequire } from "node:module";

// Dev accepts both localhost + 127.0.0.1 spellings; production sets CORS_ORIGIN.
const DEFAULT_CORS_ORIGINS = ["http://localhost:3137", "http://127.0.0.1:3137"];
// Sketch clarify round-trip (PATCH /factory/jobs/:id/ir) sends this; omitting it
// from the preflight allow-list blocks "Generate design" cross-origin.
const IDEMPOTENCY_HEADER = "x-idempotency-key";
const BOOT_MARKER = "shinrai-be-p9";
const require_ = createRequire(import.meta.url);
const pkg = require_("../package.json");
const VERSION = pkg.version;

/** Strict CORS: reflect ONLY an allow-listed FE origin; enumerate every verb the
 *  API uses (GET/POST/PATCH/DELETE/OPTIONS) + the headers the FE must send. */
function cors(allowedOrigins: string[]) {
    return (req: Request, res: Response, next: NextFunction): void => {
        const origin = req.headers.origin;
        if (origin && allowedOrigins.includes(origin)) {
            res.setHeader("Access-Control-Allow-Origin", origin);
            res.setHeader("Vary", "Origin");
            res.setHeader("Access-Control-Allow-Credentials", "true");
        }
        res.setHeader("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS");
        res.setHeader(
            "Access-Control-Allow-Headers",
            `Content-Type, Authorization, ${PRODUCT_HEADER}, ${IDEMPOTENCY_HEADER}`,
        );
        if (req.method === "OPTIONS") {
            res.status(204).end();
            return;
        }
        next();
    };
}

/** Build the Express app (no listen — caller bootstraps). */
export function buildApp(): express.Express {
    const app = express();
    const corsOrigins = process.env.CORS_ORIGIN
        ? process.env.CORS_ORIGIN.split(",").map((s) => s.trim()).filter(Boolean)
        : DEFAULT_CORS_ORIGINS;

    app.disable("x-powered-by");
    app.disable("etag"); // never ETag tenant-private reads (304 would leak stale ns data)
    app.use(cors(corsOrigins));
    app.use((_req: Request, res: Response, next: NextFunction) => {
        res.setHeader("Cache-Control", "no-store");
        next();
    });
    // E5.2 webhook ingress — MOUNTED BEFORE express.json ON PURPOSE. HMAC is
    // computed over the exact bytes the sender signed; once a JSON parser has
    // consumed the stream those bytes are gone, and re-serialising the parsed
    // object does not reproduce them. The router applies its own raw parser.
    app.use("/hooks", hooksRouter());

    app.use(express.json({ limit: "1mb" }));

    // health — unauthenticated liveness (+ Spark plane + product sidecar probes).
    app.get("/health", async (_req, res) => {
        res.setHeader("Cache-Control", "no-store");
        const [spark, sidecars] = await Promise.all([sparkHealthReport(), productSidecarHealth()]);
        res.json({
            service: "shinrai-core-be",
            version: VERSION,
            boot_marker: BOOT_MARKER,
            phase: "7",
            flags: flagSummary(),
            ...(process.env.SHINRAI_GIT_COMMIT ? { commit: process.env.SHINRAI_GIT_COMMIT } : {}),
            spark,
            sidecars,
        });
    });

    // Public auth (password login/signup for the default landing). No requireAuth here.
    app.use("/auth", authRouter());

    // the ns-gated stores.
    app.use("/agent/chats", chatsRouter());
    app.use("/agent/files", filesRouter());
    app.use("/agent", oauthRouter());
    app.use("/agent", imapRouter());
    app.use("/agent", inboxRouter());
    app.use("/agent", brainRouter());
    // Programme D — Brain Intelligence (presentation/orchestration over GBrain).
    if (isBrainIntelligenceEnabled()) {
        app.use("/agent", brainIntelligenceRouter());
    }
    // Phase 6.5 — Platform Integration (aggregation / readiness; no new runtime).
    if (isPlatformIntegrationEnabled()) {
        app.use("/agent", platformIntegrationRouter());
    }
    // Phase 6.6 — Pilot & Production Validation (no new runtime / product).
    if (isPlatformValidationEnabled()) {
        app.use("/agent", platformValidationRouter());
    }
    // Phase 7 — API Freeze & Extension SDK (read-only contract; no plugin load/exec).
    if (isExtensionSdkEnabled()) {
        app.use("/agent", extensionSdkRouter());
    }
    app.use("/agent", sparkRouter());
    app.use("/agent", connectorsRouter());
    // A3 — the unified Action layer: one API consumed by every surface.
    app.use("/agent", actionsRouter());
    app.use("/agent", ingestRouter());
    app.use("/agent", meetingsRouter());
    // Programme B — Meeting Intelligence (presentation/orchestration over Meetings Runtime).
    if (isMeetingIntelligenceEnabled()) {
        app.use("/agent", meetingIntelligenceRouter());
    }
    app.use("/agent", transcribeRouter());
    app.use("/agent", calendarRouter());
    app.use("/agent", omnisearchRouter());
    // THE MOAT's landing gate: /agent/approve · /agent/reject · /agent/approvals
    // (GET/POST only — both already in the CORS verb allow-list above).
    app.use("/agent", gradebookRouter());
    app.use("/agent", rosterRouter());
    app.use("/agent", approvalsRouter());
    app.use("/agent", clarifyRouter());
    app.use("/agent", factoryRouter());
    app.use("/agent", factoryCasesRouter());
    // Programme C — Factory Intelligence (presentation/orchestration over Factory Runtime).
    if (isFactoryIntelligenceEnabled()) {
        app.use("/agent", factoryIntelligenceRouter());
    }
    app.use("/agent", quotesRouter());
    app.use("/agent", drawingsRouter());
    app.use("/agent", pageAgentRouter());
    // WR-1 Workspace Lifecycle — mounted only when SHINRAI_WORKSPACE_RUNTIME=1
    // (default off; Era B / SIL-X.0 path unchanged when flag is unset).
    if (isWorkspaceRuntimeEnabled()) {
        app.use("/agent", workspaceRouter());
        // Phase 6 Wave 1 Developer Runtime — also requires SHINRAI_DEV_RUNTIME=1.
        if (isDevRuntimeEnabled()) {
            app.use("/agent", devRuntimeRouter());
            // Phase 6 Wave 4 Developer Intelligence — also requires SHINRAI_DEV_INTELLIGENCE=1.
            if (isDevIntelligenceEnabled()) {
                app.use("/agent", devIntelligenceRouter());
            }
        }
    }
    // runtime→BE read channel (service-key gated, fail-closed; P9·4 task 3).
    // NOT under /agent: never exposed through the public ingress route map.
    app.use("/internal/read", internalReadRouter());

    // fail-closed JSON 500 handler (never leak a stack to the client).
    app.use((err: unknown, _req: Request, res: Response, _next: NextFunction) => {
        // The body parser's own client errors (an upload over the limit, a malformed body) are the request's fault, not ours.
        const client = clientErrorOf(err);
        if (client !== null) {
            if (!res.headersSent) res.status(client.status).json(client.body);
            return;
        }
        // eslint-disable-next-line no-console
        console.error("[shinrai-be] unhandled error:", err);
        if (!res.headersSent) {
            res.status(500).json({ error: "internal_error" });
        }
    });

    return app;
}

export { BOOT_MARKER };
