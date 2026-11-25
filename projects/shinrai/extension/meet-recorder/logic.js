/**
 * logic.js — the SHINRAI Meet recorder's decisions, kept free of the browser so they can be tested.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Loaded as a plain script everywhere in the extension (the content script, the service worker through importScripts, the
 * offscreen recorder) and by Node's test runner. It exposes ONE object, ShinraiRecorderLogic.
 */
(function (root, factory) {
    if (typeof module === "object" && module.exports) module.exports = factory();
    else root.ShinraiRecorderLogic = factory();
})(typeof self !== "undefined" ? self : this, function () {
    "use strict";

    var MEET_CODE = /^\/([a-z]{3,4}-[a-z]{3,4}-[a-z]{3,4})(?:[/?#]|$)/i;

    /** "abc-mnop-xyz" from a Meet page path ("/abc-mnop-xyz"); "" for the lobby, the landing page or any other page. */
    function meetCodeFromPath(pathname) {
        var m = MEET_CODE.exec(String(pathname || ""));
        return m ? m[1].toLowerCase() : "";
    }

    // Meet tells the room when transcription starts ("Transcription started"). Words in the languages Meet is used in.
    var TRANSCRIPTION_NOTICE =
        /(transcri(pt|bing|ption|pci|çã|zion)|transkri|文字起こし|文字おこし|转录|轉錄|트랜스크립|расшифров|abschrift)/i;
    // On a Google Workspace account Meet's note-taking is Gemini's ("Gemini is taking notes"): Google keeps that record too.
    // Only the running notice counts — the "Take notes with Gemini" button is on screen whether or not it is on.
    var GEMINI_NOTES_NOTICE = /(gemini\s+(is\s+)?taking\s+notes|taking\s+notes\s+with\s+gemini|notes\s+by\s+gemini|gemini\s*が\s*メモ|メモを(取|作成)っています|メモを作成しています)/i;

    /** Does this on-screen notice say that Google Meet (or Gemini) is transcribing or taking notes of the meeting? */
    function mentionsTranscription(text) {
        var s = String(text || "");
        return TRANSCRIPTION_NOTICE.test(s) || GEMINI_NOTES_NOTICE.test(s);
    }

    var DEFAULT_PROMPT_DELAY_MS = 20000;
    /**
     * When the person's SHINRAI is connected to a Google Workspace account, Google can transcribe the meeting itself (and
     * SHINRAI imports that). The prompt waits longer there, so the person has time to turn on Meet's transcript or
     * Gemini's notes before SHINRAI offers to record.
     */
    var WORKSPACE_PROMPT_DELAY_MS = 60000;

    /**
     * Is the person in the call? Google's page markup changes, so no single marker is trusted:
     *   leaveIcon / leaveLabel  the red "leave call" button (its icon, or its label in several languages)
     *   hasMedia                the page shows video tiles or participant elements
     *   openForMs               how long this meeting page has been open
     * Returns { inCall, how } — how: "button" | "label" | "page" | "". A meeting page that has had media on it for 25 s counts
     * as a call even if Google's button was not recognised: asking too early is harmless (nothing records until the person acts),
     * staying silent is not.
     */
    function detectInCall(d) {
        if (!d.code) return { inCall: false, how: "" };
        if (d.leaveIcon) return { inCall: true, how: "button" };
        if (d.leaveLabel) return { inCall: true, how: "label" };
        // The lobby (before "Join now") shows the camera preview too: without this the page fallback below took it for the
        // call after 25 s, and asked to record — or, after "Record this Meet", started recording — before the person joined.
        if (d.lobby) return { inCall: false, how: "lobby" };
        if (d.hasMedia && d.openForMs >= 25000) return { inCall: true, how: "page" };
        return { inCall: false, how: "" };
    }

    // The lobby's join buttons, in the languages Meet is used in.
    var JOIN_BUTTON = /^(join now|ask to join|join anyway|今すぐ参加|参加をリクエスト|参加する|unirse ahora|solicitar unirse|participer|demander à participer|jetzt teilnehmen|teilnahme anfragen)$/i;

    /** Is this button the lobby's "Join now" / "Ask to join"? */
    function isJoinButtonText(text) {
        return JOIN_BUTTON.test(String(text || "").replace(/\s+/g, " ").trim());
    }

    /**
     * What the Meet page should do now. Pure: everything it depends on is in `s`.
     *   s.paired              the extension is paired with a SHINRAI server
     *   s.inCall              the person is in the call (not the lobby)
     *   s.googleTranscribing  Meet itself says it is transcribing
     *   s.decision            null | "approved" | "declined" for THIS meeting
     *   s.recording           this tab is being recorded right now
     *   s.joinedAtMs/nowMs    when the person joined, and now
     *   s.googleExpected      SHINRAI's Google account is a Workspace one that can import Meet transcripts
     * Returns "none" | "wait" | "prompt" | "record" | "record-badge" | "unpaired".
     *
     * Google transcribing is a reason to stay quiet ONLY when SHINRAI can bring Google's transcript in (googleExpected).
     * Otherwise — a personal Google account, or no Google account connected — Google's transcript can never reach SHINRAI,
     * and staying quiet means the meeting is not recorded anywhere SHINRAI can see. That was also what a false notice cost:
     * any text on the page mentioning "transcript" (a menu item, a tooltip) silenced the recorder for the whole meeting,
     * with nothing on screen and nothing kept to say why (2026-11-23).
     */
    function nextAction(s) {
        if (!s.inCall) return "none";
        var googleKeepsIt = !!s.googleTranscribing && !!s.googleExpected;
        if (!s.paired) {
            // Installed but not connected to SHINRAI: say so once, after the same short wait, rather than doing nothing silently.
            if (s.decision === "declined" || googleKeepsIt) return "none";
            var wait = typeof s.promptDelayMs === "number" ? s.promptDelayMs : DEFAULT_PROMPT_DELAY_MS;
            return s.nowMs - s.joinedAtMs < wait ? "none" : "unpaired";
        }
        if (s.recording) return "record-badge";
        if (s.decision === "declined") return "none";
        if (s.decision === "approved") return "record";
        // Google owns the transcript and SHINRAI imports it afterwards: nothing is recorded here.
        if (googleKeepsIt) return "none";
        var delay = typeof s.promptDelayMs === "number" ? s.promptDelayMs : s.googleExpected ? WORKSPACE_PROMPT_DELAY_MS : DEFAULT_PROMPT_DELAY_MS;
        if (s.nowMs - s.joinedAtMs < delay) return "wait";
        return "prompt";
    }

    // ── recording inside the Meet tab ─────────────────────────────────────────────────────────────────────────────

    /** The audio format to record: the first the browser can make, or "" when it can make none of them. */
    function pickMime(isTypeSupported) {
        var wanted = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"];
        for (var i = 0; i < wanted.length; i++) {
            try {
                if (isTypeSupported(wanted[i])) return wanted[i];
            } catch (e) {
                /* not supported */
            }
        }
        return "";
    }

    /**
     * Which of the audio tracks found on the Meet page to add to the recording. `tracks` are { id, label, live }; `taken` the
     * ids already in it; `inputLabels` the names of this computer's microphones. A microphone track Meet holds is left out
     * when SHINRAI records the microphone itself (it would be in the recording twice); without that it is the person's voice,
     * and it follows Meet's own mute. Returns the ids to add, in order, each once.
     */
    function tracksToAdd(tracks, taken, inputLabels, haveMic) {
        var out = [];
        var seen = {};
        for (var i = 0; i < tracks.length; i++) {
            var t = tracks[i];
            if (!t || !t.id || !t.live || seen[t.id] || (taken && taken[t.id])) continue;
            seen[t.id] = true;
            if (haveMic && t.label && inputLabels && inputLabels.indexOf(t.label) >= 0) continue;
            out.push(t.id);
        }
        return out;
    }

    /** Meet's own microphone button says muted (its markup: data-is-muted on the microphone toggle). Unknown → not muted. */
    function meetMicMuted(buttons) {
        for (var i = 0; i < buttons.length; i++) {
            var b = buttons[i];
            var label = String(b.label || "");
            if (!/microphone|mic\b|マイク|micrófono|micro\b|mikrofon/i.test(label)) continue;
            if (b.muted === "true") return true;
            if (b.muted === "false") return false;
        }
        return false;
    }

    /** Audio bytes ⇄ text, to pass a piece between the Meet page and the extension (their messages carry only JSON). */
    function bytesToBase64(bytes) {
        var u8 = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
        var s = "";
        for (var i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
        return btoa(s);
    }
    function base64ToBytes(text) {
        var bin = atob(String(text || ""));
        var out = new Uint8Array(bin.length);
        for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
        return out;
    }

    // ── sending the audio ─────────────────────────────────────────────────────────────────────────────────────────

    /**
     * Sends numbered pieces of audio, in order, one at a time, and keeps trying when the network or the server is away.
     *   send(seq, bytes) -> Promise<{ status: number }>   (status 0 = no answer at all)
     * A piece the server refuses for good (400, 413, 409) is dropped so it cannot block the ones behind it; a refusal of the
     * token (401) pauses sending and reports "needs_pairing" — the pieces are kept for when the person pairs again.
     */
    function PieceUploader(opts) {
        this.send = opts.send;
        this.sleep =
            opts.sleep ||
            function (ms) {
                return new Promise(function (r) {
                    setTimeout(r, ms);
                });
            };
        this.onState = opts.onState || function () {};
        this.maxQueue = opts.maxQueue || 2000;
        this.queue = [];
        this.nextSeq = 0;
        this.sent = 0;
        this.dropped = 0;
        this.paused = false;
        this.stopped = false;
        this.pumping = null;
        this.backoffMs = 0;
    }

    /**
     * Add a piece; returns its number. `seq` is the number the recorder gave it (the Meet page numbers its own pieces, so a
     * restarted sender never numbers them again from 0 and overwrites the start of the meeting); without it the next one.
     * When the queue is full the oldest unsent piece is the one given up.
     */
    PieceUploader.prototype.push = function (bytes, seq) {
        if (this.queue.length >= this.maxQueue) {
            this.queue.shift();
            this.dropped += 1;
        }
        if (typeof seq === "number" && seq >= 0 && Math.floor(seq) === seq) this.nextSeq = Math.max(this.nextSeq, seq + 1);
        else seq = this.nextSeq++;
        this.queue.push({ seq: seq, bytes: bytes });
        this._ensurePump();
        return seq;
    };

    PieceUploader.prototype._ensurePump = function () {
        var self = this;
        if (self.pumping || self.paused || self.stopped) return;
        self.pumping = self._pump().then(
            function () {
                self.pumping = null;
            },
            function () {
                self.pumping = null;
            },
        );
    };

    PieceUploader.prototype._pump = async function () {
        while (this.queue.length > 0 && !this.paused && !this.stopped) {
            var item = this.queue[0];
            var res;
            try {
                res = await this.send(item.seq, item.bytes);
            } catch (e) {
                res = { status: 0 };
            }
            var st = res && typeof res.status === "number" ? res.status : 0;
            if (st >= 200 && st < 300) {
                this.queue.shift();
                this.sent += 1;
                this.backoffMs = 0;
                this.onState({ type: "sent", seq: item.seq });
            } else if (st === 401 || st === 403) {
                this.paused = true;
                this.onState({ type: "needs_pairing", status: st });
            } else if (st === 400 || st === 409 || st === 413) {
                this.queue.shift();
                this.dropped += 1;
                this.onState({ type: "dropped", seq: item.seq, status: st });
            } else {
                // no answer, or a server error: wait, then try the same piece again
                this.backoffMs = Math.min(this.backoffMs ? this.backoffMs * 2 : 1000, 30000);
                this.onState({ type: "retry", seq: item.seq, in_ms: this.backoffMs, status: st });
                await this.sleep(this.backoffMs);
            }
        }
    };

    /** Give up for good (the recording is over and the server never came back): the sending loop ends, what is left stays unsent. */
    PieceUploader.prototype.stop = function () {
        this.stopped = true;
    };

    /** The token works again: carry on sending what was kept. */
    PieceUploader.prototype.resume = function () {
        this.paused = false;
        this._ensurePump();
    };

    /** Resolve when everything pushed so far was sent (or `timeoutMs` passed). Returns true when the queue is empty. */
    PieceUploader.prototype.flush = async function (timeoutMs) {
        var self = this;
        var deadline = Date.now() + (typeof timeoutMs === "number" ? timeoutMs : 60000);
        self._ensurePump();
        // Real timers here (not the injected sleep): waiting must let the sending run, whatever the sender's own pauses are.
        var tick = function (ms) {
            return new Promise(function (r) {
                setTimeout(r, ms);
            });
        };
        while (self.queue.length > 0 && !self.paused && Date.now() < deadline) {
            if (self.pumping) await Promise.race([self.pumping, tick(25)]);
            else {
                await tick(10);
                self._ensurePump();
            }
        }
        return self.queue.length === 0;
    };

    /** Tries in a row without an answer before the server counts as not answering (1 s + 2 s + 4 s of waiting: not a blip). */
    var UNREACHABLE_AFTER = 3;

    /**
     * What the sender's events (PieceUploader's onState) say about the upload, so the person can be told while the meeting
     * is still on: `problem` is "" (the audio is arriving), "refused" (the server refuses the recorder's token: nothing is
     * saved until the person pairs again), "unreachable" (no usable answer several times in a row) or "dropped" (a piece
     * the server will never take: a gap for good). A refusal or silence is said before a gap; a piece that gets through
     * calls them off, the gap stays. Pure: `prev` is the last result (or null), `e` the event.
     */
    function uploadHealth(prev, e) {
        var h = { blocked: prev ? prev.blocked : "", gap: prev ? !!prev.gap : false, fails: prev ? prev.fails : 0, status: prev ? prev.status : 0, problem: "" };
        var st = e && typeof e.status === "number" ? e.status : 0;
        if (e && e.type === "sent") {
            h.blocked = "";
            h.fails = 0;
            h.status = 0;
        } else if (e && e.type === "needs_pairing") {
            h.blocked = "refused";
            h.fails = 0;
            h.status = st;
        } else if (e && e.type === "retry") {
            h.fails += 1;
            if (h.fails >= UNREACHABLE_AFTER) {
                h.blocked = "unreachable";
                h.status = st;
            }
        } else if (e && e.type === "dropped") {
            h.gap = true;
            h.status = st;
        }
        h.problem = h.blocked || (h.gap ? "dropped" : "");
        return h;
    }

    // ── what the extension tells the person (English and Japanese) ──────────────────────────────────────────────

    var TEXT = {
        en: {
            ask: "Record this meeting with SHINRAI? The audio goes only to your company's own server.",
            askWorkspace:
                "Google can transcribe this meeting: turn on “Transcripts” or “Take notes with Gemini” in Meet and SHINRAI brings it in afterwards. Or record it with SHINRAI now.",
            approve: "Record",
            later: "Not now",
            recording: "Recording by SHINRAI",
            stop: "Stop",
            needsClick: "Click Record to start: the browser needs one click on this page before SHINRAI can record.",
            failed: "SHINRAI could not start recording",
            unpaired: "The SHINRAI Meet recorder is not connected yet. Open SHINRAI → Meetings and press “Connect the Meet recorder”.",
            notice: "Remember to tell participants that this meeting is being recorded.",
            noMic: "Your microphone is not available: recording the other participants only.",
            lost: "SHINRAI was updated or restarted: reload this Meet tab (F5) to keep recording. Audio already sent is kept.",
            problemRefused:
                "SHINRAI is refusing this recorder, so nothing is being saved. Open SHINRAI → Meetings and press “Connect the Meet recorder” again: the recording then carries on.",
            problemUnreachable: "SHINRAI cannot be reached, so nothing is being saved right now. The audio is kept here and sent as soon as it answers again.",
            problemDropped: "SHINRAI did not accept part of the audio: that part will be missing from the recording.",
            problemBlocked: "Chrome is not letting this recorder reach SHINRAI, so nothing can be saved. Click the SHINRAI icon in the toolbar and press “Allow”.",
        },
        ja: {
            ask: "この会議を SHINRAI で録音しますか？音声は会社のサーバーにのみ送られます。",
            askWorkspace:
                "この会議は Google が文字起こしできます。Meet で「文字起こし」または「Gemini でメモを取る」をオンにすると、終了後に SHINRAI に取り込まれます。今すぐ SHINRAI で録音することもできます。",
            approve: "録音する",
            later: "今はしない",
            recording: "SHINRAI が録音中",
            stop: "停止",
            needsClick: "「録音する」を押してください。録音を始めるには、このページで一度クリックが必要です。",
            failed: "SHINRAI は録音を開始できませんでした",
            unpaired: "SHINRAI Meet レコーダーはまだ接続されていません。SHINRAI の「会議」ページで「Meet レコーダーを接続」を押してください。",
            notice: "参加者に、この会議が録音されていることをお伝えください。",
            noMic: "マイクが使えないため、他の参加者の音声のみ録音しています。",
            lost: "SHINRAI が更新または再起動されました。録音を続けるには、この Meet タブを再読み込み（F5）してください。送信済みの音声は保存されています。",
            problemRefused:
                "SHINRAI がこのレコーダーを拒否しているため、何も保存されていません。SHINRAI の「会議」ページで「Meet レコーダーを接続」をもう一度押してください。録音はそのまま続きます。",
            problemUnreachable: "SHINRAI に接続できないため、今は何も保存されていません。音声はここに保持され、応答が戻りしだい送信されます。",
            problemDropped: "SHINRAI が音声の一部を受け付けませんでした。その部分は録音から欠けます。",
            problemBlocked: "Chrome がこのレコーダーの SHINRAI への接続を許可していないため、何も保存できません。ツールバーの SHINRAI アイコンを押して「許可」を押してください。",
        },
    };

    /** The shortcut the extension suggests for "record this meeting" (the person may have changed it in Chrome's settings). */
    function shortcutLabel(isMac) {
        return isMac ? "⌥⇧R" : "Alt+Shift+R";
    }

    /** The texts in the person's language, with the shortcut filled in for their system. */
    function textFor(language, isMac) {
        var base = /^ja/i.test(String(language || "")) ? TEXT.ja : TEXT.en;
        var out = {};
        Object.keys(base).forEach(function (k) {
            out[k] = String(base[k]).split("{key}").join(shortcutLabel(!!isMac));
        });
        return out;
    }

    /** A recording session id the server accepts (8-64 of letters, digits, _ and -). */
    function newSessionId(randomBytes) {
        var bytes = randomBytes || cryptoBytes(16);
        var s = "";
        for (var i = 0; i < bytes.length; i++) s += ("0" + (bytes[i] & 255).toString(16)).slice(-2);
        return "rx-" + s;
    }

    function cryptoBytes(n) {
        var a = new Uint8Array(n);
        if (typeof crypto !== "undefined" && crypto.getRandomValues) crypto.getRandomValues(a);
        else for (var i = 0; i < n; i++) a[i] = Math.floor(Math.random() * 256);
        return a;
    }

    /** The URL of one of the recorder routes on the server. `apiBase` is "http://host:3001" with or without a trailing slash. */
    function recorderUrl(apiBase, path, params) {
        var base = String(apiBase || "").replace(/\/+$/, "");
        var q = [];
        Object.keys(params || {}).forEach(function (k) {
            if (params[k] !== undefined && params[k] !== null && params[k] !== "") q.push(encodeURIComponent(k) + "=" + encodeURIComponent(String(params[k])));
        });
        return base + "/agent/recorder/" + path + (q.length ? "?" + q.join("&") : "");
    }

    /**
     * The address pattern Chrome must allow for the extension to reach a server: its origin with every path
     * ("http://127.0.0.1:3001" → "http://127.0.0.1:3001/*"); "" when `apiBase` is not an address. Chrome can withhold an
     * address the manifest asks for (the extension's "site access" set to "on click" or to specific sites): every call
     * to it then fails inside the browser, which looks exactly like a server that is away.
     */
    function hostPattern(apiBase) {
        var m = /^(https?:\/\/[^/\s?#]+)/i.exec(String(apiBase || "").trim());
        return m ? m[1] + "/*" : "";
    }

    /** Only SHINRAI pages the person chose may pair this extension (a page of any other origin is ignored). */
    function isAllowedPageOrigin(origin, allowed) {
        return Array.isArray(allowed) && allowed.indexOf(origin) >= 0;
    }

    /**
     * The build of this code — the same as manifest.json's version (a test holds them together). It lives in the code, not
     * only in the manifest, because Chrome reads the popup's files from disk each time it opens but keeps running the
     * service worker it loaded until the extension is reloaded: only the code itself can say which copy is running.
     */
    var BUILD = "0.2.3";

    /** The worker answered, but it is not this build: Chrome is still running an older copy of the extension. */
    function workerIsStale(reply, build) {
        if (!reply || typeof reply !== "object") return false; // no answer is a different problem
        return reply.build !== build;
    }

    return {
        BUILD: BUILD,
        workerIsStale: workerIsStale,
        meetCodeFromPath: meetCodeFromPath,
        mentionsTranscription: mentionsTranscription,
        nextAction: nextAction,
        detectInCall: detectInCall,
        isJoinButtonText: isJoinButtonText,
        DEFAULT_PROMPT_DELAY_MS: DEFAULT_PROMPT_DELAY_MS,
        WORKSPACE_PROMPT_DELAY_MS: WORKSPACE_PROMPT_DELAY_MS,
        pickMime: pickMime,
        tracksToAdd: tracksToAdd,
        meetMicMuted: meetMicMuted,
        bytesToBase64: bytesToBase64,
        base64ToBytes: base64ToBytes,
        PieceUploader: PieceUploader,
        uploadHealth: uploadHealth,
        hostPattern: hostPattern,
        textFor: textFor,
        shortcutLabel: shortcutLabel,
        newSessionId: newSessionId,
        recorderUrl: recorderUrl,
        isAllowedPageOrigin: isAllowedPageOrigin,
    };
});
