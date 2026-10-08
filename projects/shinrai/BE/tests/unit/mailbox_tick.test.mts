/**
 * mailbox_tick.test.mts — what one poller tick does for one mailbox, and in what order.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Triage (the AI summary, urgency and suggested reply) reads the STORE. It used to run only after a successful sync,
 * so while a mailbox's server was unreachable — the VPN, DNS, the server itself — mail synced before the outage was
 * never triaged (2026-10-07, live: five threads, zero triage rows, every tick "imap sync failed").
 */
import assert from "node:assert/strict";
import test from "node:test";

import { runMailboxTick } from "../../src/lib/google/sync.ts";

function recorder(over: {
    sync?: () => Promise<string>;
    triage?: () => Promise<{ triaged: number; suggested: number }>;
    catchUp?: () => Promise<unknown>;
} = {}) {
    const calls: string[] = [];
    const logs: string[] = [];
    return {
        calls,
        logs,
        steps: {
            sync: async () => {
                calls.push("sync");
                return over.sync ? over.sync() : "imap delta 2 messages";
            },
            triage: async () => {
                calls.push("triage");
                return over.triage ? over.triage() : { triaged: 1, suggested: 0 };
            },
            catchUp: async () => {
                calls.push("catchUp");
                return over.catchUp ? over.catchUp() : undefined;
            },
            log: (m: string) => logs.push(m),
        },
    };
}

test("a successful sync is followed by triage and the Brain catch-up", async () => {
    const r = recorder();
    await runMailboxTick("t/corporate", r.steps, { triage: true, failurePrefix: "imap sync failed" });
    assert.deepEqual(r.calls, ["sync", "triage", "catchUp"]);
    assert.match(r.logs.join("\n"), /t\/corporate: imap delta 2 messages · triaged 1/);
});

test("a FAILED sync still triages what the store already holds", async () => {
    const r = recorder({
        sync: async () => {
            throw new Error("getaddrinfo ENOTFOUND imap.example.invalid");
        },
    });
    await runMailboxTick("t/corporate", r.steps, { triage: true, failurePrefix: "imap sync failed" });
    assert.deepEqual(r.calls, ["sync", "triage", "catchUp"]);
    const log = r.logs.join("\n");
    assert.match(log, /imap sync failed \(isolated\): getaddrinfo ENOTFOUND/);
    assert.match(log, /triaged 1/);
});

test("a model outage during triage never stops the Brain catch-up, and the tick never throws", async () => {
    const r = recorder({
        triage: async () => {
            throw new Error("llm fastlane 503");
        },
    });
    await runMailboxTick("t/corporate", r.steps, { triage: true, failurePrefix: "imap sync failed" });
    assert.deepEqual(r.calls, ["sync", "triage", "catchUp"]);
    assert.match(r.logs.join("\n"), /triage skipped.*llm fastlane 503/);
});

test("background reply drafting runs last, after the Brain has the newest mail", async () => {
    const r = recorder();
    const calls = r.calls;
    await runMailboxTick(
        "t/corporate",
        {
            ...r.steps,
            draft: async () => {
                calls.push("draft");
                return { drafted: 1 };
            },
        },
        { triage: true, failurePrefix: "imap sync failed" },
    );
    assert.deepEqual(calls, ["sync", "triage", "catchUp", "draft"]);
    assert.match(r.logs.join("\n"), /triaged 1 · drafted 1/);
});

test("a drafting failure is isolated and still logged", async () => {
    const r = recorder();
    await runMailboxTick(
        "t/corporate",
        {
            ...r.steps,
            draft: async () => {
                throw new Error("genius 503");
            },
        },
        { triage: true, failurePrefix: "imap sync failed" },
    );
    assert.match(r.logs.join("\n"), /reply drafting skipped \(isolated\): genius 503/);
});

test("triage switched off is not called", async () => {
    const r = recorder();
    await runMailboxTick("t/corporate", r.steps, { triage: false, failurePrefix: "imap sync failed" });
    assert.deepEqual(r.calls, ["sync", "catchUp"]);
});

test("a mailbox that is not connected any more stops the tick quietly", async () => {
    class NotConnected extends Error {}
    const r = recorder({
        sync: async () => {
            throw new NotConnected("google_not_connected");
        },
    });
    await runMailboxTick("t/corporate", r.steps, {
        triage: true,
        failurePrefix: "sync failed",
        isNotConnected: (err) => err instanceof NotConnected,
    });
    assert.deepEqual(r.calls, ["sync"]);
    assert.deepEqual(r.logs, []);
});
