/**
 * background.js — the SHINRAI Meet recorder's service worker: pairing, which SHINRAI meeting a Meet is, starting and
 * finishing a recording, and the toolbar badge.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The audio is recorded in the Meet tab itself (content.js) and sent, piece by piece, through this worker to the offscreen
 * page (offscreen.js), which delivers it to the person's own SHINRAI server. No tab capture and no screen-share dialog:
 * the person's "Record" in the Meet tab (or on the SHINRAI page, the toolbar icon, the shortcut or the right-click menu)
 * is all it takes. This worker decides which meeting it is, remembers the pairing and keeps the badge honest.
 */
importScripts("logic.js");
const L = self.ShinraiRecorderLogic;

const DEFAULT_PAGE_ORIGINS = ["http://localhost:3137", "http://127.0.0.1:3137", "https://shinrai.shristyverse.com"];
const EXPECT_TTL_MS = 12 * 3600 * 1000;
const LOOKUP_TTL_MS = 10 * 60 * 1000;
/** The Meet tab left the meeting: its last piece gets this long to arrive before the server is told to finish anyway. */
const FINISH_GRACE_MS = 20000;
/** How long one call to the server may take (the meeting lookup, the pairing check) before it counts as not answering. */
const API_TIMEOUT_MS = 6000;
/** The popup's own check waits less: the person is looking at it. */
const POPUP_CHECK_MS = 3000;
const MEET_CODE = /^[a-z]{3,4}-[a-z]{3,4}-[a-z]{3,4}$/;

// ── storage helpers ─────────────────────────────────────────────────────────────────────────────────────────────────
const local = chrome.storage.local;
const sess = chrome.storage.session;

async function getPairing() {
    return (await local.get("pairing")).pairing || null;
}
async function customOrigins() {
    return (await local.get("customOrigins")).customOrigins || [];
}
async function allowedPageOrigins() {
    return DEFAULT_PAGE_ORIGINS.concat((await customOrigins()).map((c) => c.web));
}
async function getRec(tabId) {
    return (await sess.get("rec:" + tabId))["rec:" + tabId] || null;
}
async function setRec(tabId, value) {
    if (value) await sess.set({ ["rec:" + tabId]: value });
    else await sess.remove("rec:" + tabId);
}
async function getDecision(tabId, code) {
    return (await sess.get(`decision:${tabId}:${code}`))[`decision:${tabId}:${code}`] || null;
}
async function setDecision(tabId, code, d) {
    await sess.set({ [`decision:${tabId}:${code}`]: d });
}
async function getExpected() {
    return (await sess.get("expected")).expected || {};
}

/**
 * One call to the paired server. It gives up after `timeoutMs` (it throws, like a server that is away): a server that is
 * busy must not hold up the start of a recording, and Chrome ends a worker whose request has had no answer for 30 seconds.
 */
async function api(pairing, path, params, init, timeoutMs) {
    const url = L.recorderUrl(pairing.apiBase, path, params);
    const ctl = new AbortController();
    const timer = setTimeout(function () {
        ctl.abort();
    }, timeoutMs || API_TIMEOUT_MS);
    try {
        const res = await fetch(url, Object.assign({ headers: { Authorization: "Bearer " + pairing.token, "x-shinrai-product": "corporate" }, signal: ctl.signal }, init || {}));
        let body = null;
        try {
            body = await res.json();
        } catch (e) {
            /* no body */
        }
        return { status: res.status, body: body };
    } finally {
        clearTimeout(timer);
    }
}

/**
 * Does the server still accept this pairing? "ok" | "refused" (it answers, but not to this token: pair again) |
 * "unreachable" (no usable answer) | "" (not paired). The popup asks every time it opens: a pairing kept here says
 * nothing about a server that was restarted with another secret, or a token that ran out.
 */
async function serverCheck(pairing) {
    if (!pairing) return "";
    // Chrome is withholding the server's address from the extension: no call can leave the browser. Said as what it is —
    // it used to read "the server is not answering", about a server that was up.
    if (!(await originAllowed(L.hostPattern(pairing.apiBase)))) return "blocked";
    try {
        const r = await api(pairing, "status", null, null, POPUP_CHECK_MS);
        if (r.status === 200) return "ok";
        return r.status === 401 || r.status === 403 ? "refused" : "unreachable";
    } catch (e) {
        return "unreachable";
    }
}

/** Kept for the popup ("Last problem: …") and for whoever is asked why a meeting was not recorded. */
async function remember(message) {
    await local.set({ lastError: { message: String(message || "").slice(0, 300), at: new Date().toISOString() } });
}

const MEET_PATTERN = "https://meet.google.com/*";

/**
 * Does Chrome let the extension reach this address? The manifest asks for Meet and the SHINRAI server, but the person (or
 * a policy) can set the extension's "site access" to "on click" or to specific sites: Chrome then withholds the rest, and
 * every call to a withheld address fails inside the browser at once. True when Chrome cannot say: never invent a problem.
 */
async function originAllowed(pattern) {
    if (!pattern || !chrome.permissions || !chrome.permissions.contains) return true;
    try {
        return (await chrome.permissions.contains({ origins: [pattern] })) !== false;
    } catch (e) {
        return true;
    }
}

const BLOCKED_TEXT =
    "Chrome is not letting the recorder reach SHINRAI (the extension's site access is limited), so nothing could be saved. Click the SHINRAI icon in the toolbar and press “Allow”.";

const UPLOAD_PROBLEM = {
    blocked: BLOCKED_TEXT,
    refused: "SHINRAI refused this recorder's connection, so the meeting was not being saved. Open SHINRAI → Meetings and press “Connect the Meet recorder” again.",
    unreachable: "SHINRAI's server did not answer, so the meeting's audio was waiting to be sent.",
    dropped: "SHINRAI did not accept part of the meeting's audio: that part is missing from the recording.",
};

// ── badge ───────────────────────────────────────────────────────────────────────────────────────────────────────────
function badge(tabId, text, color) {
    try {
        chrome.action.setBadgeText({ tabId: tabId, text: text });
        if (text) chrome.action.setBadgeBackgroundColor({ tabId: tabId, color: color || "#d33" });
    } catch (e) {
        /* the tab may be gone */
    }
}

/** A message to the Meet page; resolves with its answer, or null when no script listens there. */
function tellTab(tabId, message) {
    try {
        return chrome.tabs.sendMessage(tabId, message).then(
            function (r) {
                return r === undefined ? null : r;
            },
            function () {
                return null;
            },
        );
    } catch (e) {
        return Promise.resolve(null);
    }
}

// ── offscreen page (it sends the audio) ─────────────────────────────────────────────────────────────────────────────
async function ensureOffscreen() {
    const contexts = await chrome.runtime.getContexts({ contextTypes: ["OFFSCREEN_DOCUMENT"] });
    if (contexts.length > 0) return;
    try {
        await chrome.offscreen.createDocument({
            url: "offscreen.html",
            reasons: ["BLOBS"],
            justification: "Send the meeting audio recorded in the Google Meet tab to the person's own SHINRAI server, with retries.",
        });
    } catch (e) {
        // two starts at once: the other one made it
        if (!/single offscreen|already/i.test(String((e && e.message) || e))) throw e;
    }
}
function toOffscreen(message) {
    return chrome.runtime.sendMessage(Object.assign({ target: "offscreen" }, message)).catch(function () {
        return null;
    });
}
function senderCfg(pairing, rec) {
    return { apiBase: pairing.apiBase, token: pairing.token, meetingId: rec.meetingId, code: rec.code, mime: rec.mime };
}

// ── pairing ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async function pair(msg, senderOrigin) {
    if (!L.isAllowedPageOrigin(senderOrigin, await allowedPageOrigins())) return { ok: false, error: "origin_not_allowed" };
    const apiBase = String(msg.apiBase || "").replace(/\/+$/, "");
    if (!/^https?:\/\/[^/]+$/.test(apiBase) || typeof msg.token !== "string" || msg.token.length < 20) return { ok: false, error: "bad_pairing" };
    // The server must accept the token before it is kept: a wrong address or a stale token is reported now, not mid-meeting.
    let check;
    try {
        check = await api({ apiBase: apiBase, token: msg.token }, "status");
    } catch (e) {
        return { ok: false, error: "server_unreachable" };
    }
    if (check.status !== 200) return { ok: false, error: check.status === 401 ? "token_refused" : "server_error" };
    const email = (check.body && check.body.email) || String(msg.email || "");
    await local.set({ pairing: { token: msg.token, apiBase: apiBase, email: email, pairedAt: new Date().toISOString() } });
    // A recording that was waiting for a working token carries on.
    toOffscreen({ type: "update-token", token: msg.token, apiBase: apiBase });
    return { ok: true, email: email };
}

// ── which meeting ───────────────────────────────────────────────────────────────────────────────────────────────────
/** What the server knows about a Meet code (its calendar event, whether Google transcribes it), cached for a while. */
async function lookup(pairing, code) {
    const key = "lookup:" + code;
    const cached = (await sess.get(key))[key];
    if (cached && Date.now() - cached.at < LOOKUP_TTL_MS) return cached;
    let row = { at: Date.now(), meetingId: "", title: "", googleExpected: false };
    try {
        const r = await api(pairing, "lookup", { code: code });
        if (r.status === 200 && r.body) {
            row = { at: Date.now(), meetingId: String(r.body.meeting_id || ""), title: String(r.body.title || ""), googleExpected: r.body.google_transcript_expected === true };
        }
    } catch (err) {
        /* the server is away: try again next time */
        return row;
    }
    await sess.set({ [key]: row });
    return row;
}

async function resolveMeeting(pairing, code) {
    const e = (await getExpected())[code];
    if (e && Date.now() - e.at < EXPECT_TTL_MS && e.meetingId) return { meetingId: e.meetingId, title: e.title };
    const r = await lookup(pairing, code);
    if (r.meetingId) return { meetingId: r.meetingId, title: r.title };
    return { meetingId: "gmeet-" + code + "-" + new Date().toISOString().slice(0, 10), title: "Google Meet " + code };
}

// ── a recording ─────────────────────────────────────────────────────────────────────────────────────────────────────
/** The Meet tab is about to record: a session, the meeting it belongs to, and the sender ready for its pieces. */
async function beginRecording(tabId, code, mime) {
    const pairing = await getPairing();
    if (!pairing) return { ok: false, reason: "not_paired" };
    if (!MEET_CODE.test(String(code || ""))) return { ok: false, reason: "bad_code" };
    const existing = await getRec(tabId);
    if (existing && existing.code === code && existing.state !== "finishing") {
        return { ok: true, already: true, session: existing.session, meetingId: existing.meetingId, title: existing.title };
    }
    // Chrome withholds the server's address: nothing recorded now could be saved. Not started — the Meet tab says what to
    // press (the toolbar popup can ask Chrome for the address; a page cannot).
    if (!(await originAllowed(L.hostPattern(pairing.apiBase)))) {
        await remember(BLOCKED_TEXT);
        return { ok: false, reason: "server_blocked" };
    }
    const meeting = await resolveMeeting(pairing, code);
    const rec = {
        session: L.newSessionId(),
        code: code,
        meetingId: meeting.meetingId,
        title: meeting.title,
        mime: String(mime || "audio/webm").split(";")[0].slice(0, 40),
        startedAt: Date.now(),
        state: "starting",
    };
    await ensureOffscreen();
    await setRec(tabId, rec);
    await toOffscreen({ type: "open", session: rec.session, cfg: senderCfg(pairing, rec) });
    badge(tabId, "…", "#e8a400");
    return { ok: true, session: rec.session, meetingId: rec.meetingId, title: rec.title };
}

/** Tell the sender the meeting ended for this tab (now, or after a grace period for its last piece). */
async function finishRecording(tabId, delayMs) {
    const rec = await getRec(tabId);
    if (!rec) return { ok: true, none: true };
    const pairing = await getPairing();
    rec.state = "finishing";
    await setRec(tabId, rec);
    await ensureOffscreen();
    await toOffscreen({ type: "finish", session: rec.session, delayMs: delayMs || 0, cfg: pairing ? senderCfg(pairing, rec) : null });
    return { ok: true };
}

/** Ask the Meet tab to start recording now; when the tab has no recorder script yet (opened before the extension), put it there. */
async function startInTab(tabId) {
    let r = await tellTab(tabId, { type: "start-now" });
    if (r === null && chrome.scripting) {
        try {
            await chrome.scripting.executeScript({ target: { tabId: tabId }, files: ["meet-hook.js"], world: "MAIN" });
            await chrome.scripting.executeScript({ target: { tabId: tabId }, files: ["logic.js", "content.js"] });
            await new Promise((res) => setTimeout(res, 300));
            r = await tellTab(tabId, { type: "start-now" });
        } catch (e) {
            return { ok: false, reason: "no_recorder_in_tab", message: String((e && e.message) || e) };
        }
    }
    return r || { ok: false, reason: "no_recorder_in_tab" };
}

function codeOfTab(tab) {
    try {
        return tab && tab.url ? L.meetCodeFromPath(new URL(tab.url).pathname) : "";
    } catch (e) {
        return "";
    }
}

// ── messages ────────────────────────────────────────────────────────────────────────────────────────────────────────
chrome.runtime.onMessage.addListener(function (msg, sender, sendResponse) {
    if (!msg || msg.target === "offscreen") return false; // not for the worker
    (async function () {
        const tabId = (sender.tab && sender.tab.id) || msg.tabId;
        const fromMeet = !!(sender.tab && /^https:\/\/meet\.google\.com$/.test(sender.origin || ""));
        switch (msg.type) {
            case "ping": {
                const p = await getPairing();
                sendResponse({ ok: true, paired: !!p, email: p ? p.email : "", version: chrome.runtime.getManifest().version });
                return;
            }
            case "pair": {
                const origin = sender.origin || (sender.url ? new URL(sender.url).origin : "");
                sendResponse(await pair(msg, origin));
                return;
            }
            case "unpair": {
                const origin = sender.origin || "";
                if (sender.tab && !L.isAllowedPageOrigin(origin, await allowedPageOrigins())) return sendResponse({ ok: false });
                await local.remove("pairing");
                sendResponse({ ok: true });
                return;
            }
            case "expect": {
                const origin = sender.origin || "";
                if (!L.isAllowedPageOrigin(origin, await allowedPageOrigins())) return sendResponse({ ok: false, error: "origin_not_allowed" });
                if (!MEET_CODE.test(String(msg.code || ""))) return sendResponse({ ok: false, error: "bad_code" });
                const expected = await getExpected();
                const prior = expected[msg.code];
                expected[msg.code] = {
                    meetingId: String(msg.meetingId || "").slice(0, 120),
                    title: String(msg.title || "").slice(0, 200),
                    at: Date.now(),
                    // a "record" for this meeting earlier stays in force
                    autoRecord: !!(prior && prior.autoRecord && Date.now() - prior.at < EXPECT_TTL_MS),
                };
                await sess.set({ expected: expected });
                sendResponse({ ok: true });
                return;
            }
            case "record": {
                // The person pressed "Record this Meet" on the SHINRAI page: record it — now, in the Meet tab already in the
                // call, or as soon as they join.
                const origin = sender.origin || "";
                if (!L.isAllowedPageOrigin(origin, await allowedPageOrigins())) return sendResponse({ ok: false, error: "origin_not_allowed" });
                if (!(await getPairing())) return sendResponse({ ok: false, error: "not_paired" });
                if (!MEET_CODE.test(String(msg.code || ""))) return sendResponse({ ok: false, error: "bad_code" });
                const expected = await getExpected();
                expected[msg.code] = { meetingId: String(msg.meetingId || "").slice(0, 120), title: String(msg.title || "").slice(0, 200), at: Date.now(), autoRecord: true };
                await sess.set({ expected: expected });
                const tabs = (await chrome.tabs.query({ url: "https://meet.google.com/*" })).filter((t) => codeOfTab(t) === msg.code);
                let started = 0;
                for (const t of tabs) {
                    await setDecision(t.id, msg.code, "approved");
                    const r = await startInTab(t.id);
                    if (r && r.ok) started += 1;
                }
                sendResponse({ ok: true, tabs: tabs.length, started: started });
                return;
            }
            case "state": {
                // The Meet page reports what it sees; the worker answers with what it knows.
                const code = String(msg.code || "");
                const p = await getPairing();
                let googleExpected = false;
                if (p && MEET_CODE.test(code) && msg.inCall) googleExpected = (await lookup(p, code)).googleExpected;
                if (tabId != null) {
                    // googleExpected kept with it: the popup says "Google's transcript is brought in" only when it can be.
                    await sess.set({ ["seen:" + tabId]: { code: code, inCall: !!msg.inCall, how: String(msg.how || ""), googleTranscribing: !!msg.googleTranscribing, googleExpected: googleExpected, recording: !!msg.recording, at: Date.now() } });
                }
                const rec = tabId != null ? await getRec(tabId) : null;
                let decision = tabId != null ? await getDecision(tabId, code) : null;
                const e = (await getExpected())[code];
                // "Record this Meet" on the SHINRAI page is the person's approval for this meeting (unless they then said Stop).
                if (!decision && e && e.autoRecord && Date.now() - e.at < EXPECT_TTL_MS) decision = "approved";
                sendResponse({ paired: !!p, recording: !!rec && rec.state !== "finishing", decision: decision, googleExpected: googleExpected });
                return;
            }
            case "decide": {
                if (tabId != null) await setDecision(tabId, msg.code, msg.decision === "declined" ? "declined" : "approved");
                sendResponse({ ok: true });
                return;
            }
            case "begin": {
                if (!fromMeet || tabId == null) return sendResponse({ ok: false, reason: "not_a_meet_tab" });
                sendResponse(await beginRecording(tabId, String(msg.code || ""), msg.mime));
                return;
            }
            case "rec-started": {
                const rec = tabId != null ? await getRec(tabId) : null;
                if (rec && rec.session === msg.session) {
                    rec.state = "recording";
                    rec.mic = msg.mic !== false;
                    await setRec(tabId, rec);
                    badge(tabId, "REC", "#d33");
                }
                sendResponse({ ok: true });
                return;
            }
            case "rec-failed": {
                const rec = tabId != null ? await getRec(tabId) : null;
                if (rec && rec.session === msg.session) {
                    await local.set({ lastError: { message: String(msg.message || "").slice(0, 300), at: new Date().toISOString() } });
                    await finishRecording(tabId, 0); // whatever got through is kept
                    badge(tabId, "!", "#d33");
                }
                sendResponse({ ok: true });
                return;
            }
            case "piece": {
                // Only the tab that is recording this session may add to it.
                const rec = tabId != null ? await getRec(tabId) : null;
                const pairing = await getPairing();
                if (!fromMeet || !rec || rec.session !== msg.session || !pairing) return sendResponse({ ok: false, reason: rec && rec.state === "finishing" ? "finished" : "no_session" });
                if (typeof msg.data !== "string" || !Number.isInteger(msg.seq) || msg.seq < 0) return sendResponse({ ok: false, reason: "bad_piece" });
                await ensureOffscreen();
                const r = await toOffscreen({ type: "piece", session: msg.session, seq: msg.seq, data: msg.data, cfg: senderCfg(pairing, rec) });
                sendResponse(r || { ok: false, reason: "sender_unavailable" });
                return;
            }
            case "end": {
                // The Meet tab stopped recording and sent its last piece.
                const rec = tabId != null ? await getRec(tabId) : null;
                if (rec && rec.session === msg.session) await finishRecording(tabId, 0);
                sendResponse({ ok: true });
                return;
            }
            case "approve": {
                // The toolbar popup's "Start recording this meeting" (or the shortcut and the right-click menu, below).
                if (tabId == null) return sendResponse({ ok: false, reason: "no_tab" });
                if (!(await getPairing())) return sendResponse({ ok: false, reason: "not_paired" });
                if (msg.code) await setDecision(tabId, msg.code, "approved");
                const started = await startInTab(tabId);
                await rememberFailedStart(started);
                sendResponse(started);
                return;
            }
            case "start-failed": {
                // The Meet page's own Record button could not start, before any recording existed.
                if (fromMeet) await remember(msg.message || "the recording could not start");
                sendResponse({ ok: true });
                return;
            }
            case "stop": {
                if (tabId != null && msg.code) await setDecision(tabId, msg.code, "declined");
                if (tabId == null) return sendResponse({ ok: false });
                const r = await tellTab(tabId, { type: "stop-now" });
                // no recorder answering in the tab: finish what the server has
                if (r === null) await finishRecording(tabId, 0);
                sendResponse({ ok: true });
                return;
            }
            case "popup-state": {
                const p = await getPairing();
                const rec = tabId != null ? await getRec(tabId) : null;
                const seenRow = tabId != null ? (await sess.get("seen:" + tabId))["seen:" + tabId] || null : null;
                // build: the popup is read fresh from disk, this worker is not — the popup compares the two.
                // server: asked now, so "connected" is the server's word and not just a pairing kept here.
                // meetAllowed: false when Chrome keeps the recorder off Meet pages until the person clicks its icon.
                sendResponse({ paired: !!p, email: p ? p.email : "", apiBase: p ? p.apiBase : "", recording: rec, seen: seenRow, build: L.BUILD, server: await serverCheck(p), meetAllowed: await originAllowed(MEET_PATTERN) });
                return;
            }
            case "rec-event": {
                // From the sender: finished / stopped / needs_pairing for a session.
                const all = await sess.get(null);
                const key = Object.keys(all).find((k) => k.indexOf("rec:") === 0 && all[k] && all[k].session === msg.session);
                if (!key) return sendResponse({ ok: true });
                const id = Number(key.slice(4));
                if (msg.event === "finished" || msg.event === "stopped") {
                    await setRec(id, null);
                    badge(id, "", "");
                    tellTab(id, { type: "rec-status", status: msg.event });
                    // A meeting that did not (all) reach the server is said so afterwards, never passed over in silence.
                    if (typeof msg.sent === "number") {
                        const unsent = Number(msg.unsent) || 0;
                        if (msg.sent === 0) await remember("No audio of this meeting reached SHINRAI, so there is no recording of it" + (unsent ? " (" + unsent + " piece(s) could not be sent)." : "."));
                        else if (unsent > 0) await remember("Part of this meeting did not reach SHINRAI: " + msg.sent + " piece(s) sent, " + unsent + " not.");
                    }
                } else if (msg.event === "needs_pairing" || msg.event === "upload") {
                    // The audio is not arriving (or arrives again): kept with the recording for the popup, shown on the
                    // Meet tab while the meeting is still on, and remembered.
                    let problem = msg.event === "needs_pairing" ? "refused" : Object.prototype.hasOwnProperty.call(UPLOAD_PROBLEM, msg.problem) ? msg.problem : "";
                    // "No answer" from an address Chrome is withholding is Chrome's doing, not the server's.
                    const paired = await getPairing();
                    if (problem === "unreachable" && paired && !(await originAllowed(L.hostPattern(paired.apiBase)))) problem = "blocked";
                    const rec = all[key];
                    rec.problem = problem;
                    await setRec(id, rec);
                    if (problem) {
                        const status = Number(msg.status) || 0;
                        await remember(UPLOAD_PROBLEM[problem] + (status ? " (the server answered " + status + ")" : ""));
                        badge(id, "!", "#e8a400");
                    } else if (rec.state === "recording") {
                        badge(id, "REC", "#d33");
                    }
                    tellTab(id, { type: "rec-status", status: "upload", problem: problem });
                }
                sendResponse({ ok: true });
                return;
            }
            default:
                sendResponse({ ok: false, error: "unknown_message" });
        }
    })().catch(function (err) {
        sendResponse({ ok: false, error: String((err && err.message) || err) });
    });
    return true; // async response
});

// ── the tab ends or leaves the meeting ──────────────────────────────────────────────────────────────────────────────
chrome.tabs.onRemoved.addListener(function (tabId) {
    // The page is gone, and with it the recorder: send what arrived and finish.
    finishRecording(tabId, 0);
});
chrome.tabs.onUpdated.addListener(async function (tabId, change) {
    if (!change.url) return;
    const rec = await getRec(tabId);
    if (!rec || rec.state === "finishing") return;
    let code = "";
    try {
        code = L.meetCodeFromPath(new URL(change.url).pathname);
    } catch (e) {
        /* not a URL */
    }
    if (code === rec.code) return;
    // The tab left the meeting: its recorder stops and sends its last piece; the server is told to finish in any case.
    finishRecording(tabId, FINISH_GRACE_MS);
});

// The person asked to record (the keyboard shortcut or the right-click item).
async function startFromInvocation(tab) {
    if (!tab || tab.id == null) return;
    const code = codeOfTab(tab);
    if (!code) return; // not a Meet meeting: nothing to record
    if (!(await getPairing())) {
        tellTab(tab.id, { type: "rec-status", status: "needs_pairing" });
        return;
    }
    await setDecision(tab.id, code, "approved");
    const r = await startInTab(tab.id);
    await rememberFailedStart(r);
    if (!r.ok && r.reason !== "needs_click") tellTab(tab.id, { type: "rec-status", status: "error", message: r.message || r.reason });
}

/** A start that failed is kept with its real reason; waiting for the person's click or for them to join is not a failure. */
async function rememberFailedStart(r) {
    if (!r || r.ok || r.reason === "needs_click" || r.reason === "not_in_call") return;
    await remember(r.message || r.reason || "the recording could not start");
}
chrome.commands.onCommand.addListener(async function (command, tab) {
    if (command !== "record-meeting") return;
    let t = tab;
    if (!t) t = (await chrome.tabs.query({ active: true, currentWindow: true }))[0];
    await startFromInvocation(t);
});
chrome.contextMenus.onClicked.addListener(function (info, tab) {
    if (info.menuItemId === "shinrai-record") startFromInvocation(tab);
});

chrome.runtime.onInstalled.addListener(function () {
    chrome.contextMenus.removeAll(function () {
        chrome.contextMenus.create({
            id: "shinrai-record",
            title: "Record this meeting with SHINRAI",
            contexts: ["page"],
            documentUrlPatterns: ["https://meet.google.com/*"],
        });
    });
});
