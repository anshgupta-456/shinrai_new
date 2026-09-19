import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, it } from "node:test";

function listen(server: ReturnType<typeof createServer>): Promise<number> {
    return new Promise((resolve) => {
        server.listen(0, "127.0.0.1", () => {
            const address = server.address();
            if (!address || typeof address === "string") throw new Error("server did not bind a TCP port");
            resolve(address.port);
        });
    });
}

function close(server: ReturnType<typeof createServer>): Promise<void> {
    return new Promise((resolve, reject) => server.close((err) => (err ? reject(err) : resolve())));
}

describe("factory case quote gate", () => {
    it("rejects a direct quote-draft request until the linked CAD job is quote-ready", async () => {
        const tmp = mkdtempSync(join(tmpdir(), "shinrai-factory-quote-gate-"));
        const previous = {
            db: process.env.SHINRAI_DB_PATH,
            factoryDb: process.env.SHINRAI_FACTORY_DB_PATH,
            factoryUrl: process.env.SHINRAI_FACTORY_URL,
            brainUrl: process.env.SHINRAI_FACTORY_BRAIN_URL,
            secret: process.env.SUPABASE_JWT_SECRET,
        };
        const reviewJob = "0123456789abcdef0123456789abcdef";
        const readyJob = "fedcba9876543210fedcba9876543210";
        const factory = createServer((req, res) => {
            const payload =
                req.url === `/jobs/${readyJob}`
                    ? { id: readyJob, readiness: "quote_ready", quote_ready: true, spec_text: { en: "80 x 50 x 10 mm" } }
                    : { id: reviewJob, readiness: "review_required", quote_ready: false };
            res.setHeader("Content-Type", "application/json");
            res.end(JSON.stringify(payload));
        });
        const factoryPort = await listen(factory);

        process.env.SHINRAI_DB_PATH = join(tmp, "core.db");
        process.env.SHINRAI_FACTORY_DB_PATH = join(tmp, "factory.db");
        process.env.SHINRAI_FACTORY_URL = `http://127.0.0.1:${factoryPort}`;
        delete process.env.SHINRAI_FACTORY_BRAIN_URL;
        process.env.SUPABASE_JWT_SECRET = "factory-case-quote-gate-secret-0123456789";

        try {
            const { buildApp } = await import("../../src/app.ts");
            const { mintAuthToken } = await import("../../src/middleware/auth.ts");
            const app = buildApp();
            const api = createServer(app);
            const apiPort = await listen(api);
            try {
                // A product-scoped ops token: exact factory binding with no
                // password principal. The rich password shape is version-bound
                // to a durable user, which this store-level gate does not seed.
                const token = mintAuthToken({ sub: "tenant-gate", scope: "shinrai:ops:factory" });
                const headers = {
                    Authorization: `Bearer ${token}`,
                    "X-Shinrai-Product": "factory",
                    "Content-Type": "application/json",
                };
                const created = await fetch(`http://127.0.0.1:${apiPort}/agent/factory/cases`, {
                    method: "POST",
                    headers,
                    body: JSON.stringify({ customer_en: "Gate Co.", title_en: "Review-gated drawing" }),
                });
                assert.equal(created.status, 201);
                const caseId = ((await created.json()) as { case: { case_id: string } }).case.case_id;

                const patch = async (jobId: string) =>
                    fetch(`http://127.0.0.1:${apiPort}/agent/factory/cases/${encodeURIComponent(caseId)}`, {
                        method: "PATCH",
                        headers,
                        body: JSON.stringify({ job_id: jobId, stage: "sketch" }),
                    });
                assert.equal((await patch(reviewJob)).status, 200);

                const rejected = await fetch(
                    `http://127.0.0.1:${apiPort}/agent/factory/cases/${encodeURIComponent(caseId)}/quote/draft`,
                    { method: "POST", headers, body: JSON.stringify({ locale: "en" }) },
                );
                assert.equal(rejected.status, 422);
                assert.deepEqual(await rejected.json(), { error: "cad_review_required" });

                assert.equal((await patch(readyJob)).status, 200);
                const accepted = await fetch(
                    `http://127.0.0.1:${apiPort}/agent/factory/cases/${encodeURIComponent(caseId)}/quote/draft`,
                    { method: "POST", headers, body: JSON.stringify({ locale: "en" }) },
                );
                assert.equal(accepted.status, 200);
                const body = (await accepted.json()) as { draft_md: string; case: { stage: string } };
                assert.equal(body.case.stage, "quotes");
                assert.match(body.draft_md, /Verified CAD specification:\n80 x 50 x 10 mm/);
            } finally {
                await close(api);
            }
        } finally {
            await close(factory);
            if (previous.db === undefined) delete process.env.SHINRAI_DB_PATH;
            else process.env.SHINRAI_DB_PATH = previous.db;
            if (previous.factoryDb === undefined) delete process.env.SHINRAI_FACTORY_DB_PATH;
            else process.env.SHINRAI_FACTORY_DB_PATH = previous.factoryDb;
            if (previous.factoryUrl === undefined) delete process.env.SHINRAI_FACTORY_URL;
            else process.env.SHINRAI_FACTORY_URL = previous.factoryUrl;
            if (previous.brainUrl === undefined) delete process.env.SHINRAI_FACTORY_BRAIN_URL;
            else process.env.SHINRAI_FACTORY_BRAIN_URL = previous.brainUrl;
            if (previous.secret === undefined) delete process.env.SUPABASE_JWT_SECRET;
            else process.env.SUPABASE_JWT_SECRET = previous.secret;
        }
    });
});
