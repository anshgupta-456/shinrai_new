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
import { readdirSync, readFileSync } from "node:fs";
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

test("every .ps1 carrying non-ASCII has a UTF-8 BOM", () => {
    // Windows PowerShell 5.1 — still the default `powershell.exe` — reads a
    // BOM-less file as ANSI. Non-ASCII then decodes to mojibake, and if those
    // bytes land inside a string literal the file stops parsing entirely:
    // start-shinrai.ps1 died with 'the string is missing the terminator' on
    // -Stop while pwsh 7 and Parser::ParseFile both reported it perfectly
    // valid. A BOM costs three bytes and removes the whole class.
    const skip = /node_modules|[\/]\.venv[\/]|site-packages|worktrees/;
    const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
        const full = join(dir, e.name);
        if (skip.test(full)) return [];
        return e.isDirectory() ? walk(full) : full.endsWith('.ps1') ? [full] : [];
    });
    const offenders = [];
    for (const file of walk(repo)) {
        const buf = readFileSync(file);
        const hasBom = buf[0] === 0xef && buf[1] === 0xbb && buf[2] === 0xbf;
        const body = hasBom ? buf.subarray(3) : buf;
        const nonAscii = body.some((b) => b > 0x7f);
        if (nonAscii && !hasBom) offenders.push(file.slice(repo.length + 1));
    }
    assert.deepEqual(offenders, [], `add a UTF-8 BOM: ${offenders.join(', ')}`);
});

test("no .ps1 assigns a read-only PowerShell automatic variable", () => {
    // `$pid = ...` throws 'Cannot overwrite variable PID because it is read-only
    // or constant' at RUNTIME, per iteration — start-shinrai.ps1's -Stop path
    // therefore stopped nothing, and the BOM parse error had been hiding it.
    const READONLY = ['pid', 'true', 'false', 'null', 'host', 'PSHOME', 'ExecutionContext'];
    const skip = /node_modules|[\/]\.venv[\/]|site-packages|worktrees/;
    const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
        const full = join(dir, e.name);
        if (skip.test(full)) return [];
        return e.isDirectory() ? walk(full) : full.endsWith('.ps1') ? [full] : [];
    });
    for (const file of walk(repo)) {
        const lines = readFileSync(file, 'utf8').split(/\r?\n/);
        lines.forEach((line, i) => {
            if (line.trim().startsWith('#')) return;
            for (const v of READONLY) {
                const re = new RegExp(`\\$${v}\\s*=[^=]`, 'i');
                assert.ok(
                    !re.test(line),
                    `${file.slice(repo.length + 1)}:${i + 1} assigns read-only $${v}`,
                );
            }
        });
    }
});

test("the tunnel check requires an answer, not just a bound socket", () => {
    // ssh -L holds its local listeners after its connection to the H200 dies:
    // the socket still ACCEPTS, ssh fails to open the remote channel, and closes
    // it without sending a byte. A connect-only probe reads that as healthy.
    //
    // Observed 2026-08-30 right after an H200 teardown -- the script printed
    // "Spark/genius already reachable" while every forwarded port returned 000
    // and no ssh process existed. Restarting the H200 drops the SSH session, so
    // this is the state after EVERY restart, not a rare race.
    const src = read("ops/h200-spark-laptop-tunnel.ps1");

    // Strip comments before matching: the fix documents the old behaviour in
    // prose, and a detector that reads its own explanation is worthless.
    const code = src
        .split(/\r?\n/)
        .filter((l) => !l.trim().startsWith("#"))
        .join("\n");

    // A liveness probe must exist and must actually READ a reply. Connecting is
    // exactly the thing that was already insufficient.
    assert.match(code, /function Test-PortLive/, "a liveness probe must exist");
    const probe = code.slice(code.indexOf("function Test-PortLive"));
    const probeBody = probe.slice(0, probe.indexOf("\n}"));
    assert.match(probeBody, /\.Read\(/, "the probe must read a reply, not just connect");
    assert.match(probeBody, /StartsWith\("HTTP\//, "the reply must be an HTTP status line");

    // And Test-Plane must run it, on top of the every-forward bind check.
    const fn = code.slice(code.indexOf("function Test-Plane"));
    const body = fn.slice(0, fn.indexOf("\n}"));
    assert.match(body, /foreach \(\$p in \$BindPorts\)/, "every forward must still be checked");
    assert.match(body, /foreach \(\$p in \$LivePorts\)/, "the plane must be probed for a real answer");
    assert.match(body, /Test-PortLive \$p/, "Test-Plane must call the liveness probe");

    // $LivePorts must hold always-up ports. The Hermes SKU ports are one-hot --
    // the mutex keeps two of :8801/:8802/:8805 cold on purpose -- so probing one
    // would fail whenever a different SKU is warm and rebuild the tunnel forever.
    const live = /\$LivePorts\s*=\s*@\(([^)]*)\)/.exec(code);
    assert.ok(live, "$LivePorts must be declared");
    const ports = live[1].split(",").map((x) => Number(x.trim()));
    assert.ok(ports.includes(8900) && ports.includes(8910), `expected Spark + genius: ${ports}`);
    for (const oneHot of [8801, 8802, 8805]) {
        assert.ok(!ports.includes(oneHot), `:${oneHot} is one-hot and must not be probed`);
    }
});


test("web access is opt-in: the composer globe is the only thing that enables it", () => {
    // The 2026-07-02 "web is always/auto" directive was reversed. It used to read
    // `body.web_enabled === true || plan.web`, so a 4B classifier could put the
    // turn on the public internet for a query the operator never marked as a web
    // query. Outbound network access is the one capability that must not be
    // granted by inference — a wrong guess leaks the fact of the question, and on
    // an on-prem deployment the operator's globe click IS the consent record.
    const chats = read("projects/shinrai/BE/src/routes/chats.ts");
    const line = chats
        .split("\n")
        .find((l) => /^\s*const webEnabled\s*=/.test(l));
    assert.ok(line, "routes/chats.ts should still derive webEnabled once");
    assert.equal(
        line.trim(),
        "const webEnabled = body.web_enabled === true;",
        "webEnabled must come from the request body alone — no plan/heuristic OR",
    );

    // And the composer starts with the globe off, so nothing is enabled by default.
    const page = read("projects/shinrai/frontend/src/app/(shell)/[product]/assistant/page.tsx");
    assert.match(
        page,
        /const \[webEnabled, setWebEnabled\] = useState\(false\)/,
        "the assistant composer must default the globe to OFF",
    );
    // The initial state is not enough on its own: openChat() and startNewChat()
    // both re-seed the toggle on every chat switch, and they used to re-seed it
    // to true. The mount default read as opt-in while the very first navigation
    // silently turned web back on. Only the user's own toggle may raise it, and
    // that one is a functional update (v => !v), never a literal true.
    assert.ok(
        !/setWebEnabled\(true\)/.test(page),
        "nothing may force the globe ON — only the operator's toggle raises it",
    );
});

test("the web backend is brought up automatically and reaches Hermes", () => {
    // Hermes lights up its research toolset SOLELY on SEARXNG_URL, and mk-home
    // writes that line only when the variable is set at bring-up time. Before
    // this was wired, clicking the globe told the model "WEB ACCESS: ENABLED"
    // while web_research had no backend — so it answered from stale parametric
    // memory and looked like a hallucination rather than a missing service.
    const bringup = read("ops/h200-searxng-bringup.sh");
    assert.match(bringup, /format=json/, "health must be a real JSON search, not /healthz");

    // The CPU sidecar pass must RUN it, so :8230 is never a manual step. Match
    // the invocation, not the filename: the script is also named in a `need`
    // existence check, and matching that let a mutation delete the actual call
    // while the gate stayed green.
    const serverSteps = read("ops/h200-server-bringup.sh")
        .split(/\r?\n/)
        .filter((l) => !l.trim().startsWith("#"));
    assert.ok(
        serverSteps.some((l) => /\bbash "\$OPS\/h200-searxng-bringup\.sh"/.test(l)),
        "server bringup must actually run the SearXNG bringup, not merely require it",
    );

    // The Hermes bring-up must export SEARXNG_URL *before* mk-home runs, or the
    // home .env is written without it and the toolset stays dark until someone
    // recreates the home by hand. The :8899 SKU warm path goes through here too.
    const hermes = read("ops/h200-hermes-gbrain-bringup.sh");
    const code = hermes
        .split("\n")
        .filter((l) => !l.trim().startsWith("#"))
        .join("\n");
    const exportAt = code.indexOf("export SEARXNG_URL");
    const mkHomeAt = code.indexOf('bash "$MK"');
    assert.ok(exportAt > -1, "hermes bringup must export SEARXNG_URL");
    assert.ok(mkHomeAt > -1, "hermes bringup must still call mk-home");
    assert.ok(exportAt < mkHomeAt, "SEARXNG_URL must be exported before mk-home writes the home .env");

    // mk-home is the single writer of that line — pin the contract it depends on.
    assert.match(
        read("projects/shinrai/agents/runtime/mk-home.sh"),
        /SEARXNG_URL=\$\{SEARXNG_URL\}/,
        "mk-home must persist SEARXNG_URL into the runtime home",
    );

    // Core probes it for the health surface, which needs the tunnel forward.
    assert.match(
        read("ops/h200-spark-laptop-tunnel.ps1"),
        /"-L", "8230:127\.0\.0\.1:8230"/,
        "tunnel must forward :8230",
    );
});

/**
 * PowerShell CODE only, as logical lines: drops <# ... #> blocks and whole-line # comments and joins
 * backtick continuations. The fixes document the old behaviour in prose, and a detector that reads its own
 * explanation reports on itself.
 */
function psCode(source) {
    const noBlocks = source.replace(/<#[\s\S]*?#>/g, "");
    const joined = noBlocks.split(/\r?\n/).reduce((acc, line) => {
        if (acc.length && acc[acc.length - 1].endsWith("`")) {
            acc[acc.length - 1] = acc[acc.length - 1].slice(0, -1) + " " + line.trim();
        } else {
            acc.push(line);
        }
        return acc;
    }, []);
    return joined.map((l) => l.trim()).filter((l) => l && !l.startsWith("#")).join("\n");
}

test("the logon bring-up runs the one command and never pipes a child through PowerShell", () => {
    // 2026-10-04: boot.ps1 ran `& powershell ... shinrai-stack-up.ps1 -Up *>&1 | ForEach-Object {...}`. The
    // bring-up starts long-lived servers and they inherit the stdout pipe, so the pipeline never saw EOF: the
    // scheduled task sat in "Running" for four hours, and the verification and data backup behind it never
    // ran (the newest archive was five weeks old). A task that "runs" forever looks healthy from the outside.
    const boot = psCode(read("ops/shinrai-boot.ps1"));
    assert.match(boot, /Invoke-ShinraiBash\s+-Script\s+\$planeScript/, "the bring-up must go through Invoke-ShinraiBash");
    assert.match(boot, /shinrai-laptop-plane-up\.sh/, "the logon task must run THE one command");
    assert.ok(!/shinrai-stack-up/.test(boot), "the H200-era stack-up script must not be the bring-up");
    assert.ok(!/\bpowershell\.exe\b/i.test(boot), "a child powershell whose output is piped is the hang");
    assert.ok(!/Start-Process[^\n]*\s-Wait\b/.test(boot), "-Wait waits for the whole descendant tree");
    assert.ok(!/-ToH200/.test(boot), "the H200 is retired; the backup must not reach for it");
    // The wrapper must be bounded, or a hung attempt recreates the same silent "Running forever".
    assert.match(boot, /-TimeoutMinutes\s+\$AttemptTimeoutMinutes/, "each attempt needs a timeout");
    // Anchored to the while() itself: the same comparison also appears in an `if` inside the loop, which
    // would keep a bare match green after the loop's own bound was deleted.
    assert.match(boot, /while\s*\([^)\n]*\$attempt\s+-lt\s+\$MaxAttempts\s*\)/, "the retry loop itself needs a bound");
});

test("Invoke-ShinraiBash waits on the launcher alone, with its output in files", () => {
    const common = psCode(read("ops/shinrai-common.ps1"));
    const fn = common.slice(common.indexOf("function Invoke-ShinraiBash"));
    assert.ok(fn.length > 40, "Invoke-ShinraiBash should still exist");
    assert.match(fn, /-RedirectStandardOutput/, "stdout must go to a file: a pipe is held open by the daemons");
    assert.match(fn, /-RedirectStandardError/);
    assert.match(fn, /-PassThru/, "the launcher process must be returned so it can be waited on");
    assert.match(fn, /\.WaitForExit\(/);
    assert.ok(!/\s-Wait\b/.test(fn), "Start-Process -Wait waits for descendants too — the same hang");
    // Windows PowerShell 5.1: without a cached handle ExitCode reads back empty after the process exits.
    assert.match(fn, /\[void\]\$p\.Handle/, "cache the process handle or ExitCode is empty on 5.1");
    // Plain bash.exe on PATH is the WSL launcher: a different Linux, a different filesystem.
    assert.ok(!/Get-Command\s+bash/i.test(common), "never resolve bash from PATH — that is the WSL launcher");
});

test("a tunnel pid file is trusted only when the process is our tunnel loop", () => {
    // tunnel.pid outlives a reboot and Windows reuses pids. `kill -0` on a stale number can succeed against an
    // unrelated process; the script then waited for a loop that did not exist and never started one, and no
    // amount of retrying fixes that. Identity (the command line), not existence.
    const src = read("ops/shinrai-laptop-plane-up.sh");
    const start = src.indexOf("tunnel_loop_alive() {");
    assert.ok(start > -1, "tunnel_loop_alive should still exist");
    const fn = src.slice(start, src.indexOf("\n}", start));
    assert.match(fn, /kill -0/, "it should still check the process exists");
    assert.match(fn, /\/proc\/\$pid\/cmdline/, "it must read the process's command line");
    assert.match(fn, /tunnel\.sh/, "and require it to be our tunnel loop");
});

test("Corporate moves to the harness runtime on Core's own URL, and Hermes stays up for rollback", () => {
    // One setting, read where it is used: a second "use the harness" flag would disagree with the URL Core calls.
    const code = commands(read("ops/shinrai-laptop-plane-up.sh")).join("\n");
    assert.match(code, /be_env_val SHINRAI_AGENT_RUNTIME_URL_CORPORATE\)" =~ :8811/, "the switch must be Core's Corporate URL itself");
    assert.match(code, /-L 8811:127\.0\.0\.1:8811/, "the tunnel must bring the gateway here");
    assert.match(code, /8811 harness-corp remote-tunnel/, "the plane must count it, so a dead gateway reads as incomplete");
    assert.match(code, /RT_KEY_CORPORATE=%q[^\n]*SHINRAI_AGENT_RUNTIME_KEY_CORPORATE/, "the gateway takes the key Core already holds");
    assert.match(code, /shinrai-box-harness-runtime\.sh/, "the bring-up must start the gateway on the box");
    assert.match(code, /shinrai-box-runtimes\.sh/, "Hermes must still start: it is the rollback");

    // Processing on the box, data on the laptop: no home, log or key may land on the box's disk.
    const box = commands(read("ops/shinrai-box-harness-runtime.sh")).join("\n");
    assert.match(box, /RT_ROOT="\/run\/user\/\$\(id -u\)\/shinrai-harness"/, "home and log live on tmpfs");
    // Whether the model reads images is asked of the model server, like its context window: Core attaches the pictures
    // of scanned pages, and a text-only model sent pictures would fail every such run.
    assert.match(box, /modalities\.vision===true/, "image support must be read from the model server");
    assert.match(box, /if \[\[ "\$VISION" != yes \]\]; then\nMAX_IMAGES=0;/, "a model that does not report it runs text-only");
    assert.match(box, /export SHINRAI_GATEWAY_MAX_IMAGES="\$MAX_IMAGES"/, "and the gateway is told");
    const launch = box.slice(box.indexOf("setsid nohup node"));
    assert.ok(!/RT_KEY|RT_SERVICE_KEY|SHINRAI_GATEWAY_API_KEY/.test(launch.split("\n")[0]), "no key on the gateway's command line");
});

test("Factory moves to the harness on Core's own Factory URL, with its own gateway, port and key", () => {
    // 2026-11-27: Factory's Assistant runs on the harness like Corporate's. One gateway process serves one product, so
    // Factory gets a second one; the switch is Core's Factory URL, as Corporate's is Core's Corporate URL.
    const code = commands(read("ops/shinrai-laptop-plane-up.sh")).join("\n");
    assert.match(code, /be_env_val SHINRAI_AGENT_RUNTIME_URL_FACTORY\)" =~ :8815/, "the switch must be Core's Factory URL itself");
    assert.match(code, /-L 8815:127\.0\.0\.1:8815/, "the tunnel must bring the Factory gateway here");
    assert.match(code, /8815 harness-fact remote-tunnel/, "the plane must count it");
    assert.match(code, /8811\|8815\|8420/, "an orphaned ssh holding the Factory port is cleared like the others");
    const start = code.slice(code.indexOf('if [[ "$HARNESS_FACT" == 1 ]]; then'));
    const block = start.slice(0, start.indexOf("\nfi") + 3);
    assert.match(block, /RT_KEY_FACTORY=%q[^\n]*SHINRAI_AGENT_RUNTIME_KEY_FACTORY/, "the gateway takes the key Core holds for Factory");
    assert.ok(!/CORPORATE/.test(block), "and never Corporate's key");
    assert.match(block, /'bash -s -- up factory'/, "and starts the Factory gateway, not a second Corporate one");

    const box = commands(read("ops/shinrai-box-harness-runtime.sh")).join("\n");
    assert.match(box, /factory\)\s+PORT="\$\{SHINRAI_HARNESS_PORT_FACTORY:-8815\}"; RT_ROOT="\/run\/user\/\$\(id -u\)\/shinrai-harness-factory"; KEY="\$\{RT_KEY_FACTORY:-\}"/,
        "Factory has its own port, its own tmpfs home and its own key");
    assert.match(box, /export SHINRAI_GATEWAY_PRODUCT="\$PRODUCT"/, "and the gateway is told which product it serves");
});

test("the box script counts a gateway as up only when it serves the product asked for", { skip: process.platform === "win32" ? "needs a POSIX bash and curl (run it on the box)" : false }, async () => {
    // A Corporate gateway left on the Factory port answers /health too; counting it would send Factory's turns to it.
    const { spawn } = await import("node:child_process");
    const { createServer } = await import("node:http");
    const script = read("ops/shinrai-box-harness-runtime.sh").replace(/\r/g, "");
    // Asynchronous on purpose: the stand-in gateway answers from this process, which a synchronous spawn would block.
    const box = (args, port) => new Promise((done) => {
        const child = spawn("bash", ["-s", "--", ...args], {
            env: { ...process.env, SHINRAI_HARNESS_PORT_FACTORY: String(port), SHINRAI_HARNESS_PORT: String(port) },
        });
        let stdout = "";
        let stderr = "";
        child.stdout.on("data", (d) => { stdout += d; });
        child.stderr.on("data", (d) => { stderr += d; });
        child.on("close", (status) => done({ status, stdout, stderr }));
        child.stdin.end(script);
    });
    let product = "corporate";
    const server = createServer((_req, res) => { res.end(JSON.stringify({ status: "ok", platform: "shinrai-harness", product })); });
    await new Promise((done) => server.listen(0, "127.0.0.1", done));
    const port = server.address().port;
    try {
        assert.match((await box(["status", "factory"], port)).stdout, new RegExp(`${port} shinrai-harness factory DOWN`), "a Corporate gateway is not Factory's");
        assert.match((await box(["status", "corporate"], port)).stdout, new RegExp(`${port} shinrai-harness corporate UP`));
        product = "factory";
        assert.match((await box(["status", "factory"], port)).stdout, new RegExp(`${port} shinrai-harness factory UP`));
        const other = await box(["status", "education"], port);
        assert.equal(other.status, 2, "a product the harness does not serve is refused");
        assert.match(other.stderr, /usage/);
    } finally {
        server.close();
    }
});

test("the one command starts no harness web app", () => {
    // For one evening (2026-11-16) the bring-up started the whole harness web app on the box and tunnelled it here.
    // It was taken out the same night: harness features belong inside the Assistant page, on Core's own runs. The
    // app has no login and hands its user a shell, on a box whose account can reach Docker — so it must not come
    // back as a side effect of some other change to this script.
    const code = commands(read("ops/shinrai-laptop-plane-up.sh")).join("\n");
    assert.ok(!/harness-web|shinrai-box-harness-web|-L 3080:/.test(code), "the bring-up must not start or forward a harness web app");
    assert.match(code, /8811 harness-corp remote-tunnel/, "the harness GATEWAY (the Assistant's runtime) is a different thing and stays");
});

test("the laptop checks the forwarded parser and leaves a busy Core listener in place", () => {
    const code = read("ops/shinrai-laptop-plane-up.sh");
    assert.match(code, /8209 ingest\s+local\s+\/health/);
    assert.match(code, /\[\[ "\$INGEST_LOCAL" == 1 \]\] \|\| PLANE="\$\{PLANE\/8209 ingest\s+local\s+\/8219 ingest\s+remote-tunnel\s+\}"/);
    assert.match(code, /-L 8219:127\.0\.0\.1:8209/);
    const core = code.slice(code.indexOf("# 4. Core BE"), code.indexOf("# 5. the FE"));
    assert.match(core, /if healthy 3001; then[^]*elif listening 3001; then[^]*else[^]*nohup node --import tsx src\/server\.ts/);
    assert.equal((core.match(/nohup node/g) ?? []).length, 1);
});

test("the hand-run start file runs THE one command, and never through a pipeline", () => {
    // SHINRAI-START.cmd is the front door for a person. It must not grow a second idea of what "up" means,
    // and it must not repeat the 2026-10-04 hang: servers started under a PowerShell pipeline inherit the
    // pipe, the pipeline never ends, and whoever is waiting waits forever.
    const cmd = read("SHINRAI-START.cmd");
    assert.match(cmd, /ops\\shinrai-start\.ps1/, "the .cmd must hand over to the PowerShell front door");
    const code = psCode(read("ops/shinrai-start.ps1"));
    assert.match(code, /shinrai-laptop-plane-up\.sh/, "it must run the one command");
    assert.match(code, /Invoke-ShinraiBash/, "through the launcher that writes to files and waits for the launcher only");
    assert.ok(!/plane.*\|\s*(ForEach-Object|Out-Host|Tee-Object|Select-String)/i.test(code), "never pipe the bring-up");
    assert.ok(!/Start-Process[^\n]*-Wait/.test(code), "never Start-Process -Wait it: that waits on the whole tree");
    for (const mode of ["--status", "--stop", "--no-remote"]) {
        assert.ok(code.includes(`"${mode}"`), `it should pass ${mode} straight to the one command`);
    }
    // 5.1 reads a BOM-less file as ANSI: one non-ASCII character in a string literal breaks the parse.
    assert.ok(!/[^\x00-\x7F]/.test(read("ops/shinrai-start.ps1")), "ops/shinrai-start.ps1 must stay ASCII");

    // The plane table is parsed by whitespace: a role glued to a name ("fct-compileremote-tunnel") shifts
    // the health path into the role column.
    const plane = read("ops/shinrai-laptop-plane-up.sh");
    assert.match(plane, /PLANE\/\/ docker \/ remote-tunnel \}/, "the docker->tunnel rewrite must keep its spaces");
});

test("verify asks the one command for the plane and probes what a port scan cannot", () => {
    const code = psCode(read("ops/shinrai-verify.ps1"));
    // One definition of "healthy": the one command's own --status, not a second hand-kept port list.
    assert.match(code, /shinrai-laptop-plane-up\.sh/);
    assert.match(code, /"--status"/);
    // Core's /health never touches the database, so a better-sqlite3/Node mismatch leaves it green while every
    // login 500s. A login that cannot succeed must come back 401 — and without the product header the route
    // answers 400 before it reaches the database, which would make the probe meaningless.
    assert.match(code, /\/auth\/login/);
    assert.match(code, /x-shinrai-product/);
    assert.match(code, /-eq 401/);
    for (const port of [8900, 8700, 8098, 9010, 8899]) {
        assert.ok(!new RegExp(`\\b${port}\\b`).test(code), `:${port} belongs to the retired H200 topology`);
    }
});

test("a reboot brings Corporate back even with Docker down or a laptop that slept mid-attempt", () => {
    // 2026-10-06, the first real reboot under the new logon task: Docker Desktop did not start (its own setting),
    // the laptop slept three minutes into the first attempt, and the wrapper gave up after that one overrunning
    // attempt. Corporate came back without its FE and without Hermes. Each assertion is one of those causes.
    const plane = read("ops/shinrai-laptop-plane-up.sh");
    // CODE positions, not section labels: moving the block and leaving its comment behind must still fail.
    const planeCode = commands(plane).join("\n");
    const feStartAt = planeCode.indexOf('cmd=("${next_cmd[@]}" start -p 3137)');
    const composeUpAt = planeCode.indexOf('"${COMPOSE[@]}" up -d');
    assert.ok(feStartAt > -1 && composeUpAt > -1, "both the FE start and the compose call should still exist");
    assert.ok(feStartAt < composeUpAt, "the FE must start BEFORE the Factory docker stack — Docker serves only Factory");
    const probeAt = planeCode.search(/timeout \d+ docker info/);
    assert.ok(probeAt > -1, "the engine must be asked once, with a time limit");
    assert.ok(composeUpAt > probeAt, "...before any compose call, so a dead engine costs seconds, not minutes");

    const boot = psCode(read("ops/shinrai-boot.ps1"));
    const start = boot.indexOf("if ($r.TimedOut) {");
    assert.ok(start > -1, "the timeout branch should still exist");
    const branch = boot.slice(start, boot.indexOf("else {", start));
    assert.match(branch, /Stop-ShinraiProcessTree/, "an overrunning attempt must be stopped...");
    assert.ok(!/\bbreak\b/.test(branch), "...and the loop must RETRY, not give up (that left Corporate without its FE)");
    assert.match(boot, /\\\[ok\\\] box plane up/, "the box step's success must be recognised");
    assert.match(boot, /\$planeArgs \+= "--no-remote"/, "...so retries stop re-warming the shared GPU box");
    assert.match(boot, /Test-ShinraiDockerDesktopRunning/, "wait for an engine only when something is starting it");

    const common = psCode(read("ops/shinrai-common.ps1"));
    const tree = common.slice(common.indexOf("function Stop-ShinraiProcessTree"));
    assert.match(tree.slice(0, tree.indexOf("\nfunction ")), /CreationDate -ge/, "a reused pid must not pull an unrelated process into the tree");

    // Launching Docker Desktop is opt-in: whether it starts at sign-in is the operator's choice.
    assert.match(
        psCode(read("ops/shinrai-autostart.ps1")),
        /if \(\$StartDocker\) \{ " -StartDocker" \}/,
        "the task must pass -StartDocker only when installed with it",
    );
});

test("the page server is built on the box; the laptop only serves it", () => {
    // User rule 2026-11-26: every processing task on the server. On the laptop the build took ~5 min and three tries.
    const sh = read("ops/shinrai-fe-build-on-box.sh");
    assert.match(sh, /shinrai-box-tests\.sh" run \\\n\s+'cd frontend && rm -rf \.next && node node_modules\/next\/dist\/bin\/next build/, "built in the box's copy");
    assert.match(sh, /--exclude=\.\/cache --exclude=\.\/standalone/, "only the output comes back");
    const ps = psCode(read("ops/shinrai-fe-swap.ps1"));
    assert.match(ps, /\$Previous = Join-Path \$env:USERPROFILE "\.shinrai\\stack\\next-previous"/, "the previous build is kept outside the repo");
    assert.match(ps, /putting the previous build back/, "a build that does not answer is replaced by the previous one");
    assert.match(ps, /\$start = Join-Path \$Repo "ops\\shinrai-start\.ps1"/, "started through the one command...");
    assert.match(ps, /-File `"\$start`" -Mode up -NoRemote"/, "...without touching the box");
    assert.match(ps, /Invoke-CimMethod Win32_Process -MethodName Create/, "...detached from the calling session");
    assert.match(ps, /function Move-WithRetry/, "moves are retried (a fresh folder can be held open)");
});

test("the Hermes runtimes are told the same zone as the gateway", () => {
    // 2026-11-26: Hermes's read tools write local times (shinrai_read/tools/_time.py); the zone must be the one the
    // gateway uses, or the two runtimes would tell the model different clocks.
    const plane = read("ops/shinrai-laptop-plane-up.sh");
    const hermes = plane.slice(plane.indexOf('if [[ "$RUNTIMES_LOCAL" != 1 ]]; then'), plane.indexOf('if [[ "$HARNESS_CORP" == 1 ]]; then'));
    assert.match(hermes, /printf 'RT_TIME_ZONE=%q\\n' "\$\(be_env_val SHINRAI_DEFAULT_TZ\)"/, "the Hermes block passes Core's zone");
    const box = read("ops/shinrai-box-runtimes.sh");
    assert.match(box, /if \[\[ "\$\{RT_TIME_ZONE:-\}" =~ \^\[A-Za-z_\]\+/, "only a zone name is accepted");
    assert.match(box, /SHINRAI_TIME_ZONE="\$tz" bash "\$AGENTS\/runtime\/run-api-server\.sh"/, "and it reaches the runtime");
});

test("GBrain's reranker reads 2,000 characters of each passage, from all 50 candidates", () => {
    // 2026-11-26: 50 passages × 4,000 characters took the box's reranker 6–12 s a search; 2,000 kept every eval answer
    // in place at 4.8 s. Fewer candidates (30) was faster and lost questions, so the pool is left at its default.
    const plane = read("ops/shinrai-laptop-plane-up.sh");
    const gbrain = plane.slice(plane.indexOf("# 2. CPU sidecars"), plane.indexOf("start_svc gbrain 8210"));
    assert.match(gbrain, /SHINRAI_GBRAIN_RERANK_MAX_CHARS=2000 \\/, "the cap is passed to GBrain");
    assert.doesNotMatch(gbrain, /SHINRAI_GBRAIN_RERANK_POOL=/, "the candidate pool is not cut");
});

test("a logon run killed before it starts is tried again, and a finished one is not repeated", () => {
    // 2026-11-25: the laptop booted at 10:02; the task started at 10:02:57 and its PowerShell was killed before the
    // engine started (0xC000013A, no log line). One trigger, no retry: the stack stayed down until 15:05.
    const install = psCode(read("ops/shinrai-autostart.ps1"));
    assert.match(install, /\$retry = New-ScheduledTaskTrigger -AtLogOn -User \$env:USERNAME/, "a second logon trigger...");
    assert.match(install, /\$retry\.Delay = "PT5M"/, "...five minutes later");
    assert.match(install, /-Trigger @\(\$trigger, \$retry\)/, "both are registered");
    assert.match(install, /-MultipleInstances IgnoreNew/, "while the first run is still going, the second is dropped");

    const boot = psCode(read("ops/shinrai-boot.ps1"));
    const checkAt = boot.indexOf("if (-not $Force -and (Test-Path -LiteralPath $bootMarker))");
    const settleAt = boot.indexOf('Say "waiting ${DelaySeconds}s for the desktop session to settle"');
    assert.ok(checkAt > -1 && settleAt > -1, "the done-check and the settle step should both exist");
    assert.ok(checkAt < settleAt, "a run with nothing to do ends before it waits or starts anything");
    const writeAt = boot.indexOf("if ($planeUp) { Set-ShinraiBootDone $bootMarker }");
    const loopEndAt = boot.indexOf('if ($planeUp) { Say "plane COMPLETE');
    assert.ok(writeAt > loopEndAt && loopEndAt > -1, "marked done only once the plane is up");

    const common = psCode(read("ops/shinrai-common.ps1"));
    assert.match(common, /function Get-ShinraiBootMarker[\s\S]*LastBootUpTime/, "one marker per Windows boot");

    // The documented way to re-run the bring-up by hand must still run it.
    const runNow = install.slice(install.indexOf("if ($RunNow) {"));
    const clearAt = runNow.indexOf("Remove-Item -LiteralPath (Get-ShinraiBootMarker)");
    assert.ok(clearAt > -1 && clearAt < runNow.indexOf("Start-ScheduledTask"), "-RunNow clears this boot's marker first");
});

test("the installer saves the GPU box and checks Git Bash before registering anything", () => {
    // A logon task has no command line to carry the box, and nobody is watching when it fails at logon.
    const code = psCode(read("ops/shinrai-autostart.ps1"));
    assert.match(code, /shinrai-boot\.ps1/, "the task must run the boot wrapper");
    const install = code.slice(code.indexOf("if ($Install)"));
    assert.match(install, /\$ModelHostFile/, "the box must be persisted for the task to read");
    const gitBashAt = install.indexOf("Get-ShinraiGitBash");
    const registerAt = install.indexOf("Register-ScheduledTask");
    assert.ok(gitBashAt > -1 && registerAt > -1, "both steps should exist");
    assert.ok(gitBashAt < registerAt, "fail at install time, at the keyboard — not at logon");
});

test("the CPU 26B is launched with a batch size big enough for page images (Gemma aborts the server otherwise)", () => {
    // 2026-10-15: Gemma 4 26B's vision path needs n_ubatch >= the image's token count (non-causal attention). At llama.cpp's
    // default of 512 a 200-dpi page killed the server (GGML_ASSERT in llama-context.cpp) and the caller saw a dropped connection.
    const code = commands(read("ops/shinrai-box-plane-up.sh")).find((l) => /start geniuscpu 8003/.test(l));
    assert.ok(code, "the geniuscpu start line exists");
    const ub = /-ub (\d+)/.exec(code);
    const b = /(?:^|\s)-b (\d+)/.exec(code);
    assert.ok(ub && Number(ub[1]) >= 4096, "-ub must be at least 4096");
    assert.ok(b && Number(b[1]) >= Number(ub[1]), "-b must not be below -ub");
    assert.match(code, /--mmproj/, "it is started with its vision projector");
});

test("the box bring-up takes a lock so two overlapping runs cannot start two keep-alive loops per OCR replica", () => {
    const script = readFileSync(new URL("../shinrai-box-plane-up.sh", import.meta.url), "utf8");
    assert.match(script, /mkdir "\$LOCK"/);
    assert.match(script, /another bring-up is already running/);
    assert.match(script, /trap 'rmdir "\$LOCK"/);
});

test("the box bring-up never starts a second copy of a service that is listening but busy", { skip: process.platform !== "linux" ? "needs Linux ss and bash (run it on the box)" : false }, async () => {
    // 2026-11-27: an OCR replica reading pages answered /health in 13.8 s; the 3 s check would have started a second
    // keep-alive loop on its port, failing "address in use" forever (each replica log held five or six of those).
    const { spawnSync } = await import("node:child_process");
    const { createServer } = await import("node:net");
    const { mkdtempSync, existsSync, rmSync } = await import("node:fs");
    const { tmpdir } = await import("node:os");
    const { join } = await import("node:path");
    const script = readFileSync(new URL("../shinrai-box-plane-up.sh", import.meta.url), "utf8");
    const helpers = script.slice(script.indexOf("# ---- helpers"), script.indexOf("# ---- the plane"));
    assert.match(helpers, /^listening\(\)/m);
    const dir = mkdtempSync(join(tmpdir(), "bringup-busy-"));
    const busy = createServer(() => { /* accepts, never answers */ });
    await new Promise((r) => busy.listen(0, "127.0.0.1", r));
    const port = busy.address().port;
    const run = (p, mark) =>
        spawnSync("bash", ["-c", `LOGS=${dir}; PIDS=${dir}; ${helpers}\nstart probe ${p} /health 1 1 ${dir} -- touch ${mark}`], { encoding: "utf8", timeout: 30_000 });
    try {
        const held = run(port, join(dir, "started-busy"));
        assert.match(held.stdout, /\[busy\] probe :\d+ is listening/);
        assert.equal(existsSync(join(dir, "started-busy")), false, "nothing was started on the busy port");
        busy.close();
        await new Promise((r) => setTimeout(r, 200));
        const free = run(port, join(dir, "started-free"));
        assert.match(free.stdout, /\[start\] probe/);
        for (let i = 0; i < 20 && !existsSync(join(dir, "started-free")); i++) await new Promise((r) => setTimeout(r, 100));
        assert.equal(existsSync(join(dir, "started-free")), true, "a port nobody holds is started as before");
    } finally {
        busy.close();
        rmSync(dir, { recursive: true, force: true });
    }
});

test("the box bring-up runs the OCR replicas with recognition batch 1 (measured: 42% less memory, same text)", () => {
    const script = readFileSync(new URL("../shinrai-box-plane-up.sh", import.meta.url), "utf8");
    assert.match(script, /SHINRAI_OCR_REC_BATCH="\$\{SHINRAI_OCR_REC_BATCH:-1\}"/);
});

// ── a VPN that vanishes must not leave the tunnel refused ────────────────────────────────────────────────────────
// 2026-11-17: FortiClient ended its session, which removes the laptop's end of the tunnel and tells the box nothing.
// The box's sshd kept the dead session and, with it, the reverse forward's port (127.0.0.1:13011). When the VPN
// returned, every reconnect failed "remote port forwarding failed for listen port 13011" — and with
// ExitOnForwardFailure that one port is the whole tunnel: models, parser, speech-to-text and the runtimes all stayed
// unreachable with the VPN up, for four minutes that day and for as long as the box's TCP keepalive (about two
// hours) when nothing happens to touch the dead session. So every tunnel session carries a marker process named
// after this laptop, and the loop ends the sessions still carrying it before it opens a new one.

/** The generated tunnel loop: the body of the `TEOF` here-document in the one command. */
function tunnelLoop() {
    const src = read("ops/shinrai-laptop-plane-up.sh").replace(/\r\n/g, "\n");
    const start = src.indexOf("<<'TEOF'\n");
    const end = src.indexOf("\nTEOF\n", start);
    assert.ok(start > -1 && end > start, "the tunnel loop here-document should still exist");
    return src.slice(start + "<<'TEOF'\n".length, end);
}

/** What the loop runs ON THE BOX to end its dead sessions: the body of the `DEAD` here-document. */
function deadSessionScript() {
    const loop = tunnelLoop();
    const start = loop.indexOf("<<'DEAD'\n");
    const end = loop.indexOf("\nDEAD\n", start);
    assert.ok(start > -1 && end > start, "the loop must carry the script that ends its dead sessions on the box");
    return loop.slice(start + "<<'DEAD'\n".length, end) + "\n";
}

test("the tunnel loop ends this laptop's dead sessions on the box before every connection", () => {
    const loop = tunnelLoop();
    const code = commands(loop).join("\n");
    // The marker names this laptop, so a session another machine opened on the same account is never touched.
    assert.match(code, /MARK="shinrai-tunnel-\$\(hostname[^\n]*tr -cd 'A-Za-z0-9_\.-'\)"/, "the marker must be built from this laptop's name, reduced to safe characters");
    // The tunnel session itself runs the marker; with -N there is no process on the box to find the session by.
    const tunnel = code.split("\n").find((l) => /ExitOnForwardFailure=yes/.test(l));
    assert.ok(tunnel, "the tunnel ssh should still exist");
    assert.match(tunnel, /"\$SHINRAI_MODEL_HOST" "bash -c 'exec -a \\"\\\$0\\" sleep infinity' \$MARK"$/, "the tunnel session must run the marker process");
    assert.ok(!/\s-N(\s|$)/.test(tunnel), "-N would leave the session with no marker");
    assert.match(tunnel, /\sssh -n\s|^ssh -n\s/, "the loop has no terminal: ssh must not read its stdin");
    // Order inside the loop: end the dead sessions first, connect second.
    const body = code.slice(code.indexOf("while true; do"));
    assert.ok(body.indexOf("end_dead_sessions") > -1, "the loop must end dead sessions");
    assert.ok(body.indexOf("end_dead_sessions") < body.indexOf("ExitOnForwardFailure=yes"), "and do it BEFORE it connects");
    // The marker reaches the box as an argument, never spliced into the script the box runs.
    assert.match(code, /"bash -s -- \$MARK"/, "the marker must be passed as an argument");
});

test("a tunnel loop started by an older version of the script is replaced", () => {
    // A loop reads its script once. Without a revision in the record, a loop that predates a fix keeps every port
    // answering, every check passes, and the fix never runs.
    const code = commands(read("ops/shinrai-laptop-plane-up.sh")).join("\n");
    assert.match(code, /TUNNEL_REV=\d+/, "the loop must have a revision");
    assert.match(code, /TUNNEL_STAMP="rev\$TUNNEL_REV \$TUNNEL_EXTRA"/, "the record is the revision plus the forwards");
    const compared = code.match(/cat "\$PIDS\/tunnel\.forwards" 2>\/dev\/null\)" [!=]= "\$TUNNEL_(STAMP|EXTRA)"/g) ?? [];
    assert.equal(compared.length, 2, "both the restart check and the skip check read the record");
    for (const c of compared) assert.match(c, /TUNNEL_STAMP/, "and both must compare the revision too");
    assert.match(code, /printf '%s' "\$TUNNEL_STAMP" >"\$PIDS\/tunnel\.forwards"/, "the record written is the one compared");
    // The stamp must be built after the last forward is added, or a loop missing the newest forward would match.
    assert.ok(code.indexOf('TUNNEL_STAMP="rev') > code.lastIndexOf('TUNNEL_EXTRA="$TUNNEL_EXTRA '), "the stamp must come after every forward is added");
});

// Runs the real script against real processes, so it needs Linux's ps and pgrep: it is skipped on the laptop and
// runs on the box (or any Linux machine). From the repo root, with the box's Node on PATH there:
//   tar -cf - ops/tests/bringup-automation.test.mjs ops/shinrai-laptop-plane-up.sh | ssh <box> 'D=/run/user/$(id -u)/t; mkdir -p $D
//     && cd $D && tar -xf - && node --test --test-name-pattern dead-session ops/tests/bringup-automation.test.mjs; rm -rf $D'
test("the dead-session script ends this laptop's sessions and nothing else", { skip: process.platform !== "linux" ? "needs Linux ps and pgrep (run it on the box)" : false }, async () => {
    const { spawn, spawnSync } = await import("node:child_process");
    const script = deadSessionScript();
    const mark = `shinrai-tunnel-selftest-${process.pid}`;
    const alive = (pid) => { try { process.kill(pid, 0); return true; } catch { return false; } };
    const settle = async (pids, want) => {
        for (let i = 0; i < 40 && pids.some((p) => alive(p) !== want); i++) await new Promise((r) => setTimeout(r, 50));
    };
    // A stand-in for sshd's per-session process: its command line starts "sshd:", and the marker is its child.
    // Like the real one, it OUTLIVES its marker (the trailing sleep): a dead session keeps its forwards when only
    // its command is ended, so "the session is gone" must mean the script ended the session itself.
    const sessionOf = (name) => spawn("bash", ["-c", `exec -a 'sshd: selftest' bash -c 'exec -a "$0" sleep 300 & wait; sleep 300' ${name}`], { detached: true, stdio: "ignore" });
    // A marker with no session above it: its parent is an ordinary shell (which also outlives it) and must be left alone.
    const orphanOf = (name) => spawn("bash", ["-c", `exec -a "$0" sleep 300 & wait; sleep 300`, name], { detached: true, stdio: "ignore" });
    const childOf = (pid) => Number(spawnSync("pgrep", ["-P", String(pid)], { encoding: "utf8" }).stdout.trim().split("\n")[0]);

    const dead = sessionOf(mark);
    const other = sessionOf(`${mark}-other`); // another laptop whose name merely starts with this one's
    const orphan = orphanOf(mark);
    const started = [dead, other, orphan];
    try {
        await new Promise((r) => setTimeout(r, 400));
        const kids = { dead: childOf(dead.pid), other: childOf(other.pid), orphan: childOf(orphan.pid) };
        for (const [name, pid] of Object.entries(kids)) assert.ok(pid > 1 && alive(pid), `the ${name} marker should be running before the script`);

        const run = spawnSync("bash", ["-s", "--", mark], { input: script, encoding: "utf8" });
        assert.equal(run.status, 0, `the script must succeed (it is also the loop's "the box answers" check): ${run.stderr}`);

        await settle([dead.pid, kids.dead, kids.orphan], false);
        assert.equal(alive(dead.pid), false, "this laptop's dead session must be ended");
        assert.equal(alive(kids.dead), false, "and its marker with it");
        assert.equal(alive(kids.orphan), false, "a marker left without a session is removed too");
        assert.equal(alive(orphan.pid), true, "but an ordinary shell above a marker is not a session and is left alone");
        assert.equal(alive(other.pid), true, "another laptop's session must not be touched");
        assert.equal(alive(kids.other), true, "nor its marker");

        // With no marker given, nothing at all may be matched.
        const empty = spawnSync("bash", ["-s", "--", ""], { input: script, encoding: "utf8" });
        assert.equal(empty.status, 0);
        assert.equal(alive(other.pid), true, "an empty marker must end nothing");
    } finally {
        for (const p of started) { try { process.kill(-p.pid, "SIGKILL"); } catch { /* already gone */ } }
    }
});
