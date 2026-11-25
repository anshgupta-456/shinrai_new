/**
 * page.js — runs on the person's SHINRAI pages ONLY (the addresses in the manifest, plus any they added in Options).
 * It is the bridge between the SHINRAI web app and this extension: the page can ask whether the extension is installed,
 * pair it, say which SHINRAI meeting a Meet link belongs to, and ask to record that Meet (the person's own "Record this
 * Meet" on the SHINRAI page). Messages travel through window.postMessage; the page never gets the extension's token back,
 * only "paired or not".
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
(function () {
    "use strict";
    if (window.__shinraiRecorderBridge) return;
    window.__shinraiRecorderBridge = true;

    // The only message types the page may send, and the fields each may carry. Anything else is ignored.
    var ALLOWED = {
        ping: [],
        pair: ["token", "apiBase", "email"],
        unpair: [],
        expect: ["code", "meetingId", "title"],
        record: ["code", "meetingId", "title"],
    };

    window.addEventListener("message", function (e) {
        if (e.source !== window || e.origin !== location.origin) return;
        var d = e.data;
        if (!d || d.source !== "shinrai-page" || typeof d.type !== "string" || !Object.prototype.hasOwnProperty.call(ALLOWED, d.type)) return;
        var msg = { type: d.type };
        ALLOWED[d.type].forEach(function (k) {
            if (typeof d[k] === "string") msg[k] = d[k].slice(0, 4000);
        });
        var id = d.id;
        try {
            chrome.runtime.sendMessage(msg, function (reply) {
                var r = chrome.runtime.lastError || !reply ? { ok: false, error: "extension_unavailable" } : reply;
                // never hand a token back to the page
                delete r.token;
                window.postMessage(Object.assign({ source: "shinrai-recorder", type: d.type + "-reply", id: id }, r), location.origin);
            });
        } catch (err) {
            window.postMessage({ source: "shinrai-recorder", type: d.type + "-reply", id: id, ok: false, error: "extension_unavailable" }, location.origin);
        }
    });

    // Tell the page the extension is here (it may have loaded before or after the extension).
    window.postMessage({ source: "shinrai-recorder", type: "ready", version: chrome.runtime.getManifest().version }, location.origin);
})();
