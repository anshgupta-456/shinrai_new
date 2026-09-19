/**
 * core-web-optin-smoke.mjs — prove the globe works through CORE, not just the runtime.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 *   node ops/core-web-optin-smoke.mjs                    # corporate
 *   node ops/core-web-optin-smoke.mjs --product education
 *
 * h200-web-optin-prove.py posts straight to a Hermes gateway, so it proves the
 * runtime gate and the SearXNG backend but SKIPS the half of the path a user
 * actually goes through: the composer's globe -> postTurn body -> Core's
 * webEnabled derivation -> the run body Core sends on. A regression there (an
 * `|| plan.web` creeping back, the FE re-seeding the toggle) would leave the
 * runtime proof passing while the product silently searches the web on turns
 * nobody asked to.
 *
 * Auth is a product-scoped ops token, the one shape middleware/auth.ts accepts
 * besides a human password session. It is exact and product-bound: it cannot
 * widen to another SKU and cannot stand in for a password principal. No
 * credential is entered anywhere and the secret is never printed.
 */
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import jwt from "../projects/shinrai/node_modules/jsonwebtoken/index.js";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const CORE = process.env.SHINRAI_CORE_URL ?? "http://127.0.0.1:3001";
const product = (() => {
    const i = process.argv.indexOf("--product");
    return i > -1 ? process.argv[i + 1] : "corporate";
})();

// The same question h200-web-optin-prove.py asks: a version number that moves,
// so a frozen model cannot answer it from parametric memory.
const QUESTION =
    "What is the newest stable Kubernetes release version available today? " +
    "Reply with just the version number and its source.";
const WEB_TOOL = /web_research|web_search|web_extract|deep_research/;

function jwtSecret() {
    // Read from the BE's own env so this can never drift from what Core verifies.
    const env = readFileSync(join(repo, "projects/shinrai/BE/.env"), "utf8");
    for (const line of env.split(/\r?\n/)) {
        const m = /^\s*(?:export\s+)?SUPABASE_JWT_SECRET\s*=\s*(.*)$/.exec(line);
        if (m) return m[1].trim().replace(/^["']|["']$/g, "");
    }
    throw new Error("SUPABASE_JWT_SECRET not found in projects/shinrai/BE/.env");
}

const token = jwt.sign(
    { sub: `ops-web-smoke-${product}`, scope: `shinrai:ops:${product}` },
    jwtSecret(),
    { algorithm: "HS256", expiresIn: "10m" },
);
const headers = {
    Authorization: `Bearer ${token}`,
    "x-shinrai-product": product,
    "Content-Type": "application/json",
};

async function turn(chatId, webEnabled) {
    // The turn route is 404-as-separation: an unknown chat id looks exactly
    // like one in another namespace, so the chat has to exist first. Each
    // state gets its own fresh chat so Hermes cannot hydrate the previous
    // answer from SessionDB and skip calling any tool.
    const made = await fetch(`${CORE}/agent/chats`, {
        method: "POST",
        headers,
        body: JSON.stringify({ chat_id: chatId, title: "web opt-in smoke" }),
    });
    if (!made.ok) {
        throw new Error(`create chat ${made.status}: ${(await made.text()).slice(0, 200)}`);
    }

    const res = await fetch(`${CORE}/agent/chats/${chatId}/turns`, {
        method: "POST",
        headers,
        body: JSON.stringify({
            message: QUESTION,
            web_enabled: webEnabled,
            locale: "en",
        }),
    });
    if (!res.ok) {
        throw new Error(`Core ${res.status}: ${(await res.text()).slice(0, 300)}`);
    }

    // Core answers as SSE. Count tool COMPLETIONS, never starts: with the globe
    // off the model may still try a web tool and the runtime refuses it, and
    // scoring the attempt would report that correct refusal as a leak.
    const attempted = [];
    const reached = [];
    let answer = "";
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop() ?? "";
        for (const line of lines) {
            if (!line.startsWith("data:")) continue;
            let ev;
            try {
                ev = JSON.parse(line.slice(5).trim());
            } catch {
                continue;
            }
            if (ev.type === "tool_call_start" && WEB_TOOL.test(String(ev.name ?? ""))) {
                attempted.push(ev.name);
            } else if (ev.type === "tool_call_done" && WEB_TOOL.test(String(ev.name ?? ""))) {
                if (ev.ok) reached.push(ev.name);
            } else if (ev.type === "text_delta" && typeof ev.delta === "string") {
                answer += ev.delta;
            } else if (ev.type === "text" && typeof ev.text === "string" && ev.text) {
                answer = ev.text;
            }
        }
    }
    return { attempted, reached, answer: answer.trim() };
}

const failures = [];
for (const web of [false, true]) {
    const label = web ? "ON " : "OFF";
    const chatId = `chat_websmoke${randomUUID().replace(/-/g, "").slice(0, 10)}`;
    const r = await turn(chatId, web);
    console.log(`[globe ${label}] web attempted=${JSON.stringify(r.attempted)} SUCCEEDED=${JSON.stringify(r.reached)}`);
    console.log(`[globe ${label}] answer: ${r.answer.slice(0, 260) || "(empty)"}\n`);
    if (web && r.reached.length === 0) {
        failures.push("globe ON did not reach the web through Core");
    }
    if (!web && r.reached.length > 0) {
        failures.push(`globe OFF reached the web via ${r.reached} — Core leaked`);
    }
}

if (failures.length) {
    for (const f of failures) console.error(`FAIL: ${f}`);
    process.exit(1);
}
console.log("PASS: through Core, web access follows the globe and nothing else");
