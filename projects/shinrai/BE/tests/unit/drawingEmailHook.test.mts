import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
    DRAWING_THREAD_LABEL,
    mergeDrawingLabel,
    recheckDrawingLabels,
    scanThreadForDrawings,
} from "../../src/lib/drawingEmailHook.ts";
import type { InboxMessage, InboxThreadDetail } from "../../src/lib/google/gmail.ts";

const OWNER = "owner@factory.example";

function msg(over: Partial<InboxMessage> = {}): InboxMessage {
    return {
        message_id: "m1",
        from: "Vendor <sales@acme.co.jp>",
        to: OWNER,
        subject: "図面送付",
        date: new Date().toISOString(),
        body_text: "アルミ A5052、数量500",
        label_ids: ["INBOX", "CATEGORY_PERSONAL"],
        signals: {},
        attachments: [{ attachment_id: "a1", filename: "sketch.png", mime_type: "image/png", size: 180_000 }],
        ...over,
    };
}
function thread(messages: InboxMessage[], subject = messages[0]?.subject ?? ""): InboxThreadDetail {
    return { thread_id: "t1", subject, unread: true, label_ids: ["INBOX"], messages };
}
const pdf = (filename: string, size = 120_000) => [{ attachment_id: "p1", filename, mime_type: "application/pdf", size }];

describe("drawingEmailHook", () => {
    it("detects drawing attachments in a thread", () => {
        const detail = thread([msg()]);
        const hint = scanThreadForDrawings(detail, OWNER);
        assert.equal(hint?.partner_folder, "acme-co-jp");
        assert.equal(hint?.attachments.length, 1);
        assert.equal(mergeDrawingLabel(detail.label_ids, true).includes("drawing"), true);
    });

    it("a quote request with a PDF drawing, in English or by its file name, is a candidate", () => {
        assert.ok(scanThreadForDrawings(thread([msg({ subject: "Request for quotation", body_text: "Please see attached.", attachments: pdf("part-12.pdf") })])));
        assert.ok(scanThreadForDrawings(thread([msg({ subject: "Fwd", body_text: "", attachments: pdf("KS-452_drawing.pdf") })])));
        assert.ok(scanThreadForDrawings(thread([msg({ subject: "お見積りのお願い", body_text: "", attachments: pdf("452-260702-100.pdf") })])));
    });

    it("a PDF nobody wrote about as a drawing or a quote is not one (a bill, a statement)", () => {
        assert.equal(scanThreadForDrawings(thread([msg({ subject: "Bill for your mobile - October", body_text: "Your bill is attached.", attachments: pdf("bill-931.pdf") })])), null);
        assert.equal(scanThreadForDrawings(thread([msg({ subject: "地図のご案内", body_text: "ご注文ありがとうございます", attachments: pdf("map.pdf") })])), null,
            "地図 and ご注文 are not drawing words");
    });

    it("the owner's own mail never counts: sent, a draft, or from the owner's address with no label", () => {
        const own = { subject: "Drawing for review", body_text: "Sketch attached.", attachments: pdf("resume.pdf") };
        assert.equal(scanThreadForDrawings(thread([msg({ ...own, label_ids: ["SENT"] })]), OWNER), null);
        assert.equal(scanThreadForDrawings(thread([msg({ ...own, label_ids: ["DRAFT"] })]), OWNER), null);
        assert.equal(scanThreadForDrawings(thread([msg({ ...own, from: `Owner <${OWNER}>`, label_ids: [] })]), OWNER), null);
        // The same message from someone else is a candidate.
        assert.ok(scanThreadForDrawings(thread([msg({ ...own, label_ids: [] })]), OWNER));
    });

    it("mailings, notices and bounces never count", () => {
        const drawing = { subject: "Weekly technical picks: CAD drawings", attachments: pdf("drawing.pdf") };
        assert.equal(scanThreadForDrawings(thread([msg({ ...drawing, label_ids: ["INBOX", "CATEGORY_PROMOTIONS"] })])), null, "Promotions");
        assert.equal(scanThreadForDrawings(thread([msg({ ...drawing, label_ids: ["INBOX", "CATEGORY_SOCIAL"] })])), null, "Social");
        assert.equal(scanThreadForDrawings(thread([msg({ ...drawing, signals: { list_unsubscribe: true } })])), null, "List-Unsubscribe");
        assert.equal(scanThreadForDrawings(thread([msg({ ...drawing, signals: { precedence: "bulk" } })])), null, "Precedence: bulk");
        assert.equal(scanThreadForDrawings(thread([msg({ ...drawing, signals: { auto_submitted: "auto-replied" } })])), null, "Auto-Submitted");
        assert.equal(scanThreadForDrawings(thread([msg({ ...drawing, from: "Mail Delivery Subsystem <mailer-daemon@googlemail.com>" })])), null, "a bounce");
        assert.equal(scanThreadForDrawings(thread([msg({ ...drawing, from: "IBDA <noreply@ibda.co>" })])), null, "no-reply");
        // A supplier system's mail in Gmail's Updates tab still counts.
        assert.ok(scanThreadForDrawings(thread([msg({ ...drawing, label_ids: ["INBOX", "CATEGORY_UPDATES"] })])));
    });

    it("icons, signature pictures and logos are not drawings", () => {
        const pic = (filename: string, size: number) => ({ attachment_id: filename, filename, mime_type: "image/png", size });
        for (const a of [pic("icon.png", 1_200), pic("image001.png", 20_000), pic("logo.png", 50_000), pic("WEbtop.png", 90_000)]) {
            assert.equal(scanThreadForDrawings(thread([msg({ attachments: [a] })])), null, a.filename);
        }
        assert.ok(scanThreadForDrawings(thread([msg({ attachments: [pic("bracket-photo.png", 40_000)] })])));
    });

    it("only the message a person sent names the partner and the files", () => {
        const hint = scanThreadForDrawings(
            thread([
                msg({ message_id: "m0", from: `Owner <${OWNER}>`, label_ids: ["SENT"], subject: "Re: 図面", attachments: pdf("my-cv.pdf") }),
                msg({ message_id: "m1", subject: "Re: 図面", attachments: pdf("A-102.pdf") }),
            ]),
            OWNER,
        );
        assert.equal(hint?.partner_folder, "acme-co-jp");
        assert.deepEqual(hint?.attachments.map((a) => a.filename), ["A-102.pdf"]);
    });

    it("the label recheck takes the label off stored threads that do not hold, and adds none", () => {
        const stored = (from: string, labels: string[], attachments: unknown[], body = "") => ({
            from_addr: from,
            labels: JSON.stringify(labels),
            attachments: JSON.stringify(attachments),
            headers: "{}",
            body_text: body,
        });
        const threads: Record<string, { subject: string; labels: string[]; messages: ReturnType<typeof stored>[] }> = {
            newsletter: { subject: "Weekly picks", labels: ["INBOX", DRAWING_THREAD_LABEL], messages: [stored("news@broker.example", ["CATEGORY_PROMOTIONS"], pdf("top.pdf"))] },
            bounce: { subject: "Delivery Status Notification", labels: [DRAWING_THREAD_LABEL], messages: [stored("mailer-daemon@googlemail.com", ["INBOX"], pdf("resume.pdf"))] },
            rfq: { subject: "見積依頼", labels: [DRAWING_THREAD_LABEL], messages: [stored("buyer@client.example", ["INBOX"], pdf("B-7.pdf"), "図面を添付します")] },
            unlabelled: { subject: "図面", labels: ["INBOX"], messages: [stored("buyer@client.example", ["INBOX"], pdf("C-1.pdf"))] },
            // Stored with no SENT label (sent from another client): only the mailbox's own address shows it is the owner's.
            own: { subject: "Drawing for review", labels: [DRAWING_THREAD_LABEL], messages: [stored(`Owner <${OWNER}>`, [], pdf("cv.pdf"), "sketch attached")] },
        };
        const writes: Array<{ thread_id: string; labels?: string }> = [];
        const h = {
            listInboxThreadsByLabel: (label: string) =>
                Object.entries(threads)
                    .filter(([, t]) => t.labels.includes(label))
                    .map(([id, t]) => ({ tenant_id: "t", product: "factory", thread_id: id, account_id: "a", subject: t.subject, snippet: "", participants: "[]", labels: JSON.stringify(t.labels), unread: 0, message_count: 1, last_message_at: "2026-11-27T00:00:00Z" })),
            listThreadMessagesLite: (id: string) => threads[id]!.messages,
            upsertInboxThread: (input: { thread_id: string; labels?: string }) => {
                writes.push(input);
                return input;
            },
        } as unknown as Parameters<typeof recheckDrawingLabels>[0];
        assert.equal(recheckDrawingLabels(h, OWNER), 3);
        assert.deepEqual(writes.map((w) => w.thread_id).sort(), ["bounce", "newsletter", "own"]);
        for (const w of writes) assert.ok(!JSON.parse(w.labels!).includes(DRAWING_THREAD_LABEL));
        assert.deepEqual(JSON.parse(writes.find((w) => w.thread_id === "newsletter")!.labels!), ["INBOX"], "other labels are kept");
    });
});
