/**
 * local-first-sessiondb-suppress.smoke.mjs — hermetic twin of Hermes VENDOR #11f.
 * When conversation_history key is present, SessionDB must not attach (no writes).
 * When key is absent, SessionDB attach remains (appliance path).
 */
import assert from "node:assert/strict";

/** Mirrors api_server._handle_runs → _create_agent(attach_session_db=…). */
function attachSessionDb(body) {
    const history_provided = Object.prototype.hasOwnProperty.call(body, "conversation_history");
    return !history_provided;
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

console.log("local-first-sessiondb-suppress.smoke");

check("absent history key → SessionDB attach (appliance)", () => {
    assert.equal(attachSessionDb({ session_id: "s1", input: "hi" }), true);
});

check("explicit [] → SessionDB detached (local-first turn 1)", () => {
    assert.equal(attachSessionDb({ session_id: "s1", input: "hi", conversation_history: [] }), false);
});

check("explicit prior turns → SessionDB detached", () => {
    assert.equal(
        attachSessionDb({
            session_id: "s1",
            input: "again",
            conversation_history: [{ role: "user", content: "hi" }],
        }),
        false,
    );
});

check("null history value still counts as provided → detach", () => {
    assert.equal(attachSessionDb({ conversation_history: null }), false);
});

if (failures) {
    console.error(`local-first-sessiondb-suppress.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("local-first-sessiondb-suppress.smoke: ALL GREEN");
