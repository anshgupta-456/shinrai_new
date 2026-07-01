import { describe, expect, it } from "vitest";
import { mergeDrawingLabel, scanThreadForDrawings } from "../../src/lib/drawingEmailHook.ts";
import type { InboxThreadDetail } from "../../src/lib/google/gmail.ts";

describe("drawingEmailHook", () => {
    it("detects drawing attachments in a thread", () => {
        const detail: InboxThreadDetail = {
            thread_id: "t1",
            subject: "図面送付",
            unread: true,
            label_ids: ["INBOX"],
            messages: [
                {
                    message_id: "m1",
                    from: "Vendor <sales@acme.co.jp>",
                    to: "me@corp.local",
                    subject: "図面送付",
                    date: new Date().toISOString(),
                    body_text: "アルミ A5052、数量500",
                    attachments: [
                        {
                            attachment_id: "a1",
                            filename: "sketch.png",
                            mime_type: "image/png",
                            size: 1024,
                        },
                    ],
                },
            ],
        };
        const hint = scanThreadForDrawings(detail);
        expect(hint?.partner_folder).toBe("acme-co-jp");
        expect(hint?.attachments).toHaveLength(1);
        expect(mergeDrawingLabel(detail.label_ids, true)).toContain("drawing");
    });
});
