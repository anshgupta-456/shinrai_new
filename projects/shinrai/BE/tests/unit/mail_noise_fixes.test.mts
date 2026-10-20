/**
 * mail_noise_fixes.test.mts — three sources of clutter found on a real mailbox:
 * decorative email images in Files, the same attachment stored once per mail, and an optional service
 * that was retried (and logged with a stack trace) on every document while it was down.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { attachmentKey, isDuplicateAttachment, worthIngesting } from "../../src/lib/google/emailAttachmentIngest.ts";
import { createLaneBreaker } from "../../src/lib/laneBreaker.ts";

const KB = 1024;

// ── decorative images ───────────────────────────────────────────────────────────────────────────────────────────────

test("banners, logos, headers, social icons and 'Top.png' are mail decoration, not documents", () => {
    for (const name of [
        "email-banner.jpg", "Header.png", "Top.png", "IPOTop.jpg", "company-logo.png", "footer.gif",
        "facebook.png", "linkedin-icon.png", "spacer.gif", "Signature.jpg", "app-store-badge.png", "do.png", "image.png", "image.jpeg", "img3.jpg",
    ]) {
        assert.equal(worthIngesting(name, "image/png", 60 * KB), false, name);
    }
});

test("a decoratively named image that is really a picture someone sent (large) is kept", () => {
    assert.equal(worthIngesting("header-photo.jpg", "image/jpeg", 900 * KB), true);
    assert.equal(worthIngesting("image.jpeg", "image/jpeg", 2_000 * KB), true);
});

test("ordinary images and documents still pass; tiny files and unnamed ones still do not", () => {
    assert.equal(worthIngesting("IMG_2041.jpg", "image/jpeg", 300 * KB), true);
    assert.equal(worthIngesting("passport-scan.png", "image/png", 80 * KB), true);
    assert.equal(worthIngesting("Invoice 1042.pdf", "application/pdf", 40 * KB), true);
    assert.equal(worthIngesting("2458839034.pdf", "application/pdf", 5 * KB), true);
    assert.equal(worthIngesting("tiny.png", "image/png", 2 * KB), false);
    assert.equal(worthIngesting("", "application/pdf", 50 * KB), false);
    // a PDF whose name contains a decoration word is a document, not an image
    assert.equal(worthIngesting("logo-guidelines.pdf", "application/pdf", 60 * KB), true);
    assert.equal(worthIngesting("Header-report.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", 60 * KB), true);
});

// ── the same attachment on several mails ───────────────────────────────────────────────────────────────────────────

test("the same file (name and size) already in the folder is not stored again; a different size or name is", () => {
    const known = new Set([attachmentKey("2458839034.pdf", 5115), attachmentKey("NSDLe-CAS_SEP_2026.PDF", 569_920)]);
    assert.equal(isDuplicateAttachment(known, "2458839034.pdf", 5115), true);
    assert.equal(isDuplicateAttachment(known, "  2458839034.PDF ", 5115), true, "case and spaces do not make it a new file");
    assert.equal(isDuplicateAttachment(known, "2458839034.pdf", 5118), false, "same name, different size: a different document");
    assert.equal(isDuplicateAttachment(known, "other.pdf", 5115), false);
    assert.equal(isDuplicateAttachment(new Set(), "2458839034.pdf", 5115), false);
});

// ── the optional lane ───────────────────────────────────────────────────────────────────────────────────────────────

test("a failed lane is skipped for the cool-down, probed once after it, and reopened or closed by the probe", () => {
    let t = 1_000_000;
    const b = createLaneBreaker({ coolDownMs: 60_000, now: () => t });
    assert.equal(b.allow(), true, "closed: calls go through");
    assert.equal(b.failed(), true, "the first failure opens it (and says so, so it is logged once)");
    assert.equal(b.isOpen(), true);
    assert.equal(b.failed(), false, "a second failure while open is not a new event");
    assert.equal(b.allow(), false, "open: no connection attempt, no log line, per document");
    t += 59_000;
    assert.equal(b.allow(), false);
    t += 2_000;
    assert.equal(b.allow(), true, "cool-down over: one probe is let through");
    assert.equal(b.allow(), false, "…and only one: the others wait for its answer");
    assert.equal(b.failed(), false, "the probe failed: stay open for another cool-down");
    t += 61_000;
    assert.equal(b.allow(), true);
    assert.equal(b.ok(), true, "the probe worked: closed, and the recovery is reported once");
    assert.equal(b.ok(), false);
    assert.equal(b.isOpen(), false);
    assert.equal(b.allow(), true);
});

// ── stale AI reply drafts ───────────────────────────────────────────────────────────────────────────────────────────

test("an AI reply draft can be removed for one message, and only that message", async () => {
    const dir = mkdtempSync(join(tmpdir(), "shinrai-drafts-"));
    process.env.SHINRAI_DB_PATH = join(dir, "d.db");
    const { getDb } = await import("../../src/db/shinraiDb.ts");
    try {
        const h = getDb().open("dr-a", "corporate");
        h.upsertEmailReplyDraft({ message_id: "m1", thread_id: "t1", draft: "{}" });
        h.upsertEmailReplyDraft({ message_id: "m2", thread_id: "t2", draft: "{}" });
        assert.equal(h.deleteEmailReplyDraft("m1"), 1);
        assert.equal(h.getEmailReplyDraft("m1"), null);
        assert.notEqual(h.getEmailReplyDraft("m2"), null);
        assert.equal(h.deleteEmailReplyDraft("m1"), 0, "already gone");
        const other = getDb().open("dr-b", "corporate");
        other.upsertEmailReplyDraft({ message_id: "m2", thread_id: "t2", draft: "{}" });
        assert.equal(other.deleteEmailReplyDraft("m2"), 1);
        assert.notEqual(h.getEmailReplyDraft("m2"), null, "another tenant's draft with the same id is untouched");
    } finally {
        getDb().close();
        rmSync(dir, { recursive: true, force: true });
    }
});
