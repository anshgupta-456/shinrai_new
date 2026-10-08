/**
 * mailHostGuard.test.mts — a mail server name that resolves to a never-legitimate address is refused at connect.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * imapConfig.ts refuses loopback and link-local IP LITERALS, but a NAME was never resolved: `localhost`, or any
 * name pointing at 127.0.0.1 or the cloud-metadata address 169.254.169.254, went straight through — and the connect
 * route returns the connection error, so an internal port could be probed by name. RFC1918 addresses stay allowed:
 * on-prem mail servers live there. The resolver is injected; no real DNS is touched.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { assertMailHostAllowed, MailHostRefused } from "../../src/lib/imap/mailHostGuard.ts";

const resolver = (table: Record<string, string[]>) => async (host: string) => {
    const addrs = table[host];
    if (!addrs) throw Object.assign(new Error(`getaddrinfo ENOTFOUND ${host}`), { code: "ENOTFOUND" });
    return addrs.map((address) => ({ address, family: address.includes(":") ? 6 : 4 }));
};

const DNS = resolver({
    localhost: ["127.0.0.1", "::1"],
    "metadata.evil.example": ["169.254.169.254"],
    "v6-loop.evil.example": ["::1"],
    "v6-link.evil.example": ["fe80::1"],
    "mapped.evil.example": ["::ffff:127.0.0.1"],
    "zero.evil.example": ["0.0.0.0"],
    "mixed.evil.example": ["10.0.0.25", "127.0.0.1"],
    "mail.corp.example": ["10.0.0.25"],
    "imap.gmail.com": ["142.250.4.108", "2404:6800:4003:c00::6c"],
});

test("a name that resolves to loopback, link-local, unspecified or a mapped loopback is refused", async () => {
    for (const host of ["localhost", "metadata.evil.example", "v6-loop.evil.example", "v6-link.evil.example", "mapped.evil.example", "zero.evil.example"]) {
        await assert.rejects(assertMailHostAllowed(host, "imapHost", { lookup: DNS, env: {} }), MailHostRefused, host);
    }
});

test("one bad address among good ones is enough to refuse", async () => {
    await assert.rejects(assertMailHostAllowed("mixed.evil.example", "smtpHost", { lookup: DNS, env: {} }), MailHostRefused);
});

test("on-prem private ranges and public mail servers are allowed", async () => {
    await assertMailHostAllowed("mail.corp.example", "imapHost", { lookup: DNS, env: {} });
    await assertMailHostAllowed("imap.gmail.com", "imapHost", { lookup: DNS, env: {} });
});

test("a name that does not resolve is left to the connection test, which reports it", async () => {
    await assertMailHostAllowed("no-such-host.example", "imapHost", { lookup: DNS, env: {} });
});

test("loopback is allowed only by the explicit local-testing switch", async () => {
    await assertMailHostAllowed("localhost", "imapHost", { lookup: DNS, env: { SHINRAI_MAIL_ALLOW_LOOPBACK: "1" } });
    // link-local (the metadata address) is never allowed, switch or not
    await assert.rejects(
        assertMailHostAllowed("metadata.evil.example", "imapHost", { lookup: DNS, env: { SHINRAI_MAIL_ALLOW_LOOPBACK: "1" } }),
        MailHostRefused,
    );
});

test("the refusal names the field, so the form can say which server", async () => {
    await assert.rejects(assertMailHostAllowed("localhost", "smtpHost", { lookup: DNS, env: {} }), (err: Error) => {
        assert.ok(err instanceof MailHostRefused);
        assert.equal((err as MailHostRefused).code, "host_invalid");
        assert.match(err.message, /smtpHost/);
        return true;
    });
});
