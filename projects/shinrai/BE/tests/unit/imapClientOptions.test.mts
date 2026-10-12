// The TLS rule of the IMAP connection, pinned without a server.
//
// imapflow has no `requireTLS` option (that is nodemailer's). The code used to pass it, imapflow ignored it, and a
// server that did not offer STARTTLS — or a man in the middle that stripped the offer — was sent the login in the clear.
// The option that makes imapflow refuse is `doSTARTTLS: true`. The behaviour itself, on the wire, is checked by
// tests/email-imap-wire.verify.mjs (needs a dev-only IMAP test server); this keeps the OPTION from regressing in `npm test`.
//
// Run: node --experimental-strip-types --test tests/unit/imapClientOptions.test.mts

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const { imapClientOptions }: typeof import("../../src/lib/imap/imapClient.ts") = await import("../../src/lib/imap/imapClient.ts");

const base = { host: "mail.example.test", port: 143, user: "u", pass: "p" };

test("a connection that is not implicit TLS must upgrade with STARTTLS or fail", () => {
    const o = imapClientOptions({ ...base, secure: false }) as Record<string, unknown>;
    assert.equal(o.doSTARTTLS, true);
    assert.equal(o.secure, false);
});

test("an implicit-TLS connection does not also ask for STARTTLS (imapflow rejects that combination)", () => {
    const o = imapClientOptions({ ...base, port: 993, secure: true }) as Record<string, unknown>;
    assert.equal(o.secure, true);
    assert.equal("doSTARTTLS" in o, false);
});

test("no option the library ignores is relied on for security", () => {
    for (const secure of [true, false]) {
        const o = imapClientOptions({ ...base, secure }) as Record<string, unknown>;
        assert.equal("requireTLS" in o, false, "requireTLS is nodemailer's; imapflow ignores it");
        assert.equal(o.logger, false, "no protocol log (it would contain the login)");
    }
});

test("every ImapFlow in the source is built from these options", () => {
    const src = readFileSync(new URL("../../src/lib/imap/imapClient.ts", import.meta.url), "utf8");
    assert.equal((src.match(/new ImapFlow\(/g) ?? []).length, 1);
    assert.match(src, /new ImapFlow\(imapClientOptions\(/);
});
