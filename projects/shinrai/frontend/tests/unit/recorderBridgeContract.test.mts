/**
 * recorderBridgeContract.test.mts — the page bridge of the extension (extension/meet-recorder/page.js) and the web app's
 * bridge (src/lib/recorderExtension.ts) agree on the message format. The REAL page.js is run against the REAL bridge, in a
 * fake window, with a fake extension background behind it.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

import { createRecorderBridge, type BridgeWindow } from "../../src/lib/recorderExtension.ts";

const pageJs = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "../../../extension/meet-recorder/page.js"), "utf8");

function setup(background: (msg: Record<string, unknown>) => Record<string, unknown> | undefined) {
    const listeners = new Set<(e: MessageEvent) => void>();
    const seenByBackground: Record<string, unknown>[] = [];
    const win = {
        location: { origin: "https://shinrai.example.co.jp" },
        addEventListener: (_t: string, fn: (e: MessageEvent) => void) => void listeners.add(fn),
        removeEventListener: (_t: string, fn: (e: MessageEvent) => void) => void listeners.delete(fn),
        // like a real window: a message posted to itself reaches every listener, with source = the window itself
        postMessage(data: unknown, origin: string) {
            queueMicrotask(() => listeners.forEach((fn) => fn({ data, source: win, origin: origin === "*" ? win.location.origin : origin } as unknown as MessageEvent)));
        },
    };
    const chrome = {
        runtime: {
            lastError: undefined as unknown,
            getManifest: () => ({ version: "0.1.0" }),
            sendMessage(msg: Record<string, unknown>, cb: (r: unknown) => void) {
                seenByBackground.push(msg);
                const r = background(msg);
                queueMicrotask(() => cb(r));
            },
        },
    };
    const context = vm.createContext({ window: win, location: win.location, chrome, setTimeout, console });
    vm.runInContext(pageJs, context);
    return { win, seenByBackground, bridge: createRecorderBridge(win as unknown as BridgeWindow, { timeoutMs: 300 }) };
}

test("ping, pair and expect go through the real page.js to the background and back", async () => {
    let paired = false;
    const { bridge, seenByBackground } = setup((m) => {
        if (m.type === "ping") return { ok: true, paired, email: paired ? "me@x.co.jp" : "", version: "0.1.0" };
        if (m.type === "pair") {
            paired = true;
            return { ok: true, email: "me@x.co.jp", token: "SECRET-SHOULD-NOT-REACH-THE-PAGE" };
        }
        if (m.type === "expect") return { ok: true };
        return undefined;
    });
    assert.deepEqual(await bridge.ping(), { installed: true, paired: false, email: "", version: "0.1.0" });
    const reply = await bridge.pair({ token: "recorder-token-0123456789abcdef", apiBase: "http://127.0.0.1:3001", email: "me@x.co.jp" });
    assert.equal(reply?.ok, true);
    assert.equal((reply as Record<string, unknown>).token, undefined, "the extension's answer never carries a token back to the page");
    assert.equal((await bridge.ping())?.paired, true);
    assert.equal((await bridge.expect({ code: "abc-mnop-xyz", meetingId: "ev-1", title: "Weekly" }))?.ok, true);
    const pairMsg = seenByBackground.find((m) => m.type === "pair")!;
    assert.deepEqual(Object.keys(pairMsg).sort(), ["apiBase", "email", "token", "type"], "the background gets only the known fields");
    // (objects made inside the sandbox have another prototype: compare their contents)
    assert.deepEqual(JSON.parse(JSON.stringify(seenByBackground.find((m) => m.type === "expect"))), { type: "expect", code: "abc-mnop-xyz", meetingId: "ev-1", title: "Weekly" });
    bridge.dispose();
});

test("the page cannot make the extension do anything else: unknown types never reach the background", async () => {
    const { win, seenByBackground, bridge } = setup(() => ({ ok: true }));
    for (const type of ["startRecording", "approve", "stop", "state", "__proto__", "toString"]) {
        win.postMessage({ source: "shinrai-page", type, id: 7 }, win.location.origin);
    }
    // a message from another source, and one that is not an object
    win.postMessage({ source: "other", type: "ping", id: 8 }, win.location.origin);
    win.postMessage("ping", win.location.origin);
    await new Promise((r) => setTimeout(r, 30));
    assert.equal(seenByBackground.length, 0);
    bridge.dispose();
});

test("oversized or non-text fields are cut or dropped before they reach the background", async () => {
    const { win, seenByBackground, bridge } = setup(() => ({ ok: true }));
    win.postMessage({ source: "shinrai-page", type: "expect", id: 1, code: "abc-mnop-xyz", meetingId: "m".repeat(9000), title: { evil: true }, extra: "ignored" }, win.location.origin);
    await new Promise((r) => setTimeout(r, 30));
    const m = seenByBackground[0]!;
    assert.equal((m.meetingId as string).length, 4000);
    assert.equal(m.title, undefined, "a non-text field is dropped");
    assert.equal(m.extra, undefined, "an unknown field is dropped");
    bridge.dispose();
});

test("an extension that has been reloaded (the runtime errors) reads as not installed", async () => {
    const { bridge } = setup(() => undefined);
    assert.equal(await bridge.ping(), null);
    bridge.dispose();
});
