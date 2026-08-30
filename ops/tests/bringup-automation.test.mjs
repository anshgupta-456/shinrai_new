/**
 * bringup-automation.test.mjs — the stack must come up without hand-holding.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Every assertion here is a bug that actually happened on 2026-08-30 and cost a
 * live debugging session. They share one shape: the stack *looked* healthy —
 * ports bound, health endpoints 200 — while a required piece was silently absent
 * or self-blocked, and the failure only surfaced as `agent_runtime_unavailable`
 * on a user's turn, far from the cause.
 *
 * These are source assertions on purpose. They run on any box, need no GPU, no
 * H200 and no network, and they fail the moment someone reintroduces the shape.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const read = (rel) => readFileSync(join(repo, rel), "utf8");

/** Bash logical lines: join `\`-continuations, drop comments and blanks. */
function commands(source) {
    const joined = source.split("\n").reduce((acc, line) => {
        if (acc.length && acc[acc.length - 1].endsWith("\\")) {
            acc[acc.length - 1] = acc[acc.length - 1].slice(0, -1) + " " + line.trim();
        } else {
            acc.push(line);
        }
        return acc;
    }, []);
    return joined.map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
}

test("a long-lived child never inherits the SKU mutex descriptor", () => {
    // warm() holds the mutex with `exec 9>"$LOCK"; flock -w 90 9`. A child that
    // inherits fd 9 and outlives the script holds that flock FOREVER: the warm
    // server did exactly this and deadlocked against itself, so every
    // POST /v1/runtime/warm burned the full 90s wait and returned 504.
    const src = read("ops/h200-hermes-sku-mutex.sh");
    assert.match(src, /exec 9>"\$LOCK"/, "the mutex should still use fd 9");
    for (const cmd of commands(src)) {
        const spawnsLongLived = /\bnohup\b|\bsetsid\b/.test(cmd);
        const runsBringup = /bash "\$BRINGUP"/.test(cmd);
        if (!spawnsLongLived && !runsBringup) continue;
        assert.match(
            cmd,
            /9>&-/,
            `spawn inherits the mutex fd (add 9>&-): ${cmd.slice(0, 110)}`,
        );
    }
});

test("no `:?` abort sits in front of its own fallback", () => {
    // `X="${VAR:?msg}"` immediately followed by `if [[ -z "${VAR:-}" ]]` is dead
    // code: the :? already exited. h200-hermes-gbrain-bringup.sh shipped exactly
    // that, so the spark-dev-tokens.txt fallback could never run and any
    // non-interactive caller (the :8899 warm daemon) failed to start a cold SKU.
    for (const rel of [
        "ops/h200-hermes-gbrain-bringup.sh",
        "ops/h200-server-bringup.sh",
        "ops/shinrai-h200-up.sh",
        "ops/h200-hermes-sku-mutex.sh",
    ]) {
        const lines = read(rel).split("\n");
        for (let i = 0; i < lines.length; i += 1) {
            const m = /^\s*[A-Z_]+="\$\{([A-Z_]+):\?/.exec(lines[i]);
            if (!m) continue;
            const guarded = lines.slice(i + 1, i + 4).join("\n");
            assert.ok(
                !guarded.includes(`${m[1]}:-`),
                `${rel}:${i + 1} aborts on ${m[1]} then tests it again — the fallback is unreachable`,
            );
        }
    }
});

test("the genius proxy is not gated on SKIP_SPARK", () => {
    // SKIP_SPARK means "Spark is already running, leave it alone". It does NOT
    // mean "skip the CPU-side Bearer shim on :8910". Conflating them made
    // shinrai-h200-up.sh skip the very proxy it had just announced as part of
    // the "CPU remainder", and the bringup then aborted at Hermes.
    const src = read("ops/h200-server-bringup.sh");
    const gate = src
        .split("\n")
        .find((l) => l.includes("SKIP_GENIUS_PROXY") && l.trim().startsWith("if"));
    assert.ok(gate, "the genius-proxy gate should still exist");
    assert.ok(
        !gate.includes("SKIP_SPARK"),
        `the proxy must not be gated on SKIP_SPARK: ${gate.trim()}`,
    );
});

test("shinrai-h200-up sets SKIP_SPARK and still expects the proxy", () => {
    // Pins the interaction the bug lived in: the 1-GPU path starts Spark itself,
    // exports SKIP_SPARK=1, and hands the CPU remainder to the bringup. If that
    // contract changes, the test above needs rereading.
    const src = read("ops/shinrai-h200-up.sh");
    assert.match(src, /export SKIP_SPARK=1/);
    assert.match(src, /genius proxy/i);
});

test("the laptop tunnel verifies every forward, not just one", () => {
    // ssh -L binds all its local ports at once, so a stale tunnel with a NARROWER
    // forward list still passes an any-of check. That left :8802/:8805
    // unforwarded while :8900 was up — Education and Factory turns failed with
    // agent_runtime_unavailable although the H200 gateways were healthy.
    const src = read("ops/h200-spark-laptop-tunnel.ps1");
    const fn = src.slice(src.indexOf("function Test-Plane"));
    const whole = fn.slice(0, fn.indexOf("\n}"));
    // Strip PowerShell comments first: the fix documents the old `-or` form in
    // a comment, and matching prose instead of code is how a detector starts
    // reporting on itself.
    const body = whole
        .split("\n")
        .filter((l) => !l.trim().startsWith("#"))
        .join("\n");
    assert.ok(
        !/-or/.test(body),
        "Test-Plane must not accept any-one-port; a partial tunnel has to rebuild",
    );
    assert.match(body, /foreach \(\$p in \$BindPorts\)/, "it should walk the full BindPorts set");
    // And the hermes SKU ports must be in that set at all.
    for (const port of [8801, 8802, 8805, 8899]) {
        assert.match(
            src,
            new RegExp(`"-L", "${port}:127\\.0\\.0\\.1:${port}"`),
            `tunnel must forward :${port}`,
        );
        assert.match(src, new RegExp(`\\b${port}\\b[^\\n]*`), `:${port} should be in BindPorts`);
    }
});

test("warm-on-demand is wired end to end, so no SKU is started by hand", () => {
    // Core -> :8899 -> mutex -> gateway. Each link must exist, or an operator
    // ends up starting gateways manually (which is how the mutex's one-hot
    // invariant gets silently broken).
    const core = read("projects/shinrai/BE/src/lib/hermesSkuWarm.ts");
    assert.match(core, /SHINRAI_HERMES_WARM_URL/, "Core must know the warm endpoint");
    assert.match(core, /\/v1\/runtime\/warm/, "Core must call the warm route");
    assert.match(core, /SHINRAI_SPARK_TOKEN/, "Core must have a token fallback");

    const server = read("ops/h200-hermes-warm-server.py");
    assert.match(server, /\/v1\/runtime\/warm/, "the daemon must serve that route");
    assert.match(server, /"warm", product/, "it must delegate to the mutex");

    // Core calls it before every hermes turn, not only at boot.
    const chats = read("projects/shinrai/BE/src/routes/chats.ts");
    assert.match(chats, /ensureHermesRuntime\(product\)/, "each turn must ensure the runtime");

    // And the bringup must start the daemon, so :8899 is never a manual step.
    const bringup = read("ops/h200-server-bringup.sh") + read("ops/shinrai-h200-up.sh");
    assert.match(bringup, /hermes-sku-mutex\.sh/, "bringup must start the SKU warm service");
});
