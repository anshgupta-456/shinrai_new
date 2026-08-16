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
import { inboxRouter } from "./routes/inbox.ts";
import { actionsRouter } from "./routes/actions.ts";
import { brainRouter } from "./routes/brain.ts";
import { connectorsRouter } from "./routes/connectors.ts";
import { ingestRouter } from "./routes/ingest.ts";
import { internalReadRouter } from "./routes/internalRead.ts";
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
    app.use(express.json({ limit: "1mb" }));

    // health — unauthenticated liveness (+ Spark plane report when configured).
    app.get("/health", async (_req, res) => {
        res.setHeader("Cache-Control", "no-store");
        const spark = await sparkHealthReport();
        res.json({
            service: "shinrai-core-be",
            version: VERSION,
            boot_marker: BOOT_MARKER,
            ...(process.env.SHINRAI_GIT_COMMIT ? { commit: process.env.SHINRAI_GIT_COMMIT } : {}),
            spark,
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
    app.use("/agent", connectorsRouter());
    // A3 — the unified Action layer: one API consumed by every surface.
    app.use("/agent", actionsRouter());
    app.use("/agent", ingestRouter());
    app.use("/agent", meetingsRouter());
    app.use("/agent", transcribeRouter());
    app.use("/agent", calendarRouter());
    app.use("/agent", omnisearchRouter());
    // THE MOAT's landing gate: /agent/approve · /agent/reject · /agent/approvals
    // (GET/POST only — both already in the CORS verb allow-list above).
    app.use("/agent", approvalsRouter());
    app.use("/agent", clarifyRouter());
    app.use("/agent", factoryRouter());
    app.use("/agent", factoryCasesRouter());
    app.use("/agent", quotesRouter());
    app.use("/agent", drawingsRouter());
    app.use("/agent", pageAgentRouter());
    // runtime→BE read channel (service-key gated, fail-closed; P9·4 task 3).
    // NOT under /agent: never exposed through the public ingress route map.
    app.use("/internal/read", internalReadRouter());

    // fail-closed JSON 500 handler (never leak a stack to the client).
    app.use((err: unknown, _req: Request, res: Response, _next: NextFunction) => {
        // eslint-disable-next-line no-console
        console.error("[shinrai-be] unhandled error:", err);
        if (!res.headersSent) {
            res.status(500).json({ error: "internal_error" });
        }
    });

    return app;
}

export { BOOT_MARKER };
