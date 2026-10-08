/**
 * mailbox_owner.test.mts — who "me" is, for every mail provider.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The inbox decides who owes whom by comparing senders with the mailbox's own address. It used to read that address
 * from the Google account only, so on an IMAP mailbox "me" was always "": Waiting On never fired, every message
 * counted as addressed to me, and the action extractor returned nothing at all (2026-10-07).
 */
import assert from "node:assert/strict";
import test from "node:test";

import { mailboxAddress } from "../../src/lib/google/mailbox.ts";
import { classifyThread } from "../../src/lib/google/smartInbox.ts";

const google = (email: string) => ({ email }) as never;
const imap = (address: string) => ({ address }) as never;

test("the Google account's address when Gmail is connected", () => {
    assert.equal(
        mailboxAddress({ getGoogleAccount: () => google("me@gmail.example"), getImapAccount: () => null }),
        "me@gmail.example",
    );
});

test("the IMAP account's address when only IMAP is connected", () => {
    assert.equal(
        mailboxAddress({ getGoogleAccount: () => null, getImapAccount: () => imap("me@corp.example") }),
        "me@corp.example",
    );
});

test("Gmail first when both are connected (the same precedence the senders use)", () => {
    assert.equal(
        mailboxAddress({
            getGoogleAccount: () => google("me@gmail.example"),
            getImapAccount: () => imap("me@corp.example"),
        }),
        "me@gmail.example",
    );
});

test("empty when no mailbox is connected", () => {
    assert.equal(mailboxAddress({ getGoogleAccount: () => null, getImapAccount: () => null }), "");
});

test("an IMAP mailbox's own reply is Waiting On once the owner is known", () => {
    const owner = mailboxAddress({ getGoogleAccount: () => null, getImapAccount: () => imap("me@corp.example") });
    const c = classifyThread({
        thread: {
            thread_id: "t1",
            subject: "Re: delivery",
            snippet: "",
            labels: "[]",
            unread: 0,
            last_message_at: "2026-10-06T00:00:00.000Z",
        },
        messages: [
            {
                from_addr: "buyer@customer.example",
                to_addrs: JSON.stringify(["me@corp.example"]),
                sent_at: "2026-10-05T00:00:00.000Z",
                body_text: "Could you confirm the delivery date?",
                snippet: "",
            },
            {
                from_addr: "Me <me@corp.example>",
                to_addrs: JSON.stringify(["buyer@customer.example"]),
                sent_at: "2026-10-06T00:00:00.000Z",
                body_text: "It ships on Friday.",
                snippet: "",
            },
        ],
        myAddress: owner,
        nowIso: "2026-10-07T00:00:00.000Z",
    });
    assert.ok(c.buckets.includes("waiting_on"), JSON.stringify(c));
    assert.ok(!c.buckets.includes("needs_reply"));
});
