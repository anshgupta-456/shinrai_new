/**
 * gmail_buildraw.test.mts — header/CRLF-injection guard on buildRawMessage.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The Gmail raw-message builder interpolates recipient/subject/threading fields
 * into a \r\n-joined header block. A CR/LF in any header-bound field would let a
 * draft smuggle extra headers (a hidden Bcc, a split message) PAST the human-
 * approved intent — defeating the approve-then-send moat. These tests mutation-
 * prove the fail-closed guard: any line break in a header field is refused.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { buildRawMessage } from "../../src/lib/google/gmail.ts";

test("buildRawMessage: clean fields produce a well-formed header block", () => {
    const raw = buildRawMessage({ to: "alice@example.com", subject: "Hello", body: "Hi there" });
    assert.ok(raw.startsWith("To: alice@example.com\r\n"));
    assert.ok(raw.includes("\r\nSubject: Hello\r\n"));
    assert.ok(raw.includes("\r\n\r\n"), "blank line separates headers from body");
    assert.ok(raw.endsWith("Hi there"));
});

test("buildRawMessage: CRLF in `to` is refused (Bcc-smuggling blocked)", () => {
    assert.throws(
        () => buildRawMessage({ to: "alice@example.com\r\nBcc: attacker@evil.com", subject: "S", body: "b" }),
        /CRLF injection blocked/,
    );
});

test("buildRawMessage: CRLF in `subject` is refused (header split blocked)", () => {
    assert.throws(
        () => buildRawMessage({ to: "a@x.com", subject: "Quote\r\nX-Spoof: yes", body: "b" }),
        /CRLF injection blocked/,
    );
    // bare LF and bare CR both blocked
    assert.throws(() => buildRawMessage({ to: "a@x.com", subject: "x\ninjected", body: "b" }), /CRLF/);
    assert.throws(() => buildRawMessage({ to: "a@x.com", subject: "x\rinjected", body: "b" }), /CRLF/);
});

test("buildRawMessage: CRLF in cc / threading headers is refused", () => {
    assert.throws(() => buildRawMessage({ to: "a@x.com", cc: "b@x.com\r\nBcc: e@evil.com", subject: "S", body: "b" }), /CRLF/);
    assert.throws(() => buildRawMessage({ to: "a@x.com", subject: "S", body: "b", references: "ref\r\nEvil: 1" }), /CRLF/);
});

test("buildRawMessage: newlines in the BODY are allowed (not a header)", () => {
    const raw = buildRawMessage({ to: "a@x.com", subject: "S", body: "line1\r\nline2\r\nline3" });
    assert.ok(raw.endsWith("line1\r\nline2\r\nline3"));
});
