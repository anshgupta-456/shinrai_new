import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import {
    chmodSync,
    copyFileSync,
    existsSync,
    mkdtempSync,
    mkdirSync,
    readFileSync,
    readdirSync,
    realpathSync,
    rmSync,
    statSync,
    symlinkSync,
    writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const helper = join(repo, "ops/lib/ws-product-env.sh");
const deployScript = join(repo, "ops/ws-product-deploy.sh");
const hotDeployScript = join(repo, "ops/ws-hot-deploy-be-fe.sh");
const resyncScript = join(repo, "ops/ws-runtime-resync.sh");
const restartScript = join(repo, "ops/ws-runtime-restart.sh");
const bindAllScript = join(repo, "ops/ws-runtime-bind-all-fix.sh");
const fixBeEnvScript = join(repo, "ops/ws-fix-be-env.sh");
const mkHomeScript = join(repo, "projects/shinrai/agents/runtime/mk-home.sh");
const capabilityScript = join(repo, "ops/ws-capability-verify.py");
const toolAuditScript = join(repo, "ops/ws-tool-audit.py");
const operatorAuthModule = join(repo, "ops/lib/operator_auth.py");
const composeFile = join(repo, "deploy/product/docker-compose.yml");
const envExample = join(repo, "deploy/product/.env.example");
const frontendRoot = join(repo, "projects/shinrai/frontend");
const sentinelPassword = "bootstrap-password-sentinel-0123456789abcdef";
const sensitiveRuntimeEnv = {
    SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD: sentinelPassword,
    SUPABASE_JWT_SECRET: "jwt-secret-sentinel",
    SHINRAI_MOAT_SECRET: "moat-secret-sentinel",
    GOOGLE_OAUTH_CLIENT_ID: "oauth-id-sentinel",
    GOOGLE_OAUTH_CLIENT_SECRET: "oauth-secret-sentinel",
    EMAIL_PASSWORD: "mail-secret-sentinel",
    IMAP_PASSWORD: "imap-secret-sentinel",
    SMTP_PASSWORD: "smtp-secret-sentinel",
    CLOUDFLARED_TUNNEL_TOKEN: "tunnel-secret-sentinel",
    SHINRAI_RUNTIME_SERVICE_KEY: "runtime-service-key-sentinel",
    RUNTIME_KEY_CORPORATE: "runtime-corporate-key-sentinel",
    RUNTIME_KEY_EDUCATION: "runtime-education-key-sentinel",
    RUNTIME_KEY_CORPORATE_FAST: "runtime-corporate-fast-key-sentinel",
    RUNTIME_KEY_EDUCATION_FAST: "runtime-education-fast-key-sentinel",
};
let tempRoot = "";

function writePrivate(path, content, mode = 0o600) {
    writeFileSync(path, content, { mode });
    chmodSync(path, mode);
}

function writeExecutable(path, content) {
    writeFileSync(path, content, { mode: 0o755 });
    chmodSync(path, 0o755);
}

function copyTracked(source, destination, mode = 0o755) {
    mkdirSync(dirname(destination), { recursive: true });
    copyFileSync(source, destination);
    chmodSync(destination, mode);
}

function shellQuote(value) {
    return `'${value.replaceAll("'", `'\\''`)}'`;
}

function waitForFile(path, timeoutMs = 2000) {
    const deadline = Date.now() + timeoutMs;
    while (!existsSync(path) && Date.now() < deadline) {
        Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 20);
    }
    assert.equal(existsSync(path), true, `timed out waiting for ${path}`);
}

function makeLauncherFixture(name) {
    const root = join(tempRoot, name);
    const home = join(root, "home");
    const runtimeRoot = join(root, "runtime");
    const captureDir = join(root, "captures");
    const secretsDir = join(root, "secrets");
    const mockBin = join(root, "bin");
    const hermesVenv = join(root, "hermes-venv");
    const hermesSrc = join(root, "hermes-src");
    const envFile = join(secretsDir, "product.env");
    const secretFile = join(secretsDir, "operator-password");
    const credentialsFile = join(secretsDir, "cloudflared.json");
    const dockerLog = join(root, "docker.log");
    const dockerEnvLog = join(root, "docker-env.log");
    const preflightEnvLog = join(root, "preflight-env.log");

    for (const dir of [root, home, runtimeRoot, captureDir, secretsDir, mockBin, hermesVenv, hermesSrc]) {
        mkdirSync(dir, { recursive: true, mode: 0o700 });
        chmodSync(dir, 0o700);
    }
    mkdirSync(join(root, "ops/lib"), { recursive: true });
    mkdirSync(join(root, "projects/shinrai/agents/runtime"), { recursive: true });
    mkdirSync(join(root, "projects/shinrai/agents/hermes"), { recursive: true });
    mkdirSync(join(root, "deploy/product"), { recursive: true });
    mkdirSync(join(hermesVenv, "bin"), { recursive: true });

    copyTracked(helper, join(root, "ops/lib/ws-product-env.sh"), 0o644);
    copyTracked(composeFile, join(root, "deploy/product/docker-compose.yml"), 0o644);
    writeExecutable(
        join(root, "ops/campus-doctor.sh"),
        `#!/usr/bin/env bash
/usr/bin/env | /usr/bin/sort > ${shellQuote(preflightEnvLog)}
exit 0
`,
    );
    writeExecutable(join(root, "ops/ws-product-smoke.sh"), "#!/usr/bin/env bash\nexit 0\n");
    writeExecutable(join(hermesVenv, "bin/python"), "#!/usr/bin/env bash\nexit 0\n");
    writeFileSync(join(hermesSrc, ".sync-stamp"), "fixture\n");

    writeExecutable(
        join(root, "projects/shinrai/agents/runtime/mk-home.sh"),
        `#!/usr/bin/env bash
set -euo pipefail
label="$(basename "$1")"
/usr/bin/env | /usr/bin/sort > ${shellQuote(captureDir)}/"mk-home-$label.env"
printf '%s\n' "$@" > ${shellQuote(captureDir)}/"mk-home-$label.args"
IFS= read -r api_key <&3
IFS= read -r moat_secret <&4
IFS= read -r service_key <&5
printf 'api=%s\nmoat=%s\nservice=%s\n' "$api_key" "$moat_secret" "$service_key" > ${shellQuote(captureDir)}/"mk-home-$label.fds"
mkdir -p "$1"
printf 'API_SERVER_PORT=%s\n' "$4" > "$1/.env"
printf '%s\n' "\${api_key:-fixture-key-$4}"
`,
    );
    writeExecutable(
        join(root, "projects/shinrai/agents/runtime/run-api-server.sh"),
        `#!/usr/bin/env bash
set -euo pipefail
label="$(basename "$1")"
/usr/bin/env | /usr/bin/sort > ${shellQuote(captureDir)}/"$label.env"
printf '%s\n' "$@" > ${shellQuote(captureDir)}/"$label.args"
`,
    );

    writeExecutable(join(mockBin, "sudo"), "#!/usr/bin/env bash\nexit 0\n");
    writeExecutable(join(mockBin, "pkill"), "#!/usr/bin/env bash\nexit 0\n");
    writeExecutable(join(mockBin, "pgrep"), "#!/usr/bin/env bash\nexit 1\n");
    writeExecutable(join(mockBin, "sleep"), "#!/usr/bin/env bash\n/bin/sleep 0.05\n");
    writeExecutable(join(mockBin, "setsid"), "#!/usr/bin/env bash\nexec \"$@\"\n");
    writeExecutable(
        join(mockBin, "ss"),
        `#!/usr/bin/env bash
for port in 8801 8802 8803 8804 8004; do
  printf 'LISTEN 0 128 172.17.0.1:%s 0.0.0.0:*\n' "$port"
done
`,
    );
    writeExecutable(
        join(mockBin, "curl"),
        `#!/usr/bin/env bash
set -u
url="\${!#}"
case "$url" in
  */models) exit 0 ;;
  *:8801/health) label=corporate ;;
  *:8802/health) label=education ;;
  *:8803/health) label=corporate-fast ;;
  *:8804/health) label=education-fast ;;
  */v1/runs) printf '202'; exit 0 ;;
  *) exit 0 ;;
esac
if [[ -f ${shellQuote(captureDir)}/"$label.env" ]]; then
  printf '{"status":"ok"}'
  exit 0
fi
exit 1
`,
    );
    writeExecutable(
        join(mockBin, "docker"),
        `#!/usr/bin/env bash
printf '%s\n' "$*" >> ${shellQuote(dockerLog)}
printf '%s\n' '---' >> ${shellQuote(dockerEnvLog)}
/usr/bin/env | /usr/bin/sort >> ${shellQuote(dockerEnvLog)}
if [[ "\${1:-}" == exec ]]; then exit 1; fi
exit 0
`,
    );

    writePrivate(secretFile, sentinelPassword);
    writePrivate(credentialsFile, "{}\n");
    writePrivate(
        envFile,
        [
            "SHINRAI_OPERATOR_BOOTSTRAP_EMAIL=operator@example.test",
            `SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE=${secretFile}`,
            ...Object.entries(sensitiveRuntimeEnv)
                .filter(([key]) => key !== "SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD")
                .map(([key, value]) => `${key}=${value}`),
            `CLOUDFLARED_CREDENTIALS_FILE=${credentialsFile}`,
            "GOOGLE_OAUTH_REDIRECT_URI=https://example.test/oauth/callback",
            "SHINRAI_GENIUS_URL=http://127.0.0.1:8003/v1",
            "SHINRAI_FASTLANE_URL=http://127.0.0.1:8004/v1",
            "SHINRAI_SEARXNG_URL=http://127.0.0.1:8230",
            "SHINRAI_GENIUS_MODEL=shinrai-genius",
            "SHINRAI_FASTLANE_MODEL=shinrai-fast",
        ].join("\n") + "\n",
    );

    return {
        root,
        home,
        runtimeRoot,
        captureDir,
        mockBin,
        hermesVenv,
        hermesSrc,
        envFile,
        secretFile,
        credentialsFile,
        dockerLog,
        dockerEnvLog,
        preflightEnvLog,
    };
}

function runLauncher(script, fixture, extraEnv = {}) {
    return spawnSync("/bin/bash", [script], {
        cwd: fixture.root,
        encoding: "utf8",
        timeout: 15000,
        env: {
            HOME: fixture.home,
            PATH: `${fixture.mockBin}:/usr/bin:/bin`,
            LANG: "C.UTF-8",
            SHINRAI_WS_ROOT: fixture.root,
            SHINRAI_PRODUCT_ENV: fixture.envFile,
            SHINRAI_RUNTIME_ROOT: fixture.runtimeRoot,
            SHINRAI_HERMES_VENV: fixture.hermesVenv,
            SHINRAI_HERMES_SRC: fixture.hermesSrc,
            SHINRAI_SKIP_GIT_PULL: "1",
            SHINRAI_SKIP_QWOPUS: "1",
            ...sensitiveRuntimeEnv,
            SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE: fixture.secretFile,
            CLOUDFLARED_CREDENTIALS_FILE: fixture.credentialsFile,
            ...extraEnv,
        },
    });
}

function assertCapturedRuntimeEnv(fixture, labels, extraAllowed = []) {
    const allowed = new Set([
        "HOME",
        "PATH",
        "LANG",
        "SHINRAI_HERMES_VENV",
        "HERMES_REDACT_SECRETS",
        "SEARXNG_URL",
        "SHINRAI_FASTLANE_URL",
        "SHINRAI_GENIUS_MODEL",
        "SHINRAI_FASTLANE_MODEL",
        "PWD",
        "SHLVL",
        "_",
        ...extraAllowed,
    ]);
    for (const label of labels) {
        const capture = join(fixture.captureDir, `${label}.env`);
        waitForFile(capture);
        const text = readFileSync(capture, "utf8");
        const names = text.trim().split("\n").map((line) => line.slice(0, line.indexOf("=")));
        for (const name of names) assert.equal(allowed.has(name), true, `${label} inherited unexpected ${name}`);
        for (const [name, value] of Object.entries(sensitiveRuntimeEnv)) {
            assert.equal(names.includes(name), false, `${label} inherited ${name}`);
            assert.equal(text.includes(value), false, `${label} inherited sentinel ${value}`);
        }
        assert.equal(text.includes(fixture.secretFile), false, `${label} inherited bootstrap path`);
        assert.match(text, /^HERMES_REDACT_SECRETS=true$/m);
        assert.match(text, /^SHINRAI_HERMES_VENV=/m);
    }
}

function assertNoSensitiveText(text, label, fixture) {
    assert.equal(text.includes(sentinelPassword), false, `${label} exposed bootstrap password`);
    for (const value of Object.values(sensitiveRuntimeEnv)) {
        assert.equal(text.includes(value), false, `${label} exposed sentinel ${value}`);
    }
    if (fixture) {
        assert.equal(text.includes(fixture.secretFile), false, `${label} exposed bootstrap secret path`);
    }
}

function assertCapturedRuntimeArgs(fixture, labels) {
    for (const label of labels) {
        const args = readFileSync(join(fixture.captureDir, `${label}.args`), "utf8");
        assertNoSensitiveText(args, `${label} argv`, fixture);
    }
}

function assertMkHomeFdHandoff(fixture, labels) {
    for (const label of labels) {
        const args = readFileSync(join(fixture.captureDir, `mk-home-${label}.args`), "utf8");
        assertNoSensitiveText(args, `mk-home ${label} argv`, fixture);
        const fdCapture = readFileSync(join(fixture.captureDir, `mk-home-${label}.fds`), "utf8");
        assert.match(fdCapture, /^moat=moat-secret-sentinel$/m);
        assert.match(fdCapture, /^service=runtime-service-key-sentinel$/m);
        const keyName = `RUNTIME_KEY_${label.replaceAll("-", "_").toUpperCase()}`;
        assert.match(fdCapture, new RegExp(`^api=${sensitiveRuntimeEnv[keyName]}$`, "m"));
    }
}

function assertDockerChildrenClean(fixture) {
    const text = readFileSync(fixture.dockerEnvLog, "utf8");
    assertNoSensitiveText(text, "docker inherited environment", undefined);
    for (const name of Object.keys(sensitiveRuntimeEnv)) {
        assert.doesNotMatch(text, new RegExp(`^${name}=`, "m"), `docker inherited ${name}`);
    }
}

function assertPreflightChildClean(fixture) {
    const text = readFileSync(fixture.preflightEnvLog, "utf8");
    assertNoSensitiveText(text, "deploy preflight inherited environment", fixture);
    for (const name of Object.keys(sensitiveRuntimeEnv)) {
        assert.doesNotMatch(text, new RegExp(`^${name}=`, "m"), `deploy preflight inherited ${name}`);
    }
}

function readEnvAssignments(path) {
    return Object.fromEntries(
        readFileSync(path, "utf8")
            .split("\n")
            .filter((line) => /^[A-Za-z_][A-Za-z0-9_]*=/.test(line))
            .map((line) => {
                const index = line.indexOf("=");
                return [line.slice(0, index), line.slice(index + 1)];
            }),
    );
}

function runHelper(script, extraEnv = {}) {
    return spawnSync("/bin/bash", ["-c", `source "$1"\n${script}`, "bash", helper], {
        cwd: repo,
        encoding: "utf8",
        env: { ...process.env, ...extraEnv },
    });
}

before(() => {
    tempRoot = realpathSync(mkdtempSync(join(tmpdir(), "shinrai-core-auth-boundary-")));
    chmodSync(tempRoot, 0o700);
});

after(() => {
    rmSync(tempRoot, { recursive: true, force: true });
});

test("private product env and bounded bootstrap secret pass the production validator", () => {
    const dir = join(tempRoot, "valid");
    mkdirSync(dir, { mode: 0o700 });
    const envFile = join(dir, "product.env");
    const secretFile = join(dir, "operator-password");
    writePrivate(envFile, "SHINRAI_OPERATOR_BOOTSTRAP_EMAIL=operator@example.test\n");
    writePrivate(secretFile, sentinelPassword);

    const result = runHelper(`shinrai_validate_product_env "${envFile}"\nshinrai_validate_bootstrap_secret "${secretFile}"`);
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout, "");
});

test("unsafe modes, symlinks, writable parents, and oversized secrets are rejected", () => {
    const dir = join(tempRoot, "unsafe");
    mkdirSync(dir, { mode: 0o700 });
    const envFile = join(dir, "product.env");
    const secretFile = join(dir, "operator-password");
    writePrivate(envFile, "A=1\n", 0o644);
    writePrivate(secretFile, sentinelPassword);

    let result = runHelper(`shinrai_validate_product_env "${envFile}"`);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /mode must be exactly 0600/);

    chmodSync(envFile, 0o600);
    const secretLink = join(dir, "operator-password-link");
    symlinkSync(secretFile, secretLink);
    result = runHelper(`shinrai_validate_bootstrap_secret "${secretLink}"`);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /must not be a symlink/);

    writePrivate(secretFile, "x".repeat(257));
    result = runHelper(`shinrai_validate_bootstrap_secret "${secretFile}"`);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /between 32 and 256 bytes/);

    const writableDir = join(tempRoot, "writable-parent");
    mkdirSync(writableDir, { mode: 0o777 });
    chmodSync(writableDir, 0o777);
    const nestedEnv = join(writableDir, "product.env");
    writePrivate(nestedEnv, "A=1\n");
    result = runHelper(`shinrai_validate_product_env "${nestedEnv}"`);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /parent is group\/other writable/);

    const trustedTarget = join(tempRoot, "trusted-target");
    mkdirSync(trustedTarget, { mode: 0o700 });
    const parentLink = join(tempRoot, "parent-link");
    symlinkSync(trustedTarget, parentLink);
    const linkedEnv = join(parentLink, "product.env");
    writePrivate(join(trustedTarget, "product.env"), "A=1\n");
    result = runHelper(`shinrai_validate_product_env "${linkedEnv}"`);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /must not traverse a symlink or non-canonical parent/);
});

test("runtime child environment is behavioral allowlist, not inherited product env", () => {
    const sensitive = {
        SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD: sentinelPassword,
        SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE: "/operator/secret/path",
        SUPABASE_JWT_SECRET: "jwt-secret-sentinel",
        SHINRAI_MOAT_SECRET: "moat-secret-sentinel",
        GOOGLE_OAUTH_CLIENT_ID: "oauth-id-sentinel",
        GOOGLE_OAUTH_CLIENT_SECRET: "oauth-secret-sentinel",
        EMAIL_PASSWORD: "mail-secret-sentinel",
        IMAP_PASSWORD: "imap-secret-sentinel",
        SMTP_PASSWORD: "smtp-secret-sentinel",
        CLOUDFLARED_TUNNEL_TOKEN: "tunnel-secret-sentinel",
        SHINRAI_RUNTIME_SERVICE_KEY: "runtime-key-sentinel",
        RUNTIME_KEY_CORPORATE: "gateway-key-sentinel",
    };
    const script = [
        `HOME="${tempRoot}"`,
        'SHINRAI_HERMES_VENV="/runtime/hermes-venv"',
        'SEARXNG_URL="http://127.0.0.1:8230"',
        'SHINRAI_FASTLANE_URL="http://127.0.0.1:8004/v1"',
        'SHINRAI_GENIUS_MODEL="shinrai-genius"',
        'SHINRAI_FASTLANE_MODEL="shinrai-fast"',
        "shinrai_build_runtime_child_env",
        'env -i "${SHINRAI_RUNTIME_CHILD_ENV[@]}" env',
    ].join("\n");
    const result = runHelper(script, sensitive);
    assert.equal(result.status, 0, result.stderr);
    const child = Object.fromEntries(
        result.stdout.trim().split("\n").map((line) => {
            const index = line.indexOf("=");
            return [line.slice(0, index), line.slice(index + 1)];
        }),
    );

    assert.equal(child.SHINRAI_HERMES_VENV, "/runtime/hermes-venv");
    assert.equal(child.SEARXNG_URL, "http://127.0.0.1:8230");
    assert.equal(child.SHINRAI_FASTLANE_URL, "http://127.0.0.1:8004/v1");
    assert.equal(child.SHINRAI_GENIUS_MODEL, "shinrai-genius");
    assert.equal(child.SHINRAI_FASTLANE_MODEL, "shinrai-fast");
    assert.equal(child.HERMES_REDACT_SECRETS, "true");
    for (const name of Object.keys(sensitive)) assert.equal(name in child, false, `${name} leaked to runtime child`);
    for (const value of Object.values(sensitive)) assert.equal(result.stdout.includes(value), false, `${value} leaked`);
});

test("entry-point inventory covers every Core Compose and Hermes launcher", () => {
    const rootShellScripts = readdirSync(join(repo, "ops"), { withFileTypes: true })
        .filter((entry) => entry.isFile() && entry.name.endsWith(".sh"))
        .map((entry) => ({ name: entry.name, source: readFileSync(join(repo, "ops", entry.name), "utf8") }));
    const coreEntryPoints = rootShellScripts
        .filter(({ source }) => source.includes("shinrai_core_compose"))
        .map(({ name }) => name)
        .sort();
    const runtimeEntryPoints = rootShellScripts
        .filter(({ source }) => source.includes("SHINRAI_RUNTIME_CHILD_ENV") || source.includes("SHINRAI_RUNTIME_CONTROL_ENV"))
        .map(({ name }) => name)
        .sort();

    assert.deepEqual(coreEntryPoints, [
        "ws-fix-be-env.sh",
        "ws-hot-deploy-be-fe.sh",
        "ws-product-deploy.sh",
        "ws-runtime-resync.sh",
    ]);
    assert.deepEqual(runtimeEntryPoints, [
        "ws-product-deploy.sh",
        "ws-runtime-bind-all-fix.sh",
        "ws-runtime-restart.sh",
        "ws-runtime-resync.sh",
    ]);
});

test("every Hermes launcher uses a clean child or control allowlist", () => {
    for (const script of [deployScript, resyncScript, restartScript, bindAllScript]) {
        const source = readFileSync(script, "utf8");
        assert.match(source, /source "\$SCRIPT_DIR\/lib\/ws-product-env\.sh"/);
        assert.match(source, /SHINRAI_RUNTIME_(?:CHILD|CONTROL)_ENV/);
        assert.match(source, /env -i "\$\{SHINRAI_RUNTIME_(?:CHILD|CONTROL)_ENV\[@\]\}"/);
        assert.doesNotMatch(source, /\bset -a\b/);
        assert.doesNotMatch(source, /env SHINRAI_HERMES_VENV=/);
    }
    assert.doesNotMatch(readFileSync(deployScript, "utf8"), /SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD(?!_FILE)/);
});

test("every launch and recreate entry point scrubs ambient secrets before its first subprocess", () => {
    const entryPoints = new Set([
        deployScript,
        hotDeployScript,
        resyncScript,
        restartScript,
        bindAllScript,
        fixBeEnvScript,
    ]);
    for (const script of entryPoints) {
        const source = readFileSync(script, "utf8");
        const scrub = source.indexOf("shinrai_unexport_sensitive_variables");
        const firstSubprocess = source.indexOf('SCRIPT_DIR="$(cd');
        assert.ok(scrub >= 0, `${script} does not scrub ambient secrets`);
        assert.ok(firstSubprocess < 0 || scrub < firstSubprocess, `${script} spawns before scrubbing ambient secrets`);
    }
});

test("mk-home accepts secrets only on fixed file descriptors", () => {
    const source = readFileSync(mkHomeScript, "utf8");
    assert.match(source, /read -r API_KEY <&3/);
    assert.match(source, /read -r MOAT_SECRET <&4/);
    assert.match(source, /read -r SERVICE_KEY <&5/);
    assert.doesNotMatch(source, /\$\{6|\$\{7|\$\{8|MOAT_SECRET:-|SHINRAI_RUNTIME_SERVICE_KEY:-/);

    for (const script of [deployScript, resyncScript]) {
        const launcher = readFileSync(script, "utf8");
        assert.match(launcher, /3<<<.*4<<<.*5<<</s);
        assert.doesNotMatch(launcher, /sed -i[^\n]*(?:RUNTIME_KEY|JWT_SECRET|MOAT_SECRET|SERVICE_KEY)/);
        assert.doesNotMatch(launcher, /-H "Authorization: Bearer \$/);
    }
});

test("real mk-home consumes protected FD files and writes one isolated 0600 home", () => {
    const root = join(tempRoot, "real-mk-home");
    const home = join(root, "home");
    const apiFile = join(root, "api-key");
    const moatFile = join(root, "moat-key");
    const serviceFile = join(root, "service-key");
    mkdirSync(root, { mode: 0o700 });
    const apiKey = "runtime-api-key-from-protected-fd";
    const moatKey = "runtime-moat-key-from-protected-fd";
    const serviceKey = "runtime-service-key-from-protected-fd";
    writePrivate(apiFile, apiKey);
    writePrivate(moatFile, moatKey);
    writePrivate(serviceFile, serviceKey);

    const result = spawnSync(
        "/bin/bash",
        [
            "-c",
            'exec /bin/bash "$1" "$2" "$3" "$4" "$5" "$6" 3<"$7" 4<"$8" 5<"$9"',
            "bash",
            mkHomeScript,
            home,
            "corporate",
            "http://127.0.0.1:8003/v1",
            "8899",
            "shinrai-genius",
            apiFile,
            moatFile,
            serviceFile,
        ],
        {
            cwd: repo,
            encoding: "utf8",
            env: {
                HOME: root,
                PATH: process.env.PATH ?? "/usr/local/bin:/usr/bin:/bin",
                LANG: "C.UTF-8",
                SHINRAI_RUNTIME_BIND_HOST: "127.0.0.1",
            },
        },
    );
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    assert.equal(result.stdout.trim(), apiKey);
    const runtimeEnv = readFileSync(join(home, ".env"), "utf8");
    assert.match(runtimeEnv, /^API_SERVER_HOST=127\.0\.0\.1$/m);
    assert.match(runtimeEnv, new RegExp(`^API_SERVER_KEY=${apiKey}$`, "m"));
    assert.match(runtimeEnv, new RegExp(`^MOAT_SECRET=${moatKey}$`, "m"));
    assert.match(runtimeEnv, new RegExp(`^SHINRAI_RUNTIME_SERVICE_KEY=${serviceKey}$`, "m"));
    assert.equal(statSync(join(home, ".env")).mode & 0o777, 0o600);
    assertNoSensitiveText(result.stderr, "mk-home stderr", undefined);
});

test("deploy launcher spawns Hermes with no product or caller sentinels", () => {
    const fixture = makeLauncherFixture("deploy-launcher");
    const script = join(fixture.root, "ops/ws-product-deploy.sh");
    copyTracked(deployScript, script);

    const result = runLauncher(script, fixture);
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    assertCapturedRuntimeEnv(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
    assertCapturedRuntimeEnv(
        fixture,
        ["mk-home-corporate", "mk-home-education", "mk-home-corporate-fast", "mk-home-education-fast"],
        ["SHINRAI_RUNTIME_BIND_HOST", "SHINRAI_CORE_INTERNAL_URL"],
    );
    assertCapturedRuntimeArgs(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
    assertMkHomeFdHandoff(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
    assertPreflightChildClean(fixture);
    assertDockerChildrenClean(fixture);

    const dockerCalls = readFileSync(fixture.dockerLog, "utf8");
    assert.match(dockerCalls, /compose .* up -d --force-recreate --no-deps core-be/);
    assert.doesNotMatch(dockerCalls, /^run\b/m);
});

test("deploy mints missing secrets without exposing generated values to argv or child env", () => {
    const fixture = makeLauncherFixture("deploy-secret-mint");
    const script = join(fixture.root, "ops/ws-product-deploy.sh");
    copyTracked(deployScript, script);
    const current = readEnvAssignments(fixture.envFile);
    current.SUPABASE_JWT_SECRET = "change-me-jwt-secret-min-32-chars";
    current.SHINRAI_MOAT_SECRET = "change-me-moat-secret-32bytes-minimum!!";
    current.SHINRAI_RUNTIME_SERVICE_KEY = "change-me-runtime-service-key-32min!!";
    for (const name of Object.keys(current)) {
        if (name.startsWith("RUNTIME_KEY_")) delete current[name];
    }
    writePrivate(
        fixture.envFile,
        `${Object.entries(current).map(([name, value]) => `${name}=${value}`).join("\n")}\n`,
    );

    const result = runLauncher(script, fixture);
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    const persisted = readEnvAssignments(fixture.envFile);
    const generatedNames = [
        "SUPABASE_JWT_SECRET",
        "SHINRAI_MOAT_SECRET",
        "SHINRAI_RUNTIME_SERVICE_KEY",
        "RUNTIME_KEY_CORPORATE",
        "RUNTIME_KEY_EDUCATION",
        "RUNTIME_KEY_CORPORATE_FAST",
        "RUNTIME_KEY_EDUCATION_FAST",
    ];
    const generatedValues = generatedNames.map((name) => persisted[name]);
    for (const name of generatedNames) {
        assert.ok(persisted[name]?.length >= 16, `${name} was not persisted as a generated secret`);
    }

    const exposedSurfaces = [
        readFileSync(fixture.dockerEnvLog, "utf8"),
        ...["corporate", "education", "corporate-fast", "education-fast"].flatMap((label) => [
            readFileSync(join(fixture.captureDir, `${label}.args`), "utf8"),
            readFileSync(join(fixture.captureDir, `${label}.env`), "utf8"),
            readFileSync(join(fixture.captureDir, `mk-home-${label}.args`), "utf8"),
            readFileSync(join(fixture.captureDir, `mk-home-${label}.env`), "utf8"),
        ]),
    ].join("\n");
    for (const value of generatedValues) {
        assert.equal(exposedSurfaces.includes(value), false, `generated secret leaked outside protected FD/file handoff`);
    }
});

test("resync launcher spawns Hermes with no product or caller sentinels", () => {
    const fixture = makeLauncherFixture("resync-launcher");
    const script = join(fixture.root, "ops/ws-runtime-resync.sh");
    copyTracked(resyncScript, script);

    const result = runLauncher(script, fixture);
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    assertCapturedRuntimeEnv(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
    assertCapturedRuntimeEnv(
        fixture,
        ["mk-home-corporate", "mk-home-education", "mk-home-corporate-fast", "mk-home-education-fast"],
        ["SHINRAI_RUNTIME_BIND_HOST", "SHINRAI_CORE_INTERNAL_URL"],
    );
    assertCapturedRuntimeArgs(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
    assertMkHomeFdHandoff(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
    assertDockerChildrenClean(fixture);

    const dockerCalls = readFileSync(fixture.dockerLog, "utf8");
    assert.match(dockerCalls, /compose .* up -d --force-recreate --no-deps core-be/);
    assert.doesNotMatch(dockerCalls, /^run\b/m);
});

test("restart fallback spawns Hermes with no caller sentinels", () => {
    const fixture = makeLauncherFixture("restart-launcher");
    const script = join(fixture.root, "ops/ws-runtime-restart.sh");
    copyTracked(restartScript, script);
    for (const label of ["corporate", "education", "corporate-fast", "education-fast"]) {
        const home = join(fixture.runtimeRoot, label);
        mkdirSync(home, { recursive: true });
        writePrivate(join(home, ".env"), "API_SERVER_ENABLED=true\n");
    }

    const result = runLauncher(script, fixture);
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    assertCapturedRuntimeEnv(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
    assertCapturedRuntimeArgs(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
});

test("bind-all wrapper delegates through a clean control environment", () => {
    const fixture = makeLauncherFixture("bind-all-launcher");
    copyTracked(bindAllScript, join(fixture.root, "ops/ws-runtime-bind-all-fix.sh"));
    copyTracked(resyncScript, join(fixture.root, "ops/ws-runtime-resync.sh"));

    const result = runLauncher(join(fixture.root, "ops/ws-runtime-bind-all-fix.sh"), fixture);
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    assertCapturedRuntimeEnv(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
    assertMkHomeFdHandoff(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
    assertDockerChildrenClean(fixture);
});

test("hot deploy validates custody and runs Core only through clean Compose", () => {
    const fixture = makeLauncherFixture("hot-deploy-launcher");
    const script = join(fixture.root, "ops/ws-hot-deploy-be-fe.sh");
    copyTracked(hotDeployScript, script);

    const result = runLauncher(script, fixture);
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    const dockerCalls = readFileSync(fixture.dockerLog, "utf8");
    assert.match(dockerCalls, /compose .* build core-be/);
    assert.match(dockerCalls, /compose .* build --no-cache core-fe/);
    assert.match(dockerCalls, /compose .* up -d --force-recreate core-be core-fe/);
    assertDockerChildrenClean(fixture);
});

test("every Core Compose entry point rejects unsafe env and bootstrap files before Docker", () => {
    const entryPoints = [deployScript, hotDeployScript, resyncScript, fixBeEnvScript];
    for (const sourceScript of entryPoints) {
        const name = sourceScript.split("/").at(-1);

        const unsafeEnv = makeLauncherFixture(`unsafe-env-${name}`);
        const unsafeEnvScript = join(unsafeEnv.root, "ops", name);
        copyTracked(sourceScript, unsafeEnvScript);
        chmodSync(unsafeEnv.envFile, 0o644);
        let result = runLauncher(unsafeEnvScript, unsafeEnv);
        assert.notEqual(result.status, 0, `${name} accepted an unsafe product.env`);
        assert.match(result.stderr, /mode must be exactly 0600/);
        assert.equal(existsSync(unsafeEnv.dockerLog), false, `${name} reached Docker before env validation`);

        const unsafeBootstrap = makeLauncherFixture(`unsafe-bootstrap-${name}`);
        const unsafeBootstrapScript = join(unsafeBootstrap.root, "ops", name);
        copyTracked(sourceScript, unsafeBootstrapScript);
        chmodSync(unsafeBootstrap.secretFile, 0o644);
        result = runLauncher(unsafeBootstrapScript, unsafeBootstrap);
        assert.notEqual(result.status, 0, `${name} accepted an unsafe bootstrap file`);
        assert.match(result.stderr, /mode must be exactly 0600/);
        assert.equal(existsSync(unsafeBootstrap.dockerLog), false, `${name} reached Docker before bootstrap validation`);
    }
});

test("legacy BE env fixer is a validated Compose-only wrapper", () => {
    const fixture = makeLauncherFixture("fix-be-env");
    const script = join(fixture.root, "ops/ws-fix-be-env.sh");
    copyTracked(fixBeEnvScript, script, 0o644);
    symlinkSync(process.execPath, join(fixture.mockBin, "node"));
    const mounts = JSON.stringify([
        {
            Type: "bind",
            Source: fixture.secretFile,
            Destination: "/run/secrets/operator-bootstrap-password",
            RW: false,
        },
    ]);
    writeExecutable(
        join(fixture.mockBin, "docker"),
        `#!/usr/bin/env bash
printf '%s\n' "$*" >> ${shellQuote(fixture.dockerLog)}
if [[ "\${1:-}" == inspect ]]; then
  printf '%s\n' ${shellQuote(mounts)}
fi
exit 0
`,
    );

    const result = runLauncher(script, fixture);
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    assert.match(result.stdout, /one read-only operator bootstrap mount/);

    const dockerCalls = readFileSync(fixture.dockerLog, "utf8");
    assert.match(dockerCalls, /compose version/);
    assert.match(dockerCalls, /compose .* config --quiet/);
    assert.match(dockerCalls, /compose .* up -d --force-recreate --no-deps core-be/);
    assert.match(dockerCalls, /inspect shinrai-core-be/);
    assert.doesNotMatch(dockerCalls, /^(run|stop|rm)\b/m);

    const source = readFileSync(fixBeEnvScript, "utf8");
    assert.match(source, /shinrai_load_core_compose_contract/);
    assert.match(source, /shinrai_core_compose/);
    assert.match(source, /docs\/AUTH-BOOTSTRAP\.md/);
    assert.doesNotMatch(source, /\bdocker (run|stop|rm)\b/);
});

test("Compose fails without a secret path and renders only the Core BE file mount", () => {
    const dir = join(tempRoot, "compose");
    mkdirSync(dir, { mode: 0o700 });
    const secretFile = join(dir, "operator-password");
    const credentialsFile = join(dir, "cloudflared.json");
    const envFile = join(dir, "product.env");
    const incompleteEnv = join(dir, "incomplete.env");
    writePrivate(secretFile, sentinelPassword);
    writePrivate(credentialsFile, "{}\n");
    const common = [
        "SHINRAI_OPERATOR_BOOTSTRAP_EMAIL=operator@example.test",
        `SUPABASE_JWT_SECRET=${"j".repeat(48)}`,
        `SHINRAI_MOAT_SECRET=${"m".repeat(48)}`,
        `SHINRAI_RUNTIME_SERVICE_KEY=${"r".repeat(48)}`,
        `RUNTIME_KEY_CORPORATE=${"c".repeat(48)}`,
        `RUNTIME_KEY_EDUCATION=${"e".repeat(48)}`,
        `CLOUDFLARED_CREDENTIALS_FILE=${credentialsFile}`,
    ];
    writePrivate(incompleteEnv, `${common.join("\n")}\n`);
    writePrivate(envFile, `${common.join("\n")}\nSHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE=${secretFile}\n`);

    const cleanProcessEnv = {
        HOME: process.env.HOME ?? tempRoot,
        PATH: process.env.PATH ?? "/usr/local/bin:/usr/bin:/bin",
    };
    const failed = spawnSync(
        "docker",
        ["compose", "--env-file", incompleteEnv, "-f", composeFile, "config", "--format", "json"],
        { cwd: repo, encoding: "utf8", env: cleanProcessEnv },
    );
    assert.notEqual(failed.status, 0);
    assert.match(`${failed.stdout}${failed.stderr}`, /SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE/);

    const renderedText = execFileSync(
        "docker",
        ["compose", "--env-file", envFile, "-f", composeFile, "config", "--format", "json"],
        { cwd: repo, encoding: "utf8", env: cleanProcessEnv },
    );
    assert.equal(renderedText.includes(sentinelPassword), false);
    const rendered = JSON.parse(renderedText);
    const coreBe = rendered.services["core-be"];
    const coreFe = rendered.services["core-fe"];
    assert.equal(coreBe.environment.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE, "/run/secrets/operator-bootstrap-password");
    assert.equal("SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD" in coreBe.environment, false);
    assert.equal("SUPABASE_JWT_SECRET" in coreFe.environment, false);
    const secretMount = coreBe.volumes.find((volume) => volume.target === "/run/secrets/operator-bootstrap-password");
    assert.deepEqual(
        { source: secretMount.source, read_only: secretMount.read_only, bind: secretMount.bind },
        { source: secretFile, read_only: true, bind: { create_host_path: false } },
    );
    for (const [serviceName, service] of Object.entries(rendered.services)) {
        if (serviceName === "core-be") continue;
        assert.equal(JSON.stringify(service).includes("operator-bootstrap-password"), false, `${serviceName} received secret mount`);
    }

    const inspectFixture = [{
        Config: { Env: Object.entries(coreBe.environment).map(([key, value]) => `${key}=${value}`) },
        Mounts: coreBe.volumes,
    }];
    const inspectJson = JSON.stringify(inspectFixture);
    assert.equal(inspectJson.includes(sentinelPassword), false);
    assert.equal(inspectJson.includes("SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD="), false);

    const frontendInspectFixture = [{
        Config: { Env: Object.entries(coreFe.environment).map(([key, value]) => `${key}=${value}`) },
        Mounts: coreFe.volumes ?? [],
    }];
    const frontendInspectJson = JSON.stringify(frontendInspectFixture);
    assert.equal(frontendInspectJson.includes("SUPABASE_JWT_SECRET"), false);
});

test("tracked deployment config contains no static bootstrap password", () => {
    const compose = readFileSync(composeFile, "utf8");
    const example = readFileSync(envExample, "utf8");
    assert.doesNotMatch(compose, /SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD:/);
    assert.doesNotMatch(example, /^SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD=/m);
    assert.match(example, /^SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE=/m);
    assert.equal(existsSync(join(frontendRoot, "src/app/api/dev-login/route.ts")), false);
    assert.equal(existsSync(join(frontendRoot, "src/lib/devAuth.ts")), false);
    assert.doesNotMatch(compose, /core-fe:[\s\S]*SUPABASE_JWT_SECRET/);
    assert.equal(compose.includes(sentinelPassword), false);
    assert.equal(example.includes(sentinelPassword), false);
});

test("active frontend and operator probes contain no dev-login or signing residue", () => {
    const loginPage = readFileSync(join(frontendRoot, "src/app/login/page.tsx"), "utf8");
    const frontendPackage = JSON.parse(readFileSync(join(frontendRoot, "package.json"), "utf8"));
    const i18n = readFileSync(join(frontendRoot, "src/lib/i18n.ts"), "utf8");
    const css = readFileSync(join(frontendRoot, "src/app/globals.css"), "utf8");
    for (const source of [loginPage, i18n, css]) {
        assert.doesNotMatch(source, /dev[-_ ]?login|tenant-(?:corp|edu)-0001/i);
    }
    assert.equal("jsonwebtoken" in frontendPackage.dependencies, false);
    assert.equal("@types/jsonwebtoken" in frontendPackage.devDependencies, false);

    for (const script of [capabilityScript, toolAuditScript]) {
        const source = readFileSync(script, "utf8");
        assert.match(source, /load_operator_sessions/);
        assert.doesNotMatch(source, /api\/dev-login|tenant-(?:corp|edu)-0001|SHINRAI_AUDIT_PASSWORD/);
        assert.doesNotMatch(source, /add_argument\(["']--(?:password|token)["']/);
    }
    const operatorAuth = readFileSync(operatorAuthModule, "utf8");
    assert.match(operatorAuth, /\/auth\/login/);
    assert.match(operatorAuth, /mode must be exactly 0600/);
    assert.doesNotMatch(operatorAuth, /os\.environ\.get/);
});
