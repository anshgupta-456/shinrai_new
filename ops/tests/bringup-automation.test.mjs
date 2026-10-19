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
    const feStartAt = planeCode.indexOf("cmd=(npx next start -p 3137)");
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

test("the box bring-up runs the OCR replicas with recognition batch 1 (measured: 42% less memory, same text)", () => {
    const script = readFileSync(new URL("../shinrai-box-plane-up.sh", import.meta.url), "utf8");
    assert.match(script, /SHINRAI_OCR_REC_BATCH="\$\{SHINRAI_OCR_REC_BATCH:-1\}"/);
});
