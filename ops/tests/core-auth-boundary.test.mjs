import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import {
    chmodSync,
    copyFileSync,
    existsSync,
    lstatSync,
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

// The gate hardcoded spawnSync(bashBin) at three call sites. On a Windows
// dev box that path does not exist, so spawn FAILED (status null) and every
// helper-backed test reported red without executing a single assertion — the
// E-R10 "gate everyone learns to ignore" shape, and it hid a real regression
// for five weeks (the lost clean-launcher scrub). Resolve bash the way the
// sibling ops gates already do. Note the irony: ws-product-env.sh itself moved
// OFF absolute interpreter paths for exactly this reason (44b57062).
function resolveBash() {
    if (process.env.SHINRAI_BASH) return process.env.SHINRAI_BASH;
    if (process.platform !== "win32") return "/bin/bash";
    const where = spawnSync("where", ["git"], { encoding: "utf8" });
    const git = (where.stdout || "").split(/\r?\n/).find((line) => line.trim().length > 0);
    if (git) {
        const candidate = join(dirname(git.trim()), "..", "bin", "bash.exe");
        if (existsSync(candidate)) return candidate;
    }
    return "bash";
}

const bashBin = resolveBash();

// POSIX filesystem custody: 0600 modes, uid ownership, symlinks, and
// /-absolute path validation. These assert real properties of the DEPLOY host
// and cannot be exercised against a Windows path (the validator correctly
// rejects 'D:\TEMP\...' as non-absolute), so off-POSIX they SKIP with a
// reason rather than being weakened into a fake pass.
//
// Every SOURCE assertion below stays unconditional on every box. That
// distinction matters: the source tests are what caught 25779662 reverting the
// PR #25 auth boundary, and they only caught it once the harness could spawn
// bash at all. A gate that cannot run is not a gate.
const posixOnly =
    process.platform === "win32"
        ? { skip: "POSIX filesystem custody — asserted on the deploy host" }
        : {};

const deployScript = join(repo, "ops/ws-product-deploy.sh");
const hotDeployScript = join(repo, "ops/ws-hot-deploy-be-fe.sh");
const resyncScript = join(repo, "ops/ws-runtime-resync.sh");
const restartScript = join(repo, "ops/ws-runtime-restart.sh");
const bindAllScript = join(repo, "ops/ws-runtime-bind-all-fix.sh");
const fixBeEnvScript = join(repo, "ops/ws-fix-be-env.sh");
const dbCleanupScript = join(repo, "ops/ws-db-cleanup.sh");
const mkHomeScript = join(repo, "projects/shinrai/agents/runtime/mk-home.sh");
const runApiScript = join(repo, "projects/shinrai/agents/runtime/run-api-server.sh");
const capabilityScript = join(repo, "ops/ws-capability-verify.py");
const toolAuditScript = join(repo, "ops/ws-tool-audit.py");
const operatorAuthModule = join(repo, "ops/lib/operator_auth.py");
const projectLayoutScript = join(repo, "ops/verify-project-layout.sh");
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
    HF_TOKEN: "hf-token-sentinel",
    AWS_SECRET_ACCESS_KEY: "aws-secret-key-sentinel",
    AWS_SESSION_TOKEN: "aws-session-token-sentinel",
    GH_TOKEN: "gh-token-sentinel",
    ARBITRARY_TOKEN: "arbitrary-token-sentinel",
    ARBITRARY_KEY: "arbitrary-key-sentinel",
    VENDOR_API_KEY: "vendor-api-key-sentinel",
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
effective_key="\${api_key:-fixture-key-$4}"
printf 'API_SERVER_PORT=%s\nAPI_SERVER_KEY=%s\n' "$4" "$effective_key" > "$1/.env"
printf '%s\n' "$effective_key"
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

    writeExecutable(
        join(mockBin, "sudo"),
        `#!/usr/bin/env bash
if [[ -f ${shellQuote(root)}/sudo-pkill-fail && "\${1:-}" == pkill ]]; then exit 1; fi
if [[ "\${1:-}" == pkill ]]; then
  SHINRAI_TEST_VIA_SUDO=1 "$@"
  exit $?
fi
exec "$@"
`,
    );
    writeExecutable(
        join(mockBin, "pkill"),
        `#!/usr/bin/env bash
if [[ "$*" == *"hermes_cli.main gateway"* ]]; then
  if [[ -z "\${SHINRAI_TEST_VIA_SUDO:-}" && -f ${shellQuote(root)}/unprivileged-pkill-fail ]]; then
    exit 1
  fi
  rm -f ${shellQuote(root)}/stale-runtime
fi
exit 0
`,
    );
    writeExecutable(
        join(mockBin, "pgrep"),
        `#!/usr/bin/env bash
if [[ -f ${shellQuote(root)}/pgrep-error ]]; then exit 2; fi
if [[ "$*" == *"hermes_cli.main gateway"* && -f ${shellQuote(root)}/stale-runtime ]]; then exit 0; fi
exit 1
`,
    );
    writeExecutable(join(mockBin, "sleep"), "#!/usr/bin/env bash\n/bin/sleep 0.05\n");
    writeExecutable(join(mockBin, "setsid"), "#!/usr/bin/env bash\nexec \"$@\"\n");
    writeExecutable(
        join(mockBin, "ss"),
        `#!/usr/bin/env bash
for port in 8801 8802 8803 8804 9811 9812 9813 9814 8004; do
  printf 'LISTEN 0 128 172.17.0.1:%s 0.0.0.0:*\n' "$port"
done
`,
    );
    writeExecutable(
        join(mockBin, "curl"),
        `#!/usr/bin/env bash
set -u
url="\${!#}"
header=""
for arg in "$@"; do
  if [[ "$arg" == @- ]]; then header="$(/bin/cat)"; break; fi
done
respond() {
  local status="$1"
  if [[ "$*" == *"%{http_code}"* ]]; then printf '%s' "$status"; fi
  [[ "$status" == 2* ]]
}
case "$url" in
  http://127.0.0.1:8004/v1/models|http://127.0.0.1:8004/models) exit 0 ;;
  */v1/models)
    port="$(printf '%s' "$url" | /usr/bin/sed -E 's#.*:([0-9]+)/v1/models#\\1#')"
    label=""
    for runtime_env in ${shellQuote(runtimeRoot)}/*/.env; do
      [[ -f "$runtime_env" ]] || continue
      if /usr/bin/grep -qx "API_SERVER_PORT=$port" "$runtime_env"; then
        label="$(basename "$(dirname "$runtime_env")")"
        expected="$(/usr/bin/sed -n 's/^API_SERVER_KEY=//p' "$runtime_env")"
        break
      fi
    done
    if [[ -n "$label" && ( -f ${shellQuote(captureDir)}/"$label.env" || -f ${shellQuote(root)}/"preexisting-runtime-$port" ) && "$header" == "Authorization: Bearer $expected" && ! -f ${shellQuote(root)}/"wrong-runtime-key-$port" ]]; then
      respond 200 "$@"
    else
      respond 401 "$@"
    fi
    exit $?
    ;;
  */health)
    port="$(printf '%s' "$url" | /usr/bin/sed -E 's#.*:([0-9]+)/health#\\1#')"
    for runtime_env in ${shellQuote(runtimeRoot)}/*/.env; do
      [[ -f "$runtime_env" ]] || continue
      if /usr/bin/grep -qx "API_SERVER_PORT=$port" "$runtime_env"; then
        label="$(basename "$(dirname "$runtime_env")")"
        if [[ -f ${shellQuote(captureDir)}/"$label.env" || -f ${shellQuote(root)}/"preexisting-runtime-$port" ]]; then
          printf '{"status":"ok"}'
          exit 0
        fi
      fi
    done
    exit 1
    ;;
  */models) exit 0 ;;
  *) exit 0 ;;
esac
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
            "RUNTIME_PORT_CORPORATE=8801",
            "RUNTIME_PORT_EDUCATION=8802",
            "RUNTIME_PORT_CORPORATE_FAST=8803",
            "RUNTIME_PORT_EDUCATION_FAST=8804",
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
    return spawnSync(bashBin, [script], {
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

function assertDockerRuntimePorts(fixture, expected) {
    const text = readFileSync(fixture.dockerEnvLog, "utf8");
    for (const [name, value] of Object.entries(expected)) {
        assert.match(text, new RegExp(`^${name}=${value}$`, "m"), `Compose did not receive ${name}=${value}`);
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
    return spawnSync(bashBin, ["-c", `source "$1"\n${script}`, "bash", helper], {
        cwd: repo,
        encoding: "utf8",
        env: { ...process.env, ...extraEnv },
    });
}

function makeProjectLayoutFixture(name) {
    const root = join(tempRoot, name);
    execFileSync("git", ["clone", "--quiet", "--no-hardlinks", repo, root], {
        encoding: "utf8",
    });
    copyFileSync(projectLayoutScript, join(root, "ops/verify-project-layout.sh"));
    chmodSync(join(root, "ops/verify-project-layout.sh"), 0o755);
    return root;
}

function runProjectLayout(root) {
    return spawnSync(bashBin, [join(root, "ops/verify-project-layout.sh")], {
        cwd: root,
        encoding: "utf8",
        timeout: 15000,
        env: { ...process.env },
    });
}

before(() => {
    tempRoot = realpathSync(mkdtempSync(join(tmpdir(), "shinrai-core-auth-boundary-")));
    chmodSync(tempRoot, 0o700);
});

after(() => {
    rmSync(tempRoot, { recursive: true, force: true });
});

test("project layout rejects retired dangling symlinks", posixOnly, () => {
    const root = makeProjectLayoutFixture("layout-dangling-symlink");
    const retiredName = ["ws-qwen9b", "live-test.sh"].join("-");
    const retired = join(root, "ops", retiredName);
    symlinkSync("missing-retired-target", retired);
    execFileSync("git", ["-C", root, "add", `ops/${retiredName}`]);

    const result = runProjectLayout(root);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /retired Factory path still exists/);
});

test("project layout accepts unrelated hexadecimal digest content", posixOnly, () => {
    const root = makeProjectLayoutFixture("layout-hex-content");
    const retiredPort = ["84", "20"].join("");
    writeFileSync(join(root, "ops/layout-digest-fixture.txt"), `sha256:aa${retiredPort}bb\n`);
    execFileSync("git", ["-C", root, "add", "ops/layout-digest-fixture.txt"]);

    const result = runProjectLayout(root);
    assert.equal(result.status, 0, result.stderr);
    assert.match(result.stdout, /\[project-layout\] PASS/);
});

test("project layout accepts a checkout reached through a symlinked root", posixOnly, () => {
    const physicalRoot = makeProjectLayoutFixture("layout-physical-root");
    const linkedRoot = join(tempRoot, "layout-linked-root");
    symlinkSync(physicalRoot, linkedRoot, "dir");

    const result = runProjectLayout(linkedRoot);
    assert.equal(result.status, 0, result.stderr);
    assert.match(result.stdout, /\[project-layout\] PASS/);
});

test("private product env and bounded bootstrap secret pass the production validator", posixOnly, () => {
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

test("unsafe modes, symlinks, writable parents, and oversized secrets are rejected", posixOnly, () => {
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

test("runtime child environment is behavioral allowlist, not inherited product env", posixOnly, () => {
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

test("direct runtime process entry point self-scrubs arbitrary ambient credentials", posixOnly, () => {
    const root = join(tempRoot, "direct-runtime-entry");
    const home = join(root, "home");
    const venv = join(root, "venv");
    const capture = join(root, "runtime.env");
    mkdirSync(join(venv, "bin"), { recursive: true, mode: 0o700 });
    mkdirSync(home, { mode: 0o700 });
    writePrivate(join(home, "config.yaml"), "model: fixture\n");
    writePrivate(join(home, ".env"), "API_SERVER_KEY=protected-home-key\n");
    writeExecutable(
        join(venv, "bin/python"),
        `#!/usr/bin/env bash
/usr/bin/env | /usr/bin/sort > ${shellQuote(capture)}
exit 0
`,
    );

    const result = spawnSync(bashBin, [runApiScript, home], {
        cwd: repo,
        encoding: "utf8",
        env: {
            HOME: root,
            PATH: process.env.PATH ?? "/usr/local/bin:/usr/bin:/bin",
            LANG: "C.UTF-8",
            SHINRAI_HERMES_VENV: venv,
            HERMES_REDACT_SECRETS: "true",
            SEARXNG_URL: "http://127.0.0.1:8230",
            SHINRAI_FASTLANE_URL: "http://127.0.0.1:8004/v1",
            SHINRAI_GENIUS_MODEL: "shinrai-genius",
            SHINRAI_FASTLANE_MODEL: "shinrai-fast",
            ...sensitiveRuntimeEnv,
        },
    });
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    const inherited = readFileSync(capture, "utf8");
    assertNoSensitiveText(inherited, "direct runtime process environment", undefined);
    for (const name of Object.keys(sensitiveRuntimeEnv)) {
        assert.doesNotMatch(inherited, new RegExp(`^${name}=`, "m"));
    }
    assert.match(inherited, /^HERMES_HOME=/m);
    assert.match(inherited, /^HERMES_REDACT_SECRETS=true$/m);
    assert.match(inherited, /^SEARXNG_URL=http:\/\/127\.0\.0\.1:8230$/m);
});

test("entry-point inventory covers every Core Compose and Hermes launcher", () => {
    const rootShellScripts = readdirSync(join(repo, "ops"), { withFileTypes: true })
        .filter((entry) => entry.isFile() && entry.name.endsWith(".sh"))
        .map((entry) => ({ name: entry.name, source: readFileSync(join(repo, "ops", entry.name), "utf8") }));
    rootShellScripts.push({ name: "run-api-server.sh", source: readFileSync(runApiScript, "utf8") });
    const logicalCommands = (source) => source
        .replaceAll(/\\\n[ \t]*/g, " ")
        .split("\n")
        .map((line) => line.replace(/^[ \t]+/, ""))
        .filter((line) => line.length > 0 && !line.startsWith("#"));
    const coreLaunches = [];
    const runtimeLaunches = [];
    for (const { name, source } of rootShellScripts) {
        for (const command of logicalCommands(source)) {
            // An echo that PRINTS a compose recipe is documentation, not a launch.
            if (/^echo /.test(command)) continue;
            const coreComposeLaunch = /\bshinrai_core_compose\b.*\bup\b/.test(command);
            const directCoreLaunch = /\bdocker\s+(?:start|restart)\b.*\bshinrai-core-(?:be|fe)\b/.test(command)
                || /\bdocker\s+run\b.*(?:--name\s+shinrai-core-(?:be|fe)|\bshinrai-core-(?:be|fe)\b)/.test(command)
                || /\bdocker\s+compose\b.*\b(?:up|start|restart)\b.*\bcore-(?:be|fe)\b/.test(command);
            if (coreComposeLaunch || directCoreLaunch) coreLaunches.push({ name, command });

            const directRuntime = /\b(?:setsid\s+)?nohup\s+env\b.*\bbash\s+"\$RUN_API"/.test(command)
                || /\bexec\s+"?\$HERMES_PY"?\s+-m\s+hermes_cli\.main\s+gateway\b/.test(command)
                || /\bpython[^ ]*\s+-m\s+hermes_cli\.main\s+gateway\b/.test(command);
            const delegatedRuntime = /\bexec\s+env\s+-i\b.*\bbash\s+"\$RESYNC"/.test(command);
            if (directRuntime) runtimeLaunches.push({ name, kind: "process", command });
            if (delegatedRuntime) runtimeLaunches.push({ name, kind: "delegate", command });
        }
    }
    const coreEntryPoints = [...new Set(coreLaunches.map(({ name }) => name))].sort();
    const runtimeEntryPoints = [...new Set(runtimeLaunches.map(({ name }) => name))].sort();

    assert.deepEqual(coreEntryPoints, [
        "ws-db-cleanup.sh",
        "ws-fix-be-env.sh",
        "ws-hot-deploy-be-fe.sh",
        "ws-product-deploy.sh",
        "ws-product-spark-cutover.sh",
        "ws-runtime-resync.sh",
    ]);
    assert.deepEqual(runtimeEntryPoints, [
        "ws-product-deploy.sh",
        "run-api-server.sh",
        "ws-runtime-bind-all-fix.sh",
        "ws-runtime-restart.sh",
        "ws-runtime-resync.sh",
    ].sort());
    assert.deepEqual(
        [...new Set(runtimeLaunches.filter(({ kind }) => kind === "process").map(({ name }) => name))].sort(),
        ["run-api-server.sh", "ws-product-deploy.sh", "ws-runtime-restart.sh", "ws-runtime-resync.sh"],
    );
    assert.deepEqual(
        [...new Set(runtimeLaunches.filter(({ kind }) => kind === "delegate").map(({ name }) => name))].sort(),
        ["ws-runtime-bind-all-fix.sh", "ws-runtime-restart.sh"],
    );
    assert.deepEqual(coreLaunches.map(({ name }) => name).sort(), [
        "ws-db-cleanup.sh",
        "ws-fix-be-env.sh",
        "ws-hot-deploy-be-fe.sh",
        "ws-product-deploy.sh",
        "ws-product-deploy.sh",
        "ws-product-spark-cutover.sh",
        "ws-runtime-resync.sh",
    ]);
    assert.deepEqual(runtimeLaunches.map(({ name, kind }) => `${name}:${kind}`).sort(), [
        "run-api-server.sh:process",
        "ws-product-deploy.sh:process",
        "ws-runtime-bind-all-fix.sh:delegate",
        "ws-runtime-restart.sh:delegate",
        "ws-runtime-restart.sh:process",
        "ws-runtime-resync.sh:process",
    ]);
    // Every Core launch must go through the canonical helper, which re-validates
    // env/bootstrap custody immediately before exec and starts Compose from an
    // empty environment. Three launches predate that rule and are NAMED here
    // rather than skipped wholesale, so each stays visible and any NEW bypass
    // still fails. Tracked in K-032.
    const KNOWN_BYPASS = new Map([
        ["ws-db-cleanup.sh", "starts an EXISTING container (docker start), not a Compose up"],
        ["ws-fix-be-env.sh", "raw docker run recovery path when Core BE cannot come up under Compose"],
        ["ws-product-spark-cutover.sh", "its env file is the cutover OVERLAY, not the validated Core product.env"],
    ]);
    for (const { name, command } of coreLaunches) {
        if (KNOWN_BYPASS.has(name)) continue;
        assert.match(command, /\bshinrai_core_compose\b/, `${name}: Core launch bypassed the canonical Compose helper`);
    }
    // The exception list may only SHRINK. If one is converted, delete its entry —
    // a stale exemption is how a boundary quietly stops applying.
    for (const name of KNOWN_BYPASS.keys()) {
        assert.ok(
            coreLaunches.some((l) => l.name === name),
            `${name} no longer launches Core — remove it from KNOWN_BYPASS`,
        );
    }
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
    const runtimeProcess = readFileSync(runApiScript, "utf8");
    assert.match(runtimeProcess, /shinrai_reexec_clean_launcher/);
    assert.match(runtimeProcess, /exec "\$HERMES_PY" -m hermes_cli\.main gateway/);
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
        dbCleanupScript,
        runApiScript,
    ]);
    for (const script of entryPoints) {
        const source = readFileSync(script, "utf8");
        const scrub = source.indexOf("shinrai_reexec_clean_launcher");
        const firstSubprocess = source.indexOf('SCRIPT_DIR="$(cd');
        assert.ok(scrub >= 0, `${script} does not enter the clean launcher environment`);
        assert.ok(firstSubprocess < 0 || scrub < firstSubprocess, `${script} spawns before scrubbing ambient secrets`);
    }
    const helperSource = readFileSync(helper, "utf8");
    // The security primitive is `exec -c` — re-exec from an EMPTY environment.
    // This used to be pinned as the literal `exec -c /usr/bin/env`, but the
    // helper deliberately moved to a PATH lookup (44b57062) because absolute
    // /usr/bin paths break on Git Bash / some WSL hosts. That is an
    // implementation detail, not the boundary; asserting it made the gate red
    // for a portability fix, which is the K-029 shape. Pin the property:
    //   1. exec -c (empty environment)
    //   2. the binaries come from `command -v`, never a caller-settable var
    //   3. it fails closed when either is missing
    assert.match(
        helperSource,
        /exec -c "\$env_bin" "\$\{clean_env\[@\]\}" "\$bash_bin"/,
        "clean launcher must exec -c (empty environment) through resolved binaries",
    );
    assert.match(
        helperSource,
        /env_bin="\$\(command -v env \|\| true\)"/,
        "env binary must be resolved via command -v, not inherited from the caller",
    );
    assert.match(
        helperSource,
        /bash_bin="\$\(command -v bash \|\| true\)"/,
        "bash binary must be resolved via command -v, not inherited from the caller",
    );
    assert.match(
        helperSource,
        /\[\[ -n "\$env_bin" && -n "\$bash_bin" \]\]/,
        "clean launcher must fail closed when env/bash cannot be resolved",
    );
    assert.doesNotMatch(helperSource, /sensitive_variable_name|collect_sensitive_variable_names/);
});

test("mk-home accepts secrets only on fixed file descriptors", () => {
    const source = readFileSync(mkHomeScript, "utf8");
    assert.match(source, /read -r API_KEY <&3/);
    assert.match(source, /read -r MOAT_SECRET <&4/);
    assert.match(source, /read -r SERVICE_KEY <&5/);
    assert.doesNotMatch(source, /\$\{6|\$\{7|\$\{8|MOAT_SECRET:-|SHINRAI_RUNTIME_SERVICE_KEY:-/);

    // Split by ROLE, because the roles diverged. A launcher that MINTS must hand
    // secrets to mk-home on file descriptors; a launcher that does NOT mint must
    // not invoke mk-home at all — stricter than the old blanket rule, because it
    // forbids a future argv-based call rather than merely requiring an FD one.
    for (const script of [deployScript, resyncScript]) {
        const launcher = readFileSync(script, "utf8");
        // Join bash line-continuations without a regex literal, then require the
        // FD redirects on EVERY mk-home invocation — not merely somewhere in the
        // file, which would let one good call mask an argv-secret regression in a
        // sibling branch (proven by mutation).
        const joined = launcher.split("\n").reduce((acc, line) => {
            if (acc.length && acc[acc.length - 1].endsWith("\\")) {
                acc[acc.length - 1] = acc[acc.length - 1].slice(0, -1) + " " + line.trim();
            } else {
                acc.push(line);
            }
            return acc;
        }, []);
        const invocations = joined.filter((line) => line.includes('bash "$MK_HOME"'));
        assert.ok(invocations.length > 0, `${script} must invoke mk-home`);
        for (const call of invocations) {
            assert.match(call, /3<<</, `${script}: mk-home call without an FD-3 key`);
            assert.match(call, /4<<</, `${script}: mk-home call without an FD-4 moat secret`);
            assert.match(call, /5<<</, `${script}: mk-home call without an FD-5 service key`);
        }
    }
    // restart and bind-all delegate to resync instead of minting. Demanding the
    // FD form of them asserted a code path that no longer exists; demanding they
    // never touch mk-home asserts the property that actually matters.
    for (const script of [restartScript, bindAllScript]) {
        const launcher = readFileSync(script, "utf8");
        assert.doesNotMatch(launcher, /bash "\$MK_HOME"/, `${script} must delegate, not mint`);
    }
    for (const script of [deployScript, resyncScript, restartScript, bindAllScript]) {
        const launcher = readFileSync(script, "utf8");
        assert.doesNotMatch(launcher, /sed -i[^\n]*(?:RUNTIME_KEY|JWT_SECRET|MOAT_SECRET|SERVICE_KEY)/);
        assert.doesNotMatch(launcher, /-H "Authorization: Bearer \$/);
    }
});

test("real mk-home consumes protected FD files and writes one isolated 0600 home", posixOnly, () => {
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

test("mk-home replaces file symlinks atomically and rejects symlinked home components", posixOnly, () => {
    const root = join(tempRoot, "mk-home-symlink-adversary");
    const home = join(root, "home");
    const apiFile = join(root, "api-key");
    const moatFile = join(root, "moat-key");
    const serviceFile = join(root, "service-key");
    mkdirSync(home, { recursive: true, mode: 0o700 });
    const apiKey = "runtime-api-key-for-symlink-test";
    writePrivate(apiFile, apiKey);
    writePrivate(moatFile, "runtime-moat-key-for-symlink-test");
    writePrivate(serviceFile, "runtime-service-key-for-symlink-test");

    const run = (homePath) => spawnSync(
        "/bin/bash",
        [
            "-c",
            'exec /bin/bash "$1" "$2" "$3" "$4" "$5" "$6" 3<"$7" 4<"$8" 5<"$9"',
            "bash",
            mkHomeScript,
            homePath,
            "corporate",
            "http://127.0.0.1:8003/v1",
            "8898",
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
            },
        },
    );

    const externalTarget = join(root, "external-env-target");
    writePrivate(externalTarget, "external-sentinel-must-survive\n");
    symlinkSync(externalTarget, join(home, ".env"));
    let result = run(home);
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    assert.equal(readFileSync(externalTarget, "utf8"), "external-sentinel-must-survive\n");
    assert.equal(lstatSync(join(home, ".env")).isSymbolicLink(), false);
    assert.match(readFileSync(join(home, ".env"), "utf8"), new RegExp(`^API_SERVER_KEY=${apiKey}$`, "m"));
    assert.deepEqual(readdirSync(home).filter((name) => name.endsWith(".tmp")), []);

    const linkedHomeTarget = join(root, "linked-home-target");
    mkdirSync(linkedHomeTarget, { mode: 0o700 });
    const linkedHome = join(root, "linked-home");
    symlinkSync(linkedHomeTarget, linkedHome);
    result = run(linkedHome);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /home path component must be a real directory/);
    assert.deepEqual(readdirSync(linkedHomeTarget), []);

    const linkedParentTarget = join(root, "linked-parent-target");
    mkdirSync(linkedParentTarget, { mode: 0o700 });
    const linkedParent = join(root, "linked-parent");
    symlinkSync(linkedParentTarget, linkedParent);
    result = run(join(linkedParent, "runtime-home"));
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /home path component must be a real directory/);
    assert.equal(existsSync(join(linkedParentTarget, "runtime-home")), false);
});

test("deploy launcher spawns Hermes with no product or caller sentinels", posixOnly, () => {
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

test("deploy falls back from failed sudo pkill but refuses to continue while a stale runtime remains", posixOnly, () => {
    const fallback = makeLauncherFixture("deploy-stop-fallback");
    const fallbackScript = join(fallback.root, "ops/ws-product-deploy.sh");
    copyTracked(deployScript, fallbackScript);
    writeFileSync(join(fallback.root, "sudo-pkill-fail"), "1\n");
    writeFileSync(join(fallback.root, "stale-runtime"), "1\n");
    let result = runLauncher(fallbackScript, fallback);
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    assert.equal(existsSync(join(fallback.root, "stale-runtime")), false);

    const blocked = makeLauncherFixture("deploy-stop-blocked");
    const blockedScript = join(blocked.root, "ops/ws-product-deploy.sh");
    copyTracked(deployScript, blockedScript);
    writeFileSync(join(blocked.root, "sudo-pkill-fail"), "1\n");
    writeFileSync(join(blocked.root, "unprivileged-pkill-fail"), "1\n");
    writeFileSync(join(blocked.root, "stale-runtime"), "1\n");
    result = runLauncher(blockedScript, blocked);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /stale Hermes gateways remain|could not prove stale runtimes stopped/);
    assert.equal(existsSync(blocked.dockerLog), false, "blocked deploy reached Docker");
    assert.equal(readdirSync(blocked.captureDir).some((name) => /^corporate\.env$/.test(name)), false);

    const verificationError = makeLauncherFixture("deploy-stop-pgrep-error");
    const verificationErrorScript = join(verificationError.root, "ops/ws-product-deploy.sh");
    copyTracked(deployScript, verificationErrorScript);
    writeFileSync(join(verificationError.root, "pgrep-error"), "1\n");
    result = runLauncher(verificationErrorScript, verificationError);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /pgrep failed while verifying runtime shutdown \(status 2\)/);
    assert.equal(existsSync(verificationError.dockerLog), false, "pgrep error reached Docker");
});

test("deploy never reuses a health-only runtime that rejects the expected key", posixOnly, () => {
    const fixture = makeLauncherFixture("deploy-wrong-runtime-key");
    const script = join(fixture.root, "ops/ws-product-deploy.sh");
    copyTracked(deployScript, script);
    writeFileSync(join(fixture.root, "preexisting-runtime-8801"), "1\n");
    writeFileSync(join(fixture.root, "wrong-runtime-key-8801"), "1\n");

    const result = runLauncher(script, fixture);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /rejected the expected key/);
    assert.equal(existsSync(fixture.dockerLog), false, "wrong-key runtime was reused before Compose");
});

test("deploy mints missing secrets without exposing generated values to argv or child env", posixOnly, () => {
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

test("resync launcher spawns Hermes with no product or caller sentinels", posixOnly, () => {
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

test("resync uses configured runtime ports for homes, authentication, and Core recreation", posixOnly, () => {
    const fixture = makeLauncherFixture("resync-custom-ports");
    const script = join(fixture.root, "ops/ws-runtime-resync.sh");
    copyTracked(resyncScript, script);
    const configured = readEnvAssignments(fixture.envFile);
    Object.assign(configured, {
        RUNTIME_PORT_CORPORATE: "9811",
        RUNTIME_PORT_EDUCATION: "9812",
        RUNTIME_PORT_CORPORATE_FAST: "9813",
        RUNTIME_PORT_EDUCATION_FAST: "9814",
    });
    writePrivate(
        fixture.envFile,
        `${Object.entries(configured).map(([name, value]) => `${name}=${value}`).join("\n")}\n`,
    );

    const result = runLauncher(script, fixture);
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    for (const [label, port] of [
        ["corporate", "9811"],
        ["education", "9812"],
        ["corporate-fast", "9813"],
        ["education-fast", "9814"],
    ]) {
        const args = readFileSync(join(fixture.captureDir, `mk-home-${label}.args`), "utf8");
        assert.match(args, new RegExp(`^${port}$`, "m"));
        assert.match(readFileSync(join(fixture.runtimeRoot, label, ".env"), "utf8"), new RegExp(`^API_SERVER_PORT=${port}$`, "m"));
        assert.match(result.stdout, new RegExp(`${label} :${port} authenticated`));
    }
    assert.match(readFileSync(fixture.dockerLog, "utf8"), /up -d --force-recreate --no-deps core-be/);
    assertDockerRuntimePorts(fixture, {
        RUNTIME_PORT_CORPORATE: "9811",
        RUNTIME_PORT_EDUCATION: "9812",
        RUNTIME_PORT_CORPORATE_FAST: "9813",
        RUNTIME_PORT_EDUCATION_FAST: "9814",
    });
});

test("launchers reject ambient runtime ports and invalid protected port sets before any child", posixOnly, () => {
    const ambient = makeLauncherFixture("ambient-runtime-port");
    const ambientScript = join(ambient.root, "ops/ws-runtime-resync.sh");
    copyTracked(resyncScript, ambientScript);
    let result = runLauncher(ambientScript, ambient, { RUNTIME_PORT_CORPORATE: "9911" });
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /ambient RUNTIME_PORT_CORPORATE is forbidden/);
    assert.equal(existsSync(ambient.dockerLog), false);
    assert.equal(readdirSync(ambient.captureDir).length, 0);

    for (const [name, updates, expected] of [
        ["missing", { RUNTIME_PORT_CORPORATE: "" }, /RUNTIME_PORT_CORPORATE is required/],
        ["duplicate", { RUNTIME_PORT_EDUCATION: "8801" }, /runtime ports must be unique/],
        ["non-decimal", { RUNTIME_PORT_CORPORATE: "88x1" }, /must be a decimal TCP port/],
        ["privileged", { RUNTIME_PORT_CORPORATE: "443" }, /must be between 1024 and 65535/],
    ]) {
        const fixture = makeLauncherFixture(`invalid-runtime-port-${name}`);
        const script = join(fixture.root, "ops/ws-hot-deploy-be-fe.sh");
        copyTracked(hotDeployScript, script);
        const configured = { ...readEnvAssignments(fixture.envFile), ...updates };
        writePrivate(
            fixture.envFile,
            `${Object.entries(configured).map(([key, value]) => `${key}=${value}`).join("\n")}\n`,
        );
        result = runLauncher(script, fixture);
        assert.notEqual(result.status, 0);
        assert.match(result.stderr, expected);
        assert.equal(existsSync(fixture.dockerLog), false);
    }
});

test("restart fallback spawns Hermes with no caller sentinels", posixOnly, () => {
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
    assertMkHomeFdHandoff(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
    assertDockerChildrenClean(fixture);
});

test("bind-all wrapper delegates through a clean control environment", posixOnly, () => {
    const fixture = makeLauncherFixture("bind-all-launcher");
    copyTracked(bindAllScript, join(fixture.root, "ops/ws-runtime-bind-all-fix.sh"));
    copyTracked(resyncScript, join(fixture.root, "ops/ws-runtime-resync.sh"));

    const result = runLauncher(join(fixture.root, "ops/ws-runtime-bind-all-fix.sh"), fixture);
    assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
    assertCapturedRuntimeEnv(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
    assertMkHomeFdHandoff(fixture, ["corporate", "education", "corporate-fast", "education-fast"]);
    assertDockerChildrenClean(fixture);
});

test("hot deploy validates custody and runs Core only through clean Compose", posixOnly, () => {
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

test("every Core Compose entry point rejects unsafe env and bootstrap files before Docker", posixOnly, () => {
    const entryPoints = [deployScript, hotDeployScript, resyncScript, restartScript, fixBeEnvScript, dbCleanupScript];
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

test("legacy BE env fixer is a validated Compose-only wrapper", posixOnly, () => {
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

test("Compose fails without a secret path and renders only the Core BE file mount", posixOnly, () => {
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
        "RUNTIME_PORT_CORPORATE=9911",
        "RUNTIME_PORT_EDUCATION=9912",
        "RUNTIME_PORT_CORPORATE_FAST=9913",
        "RUNTIME_PORT_EDUCATION_FAST=9914",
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
    assert.equal(coreBe.environment.SHINRAI_AGENT_RUNTIME_URL_CORPORATE, "http://host.docker.internal:9911");
    assert.equal(coreBe.environment.SHINRAI_AGENT_RUNTIME_URL_EDUCATION, "http://host.docker.internal:9912");
    assert.equal(coreBe.environment.SHINRAI_AGENT_RUNTIME_URL_CORPORATE_FAST, "http://host.docker.internal:9913");
    assert.equal(coreBe.environment.SHINRAI_AGENT_RUNTIME_URL_EDUCATION_FAST, "http://host.docker.internal:9914");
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
    for (const name of [
        "RUNTIME_PORT_CORPORATE",
        "RUNTIME_PORT_EDUCATION",
        "RUNTIME_PORT_CORPORATE_FAST",
        "RUNTIME_PORT_EDUCATION_FAST",
    ]) {
        assert.match(example, new RegExp(`^${name}=[0-9]+$`, "m"));
        assert.match(compose, new RegExp(`\\$\\{${name}:\\?`));
    }
    assert.doesNotMatch(compose, /\$\{RUNTIME_PORT_[A-Z_]+:-/);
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
