import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, it } from "node:test";

describe("factoryCases", () => {
    it("creates, lists, patches, and records an operator-reviewed quote draft", async () => {
        const tmp = mkdtempSync(join(tmpdir(), "shinrai-factory-"));
        process.env.SHINRAI_FACTORY_DB_PATH = join(tmp, "factory.db");

        const {
            createFactoryCase,
            factoryWorkflowStats,
            getFactoryCase,
            linkFactoryCaseFile,
            listFactoryCases,
            patchFactoryCase,
        } =
            await import("../../src/lib/factoryCases.ts");

        const created = createFactoryCase("tenant-a", "factory", {
            customer_en: "Sample Co.",
            customer_ja: "サンプル",
            title_en: "Plate",
            title_ja: "プレート",
            tier: "easy",
        });
        assert.ok(created.case_id.startsWith("RFQ-"));

        const listed = listFactoryCases("tenant-a", "factory");
        assert.equal(listed.length, 1);

        const withFile = linkFactoryCaseFile("tenant-a", "factory", created.case_id, {
            file_id: "file-1",
            name: "drawing.pdf",
            kind: "pdf",
            folder_slot: "02_drawings",
        });
        assert.equal(withFile?.files.length, 1);
        assert.equal(withFile?.stage, "files");

        const stats = factoryWorkflowStats("tenant-a", "factory", {
            drawingThreads: 2,
            linkedThreadIds: [],
            pendingApprovals: 1,
        });
        assert.equal(stats.stages.files, 1);
        assert.equal(stats.drawing_threads_unlinked, 2);
        assert.equal(stats.pending_approvals, 1);

        const patched = patchFactoryCase("tenant-a", "factory", created.case_id, {
            job_id: "job-123",
            stage: "quotes",
            quote_brief: "SS400 plate qty 50",
            quote_draft_md: "# draft",
            progress_en: "Quote draft ready.",
            progress_ja: "見積ドラフト準備完了。",
        });
        assert.equal(patched?.job_id, "job-123");

        const loaded = getFactoryCase("tenant-a", "factory", created.case_id);
        assert.equal(loaded?.stage, "quotes");
    });

    it("requires verified CAD before a linked case may draft a quote", async () => {
        const { attachVerifiedCadContext, isCadQuoteReady } = await import("../../src/lib/quoteDraft.ts");

        assert.equal(isCadQuoteReady({ readiness: "review_required" }), false);
        assert.equal(isCadQuoteReady({ quote_ready: true }), true);
        assert.equal(isCadQuoteReady({ readiness: "quote_ready" }), true);
        assert.match(
            attachVerifiedCadContext("SS400 plate", { spec_text: { en: "250 x 80 x 10 mm" } }),
            /Verified CAD specification:\n250 x 80 x 10 mm/,
        );
    });
});
