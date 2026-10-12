// laptop-hermes-genius-wait.test.mjs — an agent runtime starts even while the GPU box is away.
// Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
//
// ops/laptop-hermes-cutover-up.sh refused to start a Hermes gateway unless the genius proxy (the tunnel to the GPU
// box, :8910) answered at that moment. The gateway only calls the genius per TURN, so the refusal bought nothing —
// a gateway whose tunnel drops after start already answers model errors and recovers by itself — and it cost a dead
// Assistant after every VPN drop: on 2026-10-10 all three runtimes were down a day after the tunnel had healed,
// because nothing re-runs the launcher. Now it waits briefly, then starts anyway with a warning;
// SHINRAI_HERMES_REQUIRE_GENIUS=1 restores the refusal.
//
// The REAL script runs, in a temp tree with stub mk-home / run-api-server (a tiny HTTP server answering /health).

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");

function findBash() {
    if (process.env.BASH_PATH && existsSync(process.env.BASH_PATH)) return process.env.BASH_PATH;
    for (const c of [
        "D:\\Program Files\\Git\\bin\\bash.exe",
        "C:\\Program Files\\Git\\bin\\bash.exe",
        "C:\\Program Files (x86)\\Git\\bin\\bash.exe",
        "/bin/bash",
        "/usr/bin/bash",
    ]) {
        if (existsSync(c)) return c;
    }
    return "bash";
}
const BASH = findBash();

const tmpDirs = [];
after(() => {
    for (const d of tmpDirs) {
        try {
            rmSync(d, { recursive: true, force: true });
        } catch {
            /* a stub server may still hold a file for a moment on Windows */
        }
    }
});

async function freePort() {
    return await new Promise((res) => {
        const s = createServer();
        s.listen(0, "127.0.0.1", () => {
            const { port } = s.address();
            s.close(() => res(port));
        });
    });
}

/** A temp tree holding the real launcher and stub runtime scripts. */
function tree() {
    const t = mkdtempSync(join(tmpdir(), "shinrai-hermes-wait-"));
    tmpDirs.push(t);
    mkdirSync(join(t, "ops"), { recursive: true });
    copyFileSync(join(repo, "ops/laptop-hermes-cutover-up.sh"), join(t, "ops/laptop-hermes-cutover-up.sh"));
    const rt = join(t, "projects/shinrai/agents/runtime");
    mkdirSync(rt, { recursive: true });
    writeFileSync(join(rt, "mk-home.sh"), "#!/usr/bin/env bash\nprintf '%064d\\n' 7\n");
    writeFileSync(
        join(rt, "run-api-server.sh"),
        "#!/usr/bin/env bash\n" +
            'exec node -e "require(\'http\').createServer((q,r)=>r.end(\'ok\')).listen(+process.env.STUB_PORT,\'127.0.0.1\');' +
            'setTimeout(()=>process.exit(0),+(process.env.STUB_TTL_MS||8000))"\n',
    );
    mkdirSync(join(t, "projects/shinrai/BE"), { recursive: true });
    writeFileSync(join(t, "projects/shinrai/BE/.env"), `SHINRAI_RUNTIME_SERVICE_KEY=${"s".repeat(48)}\n`);
    mkdirSync(join(t, "home"), { recursive: true });
    return t;
}

async function launch(env) {
    const t = tree();
    const port = await freePort();
    // spawnSync blocks this process, so any server the script must reach runs as a separate process.
    const r = await new Promise((res) => {
        const out = spawnSync(BASH, [join(t, "ops/laptop-hermes-cutover-up.sh"), "--product=corporate"], {
            encoding: "utf8",
            cwd: t,
            env: {
                ...process.env,
                HOME: join(t, "home"),
                USERPROFILE: join(t, "home"),
                SHINRAI_SPARK_CUTOVER_ENV_FILE: join(t, "none.env"),
                SHINRAI_RUNTIME_ROOT: join(t, "rt"),
                SHINRAI_SPARK_TOKEN: "test-token",
                RUNTIME_PORT_CORPORATE: String(port),
                STUB_PORT: String(port),
                SHINRAI_HERMES_GENIUS_WAIT_S: "1",
                ...env,
            },
            timeout: 60_000,
        });
        res(out);
    });
    return { ...r, port };
}

test("the GPU box away: the gateway starts anyway, and says so", async () => {
    const dead = await freePort();
    const r = await launch({ SHINRAI_GENIUS_URL: `http://127.0.0.1:${dead}/v1` });
    assert.equal(r.status, 0, r.stderr + r.stdout);
    assert.match(r.stderr, /WARN: genius proxy not answering/);
    assert.match(r.stdout, /\[ok\] hermes UP/);
    assert.match(r.stdout, /LAPTOP_HERMES_CUTOVER_UP_OK/);
});

test("SHINRAI_HERMES_REQUIRE_GENIUS=1 keeps the old refusal", async () => {
    const dead = await freePort();
    const r = await launch({ SHINRAI_GENIUS_URL: `http://127.0.0.1:${dead}/v1`, SHINRAI_HERMES_REQUIRE_GENIUS: "1" });
    assert.equal(r.status, 1);
    assert.match(r.stderr, /ERROR: genius proxy health/);
    assert.doesNotMatch(r.stdout, /\[start\] hermes gateway/);
});

test("the GPU box up: no warning", async () => {
    // A separate process: spawnSync blocks this one, so an in-process server could not answer.
    const gport = await freePort();
    const { spawn } = await import("node:child_process");
    const g = spawn(process.execPath, [
        "-e",
        `require('http').createServer((q,r)=>r.end('ok')).listen(${gport},'127.0.0.1');setTimeout(()=>process.exit(0),20000)`,
    ]);
    try {
        for (let i = 0; i < 50; i++) {
            const ok = await fetch(`http://127.0.0.1:${gport}/health`).then((x) => x.ok).catch(() => false);
            if (ok) break;
            await new Promise((r) => setTimeout(r, 100));
        }
        const r = await launch({ SHINRAI_GENIUS_URL: `http://127.0.0.1:${gport}/v1` });
        assert.equal(r.status, 0, r.stderr + r.stdout);
        assert.match(r.stdout, /\[ok\] genius proxy/);
        assert.doesNotMatch(r.stderr, /WARN: genius proxy/);
    } finally {
        g.kill();
    }
});
