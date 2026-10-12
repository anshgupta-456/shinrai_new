// Hermetic unit tests for src/lib/emailCitation.ts — where a citation to synced mail leads.
//
// The module is pure and imports nothing, so --experimental-strip-types loads it with no React, Next or CSS.
// The one filesystem read is deliberate: it pins this module's prefix to the one the Core BE actually writes
// (BE/src/lib/google/emailBrainIndex.ts). That is the contract that would break the link SILENTLY — a renamed
// prefix on the BE would leave every email citation pointing at "no such file" with nothing failing.
//
// Run:
//   cd projects/shinrai/frontend
//   node --experimental-strip-types --test tests/unit/emailCitation.test.mts

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const {
    EMAIL_THREAD_DOC_PREFIX,
    emailThreadHref,
    emailThreadIdFromDocumentId,
}: typeof import("../../src/lib/emailCitation.ts") = await import("../../src/lib/emailCitation.ts");

test("a Gmail-style document id yields its thread id", () => {
    assert.equal(emailThreadIdFromDocumentId("email-thread-18f3a2b4c5d6e7f8"), "18f3a2b4c5d6e7f8");
});

test("an IMAP-style id keeps its colons and spaces, and the href encodes them", () => {
    const id = emailThreadIdFromDocumentId("email-thread-imap-subj:quasar-9 warranty terms");
    assert.equal(id, "imap-subj:quasar-9 warranty terms");
    assert.equal(
        emailThreadHref("corporate", id as string),
        "/corporate/email?thread=imap-subj%3Aquasar-9%20warranty%20terms",
    );
});

test("anything that is not synced mail yields null, so the file preview is used instead", () => {
    for (const docId of ["att_e2694c544ef910f40c5f", "contract-2026.pdf", "", "Email-Thread-abc", "x-email-thread-abc"]) {
        assert.equal(emailThreadIdFromDocumentId(docId), null, `"${docId}" must not be treated as mail`);
    }
});

test("a bare prefix has no thread to open: null, never a link to ?thread=", () => {
    assert.equal(emailThreadIdFromDocumentId("email-thread-"), null);
});

test("a hashed document id (a thread whose own id the Brain refuses) offers no link rather than a dead one", () => {
    const hashed = `email-thread-h-${"0123456789abcdef".repeat(2)}01234567`; // h- + 40 hex
    assert.equal(emailThreadIdFromDocumentId(hashed), null);
    // ...but a real thread id that merely starts with "h-" is still a thread
    assert.equal(emailThreadIdFromDocumentId("email-thread-h-team-lunch"), "h-team-lunch");
});

test("the href is scoped to the product the user is in", () => {
    assert.equal(emailThreadHref("corporate", "abc"), "/corporate/email?thread=abc");
    assert.equal(emailThreadHref("education", "abc"), "/education/email?thread=abc");
});

test("a thread id cannot break out of the query string", () => {
    const href = emailThreadHref("corporate", "a&thread=evil#frag");
    assert.equal(href, "/corporate/email?thread=a%26thread%3Devil%23frag");
    assert.equal(new URL(href, "http://x").searchParams.get("thread"), "a&thread=evil#frag");
});

test("the prefix matches the document id the Core BE writes", () => {
    const be = readFileSync(
        new URL("../../../BE/src/lib/google/emailBrainIndex.ts", import.meta.url),
        "utf8",
    );
    assert.ok(
        be.includes(`export const EMAIL_THREAD_DOC_PREFIX = "${EMAIL_THREAD_DOC_PREFIX}";`),
        `the BE no longer indexes mail as ${EMAIL_THREAD_DOC_PREFIX}<thread_id> — update emailCitation.ts to match`,
    );
    // ...and the hashed form this module declines to link is the one the BE actually writes
    assert.ok(
        be.includes("${EMAIL_THREAD_DOC_PREFIX}h-${createHash(\"sha1\")"),
        "the BE's hashed document id changed shape — update HASHED_THREAD_ID in emailCitation.ts to match",
    );
});

test("the index stamp is removed from a cited excerpt, and nothing else is", async () => {
    const { stripEmailStamp } = await import("../../src/lib/emailCitation.ts");
    const stamped =
        "[Email thread_id: imap-subj:kestrel-5 contract renewal | Subject: Kestrel-5 contract renewal]\nFrom: mori@kestrel.example  Date: 2026-10-05\nHello,\n\nThe contract renews on 14 December.";
    assert.equal(
        stripEmailStamp(stamped),
        "From: mori@kestrel.example  Date: 2026-10-05\nHello,\n\nThe contract renews on 14 December.",
    );
    // Not a stamp: left alone — a document that quotes brackets, and a stamp-looking line in the middle.
    assert.equal(stripEmailStamp("[1] The renewal [Email thread_id: x] is mentioned"), "[1] The renewal [Email thread_id: x] is mentioned");
    assert.equal(stripEmailStamp("Plain excerpt."), "Plain excerpt.");
    assert.equal(stripEmailStamp(""), "");
});
