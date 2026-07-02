/**
 * conductor.eval.mjs — labeled eval for the Conductor's E4B Worker router.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Runs a labeled set of turns through planTurn() against the LIVE fast lane and
 * scores web/ground classification accuracy. The Conductor must beat the naive
 * keyword heuristics (or at least match) to earn its place — an eval gate, not a
 * vibe. Run on the WS (fast lane reachable):
 *   SHINRAI_FASTLANE_URL=http://127.0.0.1:8004/v1 SHINRAI_FASTLANE_MODEL=shinrai-fast \
 *     node --experimental-strip-types tests/conductor.eval.mjs
 */
import { planTurn } from "../src/lib/conductor.ts";

// [message, expectWeb, expectGround]
const CASES = [
    ["What are the latest Nepal stock market prices today?", true, false],
    ["Summarize my latest unread emails.", false, true],
    ["What's the weather in Tokyo right now?", true, false],
    ["Find the rent due date in my lease contract.", false, true],
    ["Write a haiku about titanium.", false, false],
    ["Search the knowledge base for our refund policy.", false, true],
    ["Who won the F1 race this weekend?", true, false],
    ["Draft a polite reply to this email in Japanese.", false, false],
    ["最新のドル円レートは？", true, false],
    ["私の契約書の支払期限を教えて。", false, true],
    ["What is 17 * 23?", false, false],
    ["Look up the current version of Kubernetes.", true, false],
    ["Summarize the PDF I uploaded about the Q3 budget.", false, true],
    ["Tell me a joke.", false, false],
    ["What are today's headlines about AI regulation in Japan?", true, false],
    ["Explain the clause on page 3 of my contract.", false, true],
];

// naive keyword heuristic mirror (the fallback the Conductor must beat/match)
function heuristicWeb(m) {
    const s = m.toLowerCase();
    if (/\b(search|google|look up|browse|online|internet|web)\b/.test(s)) return true;
    if (/検索|調べ|ネット|オンライン|ウェブ|web/i.test(m)) return true;
    if (/\b(latest|current|today|todays|right now|live|breaking|news|stock|stocks|price|prices|weather|exchange rate|forecast|score|release|released|version|recent)\b/.test(s)) return true;
    if (/最新|現在|今日|ニュース|株価|為替|天気|相場|レート/.test(m)) return true;
    return false;
}

function run() {
    let condWeb = 0, condGround = 0, heurWeb = 0, total = CASES.length;
    const rows = [];
    return (async () => {
        for (const [msg, eWeb, eGround] of CASES) {
            const hWeb = heuristicWeb(msg);
            const plan = await planTurn(msg, { web: hWeb, ground: false });
            const cw = plan.web === eWeb ? 1 : 0;
            const cg = plan.ground === eGround ? 1 : 0;
            const hw = hWeb === eWeb ? 1 : 0;
            condWeb += cw; condGround += cg; heurWeb += hw;
            rows.push(
                `${cw && cg ? "OK " : "!! "} src=${plan.source} web=${plan.web}/${eWeb} ground=${plan.ground}/${eGround} :: ${msg.slice(0, 48)}`,
            );
        }
        for (const r of rows) console.log(r);
        console.log("─".repeat(60));
        console.log(`Conductor web acc:    ${condWeb}/${total}`);
        console.log(`Conductor ground acc: ${condGround}/${total}`);
        console.log(`Heuristic web acc:    ${heurWeb}/${total}  (Conductor must be >= this)`);
        const pass = condWeb >= heurWeb && condGround >= total * 0.75;
        console.log(pass ? "PASS ✅" : "FAIL ❌");
        process.exit(pass ? 0 : 1);
    })();
}

run();
