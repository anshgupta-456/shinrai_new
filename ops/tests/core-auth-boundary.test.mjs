import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import {
    chmodSync,
    mkdtempSync,
    mkdirSync,
    readFileSync,
    realpathSync,
    rmSync,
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
const composeFile = join(repo, "deploy/product/docker-compose.yml");
const envExample = join(repo, "deploy/product/.env.example");
const sentinelPassword = "bootstrap-password-sentinel-0123456789abcdef";
let tempRoot = "";

function writePrivate(path, content, mode = 0o600) {
    writeFileSync(path, content, { mode });
    chmodSync(path, mode);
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

test("deploy script uses the clean child environment and has no global auto-export", () => {
    const source = readFileSync(deployScript, "utf8");
    assert.match(source, /env -i "\$\{SHINRAI_RUNTIME_CHILD_ENV\[@\]\}" bash/);
    assert.doesNotMatch(source, /\bset -a\b/);
    assert.doesNotMatch(source, /SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD(?!_FILE)/);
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
    assert.equal(coreBe.environment.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE, "/run/secrets/operator-bootstrap-password");
    assert.equal("SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD" in coreBe.environment, false);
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
});

test("tracked deployment config contains no static bootstrap password", () => {
    const compose = readFileSync(composeFile, "utf8");
    const example = readFileSync(envExample, "utf8");
    assert.doesNotMatch(compose, /SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD:/);
    assert.doesNotMatch(example, /^SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD=/m);
    assert.match(example, /^SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE=/m);
    assert.equal(compose.includes(sentinelPassword), false);
    assert.equal(example.includes(sentinelPassword), false);
});
