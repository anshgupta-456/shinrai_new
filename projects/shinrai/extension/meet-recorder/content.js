/**
 * content.js — runs on meet.google.com. Notices when the person is in a call, waits to see whether Google Meet itself is
 * transcribing (or Gemini is taking notes), and if not asks ONCE for approval; then records the meeting from this tab and
 * shows a clear "recording" bar for as long as SHINRAI records.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The recording is made here, in the Meet tab: the other participants' audio tracks (the ones Meet plays — meet-hook.js
 * makes them reachable) mixed with this person's microphone, cut into pieces of a few seconds. Each piece goes to the
 * extension, which sends it to the person's own SHINRAI server. No tab-capture or screen-share dialog is involved, so the
 * in-page "Record" button is all the person needs to press.
 */
(function () {
    "use strict";
    if (window.__shinraiMeetRecorder) return;
    window.__shinraiMeetRecorder = true;

    var L = self.ShinraiRecorderLogic;
    var T = L.textFor(navigator.language || document.documentElement.lang, /mac/i.test(navigator.platform || ""));
    var PIECE_MS = 5000;

    var code = "";
    var joinedAt = 0;
    var wasInCall = false;
    var leftAt = 0;
    var googleTranscribing = false;
    var googleExpected = false;
    var decision = null;
    var paired = false;
    var starting = false;
    var approveFailed = false; // an automatic start that failed is shown to the person once, not retried every 2 seconds
    var needsClick = false; // the browser wants one click on the page first: an automatic start waits for it
    var cap = null; // the recording running in this tab
    var trouble = ""; // why the audio is not reaching SHINRAI right now ("" = it is): shown with the recording bar
    var ui = { host: null, root: null, mode: "" };

    // ── reading the page ─────────────────────────────────────────────────────────────────────────────────────────────
    // The red "leave call" button carries Google's "call_end" icon in every language: its presence means the person is in the call.
    var openedAt = Date.now();
    var lastHow = "";
    // What the page shows, handed to the pure decision in logic.js.
    function readPage() {
        var leaveIcon = false;
        var icons = document.querySelectorAll("button i, button span");
        for (var i = 0; i < icons.length; i++) {
            var t = icons[i].textContent;
            if (t && t.trim() === "call_end") {
                leaveIcon = true;
                break;
            }
        }
        // Meet's markup changes: the same button is also labelled (Leave call / 通話から退出 / Salir de la llamada ...).
        var leaveLabel = !!document.querySelector(
            '[aria-label*="Leave call" i], [data-tooltip*="Leave call" i], [aria-label*="通話から退出"], [data-tooltip*="通話から退出"], ' +
                '[aria-label*="Salir de la llamada" i], [aria-label*="Quitter l\'appel" i], [aria-label*="Anruf verlassen" i]',
        );
        var hasMedia = !!document.querySelector("video, [data-self-name], [data-participant-id], [data-requested-participant-id]");
        // The lobby before joining shows the camera preview too: its "Join now" / "Ask to join" button says it is not the call.
        var lobby = false;
        var buttons = document.querySelectorAll("button");
        for (var b = 0; b < buttons.length && !lobby; b++) lobby = L.isJoinButtonText(buttons[b].textContent);
        return L.detectInCall({ code: code, leaveIcon: leaveIcon, leaveLabel: leaveLabel, hasMedia: hasMedia, lobby: lobby, openForMs: Date.now() - openedAt });
    }

    // Labels of Meet's own controls, not notices: a menu item or tab called "Transcripts", a tooltip "Start a transcript".
    // They are on the page whether or not anything is being transcribed, and once read as a notice they silenced the
    // recorder for the whole meeting (2026-11-23).
    var UI_LABELS =
        '[role="menu"], [role="menubar"], [role="menuitem"], [role="menuitemradio"], [role="menuitemcheckbox"], ' +
        '[role="tooltip"], [role="listbox"], [role="option"], [role="tab"], [role="tablist"]';
    /** The text of `node` that could be a notice: none inside a control's label. */
    function noticeText(node) {
        var all = (node && node.textContent) || "";
        if (all.length === 0 || all.length >= 400) return "";
        if (typeof node.closest !== "function") return all;
        if (node.closest(UI_LABELS)) return "";
        if (typeof node.querySelector !== "function" || !node.querySelector(UI_LABELS)) return all;
        var out = "";
        var walk = document.createTreeWalker(node, 4 /* NodeFilter.SHOW_TEXT */);
        for (var t = walk.nextNode(); t; t = walk.nextNode()) {
            var p = t.parentElement;
            if (!p || !p.closest(UI_LABELS)) out += t.textContent;
        }
        return out;
    }
    function scanForTranscriptionNotice(node) {
        if (ui.host && (node === ui.host || ui.host.contains(node))) return; // our own bar mentions none of it, but never read it
        var text = noticeText(node);
        if (text.length > 0 && L.mentionsTranscription(text)) googleTranscribing = true;
    }
    function scanLiveRegions() {
        var regions = document.querySelectorAll('[role="status"], [role="alert"], [aria-live]');
        for (var i = 0; i < regions.length; i++) scanForTranscriptionNotice(regions[i]);
    }
    new MutationObserver(function (records) {
        for (var i = 0; i < records.length; i++) {
            var added = records[i].addedNodes;
            for (var j = 0; j < added.length; j++) if (added[j].nodeType === 1) scanForTranscriptionNotice(added[j]);
        }
    }).observe(document.documentElement, { childList: true, subtree: true });

    function ask(message) {
        return new Promise(function (resolve) {
            try {
                chrome.runtime.sendMessage(message, function (reply) {
                    if (chrome.runtime.lastError) return resolve(null);
                    resolve(reply || null);
                });
            } catch (e) {
                resolve(null); // the extension was reloaded: this page's script is cut off from it
            }
        });
    }

    // ── the on-page prompt and bar (a shadow root: Meet's styles cannot touch it, ours cannot touch Meet) ───────────
    function ensureHost() {
        if (ui.host && document.documentElement.contains(ui.host)) return;
        ui.host = document.createElement("div");
        ui.host.style.cssText = "all:initial;position:fixed;z-index:2147483647;left:50%;bottom:92px;transform:translateX(-50%);";
        ui.root = ui.host.attachShadow({ mode: "closed" });
        document.documentElement.appendChild(ui.host);
        ui.mode = "";
    }
    var CARD =
        "font:14px/1.45 system-ui,-apple-system,'Segoe UI','Noto Sans JP',sans-serif;color:#fff;background:#1f2a5c;border-radius:14px;" +
        "box-shadow:0 8px 28px rgba(0,0,0,.35);padding:12px 14px;display:flex;gap:12px;align-items:center;max-width:min(620px,92vw);";
    var BTN = "font:600 13px system-ui,sans-serif;border:0;border-radius:9px;padding:8px 14px;cursor:pointer;flex:none;";
    var LIGHT = "background:#fff;color:#1f2a5c;";

    function show(mode, text, buttons) {
        ensureHost();
        var key = mode + "|" + text;
        if (ui.mode === key) return;
        ui.mode = key;
        var card = document.createElement("div");
        card.setAttribute("style", CARD);
        var icon = document.createElement("span");
        icon.style.fontSize = "18px";
        icon.textContent = mode === "badge" ? "●" : mode === "warn" ? "⚠" : "🎙";
        if (mode === "badge") icon.style.color = "#ff5a5a";
        if (mode === "warn") icon.style.color = "#ffb020";
        var words = document.createElement("span");
        words.textContent = text; // text only: nothing from the page or the server is read as markup
        card.appendChild(icon);
        card.appendChild(words);
        for (var i = 0; i < buttons.length; i++) {
            var b = document.createElement("button");
            b.setAttribute("data-act", buttons[i].act);
            b.setAttribute("style", BTN + buttons[i].style);
            b.textContent = buttons[i].label;
            b.addEventListener("click", onClick);
            card.appendChild(b);
        }
        ui.root.textContent = "";
        ui.root.appendChild(card);
    }
    function hide() {
        if (ui.host) ui.host.remove();
        ui.host = null;
        ui.mode = "";
    }

    function onClick(ev) {
        var act = ev.currentTarget.getAttribute("data-act");
        if (act === "approve") {
            decision = "approved";
            approveFailed = false;
            needsClick = false; // this click is the one the browser wanted
            ask({ type: "decide", code: code, decision: "approved" });
            startCapture();
        } else if (act === "later") {
            decision = "declined";
            ask({ type: "decide", code: code, decision: "declined" });
            hide();
        } else if (act === "stop") {
            decision = "declined";
            ask({ type: "decide", code: code, decision: "declined" });
            stopCapture();
            hide();
        }
    }

    function showBadge() {
        // The audio is not arriving: that is what the person must see, for as long as it lasts (the page loop redraws this
        // bar every 2 seconds — it used to put the plain "recording" back over the warning).
        if (trouble) return show("warn", T.recording + " — " + trouble, [{ act: "stop", label: T.stop, style: LIGHT }]);
        var text = T.recording + " · " + T.notice + (cap && cap.micMissing ? " " + T.noMic : "");
        show("badge", text, [{ act: "stop", label: T.stop, style: LIGHT }]);
    }
    function showPrompt(text) {
        show("ask", text || (googleExpected ? T.askWorkspace : T.ask), [
            { act: "approve", label: T.approve, style: "background:#4a6bff;color:#fff;" },
            { act: "later", label: T.later, style: "background:transparent;color:#cdd6ff;" },
        ]);
    }
    function showFailed(reason) {
        show("failed", T.failed + (reason ? ": " + String(reason).slice(0, 160) : "."), [{ act: "later", label: T.later, style: LIGHT }]);
    }

    // ── the recorder ─────────────────────────────────────────────────────────────────────────────────────────────────

    /** The audio tracks Meet holds on this page: the other participants (and, sometimes, its own microphone track). */
    function pageAudioTracks() {
        var out = [];
        var els = document.querySelectorAll("audio, video");
        for (var i = 0; i < els.length; i++) {
            var s = els[i].srcObject;
            if (!s || typeof s.getAudioTracks !== "function") continue;
            var list = s.getAudioTracks();
            for (var j = 0; j < list.length; j++) out.push(list[j]);
        }
        return out;
    }

    function attachRemote(c) {
        var tracks = pageAudioTracks();
        var byId = {};
        var desc = tracks.map(function (t) {
            byId[t.id] = t;
            return { id: t.id, label: t.label, live: t.readyState === "live" };
        });
        var taken = {};
        c.sources.forEach(function (_v, id) {
            taken[id] = true;
        });
        L.tracksToAdd(desc, taken, c.inputLabels, !!c.mic).forEach(function (id) {
            var t = byId[id];
            try {
                var node = c.ctx.createMediaStreamSource(new MediaStream([t]));
                node.connect(c.dest);
                c.sources.set(id, node);
                t.addEventListener("ended", function () {
                    var n = c.sources.get(id);
                    if (n) {
                        try {
                            n.disconnect();
                        } catch (e) {
                            /* gone */
                        }
                        c.sources.delete(id);
                    }
                });
            } catch (e) {
                /* a track that cannot be read is skipped; the next scan tries again */
            }
        });
    }

    /** Follow Meet's own microphone button: muted in Meet is silent in the recording too. */
    function applyMute(c) {
        if (!c.micGain) return;
        var buttons = [];
        var els = document.querySelectorAll("[data-is-muted]");
        for (var i = 0; i < els.length; i++) {
            buttons.push({ label: els[i].getAttribute("aria-label") || els[i].getAttribute("data-tooltip") || "", muted: els[i].getAttribute("data-is-muted") });
        }
        c.micGain.gain.value = L.meetMicMuted(buttons) ? 0 : 1;
    }

    async function sendPiece(c, seq, buf) {
        var data = L.bytesToBase64(new Uint8Array(buf));
        for (var attempt = 0; attempt < 4; attempt++) {
            var r = await ask({ type: "piece", session: c.session, seq: seq, data: data });
            if (r && r.ok) return true;
            if (r && r.reason === "finished") return false;
            await new Promise(function (res) {
                setTimeout(res, 1000 * (attempt + 1));
            });
        }
        c.lost += 1;
        if (!chrome.runtime || !chrome.runtime.id) show("failed", T.lost, [{ act: "later", label: T.later, style: LIGHT }]);
        return false;
    }

    /** An audio context that runs, or null: the browser lets a page use audio only after a click on it. */
    async function runningAudioContext() {
        var Ctx = window.AudioContext || window.webkitAudioContext;
        var ctx = new Ctx();
        try {
            await Promise.race([ctx.resume(), new Promise(function (r) { setTimeout(r, 1500); })]);
        } catch (e) {
            /* checked below */
        }
        if (ctx.state === "running") return ctx;
        await ctx.close().catch(function () {});
        return null;
    }

    async function openCapture(ctx, session, mime) {
        var c = { session: session, ctx: ctx, dest: ctx.createMediaStreamDestination(), sources: new Map(), chain: Promise.resolve(), seq: 0, lost: 0, mic: null, micGain: null, micMissing: false, inputLabels: [], stopping: false };
        // This person: the microphone (Meet already has the permission for this page).
        try {
            c.mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
            c.micGain = ctx.createGain();
            ctx.createMediaStreamSource(c.mic).connect(c.micGain);
            c.micGain.connect(c.dest);
            try {
                c.inputLabels = (await navigator.mediaDevices.enumerateDevices())
                    .filter(function (d) { return d.kind === "audioinput" && d.label; })
                    .map(function (d) { return d.label; });
            } catch (e) {
                /* no labels: nothing is left out */
            }
            applyMute(c);
            c.muteTimer = setInterval(function () { applyMute(c); }, 700);
        } catch (e) {
            c.micMissing = true;
        }
        // The others: what Meet plays. New participants' audio is picked up as it arrives.
        document.dispatchEvent(new CustomEvent("shinrai-expose-audio"));
        attachRemote(c);
        c.scanTimer = setInterval(function () { attachRemote(c); }, 2000);

        var recorder = new MediaRecorder(c.dest.stream, { mimeType: mime, audioBitsPerSecond: 64000 });
        recorder.ondataavailable = function (e) {
            if (!e.data || e.data.size === 0) return;
            var seq = c.seq++;
            // Read and sent one after another, so the pieces reach the server in the order they were cut.
            c.chain = c.chain
                .then(function () { return e.data.arrayBuffer(); })
                .then(function (buf) { return sendPiece(c, seq, buf); })
                .catch(function () {});
        };
        c.recorder = recorder;
        recorder.start(PIECE_MS);
        return c;
    }

    async function startCapture() {
        if (cap || starting) return { ok: true, already: true };
        starting = true;
        var reply = null;
        var ctx = null;
        try {
            var mime = L.pickMime(function (m) { return typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(m); });
            if (!mime) throw new Error("this browser cannot record audio");
            ctx = await runningAudioContext();
            if (!ctx) {
                // Not a failure: the person's click on Record starts it (an automatic start waits for that click).
                needsClick = true;
                showPrompt(T.needsClick);
                return { ok: false, reason: "needs_click" };
            }
            needsClick = false;
            reply = await ask({ type: "begin", code: code, mime: mime });
            if (!reply) throw new Error("the extension did not answer — reload this Meet tab");
            if (!reply.ok) {
                if (reply.reason === "not_paired") {
                    await ctx.close().catch(function () {});
                    show("unpaired", T.unpaired, [{ act: "later", label: T.later, style: LIGHT }]);
                    return reply;
                }
                if (reply.reason === "server_blocked") {
                    // Chrome is withholding SHINRAI's address from the extension: nothing recorded now could be saved.
                    // Said once (not at every look); the person's next Record, after "Allow" in the toolbar popup, tries again.
                    await ctx.close().catch(function () {});
                    approveFailed = true;
                    show("failed", T.problemBlocked, [{ act: "later", label: T.later, style: LIGHT }]);
                    return { ok: false, reason: "server_blocked", message: T.problemBlocked };
                }
                throw new Error(reply.message || reply.reason || "failed");
            }
            cap = await openCapture(ctx, reply.session, mime);
            approveFailed = false;
            trouble = ""; // a new recording: the last one's trouble is not its own
            showBadge();
            ask({ type: "rec-started", session: reply.session, mic: !cap.micMissing });
            return { ok: true, session: reply.session };
        } catch (e) {
            if (ctx && !cap) await ctx.close().catch(function () {});
            if (reply && reply.ok) ask({ type: "rec-failed", session: reply.session, message: String((e && e.message) || e) });
            // no recording existed yet: the extension still keeps the reason (the popup shows it, and so can whoever is asked)
            else ask({ type: "start-failed", message: String((e && e.message) || e) });
            approveFailed = true;
            showFailed((e && e.message) || "");
            return { ok: false, reason: "failed", message: String((e && e.message) || e) };
        } finally {
            starting = false;
        }
    }

    async function stopCapture() {
        var c = cap;
        if (!c || c.stopping) return;
        c.stopping = true;
        // Not recording any more from this moment: the page loop must not draw the recording bar again while the last
        // pieces are still being sent (it did, for as long as the sending took after Stop).
        cap = null;
        clearInterval(c.scanTimer);
        clearInterval(c.muteTimer);
        try {
            if (c.recorder && c.recorder.state !== "inactive") {
                // stop() hands over the last partial piece before the recorder ends
                await new Promise(function (resolve) {
                    c.recorder.addEventListener("stop", resolve, { once: true });
                    c.recorder.stop();
                });
            }
        } catch (e) {
            /* already stopped */
        }
        await c.chain; // the last piece is sent before the server is told the meeting ended
        // Only our own nodes are let go: Meet's tracks keep playing the call.
        c.sources.forEach(function (n) {
            try {
                n.disconnect();
            } catch (e) {
                /* gone */
            }
        });
        if (c.mic) c.mic.getTracks().forEach(function (t) { t.stop(); });
        await c.ctx.close().catch(function () {});
        document.dispatchEvent(new CustomEvent("shinrai-stop-exposing"));
        await ask({ type: "end", session: c.session });
    }

    chrome.runtime.onMessage.addListener(function (msg, _sender, sendResponse) {
        if (!msg) return false;
        if (msg.type === "start-now") {
            // The person asked from the SHINRAI page, the toolbar icon, the shortcut or the right-click menu.
            decision = "approved";
            approveFailed = false;
            // Put on the page a moment ago (a Meet tab that was open before the extension was loaded), the 2-second page loop
            // has not read the meeting yet: read it now, or a person who is in the call is told to join it first.
            if (!code) code = L.meetCodeFromPath(location.pathname);
            if (!code || !readPage().inCall) {
                sendResponse({ ok: false, reason: "not_in_call" });
                return false;
            }
            startCapture().then(sendResponse, function () { sendResponse({ ok: false }); });
            return true;
        }
        if (msg.type === "stop-now") {
            decision = "declined";
            stopCapture().then(function () { sendResponse({ ok: true }); });
            hide();
            return true;
        }
        if (msg.type !== "rec-status") return false;
        if (msg.status === "recording") {
            if (cap) showBadge();
        } else if (msg.status === "stopped" || msg.status === "finished") {
            if (!cap) hide();
        } else if (msg.status === "upload") {
            // The sender says the audio is not reaching SHINRAI (or is again).
            trouble = msg.problem === "refused" ? T.problemRefused : msg.problem === "unreachable" ? T.problemUnreachable : msg.problem === "dropped" ? T.problemDropped : msg.problem === "blocked" ? T.problemBlocked : "";
            if (cap) showBadge();
            else if (trouble) show("failed", trouble, [{ act: "later", label: T.later, style: LIGHT }]); // the tab stopped, the rest is still being sent
        } else if (msg.status === "error") {
            showFailed(msg.message || "");
        } else if (msg.status === "needs_pairing") {
            show("unpaired", T.unpaired, [{ act: "later", label: T.later, style: LIGHT }]);
        }
        return false;
    });

    // ── the loop ─────────────────────────────────────────────────────────────────────────────────────────────────────
    async function tick() {
        var nowCode = L.meetCodeFromPath(location.pathname);
        if (nowCode !== code) {
            // another meeting in the same tab: nothing carries over
            if (cap) await stopCapture();
            code = nowCode;
            joinedAt = 0;
            wasInCall = false;
            googleTranscribing = false;
            googleExpected = false;
            decision = null;
            approveFailed = false;
            needsClick = false;
            openedAt = Date.now();
            hide();
        }
        if (!code) return;
        var now = Date.now();
        var seen = readPage();
        var present = seen.inCall;
        lastHow = seen.how;
        if (present) {
            leftAt = 0;
            if (!wasInCall) {
                wasInCall = true;
                joinedAt = now;
            }
        } else if (wasInCall) {
            if (!leftAt) leftAt = now;
            // Gone from the call for 10 seconds: the meeting is over for this person (a brief screen change is not).
            if (now - leftAt > 10000) {
                wasInCall = false;
                joinedAt = 0;
                googleTranscribing = false;
                if (cap) await stopCapture();
                decision = null;
                hide();
            }
        }
        scanLiveRegions();
        // Report what this page looks like every time (the toolbar popup shows it, so a silent page can be diagnosed).
        var known = await ask({ type: "state", code: code, inCall: present, how: lastHow, googleTranscribing: googleTranscribing, recording: !!cap });
        if (!present) return;
        if (known) {
            paired = !!known.paired;
            googleExpected = !!known.googleExpected;
            if (known.decision && !decision) decision = known.decision;
        }
        var action = L.nextAction({
            paired: paired,
            inCall: present,
            googleTranscribing: googleTranscribing,
            googleExpected: googleExpected,
            decision: decision,
            recording: !!cap,
            joinedAtMs: joinedAt,
            nowMs: now,
        });
        if (action === "prompt") showPrompt();
        else if (action === "record") {
            if (!approveFailed && !needsClick && !starting) startCapture();
        } else if (action === "record-badge") showBadge();
        else if (action === "unpaired") show("unpaired", T.unpaired, [{ act: "later", label: T.later, style: LIGHT }]);
        else if (action === "none" && !cap && (ui.mode.indexOf("ask|") === 0 || ui.mode.indexOf("badge|") === 0 || ui.mode.indexOf("warn|") === 0)) hide();
    }

    setInterval(function () {
        tick().catch(function () {});
    }, 2000);
})();
