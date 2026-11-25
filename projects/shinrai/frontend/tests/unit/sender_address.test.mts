/**
 * sender_address.test.mts — the UI reads a From header the way Core does (TP-04 in the frontend).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A display name is the sender's to write, so it can hold an address of its own. The reader used to take the FIRST
 * <…>: `"<ceo@acme.co.jp>" <attacker@evil.example>` prefilled Reply's To with ceo@… and the reader header said the
 * mail was from ceo@…. bareAddress mirrors the BE's rules (BE lib/google/triage.ts); headerSender and parseSenderName
 * put the real address beside a name that is not it. Pure module: no network, no fs.
 *
 * Run:
 *   cd projects/shinrai/frontend
 *   node --experimental-strip-types --test tests/unit/sender_address.test.mts
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

import { bareAddress, headerSender, listSender, parseSenderName, replySubject } from "../../src/lib/emailFormat.ts";

/** Look-alike at signs a display name can use: full-width ＠ (U+FF20) and small ﹫ (U+FE6B). NFKC folds both to "@". */
const FULL_AT = String.fromCodePoint(0xff20);
const SMALL_AT = String.fromCodePoint(0xfe6b);

/** Headers an outsider can write, and ordinary ones: the FE and the BE must read every one the same way. */
const HEADERS = [
    // what a decoded display name can do to the quotes and comments around the real address
    '<owner@acme.co.jp> " <attacker@evil.example> (")',
    '<owner@acme.co.jp>, " <attacker@evil.example> (")',
    "<owner@acme.co.jp> ( <attacker@evil.example> ())",
    "<owner@acme.co.jp> attacker@evil.example",
    'owner@acme.co.jp " <attacker@evil.example> (")',
    "owner@acme.co.jp (Owner <x@evil.example>)",
    "<a@x.jp> b@y.jp",
    "<owner@acme.co.jp> ( owner@acme.co.jp(c).evil.example ())",
    "<owner@acme.co.jp> ( owner@acme.co.jp .evil.example ())",
    "<owner@acme.co.jp> ( <owner@acme.co(.jp)> ())",
    '"x@evil.example", Owner <owner@acme.co.jp>',
    '"a@x.jp" <a@x.jp>',
    '"a@x.jp" (Work) <a@x.jp>',
    "A@x.jp <a@X.jp>",
    "<a@x.jp> a@x.jp",
    "Sales a@x.jp <a@x.jp>",
    '"Taro Yamada @ Acme" <Taro@Acme.co.jp>',
    "Sales @ Acme <sales@acme.co.jp>",
    "<owner@acme.co.jp> (x @ evil.example)",
    "<owner@acme.co.jp> (x @ evil (c).example)",
    '"x @ evil.example" <owner@acme.co.jp>',
    '<owner@acme.co.jp> ("x"@evil)',
    '"Jane (@jane)" <notify@x.example>',
    " @ ",
    "a @ b",
    "John (john@x.example) <john@x.example>",
    "john@x.example (John Doe)",
    `"ceo${FULL_AT}acme.co.jp" <attacker@evil.example>`,
    `"ceo${SMALL_AT}acme.co.jp" <attacker@evil.example>`,
    "Müller, Hans <Hans@X.de>",
    '"<ceo@acme.co.jp>" <attacker@evil.example>',
    '"ceo@acme.co.jp" <attacker@evil.example>',
    "(<ceo@acme.co.jp>) attacker@evil.example",
    "Ceo (ceo@acme.co.jp) <Attacker@Evil.Example>",
    'Attacker <"<owner@acme.co.jp>"@evil.example>',
    '"<ceo@acme.co.jp>"@evil.example',
    '"ceo@acme.co.jp"@evil.example',
    "<attacker@evil.example>, <owner@acme.co.jp>",
    "<attacker@evil.example, owner@acme.co.jp>",
    "attacker@evil.example, owner@acme.co.jp",
    "Boss <ceo@acme.co.jp>, <attacker@evil.example>",
    "Ceo <ceo@acme.co.jp> <attacker@evil.example>",
    "Tanaka, Taro <taro@partner.example>",
    '"Tanaka, Taro" <taro@partner.example>',
    "A <b> C <d@e.example>",
    '"unterminated <a@b.example>',
    "Bob (comment <a@b.example> <bob@x.example>",
    "Bob (nested (comment) here) <bob@x.example>",
    '"john doe"@example.com',
    "Jane Doe <Jane@Example.com>",
    "  bob@partner.example  ",
    "a.b@weird@host",
    "山田 太郎 <yamada@example.co.jp>",
    "",
];

test("bareAddress is the BE's, line for line: the same reading of every header", async () => {
    // BE lib/google/triage.ts bareAddress, run as written (type annotations stripped by node), against the FE's copy.
    const be = readFileSync(new URL("../../../BE/src/lib/google/triage.ts", import.meta.url), "utf8");
    const start = be.indexOf("export function bareAddress(");
    assert.ok(start >= 0, "the BE still has bareAddress");
    const fn = be.slice(start, be.indexOf("\n}\n", start) + 3);
    const dir = mkdtempSync(join(tmpdir(), "shinrai-bare-address-"));
    try {
        const file = join(dir, "be-bare-address.mts");
        writeFileSync(file, fn);
        const mod = (await import(pathToFileURL(file).href)) as { bareAddress: (raw: string) => string };
        for (const h of HEADERS) assert.equal(bareAddress(h), mod.bareAddress(h), JSON.stringify(h));
    } finally {
        rmSync(dir, { recursive: true, force: true });
    }
});

test("bareAddress: the <…> left once quoted names and comments are out; a name that holds another address is nobody", () => {
    // The display name or a comment is the sender's to write: an address in it is never the sender, and neither is the
    // one beside it, because which of the two sent the mail is the sender's to choose.
    assert.equal(bareAddress('"<ceo@acme.co.jp>" <attacker@evil.example>'), "");
    assert.equal(bareAddress('"ceo@acme.co.jp" <attacker@evil.example>'), "");
    assert.equal(bareAddress("(<ceo@acme.co.jp>) attacker@evil.example"), "");
    assert.equal(bareAddress("Ceo (ceo@acme.co.jp) <Attacker@Evil.Example>"), "");
    // ...whatever a decoded display name does to the quotes and comments around it
    assert.equal(bareAddress('<owner@acme.co.jp> " <attacker@evil.example> (")'), "");
    assert.equal(bareAddress("<a@x.jp> b@y.jp"), "");
    // A name that is the address itself names one sender; so does a list holding one address.
    assert.equal(bareAddress('"a@x.jp" <A@X.jp>'), "a@x.jp");
    assert.equal(bareAddress("Müller, Hans <Hans@X.de>"), "hans@x.de");
    assert.equal(bareAddress("A@x.jp <a@X.jp>"), "a@x.jp", "the address as an unquoted display name");
    assert.equal(bareAddress("Sales a@x.jp <a@x.jp>"), "");
    // "Name @ Company": a lone `@` before a word with no dot names no mailbox; with a dot after it, it does.
    assert.equal(bareAddress('"Taro Yamada @ Acme" <Taro@Acme.co.jp>'), "taro@acme.co.jp");
    assert.equal(bareAddress("<owner@acme.co.jp> (x @ evil.example)"), "");
    assert.equal(bareAddress("Jane Doe <Jane@Example.com>"), "jane@example.com");
    assert.equal(bareAddress('"Tanaka, Taro" <taro@partner.example>'), "taro@partner.example", "a quoted comma is the name's");
    assert.equal(bareAddress("  bob@partner.example  "), "bob@partner.example");
    assert.equal(bareAddress('"john doe"@example.com'), '"john doe"@example.com', "a quoted local part stays");
    // A look-alike at sign is not an address, so the real one is read.
    assert.equal(bareAddress(`"ceo${FULL_AT}acme.co.jp" <attacker@evil.example>`), "attacker@evil.example");
});

test("bareAddress: a 100 kB header is read in time proportional to its length", () => {
    const t0 = performance.now();
    assert.equal(bareAddress(`${"a".repeat(100_000)}@b.example`), `${"a".repeat(100_000)}@b.example`);
    assert.equal(bareAddress("@".repeat(100_000)), "");
    assert.equal(bareAddress("a@(".repeat(33_000)), "");
    assert.equal(bareAddress(`${'"a@b.example" '.repeat(7_000)}<a@b.example>`), "a@b.example");
    assert.equal(bareAddress(`${'"x@evil.example" '.repeat(7_000)}<a@b.example>`), "");
    for (const h of [`<${"a".repeat(100_000)}`, "<a".repeat(50_000), `a@b${" .c".repeat(33_000)}`, `a@b${" ".repeat(100_000)}.c`]) {
        bareAddress(h);
    }
    assert.ok(performance.now() - t0 < 1000, `took ${Math.round(performance.now() - t0)} ms`);
});

test("bareAddress: a From that names no single mailbox is nobody", () => {
    // a quoted local part that carries another address: valid at the attacker's own domain, so SPF/DKIM pass
    assert.equal(bareAddress('Attacker <"<owner@acme.co.jp>"@evil.example>'), "");
    assert.equal(bareAddress('"<ceo@acme.co.jp>"@evil.example'), "");
    assert.equal(bareAddress('"ceo@acme.co.jp"@evil.example'), "");
    // two <…> with an address, a list of more than one, two addresses in one <…>
    assert.equal(bareAddress("<attacker@evil.example>, <owner@acme.co.jp>"), "");
    assert.equal(bareAddress("Ceo <ceo@acme.co.jp> <attacker@evil.example>"), "");
    assert.equal(bareAddress("attacker@evil.example, owner@acme.co.jp"), "");
    assert.equal(bareAddress("<attacker@evil.example, owner@acme.co.jp>"), "");
    // ...but a list with one address in it is that one sender
    assert.equal(bareAddress("Tanaka, Taro <taro@partner.example>"), "taro@partner.example");
    // a quote or a comment that never closes
    assert.equal(bareAddress('"unterminated <a@b>'), "");
    assert.equal(bareAddress("Bob (comment <a@b> <bob@x.example>"), "");
    assert.equal(bareAddress(""), "");
});

test("headerSender: the real address sits beside the name whenever the name is not it", () => {
    assert.deepEqual(headerSender("Jane <jane@partner.example>", "Jane"), { name: "Jane", email: "jane@partner.example" });
    const lookalike = `"ceo${FULL_AT}acme.co.jp" <attacker@evil.example>`;
    assert.deepEqual(headerSender(lookalike, `ceo${FULL_AT}acme.co.jp`), {
        name: `ceo${FULL_AT}acme.co.jp`,
        email: "attacker@evil.example",
    });
    // A name holding a real address names a second mailbox: no single sender, so the header as written.
    const named = '"ceo@acme.co.jp" <attacker@evil.example>';
    assert.deepEqual(headerSender(named, "ceo@acme.co.jp"), { name: named, email: "" });
    // the name already says exactly the address: shown once
    assert.deepEqual(headerSender("bob@partner.example", "bob@partner.example"), { name: "bob@partner.example", email: "" });
    const raw = '"<ceo@acme.co.jp>" <attacker@evil.example>';
    assert.deepEqual(headerSender(raw, raw), { name: raw, email: "" }, "a raw header that ends in the address");
    // no single mailbox: the header as written, so nothing hides behind a pretty name
    const list = "Boss <ceo@acme.co.jp>, <attacker@evil.example>";
    assert.deepEqual(headerSender(list, "Boss"), { name: list, email: "" });
});

test("parseSenderName: a display name that looks like an address is never shown alone", () => {
    assert.equal(parseSenderName('"ceo@acme.co.jp" <attacker@evil.example>'), '"ceo@acme.co.jp" <attacker@evil.example>');
    assert.equal(parseSenderName('"<ceo@acme.co.jp>" <attacker@evil.example>'), '"<ceo@acme.co.jp>" <attacker@evil.example>');
    assert.equal(parseSenderName("(<ceo@acme.co.jp>) attacker@evil.example"), "(<ceo@acme.co.jp>) attacker@evil.example");
    assert.equal(parseSenderName('Attacker <"<owner@acme.co.jp>"@evil.example>'), 'Attacker <"<owner@acme.co.jp>"@evil.example>');
    assert.equal(parseSenderName("Boss <ceo@acme.co.jp>, <attacker@evil.example>"), "Boss <ceo@acme.co.jp>, <attacker@evil.example>");
    // ordinary senders keep their list label
    assert.equal(parseSenderName("Jane Doe <jane@example.com>"), "Jane Doe");
    assert.equal(parseSenderName('"山田 太郎" <yamada@example.co.jp>'), "山田 太郎");
    assert.equal(parseSenderName('"jane@example.com" <jane@example.com>'), "jane@example.com");
    assert.equal(parseSenderName("jane.doe@example.com"), "Jane Doe");
    // A full-width ＠ or a small ﹫ reads as an at sign: the real address goes beside the name.
    for (const at of [FULL_AT, SMALL_AT]) {
        assert.equal(
            parseSenderName(`"ceo${at}acme.co.jp" <attacker@evil.example>`),
            `"ceo${at}acme.co.jp" <attacker@evil.example>`,
            `U+${at.codePointAt(0)!.toString(16)}`,
        );
        assert.equal(parseSenderName(`ceo${at}acme.co.jp <attacker@evil.example>`), `"ceo${at}acme.co.jp" <attacker@evil.example>`);
    }
});

test("listSender: a list row shows the real address only beside a name that looks like another one", () => {
    assert.equal(
        listSender('"ceo@acme.co.jp" <attacker@evil.example>', "ceo@acme.co.jp"),
        '"ceo@acme.co.jp" <attacker@evil.example>',
    );
    assert.equal(listSender("Jane <jane@partner.example>", "Jane"), "Jane");
    assert.equal(listSender("bob@partner.example", "bob@partner.example"), "bob@partner.example");
    const list = "Boss <ceo@acme.co.jp>, <attacker@evil.example>";
    assert.equal(listSender(list, "Boss"), list);
    // A full-width ＠ or a small ﹫ in the name reads as an address: the real one goes beside it.
    for (const at of [FULL_AT, SMALL_AT]) {
        assert.equal(
            listSender(`"ceo${at}acme.co.jp" <attacker@evil.example>`, `ceo${at}acme.co.jp`),
            `"ceo${at}acme.co.jp" <attacker@evil.example>`,
            `U+${at.codePointAt(0)!.toString(16)}`,
        );
    }
    assert.equal(listSender("Tanaka Taro <taro@partner.example>", "Tanaka Taro"), "Tanaka Taro", "an ordinary name stays alone");
});

test("replySubject: Re: once", () => {
    assert.equal(replySubject("納期の件"), "Re: 納期の件");
    assert.equal(replySubject("  RE: 納期の件 "), "RE: 納期の件");
    assert.equal(replySubject(""), "Re: (no subject)");
});
