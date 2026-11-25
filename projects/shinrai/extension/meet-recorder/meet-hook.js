/**
 * meet-hook.js — runs inside the Meet page itself (world: MAIN), before Meet's own scripts.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The other participants' voices reach the Meet page as WebRTC audio tracks. This notes each one as it arrives (it watches
 * the page's peer connections; it never changes what Meet sends or plays). Nothing more happens until the person approves
 * a recording: content.js then asks, with a "shinrai-expose-audio" event on the document, and from then on every remote
 * audio track is also put in a hidden, muted <audio> element, where the recorder (content.js) can pick it up. It records
 * the meeting the way the person hears it — without the browser's tab-capture or screen-share dialog.
 *
 * It reads nothing else, sends nothing anywhere and stores nothing.
 */
(function () {
    "use strict";
    var PC = window.RTCPeerConnection;
    if (typeof PC !== "function" || !PC.prototype || PC.prototype.__shinraiHooked) return;

    var tracks = []; // remote audio tracks seen so far
    var shown = {}; // track id -> its hidden element, once exposed
    var exposing = false;
    var box = null;

    function holder() {
        if (box && box.isConnected) return box;
        box = document.createElement("div");
        box.id = "shinrai-remote-audio";
        box.hidden = true;
        box.setAttribute("aria-hidden", "true");
        (document.body || document.documentElement).appendChild(box);
        return box;
    }

    function show(track) {
        if (shown[track.id] || track.readyState !== "live") return;
        try {
            var el = document.createElement("audio");
            el.muted = true; // Meet already plays it: this copy is only for the recorder
            el.setAttribute("data-shinrai-remote", "");
            el.srcObject = new MediaStream([track]);
            holder().appendChild(el);
            shown[track.id] = el;
            track.addEventListener("ended", function () {
                el.remove();
                delete shown[track.id];
            });
        } catch (e) {
            /* never break the call */
        }
    }

    function note(track) {
        if (!track || track.kind !== "audio") return;
        for (var i = 0; i < tracks.length; i++) if (tracks[i] === track) return;
        tracks.push(track);
        track.addEventListener("ended", function () {
            tracks = tracks.filter(function (t) {
                return t !== track;
            });
        });
        if (exposing) show(track);
    }

    function watch(pc) {
        if (pc.__shinraiWatched) return;
        try {
            Object.defineProperty(pc, "__shinraiWatched", { value: true });
        } catch (e) {
            return;
        }
        pc.addEventListener("track", function (e) {
            note(e.track);
        });
        try {
            pc.getReceivers().forEach(function (r) {
                note(r.track);
            });
        } catch (e) {
            /* no receivers yet */
        }
    }

    // One method of the prototype is wrapped, and it calls through unchanged: the constructor Meet uses stays its own.
    var setRemote = PC.prototype.setRemoteDescription;
    Object.defineProperty(PC.prototype, "__shinraiHooked", { value: true });
    PC.prototype.setRemoteDescription = function () {
        try {
            watch(this);
        } catch (e) {
            /* never break the call */
        }
        return setRemote.apply(this, arguments);
    };

    document.addEventListener("shinrai-expose-audio", function () {
        exposing = true;
        tracks.forEach(show);
    });
    document.addEventListener("shinrai-stop-exposing", function () {
        exposing = false;
        Object.keys(shown).forEach(function (id) {
            try {
                shown[id].remove();
            } catch (e) {
                /* gone */
            }
        });
        shown = {};
    });
})();
