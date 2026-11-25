/**
 * files.test.mjs — the extension package is complete and safe to load: every file the manifest names exists, every script
 * parses, the permissions stay minimal, and the page bridge only forwards what it should.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createHash } from "node:crypto";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (f) => readFileSync(join(root, f), "utf8");
const manifest = JSON.parse(read("manifest.json"));

test("a Manifest V3 extension that names only files that exist", () => {
    assert.equal(manifest.manifest_version, 3);
    const files = new Set([
        manifest.background.service_worker,
        manifest.action.default_popup,
        manifest.options_page,
        ...Object.values(manifest.icons),
        ...Object.values(manifest.action.default_icon),
        ...manifest.content_scripts.flatMap((c) => c.js),
        "offscreen.html",
    ]);
    for (const f of files) assert.ok(existsSync(join(root, f)), `${f} is missing`);
});

test("the build the code reports is the manifest's version (bump one, bump the other)", async () => {
    const { createRequire } = await import("node:module");
    const L = createRequire(import.meta.url)("../logic.js");
    assert.equal(L.BUILD, manifest.version);
});

test("every script parses, and nothing loads or runs remote code", () => {
    for (const f of readdirSync(root).filter((n) => n.endsWith(".js"))) {
        const src = read(f);
        assert.doesNotThrow(() => new Function(src), `${f} has a syntax error`);
        assert.doesNotMatch(src, /\beval\s*\(/, `${f} uses eval`);
        assert.doesNotMatch(src, /new Function\(|importScripts\(\s*["']https?:/, `${f} loads remote code`);
    }
    for (const f of readdirSync(root).filter((n) => n.endsWith(".html"))) {
        assert.doesNotMatch(read(f), /<script[^>]+src=["']https?:/i, `${f} loads a remote script`);
        assert.doesNotMatch(read(f), /<script(?![^>]*\bsrc=)[^>]*>\s*\S/i, `${f} has an inline script`);
    }
});

test("permissions stay minimal: no tab capture at all (no capture dialog), offscreen, storage, tabs, scripting — and the pinned ID matches the key", () => {
    assert.deepEqual([...manifest.permissions].sort(), ["contextMenus", "offscreen", "scripting", "storage", "tabs"].sort());
    assert.ok(!manifest.permissions.includes("tabCapture") && !manifest.permissions.includes("desktopCapture"), "the recording is made in the Meet tab, never by capturing it");
    // besides the in-page Record button, a shortcut and a right-click item are offered
    assert.ok(manifest.commands["record-meeting"].suggested_key.default);
    // Meet, and SHINRAI's own server addresses — never <all_urls> as a required permission
    for (const h of manifest.host_permissions) assert.ok(!/<all_urls>|\*:\/\/\*/.test(h), h);
    assert.ok(manifest.host_permissions.includes("https://meet.google.com/*"));
    const der = Buffer.from(manifest.key, "base64");
    const id = [...createHash("sha256").update(der).digest().subarray(0, 16)].map((b) => String.fromCharCode(97 + (b >> 4)) + String.fromCharCode(97 + (b & 15))).join("");
    assert.equal(id, read("EXTENSION_ID.txt").trim());
});

test("the SHINRAI page script runs only on SHINRAI addresses and forwards only five message types with fixed fields", () => {
    const pageScript = manifest.content_scripts.find((c) => c.js.includes("page.js"));
    for (const m of pageScript.matches) assert.ok(/shinrai|localhost|127\.0\.0\.1/.test(m), `${m} is not a SHINRAI address`);
    const src = read("page.js");
    assert.match(src, /ping: \[\]/);
    assert.match(src, /pair: \["token", "apiBase", "email"\]/);
    assert.match(src, /expect: \["code", "meetingId", "title"\]/);
    assert.match(src, /record: \["code", "meetingId", "title"\]/);
    assert.equal([...src.matchAll(/^\s+([a-z]+): \[/gm)].length, 5, "five, no more");
    assert.match(src, /e\.origin !== location\.origin/, "only the page's own messages");
    assert.match(src, /delete r\.token/, "the page never gets the token back");
});

test("the Meet-page hook runs in Meet's own page before Meet does, only on Meet, and changes nothing Meet sends or plays", () => {
    const hook = manifest.content_scripts.find((c) => c.js.includes("meet-hook.js"));
    assert.equal(hook.world, "MAIN");
    assert.equal(hook.run_at, "document_start");
    assert.deepEqual(hook.matches, ["https://meet.google.com/*"]);
    const src = read("meet-hook.js");
    assert.doesNotMatch(src, /fetch\(|XMLHttpRequest|sendBeacon|WebSocket|chrome\./, "it talks to nobody");
    assert.doesNotMatch(src, /window\.RTCPeerConnection\s*=/, "Meet keeps its own constructor");
    assert.match(src, /setRemote\.apply\(this, arguments\)/, "the one wrapped method calls through unchanged");
    assert.match(src, /el\.muted = true/, "its copies of the audio are silent");
    assert.doesNotMatch(src, /\.stop\(\)/, "it never stops a track of the call");
    assert.doesNotMatch(read("content.js"), /sources\.forEach\([^)]*\.stop\(\)/, "the recorder lets go of Meet's tracks without stopping them");
});

test("the worker handles every message the other scripts send, and refuses pairing or expecting from a page that is not allowed", () => {
    const bg = read("background.js");
    const sent = new Set();
    for (const f of ["content.js", "popup.js", "page.js", "offscreen.js"]) {
        for (const m of read(f).matchAll(/type: "([a-z-]+)"/g)) sent.add(m[1]);
    }
    const handled = new Set([...bg.matchAll(/case "([a-z-]+)":/g)].map((m) => m[1]));
    // messages answered elsewhere: to the Meet page, to the offscreen sender, or replies
    const elsewhere = new Set(["rec-status", "start-now", "stop-now", "open", "finish", "update-token", "ready"]);
    for (const m of sent) assert.ok(handled.has(m) || elsewhere.has(m) || m.endsWith("-reply") || m === "stop", `no handler for "${m}"`);
    for (const m of ["pair", "unpair", "expect", "record"]) {
        const block = bg.slice(bg.indexOf(`case "${m}":`), bg.indexOf(`case "${m}":`) + 400);
        assert.match(block, /isAllowedPageOrigin|origin_not_allowed|pair\(msg, origin\)/, `${m} must check the page's origin`);
    }
    assert.match(bg, /isAllowedPageOrigin\(senderOrigin/);
});

test("the recorder only talks to the SHINRAI server it was paired with, with the recorder-only token", () => {
    const off = read("offscreen.js");
    assert.match(off, /L\.recorderUrl\(s\.cfg\.apiBase, "chunk"/);
    assert.match(off, /L\.recorderUrl\(cfg\.apiBase, "finish"/);
    assert.doesNotMatch(off, /fetch\(\s*["']https?:/, "no hard-coded outside address");
    assert.doesNotMatch(read("content.js"), /fetch\(/, "the Meet page script never calls a server itself");
});
