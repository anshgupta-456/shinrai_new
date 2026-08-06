/**
 * Proves Hermes /v1/runs treats explicit empty conversation_history as intentional
 * (must NOT SessionDB-hydrate). Mirrors the SHINRAI fix in api_server._handle_runs.
 *
 * Pure logic twin of the Python gate — kept hermetic without importing Hermes.
 */
import assert from "node:assert/strict";

function resolveHistory(body) {
    const conversation_history = [];
    const history_provided = Object.prototype.hasOwnProperty.call(body, "conversation_history");
    const raw_history = history_provided ? body.conversation_history : null;
    if (history_provided) {
        const list = raw_history == null ? [] : raw_history;
        if (!Array.isArray(list)) throw new Error("must be array");
        for (const entry of list) {
            conversation_history.push({ role: String(entry.role), content: String(entry.content) });
        }
    }
    let fromSession = false;
    if (!conversation_history.length && !history_provided && body.session_id) {
        fromSession = true;
        conversation_history.push({ role: "user", content: "stale-from-sessiondb" });
    }
    return { conversation_history, fromSession, history_provided };
}

let failures = 0;
function check(name, fn) {
    try {
        fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

console.log("local-first-history-explicit.smoke");

check("absent key → SessionDB hydrate allowed", () => {
    const r = resolveHistory({ session_id: "s1" });
    assert.equal(r.history_provided, false);
    assert.equal(r.fromSession, true);
    assert.equal(r.conversation_history[0].content, "stale-from-sessiondb");
});

check("explicit [] → SessionDB hydrate suppressed", () => {
    const r = resolveHistory({ session_id: "s1", conversation_history: [] });
    assert.equal(r.history_provided, true);
    assert.equal(r.fromSession, false);
    assert.equal(r.conversation_history.length, 0);
});

check("explicit prior turns → used as-is", () => {
    const r = resolveHistory({
        session_id: "s1",
        conversation_history: [{ role: "user", content: "hi" }],
    });
    assert.equal(r.fromSession, false);
    assert.deepEqual(r.conversation_history, [{ role: "user", content: "hi" }]);
});

if (failures) {
    console.error(`local-first-history-explicit.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("local-first-history-explicit.smoke: ALL GREEN");
