/**
 * mk-home-local-first-unsigned.smoke.mjs — hermetic twin of mk-home.sh B6 branch.
 * When LOCAL_FIRST / UNSIGNED → write UNSIGNED_INTENT=1 and omit MOAT_SECRET.
 */
import assert from "node:assert/strict";

/** Mirrors projects/shinrai/agents/runtime/mk-home.sh env fragment. */
function hermesEnvLines({ localFirst, unsignedIntent, moatSecret }) {
    const lines = ["SHINRAI_PRODUCT=corporate"];
    const unsigned =
        Boolean(unsignedIntent) ||
        localFirst === "1" ||
        localFirst === "true";
    if (unsigned) {
        lines.push("SHINRAI_MOAT_UNSIGNED_INTENT=1");
        if (localFirst === "1" || localFirst === "true") {
            lines.push("SHINRAI_SESSIONDB_EPHEMERAL=1");
        }
        // deliberately omit MOAT_SECRET even if provided
    } else if (moatSecret) {
        lines.push(`MOAT_SECRET=${moatSecret}`);
    }
    return lines.join("\n");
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

console.log("mk-home-local-first-unsigned.smoke");

check("LOCAL_FIRST=1 → UNSIGNED set, MOAT_SECRET omitted", () => {
    const env = hermesEnvLines({
        localFirst: "1",
        unsignedIntent: "",
        moatSecret: "moat-secret-should-not-appear-in-hermes-home!!",
    });
    assert.match(env, /SHINRAI_MOAT_UNSIGNED_INTENT=1/);
    assert.match(env, /SHINRAI_SESSIONDB_EPHEMERAL=1/);
    assert.doesNotMatch(env, /MOAT_SECRET=/);
    assert.doesNotMatch(env, /moat-secret-should-not-appear/);
});

check("UNSIGNED flag alone omits secret", () => {
    const env = hermesEnvLines({
        localFirst: "",
        unsignedIntent: "1",
        moatSecret: "secret-value-here-32chars-minimum!!",
    });
    assert.match(env, /SHINRAI_MOAT_UNSIGNED_INTENT=1/);
    assert.doesNotMatch(env, /SHINRAI_SESSIONDB_EPHEMERAL=/);
    assert.doesNotMatch(env, /MOAT_SECRET=/);
});

check("appliance path still writes MOAT_SECRET", () => {
    const env = hermesEnvLines({
        localFirst: "",
        unsignedIntent: "",
        moatSecret: "secret-value-here-32chars-minimum!!",
    });
    assert.match(env, /^MOAT_SECRET=secret-value-here-32chars-minimum!!$/m);
    assert.doesNotMatch(env, /SHINRAI_MOAT_UNSIGNED_INTENT/);
    assert.doesNotMatch(env, /SHINRAI_SESSIONDB_EPHEMERAL/);
});

if (failures) {
    console.error(`FAIL ${failures}`);
    process.exit(1);
}
console.log("ALL GREEN");
