/**
 * route-uniqueness.smoke.mjs — no method + path is registered twice.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Express answers with the FIRST matching handler, so a second registration of the same method and path is dead
 * code that reads as live. That is how `GET /agent/meetings/:id/transcript` hid an uploaded recording's transcript
 * behind the live-caption one until 2026-10-06. This builds the app with every router flag on (each gates more
 * routes under /agent) and walks the whole router tree.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-routes-"));
process.env.SHINRAI_DB_PATH = join(dir, "routes.db");
process.env.SUPABASE_JWT_SECRET = "u".repeat(48);
process.env.SHINRAI_LOCAL_FIRST = "0";
for (const flag of [
    "SHINRAI_BRAIN_INTELLIGENCE",
    "SHINRAI_PLATFORM_INTEGRATION",
    "SHINRAI_PLATFORM_VALIDATION",
    "SHINRAI_EXTENSION_SDK",
    "SHINRAI_MEETING_INTELLIGENCE",
    "SHINRAI_FACTORY_INTELLIGENCE",
    "SHINRAI_WORKSPACE_RUNTIME",
    "SHINRAI_DEV_RUNTIME",
    "SHINRAI_DEV_INTELLIGENCE",
]) {
    process.env[flag] = "1";
}

const { buildApp } = await import("../src/app.ts");
const { getDb } = await import("../src/db/shinraiDb.ts");
const app = buildApp();

// Express 4 keeps a mounted router's path only inside its matcher, e.g. ^\/agent\/?(?=\/|$)
function mountOf(layer) {
    if (!layer.regexp || layer.regexp.fast_slash) return "";
    const m = /^\^((?:\\\/[\w.-]+)+)\\\/\?\(\?=/.exec(layer.regexp.source);
    return m ? m[1].replace(/\\\//g, "/") : `<${layer.regexp.source}>`;
}
const count = new Map();
(function walk(stack, prefix) {
    for (const layer of stack) {
        if (layer.route) {
            for (const method of Object.keys(layer.route.methods)) {
                const key = `${method.toUpperCase()} ${prefix}${layer.route.path}`;
                count.set(key, (count.get(key) ?? 0) + 1);
            }
        } else if (layer.handle?.stack) {
            walk(layer.handle.stack, prefix + mountOf(layer));
        }
    }
})(app._router.stack, "");

let failures = 0;
const check = (name, fn) => {
    try {
        fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures += 1;
        console.error(`  ✗ ${name}:`, err.message);
    }
};
console.log("route-uniqueness.smoke");
check("the walk reached the flagged routers (a vacuous pass would see a handful of routes)", () => {
    assert.ok(count.size >= 300, `only ${count.size} routes seen`);
    assert.ok(count.has("GET /agent/meetings/:meeting_id/transcript"), "the meetings router was not reached");
});
check("no method + path is registered twice", () => {
    const dups = [...count].filter(([, n]) => n > 1).map(([k, n]) => `${n}x ${k}`);
    assert.deepEqual(dups, []);
});

getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nroute-uniqueness.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log(`\nroute-uniqueness.smoke: ALL GREEN (${count.size} routes)`);
process.exit(0);
