/* popup.js — what the toolbar icon shows: paired or not, this tab's recording, and start / stop for it. */
(function () {
    "use strict";
    var L = self.ShinraiRecorderLogic;
    var ja = /^ja/i.test(navigator.language || "");
    var t = function (en, jp) { return ja ? jp : en; };
    var statusEl = document.getElementById("status");
    var actionsEl = document.getElementById("actions");

    function send(msg) {
        return new Promise(function (resolve) {
            chrome.runtime.sendMessage(msg, function (r) { resolve(chrome.runtime.lastError ? null : r); });
        });
    }
    function line(cls, text) {
        var p = document.createElement("p");
        if (cls) p.className = cls;
        p.textContent = text;
        statusEl.appendChild(p);
    }
    function button(label, ghost, fn) {
        var b = document.createElement("button");
        b.textContent = label;
        if (ghost) b.className = "ghost";
        b.addEventListener("click", fn);
        actionsEl.appendChild(b);
    }
    function why(r) {
        var reason = (r && (r.reason || r.message)) || "?";
        if (reason === "not_in_call") return t("join the call first — it starts by itself once you are in.", "先に通話に参加してください。参加すると自動で開始します。");
        if (reason === "needs_click") return t("click “Record” on the Meet page (the browser wants one click there).", "Meet のページで「録音する」を押してください（ページ上で一度クリックが必要です）。");
        if (reason === "no_recorder_in_tab") return t("reload the Meet tab (F5) and try again.", "Meet タブを再読み込み（F5）してからもう一度お試しください。");
        // Anything else: what actually went wrong, when it was said ("failed" alone told the person nothing).
        return (r && r.message) || reason;
    }
    /** Why the audio of a running recording is not reaching SHINRAI, in the person's language ("" when it is). */
    function uploadTrouble(problem) {
        var T = L.textFor(navigator.language || "", /mac/i.test(navigator.platform || ""));
        return problem === "refused" ? T.problemRefused : problem === "unreachable" ? T.problemUnreachable : problem === "dropped" ? T.problemDropped : problem === "blocked" ? T.problemBlocked : "";
    }

    // ── Chrome's "site access" for the extension ────────────────────────────────────────────────────────────────────
    // The manifest asks for Meet and the SHINRAI server, but Chrome lets a person (or a policy) limit an extension to "when
    // you click it" or to chosen sites. Chrome then withholds the rest: the recorder is not on Meet pages by itself, and
    // every call to the server fails inside the browser — which looked exactly like a server that is away.
    var SITE_ACCESS_HOW = t(
        "chrome://extensions → SHINRAI Meet recorder → Details → Site access → “On all sites”.",
        "chrome://extensions → SHINRAI Meet recorder → 詳細 → サイトへのアクセス →「すべてのサイト」。",
    );
    /** Every address the recorder needs: the paired server, Meet, and what the manifest lists (the SHINRAI page it pairs from). */
    function wantedOrigins(apiBase) {
        var m = chrome.runtime.getManifest ? chrome.runtime.getManifest() : {};
        var list = [L.hostPattern(apiBase), "https://meet.google.com/*"].concat(m.host_permissions || []);
        (m.content_scripts || []).forEach(function (c) { list = list.concat(c.matches || []); });
        return list.filter(function (o, i) { return o && list.indexOf(o) === i; });
    }
    /** Ask Chrome for addresses it withholds. Called straight from the click: Chrome only asks when the person just acted. */
    function allow(origins) {
        chrome.permissions.request({ origins: origins }, function (granted) {
            if (chrome.runtime.lastError || !granted) {
                line("bad", t("Not allowed. You can also set it by hand: ", "許可されませんでした。手動でも設定できます: ") + SITE_ACCESS_HOW);
                return;
            }
            render(); // allowed: look again
        });
    }

    async function render() {
        statusEl.textContent = "";
        actionsEl.textContent = "";
        var tabs = await chrome.tabs.query({ active: true, currentWindow: true });
        var tab = tabs[0];
        var code = tab && tab.url ? L.meetCodeFromPath(new URL(tab.url).pathname) : "";
        var reply = await send({ type: "popup-state", tabId: tab ? tab.id : undefined });
        var s = reply || {};

        // This popup comes from the files on disk; the worker answering it may be an older copy Chrome kept running after
        // the files were updated. That copy cannot record the way this version does, so offer the reload, not a start.
        if (L.workerIsStale(reply, L.BUILD)) {
            var busy = s.recording && s.recording.state !== "finishing";
            line("bad", t("Chrome is still running an older copy of this recorder (its files were updated).", "Chrome がこのレコーダーの古い版を実行したままです（ファイルは更新済みです）。"));
            line("muted", t("Reload it, then reload the Meet tab (F5) and join again.", "再読み込みしてから、Meet タブも再読み込み（F5）して参加し直してください。") + (busy ? t(" Reloading stops the recording in progress.", "再読み込みすると、録音中の録音は停止します。") : ""));
            button(t("Reload the recorder", "レコーダーを再読み込み"), false, function () { chrome.runtime.reload(); });
            return;
        }

        if (!s.paired) {
            line("warn", t("Not connected to SHINRAI yet.", "SHINRAI にまだ接続されていません。"));
            line("muted", t("Open SHINRAI → Meetings and press “Connect the Meet recorder”.", "SHINRAI の「会議」ページで「Meet レコーダーを接続」を押してください。"));
            button(t("Open settings", "設定を開く"), true, function () { chrome.runtime.openOptionsPage(); });
            return;
        }
        // Chrome itself is in the way: no call to the server can leave the browser. Nothing can be saved, so no Start —
        // the one useful thing here is to ask Chrome for the address (or show where to set it by hand).
        if (s.server === "blocked") {
            line("bad", t("Chrome is not letting this recorder reach SHINRAI at ", "Chrome がこのレコーダーの SHINRAI への接続を許可していません: ") + (s.apiBase || "") + t(": the extension's site access is limited, so nothing can be saved.", "（拡張機能のサイトへのアクセスが制限されているため、何も保存できません）。"));
            line("muted", t("Press Allow, or set it by hand: ", "「許可」を押すか、手動で設定してください: ") + SITE_ACCESS_HOW);
            button(t("Allow", "許可"), false, function () { allow(wantedOrigins(s.apiBase)); });
            button(t("Open the extension's settings", "拡張機能の設定を開く"), true, function () { chrome.tabs.create({ url: "chrome://extensions/?id=" + chrome.runtime.id }); });
            return;
        }
        // "Connected" is the server's word (the worker asked it just now), not just a pairing kept in this browser.
        if (s.server === "refused") {
            line("bad", t("SHINRAI no longer accepts this recorder (it was connected as ", "SHINRAI はこのレコーダーを受け付けなくなりました（接続時: ") + (s.email || "") + t("). Nothing can be saved until you open SHINRAI → Meetings and press “Connect the Meet recorder” again.", "）。SHINRAI の「会議」ページで「Meet レコーダーを接続」をもう一度押すまで、何も保存できません。"));
        } else if (s.server === "unreachable") {
            line("bad", t("SHINRAI is not answering at ", "SHINRAI が応答していません: ") + (s.apiBase || "") + t(". A recording is kept in this browser and sent when it answers again.", "。録音はこのブラウザに保持され、応答が戻りしだい送信されます。"));
        } else {
            line("ok", t("Connected as ", "接続中: ") + (s.email || ""));
        }
        // The server is reachable, but Chrome keeps the recorder off Meet pages until this icon is clicked.
        if (s.meetAllowed === false) {
            line("warn", t("Chrome lets this recorder see Google Meet only after you click this icon, so it cannot offer to record by itself and may miss the other participants.", "Chrome の設定により、このアイコンを押すまでレコーダーは Google Meet を見られません。そのため自動で録音を提案できず、他の参加者の音声を拾えないことがあります。"));
            button(t("Allow on Google Meet", "Google Meet で許可"), true, function () { allow(["https://meet.google.com/*"]); });
        }
        var le =(await chrome.storage.local.get("lastError")).lastError;
        if (le && Date.now() - Date.parse(le.at) < 3600000) line("warn", t("Last problem: ", "直近の問題: ") + le.message);

        if (!code) {
            line("muted", t("Open a Google Meet meeting to record it.", "Google Meet の会議を開くと録音できます。"));
            return;
        }
        if (s.recording && s.recording.state !== "finishing") {
            line("bad", "● " + t("Recording this meeting", "この会議を録音中"));
            line("muted", s.recording.title || code);
            if (uploadTrouble(s.recording.problem)) line("bad", uploadTrouble(s.recording.problem));
            if (s.recording.mic === false) line("warn", t("Your microphone is not available: only the other participants are recorded.", "マイクが使えないため、他の参加者の音声のみ録音しています。"));
            button(t("Stop recording", "録音を停止"), false, async function () { await send({ type: "stop", tabId: tab.id, code: code }); window.close(); });
            return;
        }
        line("muted", t("Meeting ", "会議 ") + code);
        var sn = s.seen;
        if (!sn || Date.now() - sn.at > 15000) {
            line("bad", t("The recorder is not running on this Meet tab. Reload the Meet tab (F5).", "このMeetタブでレコーダーが動いていません。Meetタブを再読み込み（F5）してください。"));
        } else if (!sn.inCall) {
            line("warn", t("Not detected as in a call yet (join the call; this can take up to 25 s).", "まだ通話中と認識されていません（通話に参加してください。最大25秒かかります）。"));
        } else {
            line("ok", t("In a call — detected by ", "通話中 — 検出方法: ") + (sn.how === "button" ? t("the leave-call button", "退出ボタン") : sn.how === "label" ? t("the leave-call label", "退出ラベル") : t("the page contents", "ページの内容")));
            if (sn.googleTranscribing && !sn.googleExpected) line("muted", t("Google Meet shows a transcript notice, but Google's transcript cannot reach SHINRAI from this account, so SHINRAI asks to record as usual.", "Google Meet に文字起こしの表示がありますが、このアカウントでは Google の文字起こしを SHINRAI に取り込めないため、通常どおり録音を確認します。"));
            else if (sn.googleTranscribing) line("warn", t("Google Meet says it is transcribing (or Gemini is taking notes), so SHINRAI does not ask: Google's transcript is brought in afterwards. You can still record below.", "Google Meet が文字起こし中（または Gemini がメモを作成中）のため確認バーは表示されません。終了後に Google の文字起こしが取り込まれます。下のボタンで録音することもできます。"));
        }
        line("muted", t("Also: ", "ほかに: ") + L.shortcutLabel(/mac/i.test(navigator.platform || "")) + t(" or right-click the Meet page.", " または Meet ページを右クリック"));
        button(t("Start recording this meeting", "この会議の録音を開始"), false, async function () {
            var r = await send({ type: "approve", tabId: tab.id, code: code });
            if (r && r.ok) window.close();
            else line("bad", t("Could not start: ", "開始できません: ") + why(r));
        });
    }
    render();
})();
