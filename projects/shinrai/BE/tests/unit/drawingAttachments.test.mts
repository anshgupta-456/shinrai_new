import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
    filterDrawingAttachments,
    isDrawingAttachment,
    partnerFolderFromEmail,
} from "../../src/lib/drawingAttachments.ts";

describe("drawingAttachments", () => {
    it("detects png sketch attachments", () => {
        assert.equal(isDrawingAttachment("sketch.png", "application/octet-stream"), true);
    });

    it("filters drawing files from email attachments", () => {
        const out = filterDrawingAttachments(
            [
                { filename: "quote.pdf", mime: "application/pdf" },
                { filename: "drawing.jpg", mime: "image/jpeg" },
            ],
            "Vendor <sales@acme.co.jp>",
        );
        assert.equal(out.length, 2);
        assert.equal(out[1]?.partnerHint, "acme-co-jp");
    });

    it("derives partner folder slug", () => {
        assert.equal(partnerFolderFromEmail("Partner <info@example.com>"), "example-com");
    });
});
