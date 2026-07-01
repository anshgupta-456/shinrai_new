import { describe, expect, it } from "vitest";
import {
    filterDrawingAttachments,
    isDrawingAttachment,
    partnerFolderFromEmail,
} from "../../src/lib/drawingAttachments.ts";

describe("drawingAttachments", () => {
    it("detects png sketch attachments", () => {
        expect(isDrawingAttachment("sketch.png", "application/octet-stream")).toBe(true);
    });

    it("filters drawing files from email attachments", () => {
        const out = filterDrawingAttachments(
            [
                { filename: "quote.pdf", mime: "application/pdf" },
                { filename: "drawing.jpg", mime: "image/jpeg" },
            ],
            "Vendor <sales@acme.co.jp>",
        );
        expect(out).toHaveLength(2);
        expect(out[1]?.partnerHint).toBe("acme-co-jp");
    });

    it("derives partner folder slug", () => {
        expect(partnerFolderFromEmail("Partner <info@example.com>")).toBe("example-com");
    });
});
