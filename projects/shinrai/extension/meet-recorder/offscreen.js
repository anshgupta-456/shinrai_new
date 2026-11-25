/**
 * offscreen.js — sends a meeting's audio to the person's own SHINRAI server, piece by piece, and tells it when the meeting
 * ended. Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The recording itself is made in the Meet tab (content.js). Each piece reaches here through the service worker and is
 * queued for sending, with retries while the network or the server is away — this page stays open for that, which a
 * service worker does not. Nothing is stored: a piece lives in memory only until the server has it. When the meeting ends
 * the rest is sent and the server is told to finish: it joins the pieces and transcribes them with SHINRAI's own speech
 * recognition. One recording per Meet tab, any number at once.
 */
const L = self.ShinraiRecorderLogic;
const sessions = new Map(); // session -> { cfg, uploader, finishing, finishTimer }

function report(session, event, extra) {
    chrome.runtime.sendMessage(Object.assign({ type: "rec-event", session: session, event: event }, extra || {})).catch(function () {});
}

/** The session's sender, made on first use from the settings every message carries (this page may have been reopened). */
function ensure(session, cfg) {
    let s = sessions.get(session);
    if (s) {
        if (cfg && cfg.mime && !s.cfg.mime) s.cfg.mime = cfg.mime;
        return s;
    }
    if (!cfg || !cfg.apiBase || !cfg.token || !cfg.meetingId) return null;
    s = { cfg: { apiBase: cfg.apiBase, token: cfg.token, meetingId: cfg.meetingId, code: cfg.code || "", mime: (cfg.mime || "audio/webm").split(";")[0] }, finishing: false, finishTimer: null, health: null };
    s.uploader = new L.PieceUploader({
        send: async function (seq, bytes) {
            try {
                const res = await fetch(
                    L.recorderUrl(s.cfg.apiBase, "chunk", { session: session, seq: seq, meeting: s.cfg.meetingId, code: s.cfg.code, mime: s.cfg.mime }),
                    { method: "POST", headers: { Authorization: "Bearer " + s.cfg.token, "x-shinrai-product": "corporate", "content-type": s.cfg.mime }, body: bytes },
                );
                return { status: res.status };
            } catch (e) {
                return { status: 0 };
            }
        },
        onState: function (e) {
            // The worker (and through it the Meet tab and the popup) hears when the audio stops arriving and when it arrives
            // again — once per change, not at every try. Without this the Meet tab went on saying "recording" while the
            // server refused every piece.
            const was = s.health ? s.health.problem : "";
            s.health = L.uploadHealth(s.health, e);
            if (s.health.problem === was) return;
            if (s.health.problem === "refused") report(session, "needs_pairing", { status: s.health.status });
            else report(session, "upload", { problem: s.health.problem, status: s.health.status });
        },
    });
    sessions.set(session, s);
    return s;
}

async function finishOnServer(cfg, session) {
    // Tell the server the meeting is over. A few tries: it may be restarting. If it never answers, its own sweep finishes the
    // recording after a few quiet minutes, so the audio already sent is not lost.
    for (let attempt = 0; attempt < 6; attempt++) {
        try {
            const res = await fetch(L.recorderUrl(cfg.apiBase, "finish", { session: session }), {
                method: "POST",
                headers: { Authorization: "Bearer " + cfg.token, "x-shinrai-product": "corporate" },
            });
            if (res.status === 202 || res.status === 200) return true;
            if (res.status === 401 || res.status === 404 || res.status === 409) return false;
        } catch (e) {
            /* try again */
        }
        await new Promise(function (r) { setTimeout(r, Math.min(1000 * Math.pow(2, attempt), 15000)); });
    }
    return false;
}

/** Send what is left and finish on the server — at once, or after `delayMs` unless the Meet tab says it ended sooner. */
async function finish(session, delayMs, cfg) {
    const s = sessions.get(session) || ensure(session, cfg);
    if (!s) return;
    if (s.finishing) return;
    if (delayMs > 0) {
        clearTimeout(s.finishTimer);
        s.finishTimer = setTimeout(function () { finish(session, 0); }, delayMs);
        return;
    }
    s.finishing = true;
    clearTimeout(s.finishTimer);
    await s.uploader.flush(120000);
    s.uploader.stop();
    const ok = await finishOnServer(s.cfg, session);
    // How much of the meeting arrived goes with the last report: a meeting that never reached the server is said so.
    report(session, ok ? "finished" : "stopped", { sent: s.uploader.sent, unsent: s.uploader.queue.length, dropped: s.uploader.dropped });
    sessions.delete(session);
}

chrome.runtime.onMessage.addListener(function (msg, _sender, sendResponse) {
    if (!msg || msg.target !== "offscreen") return false;
    if (msg.type === "open") {
        sendResponse({ ok: !!ensure(msg.session, msg.cfg) });
    } else if (msg.type === "piece") {
        const s = ensure(msg.session, msg.cfg);
        if (!s) sendResponse({ ok: false, reason: "no_session" });
        else if (s.finishing) sendResponse({ ok: false, reason: "finished" });
        else {
            s.uploader.push(L.base64ToBytes(msg.data), msg.seq);
            sendResponse({ ok: true });
        }
    } else if (msg.type === "finish") {
        finish(msg.session, Number(msg.delayMs) || 0, msg.cfg);
        sendResponse({ ok: true });
    } else if (msg.type === "update-token") {
        // The person paired again: every waiting recording uses the new token and carries on.
        sessions.forEach(function (s) {
            s.cfg.token = msg.token;
            if (msg.apiBase) s.cfg.apiBase = msg.apiBase;
            s.uploader.resume();
        });
        sendResponse({ ok: true });
    } else {
        sendResponse({ ok: false, error: "unknown_message" });
    }
    return false;
});
