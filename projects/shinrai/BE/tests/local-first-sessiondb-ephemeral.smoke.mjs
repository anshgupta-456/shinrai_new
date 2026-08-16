/**
 * local-first-sessiondb-ephemeral.smoke.mjs — hermetic twin of Hermes VENDOR #11h.
 * After a history-supplied turn: purge session; when EPHEMERAL + idle → unlink state.db.
 * Multi-turn recall is proven via request-body history (catalog SoR), not SessionDB.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

/** Mirrors api_server attach_session_db gate. */
function attachSessionDb(body) {
    return !Object.prototype.hasOwnProperty.call(body, "conversation_history");
}

/** Mirrors api_server._sessiondb_ephemeral_enabled. */
function ephemeralEnabled(env) {
    const v = String(env.SHINRAI_SESSIONDB_EPHEMERAL || "")
        .trim()
        .toLowerCase();
    return v === "1" || v === "true" || v === "yes" || v === "on";
}

/**
 * Mirrors _purge_after_stateless_run file wipe gate.
 * @returns {{ purgeSession: boolean, unlinkStateDb: boolean }}
 */
function purgePlan({ historyProvided, ephemeral, activeRuns }) {
    if (!historyProvided) return { purgeSession: false, unlinkStateDb: false };
    return {
        purgeSession: true,
        unlinkStateDb: ephemeral && activeRuns === 0,
    };
}

/** Catalog SoR → next-turn body survives state.db wipe. */
function nextTurnHistory(priorTurns, userMessage) {
    return [...priorTurns, { role: "user", content: userMessage }];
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

console.log("local-first-sessiondb-ephemeral.smoke");

check("history key → no SessionDB attach", () => {
    assert.equal(attachSessionDb({ conversation_history: [] }), false);
    assert.equal(attachSessionDb({ input: "hi" }), true);
});

check("ephemeral flag parsing", () => {
    assert.equal(ephemeralEnabled({ SHINRAI_SESSIONDB_EPHEMERAL: "1" }), true);
    assert.equal(ephemeralEnabled({ SHINRAI_SESSIONDB_EPHEMERAL: "true" }), true);
    assert.equal(ephemeralEnabled({}), false);
    assert.equal(ephemeralEnabled({ SHINRAI_SESSIONDB_EPHEMERAL: "0" }), false);
});

check("stateless turn → purge session; ephemeral+idle → unlink", () => {
    assert.deepEqual(
        purgePlan({ historyProvided: true, ephemeral: true, activeRuns: 0 }),
        { purgeSession: true, unlinkStateDb: true },
    );
    assert.deepEqual(
        purgePlan({ historyProvided: true, ephemeral: true, activeRuns: 1 }),
        { purgeSession: true, unlinkStateDb: false },
    );
    assert.deepEqual(
        purgePlan({ historyProvided: true, ephemeral: false, activeRuns: 0 }),
        { purgeSession: true, unlinkStateDb: false },
    );
    assert.deepEqual(
        purgePlan({ historyProvided: false, ephemeral: true, activeRuns: 0 }),
        { purgeSession: false, unlinkStateDb: false },
    );
});

check("multi-turn recall after state.db deleted (catalog history)", () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-ephem-"));
    const stateDb = path.join(tmp, "state.db");
    fs.writeFileSync(stateDb, "fake-sessiondb-bytes");
    assert.ok(fs.existsSync(stateDb));

    // Turn 1 completed; Core catalog holds the transcript.
    const catalog = [
        { role: "user", content: "codename is HOSHIZORA" },
        { role: "assistant", content: "Understood." },
    ];

    // P3 wipe between turns.
    fs.unlinkSync(stateDb);
    assert.equal(fs.existsSync(stateDb), false);

    // Turn 2 body is built from catalog — not from state.db.
    const bodyHistory = nextTurnHistory(catalog, "what is the codename?");
    assert.equal(bodyHistory.length, 3);
    assert.equal(bodyHistory[0].content, "codename is HOSHIZORA");
    assert.equal(bodyHistory[2].content, "what is the codename?");
    assert.equal(attachSessionDb({ conversation_history: bodyHistory }), false);

    fs.rmSync(tmp, { recursive: true, force: true });
});

if (failures) {
    console.error(`local-first-sessiondb-ephemeral.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("local-first-sessiondb-ephemeral.smoke: ALL GREEN");
