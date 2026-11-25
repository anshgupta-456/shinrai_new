/* options.js — the pairing, and the SHINRAI addresses this extension may talk to (a company's own server is added here). */
(function () {
    "use strict";
    var ja = /^ja/i.test(navigator.language || "");
    var t = function (en, jp) { return ja ? jp : en; };
    var $ = function (id) { return document.getElementById(id); };

    $("h2").textContent = t("SHINRAI addresses", "SHINRAI のアドレス");
    $("help").textContent = t(
        "The built-in addresses work for local use. For your company's own SHINRAI server, add its web address and its server (API) address; Chrome will ask you to allow them.",
        "標準のアドレスはローカル利用向けです。会社の SHINRAI サーバーを使う場合は、そのウェブアドレスとサーバー（API）アドレスを追加してください。Chrome が許可を求めます。",
    );
    $("l1").textContent = t("SHINRAI web address", "SHINRAI ウェブアドレス");
    $("l2").textContent = t("SHINRAI server (API) address", "SHINRAI サーバー（API）アドレス");
    $("add").textContent = t("Add", "追加");

    function origin(raw) {
        try {
            var u = new URL(String(raw).trim());
            return u.protocol === "http:" || u.protocol === "https:" ? u.origin : "";
        } catch (e) { return ""; }
    }

    async function render() {
        var data = await chrome.storage.local.get(["pairing", "customOrigins"]);
        var box = $("pairing");
        box.textContent = "";
        var p = document.createElement("p");
        if (data.pairing) {
            p.className = "ok";
            p.textContent = t("Connected as ", "接続中: ") + data.pairing.email + " · " + data.pairing.apiBase;
            box.appendChild(p);
            var b = document.createElement("button");
            b.className = "ghost";
            b.textContent = t("Disconnect", "接続を解除");
            b.addEventListener("click", async function () { await chrome.storage.local.remove("pairing"); render(); });
            box.appendChild(b);
        } else {
            p.textContent = t("Not connected. Open SHINRAI → Meetings and press “Connect the Meet recorder”.", "未接続です。SHINRAI の「会議」ページで「Meet レコーダーを接続」を押してください。");
            box.appendChild(p);
        }
        var list = $("list");
        list.textContent = "";
        (data.customOrigins || []).forEach(function (c, i) {
            var li = document.createElement("li");
            li.textContent = c.web + "  →  " + c.api + "  ";
            var rm = document.createElement("button");
            rm.className = "ghost";
            rm.textContent = t("Remove", "削除");
            rm.addEventListener("click", async function () {
                var all = (await chrome.storage.local.get("customOrigins")).customOrigins || [];
                var gone = all.splice(i, 1)[0];
                await chrome.storage.local.set({ customOrigins: all });
                try { await chrome.scripting.unregisterContentScripts({ ids: ["page-" + gone.web] }); } catch (e) { /* not registered */ }
                try { await chrome.permissions.remove({ origins: [gone.web + "/*", gone.api + "/*"] }); } catch (e) { /* kept */ }
                render();
            });
            li.appendChild(rm);
            list.appendChild(li);
        });
    }

    $("add").addEventListener("click", async function () {
        var web = origin($("web").value);
        var api = origin($("api").value);
        var msg = $("msg");
        msg.className = "bad";
        if (!web || !api) { msg.textContent = t("Enter both addresses, starting with http:// or https://", "両方のアドレスを http:// または https:// から入力してください。"); return; }
        var granted = await chrome.permissions.request({ origins: [web + "/*", api + "/*"] });
        if (!granted) { msg.textContent = t("Chrome did not allow these addresses.", "Chrome がこれらのアドレスを許可しませんでした。"); return; }
        var all = (await chrome.storage.local.get("customOrigins")).customOrigins || [];
        if (!all.some(function (c) { return c.web === web; })) all.push({ web: web, api: api });
        await chrome.storage.local.set({ customOrigins: all });
        try {
            await chrome.scripting.registerContentScripts([{ id: "page-" + web, matches: [web + "/*"], js: ["logic.js", "page.js"], runAt: "document_idle", persistAcrossSessions: true }]);
        } catch (e) { /* already registered */ }
        msg.className = "ok";
        msg.textContent = t("Added. Reload your SHINRAI page, then connect the recorder.", "追加しました。SHINRAI のページを再読み込みして、レコーダーを接続してください。");
        $("web").value = ""; $("api").value = "";
        render();
    });
    render();
})();
