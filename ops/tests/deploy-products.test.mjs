import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const helper = join(repo, "ops/lib/ws-product-env.sh");
const deployScript = join(repo, "ops/ws-product-deploy.sh");
const resyncScript = join(repo, "ops/ws-runtime-resync.sh");
const bindAllScript = join(repo, "ops/ws-runtime-bind-all-fix.sh");
const restartScript = join(repo, "ops/ws-runtime-restart.sh");
const geniusVerifyScript = join(repo, "ops/ws-genius-product-verify.sh");
const clientInstallScript = join(repo, "ops/ws-client-runtime-install.sh");
const hermesUnit = join(repo, "ops/systemd/shinrai-hermes@.service");
const composeYml = join(repo, "deploy/product/docker-compose.yml");

function resolveBash() {
    if (process.env.SHINRAI_BASH) return process.env.SHINRAI_BASH;
    if (process.platform !== "win32") return "bash";
    const where = spawnSync("where", ["git"], { encoding: "utf8" });
    const git = (where.stdout || "").split(/\r?\n/).find((line) => line.trim().length > 0);
    if (git) {
        const candidate = join(dirname(git.trim()), "..", "bin", "bash.exe");
        if (existsSync(candidate)) return candidate;
    }
    return "bash";
}

const bash = resolveBash();

function parseSkuFn(fn, arrayName, env = {}) {
    const result = spawnSync(
        bash,
        [
            "-c",
            [
                "set -euo pipefail",
                `source ${JSON.stringify(helper)}`,
                fn,
                'IFS=" "',
                `printf "%s\\n" "\${${arrayName}[*]}"`,
            ].join("; "),
        ],
        {
            encoding: "utf8",
            env: {
                PATH: process.env.PATH,
                HOME: process.env.HOME,
                ...env,
            },
        },
    );
    return result;
}

function parseDeployProducts(env = {}) {
    return parseSkuFn("shinrai_hermes_deploy_products", "SHINRAI_HERMES_PRODUCTS", env);
}

function parseResyncProducts(env = {}) {
    return parseSkuFn("shinrai_runtime_resync_products", "SHINRAI_RUNTIME_PRODUCTS", env);
}

function parseClientUnits(env = {}) {
    return parseSkuFn("shinrai_client_runtime_units", "SHINRAI_CLIENT_RUNTIME_UNITS", env);
}

function renderCloudflared(env = {}) {
    const result = spawnSync(
        bash,
        [
            "-c",
            [
                "set -euo pipefail",
                `source ${JSON.stringify(helper)}`,
                "tmp=$(mktemp)",
                "shinrai_render_cloudflared_config \"$tmp\"",
                "cat \"$tmp\"",
                "rm -f \"$tmp\"",
            ].join("; "),
        ],
        {
            encoding: "utf8",
            env: {
                PATH: process.env.PATH,
                HOME: process.env.HOME,
                ...env,
            },
        },
    );
    return result;
}

test("workstation default starts Corporate and Education hermes homes", () => {
    const result = parseDeployProducts({
        SHINRAI_PRODUCTS: "",
        SHINRAI_ALLOWED_PRODUCTS: "",
    });
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout.trim(), "corporate education");
});

test("SHINRAI_ALLOWED_PRODUCTS=education skips unused Corporate mint", () => {
    const result = parseDeployProducts({ SHINRAI_ALLOWED_PRODUCTS: "education" });
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout.trim(), "education");
});

test("SHINRAI_PRODUCTS space list is the explicit hermes set", () => {
    const result = parseDeployProducts({ SHINRAI_PRODUCTS: "education" });
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout.trim(), "education");
});

test("factory in the license pin is not a Core hermes home in this launcher", () => {
    const result = parseDeployProducts({
        SHINRAI_ALLOWED_PRODUCTS: "factory,education",
    });
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout.trim(), "education");
});

test("unknown SKU in the product list fails closed", () => {
    const result = parseDeployProducts({ SHINRAI_PRODUCTS: "hobby" });
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /unknown SKU|misconfigured|hobby/i);
});

test("ws-product-deploy.sh loops hermes products instead of hardcoding both SKUs", () => {
    const source = readFileSync(deployScript, "utf8");
    assert.match(source, /shinrai_hermes_deploy_products/);
    assert.doesNotMatch(
        source,
        /^start_runtime corporate "\$RUNTIME_PORT_CORPORATE"$/m,
    );
    assert.doesNotMatch(
        source,
        /^start_runtime education "\$RUNTIME_PORT_EDUCATION"$/m,
    );
});

test("workstation resync starts Corporate, Education, and Factory homes", () => {
    const result = parseResyncProducts({
        SHINRAI_PRODUCTS: "",
        SHINRAI_ALLOWED_PRODUCTS: "",
    });
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout.trim(), "corporate education factory");
});

test("SHINRAI_ALLOWED_PRODUCTS=education skips Corporate and Factory resync mint", () => {
    const result = parseResyncProducts({ SHINRAI_ALLOWED_PRODUCTS: "education" });
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout.trim(), "education");
});

test("factory-only license is a resync home, not a Core deploy home", () => {
    const result = parseResyncProducts({ SHINRAI_ALLOWED_PRODUCTS: "factory" });
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout.trim(), "factory");
});

test("ws-runtime-resync.sh loops licensed homes instead of hardcoding all three SKUs", () => {
    const source = readFileSync(resyncScript, "utf8");
    assert.match(source, /shinrai_runtime_resync_products/);
    assert.doesNotMatch(source, /^sync_runtime corporate 8801 /m);
    assert.doesNotMatch(source, /^sync_runtime factory 8805 /m);
});

test("ws-runtime-bind-all-fix.sh mints only licensed homes before resync", () => {
    const source = readFileSync(bindAllScript, "utf8");
    assert.match(source, /shinrai_runtime_resync_products/);
    assert.doesNotMatch(source, /corporate:8801:corporate/);
    assert.doesNotMatch(source, /factory:8805:factory/);
});

test("ws-runtime-restart.sh fallback loops licensed homes", () => {
    const source = readFileSync(restartScript, "utf8");
    assert.match(source, /shinrai_runtime_resync_products/);
    assert.doesNotMatch(source, /for product in corporate education corporate-fast education-fast/);
});

test("ws-genius-product-verify.sh probes licensed runtime ports only", () => {
    const source = readFileSync(geniusVerifyScript, "utf8");
    assert.match(source, /shinrai_runtime_resync_products/);
    assert.doesNotMatch(source, /for p in 8801 8802 8805/);
});

test("education-only client site enables only the Education hermes unit", () => {
    const result = parseClientUnits({ SHINRAI_ALLOWED_PRODUCTS: "education" });
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout.trim(), "shinrai-hermes@education");
});

test("workstation client units cover Corporate, Education, and Factory", () => {
    const result = parseClientUnits({
        SHINRAI_PRODUCTS: "",
        SHINRAI_ALLOWED_PRODUCTS: "",
    });
    assert.equal(result.status, 0, result.stderr);
    assert.equal(
        result.stdout.trim(),
        "shinrai-hermes@corporate shinrai-hermes@education shinrai-hermes@factory",
    );
});

test("client-site hermes unit is a product instance wrapping run-api-server.sh", () => {
    const source = readFileSync(hermesUnit, "utf8");
    assert.match(source, /run-api-server\.sh/);
    assert.match(source, /%i/);
    assert.doesNotMatch(source, /HERMES_HOME=%h\/\.shinrai\/runtime\/corporate/);
});

test("client runtime install loops licensed units instead of hardcoding Corporate", () => {
    const source = readFileSync(clientInstallScript, "utf8");
    assert.match(source, /shinrai_client_runtime_units/);
    assert.doesNotMatch(source, /shinrai-hermes-corporate\.service/);
});

test("cloudflared render keeps workstation public hosts by default", () => {
    const result = renderCloudflared({
        SHINRAI_PUBLIC_HOST: "",
        SHINRAI_API_PUBLIC_HOST: "",
        CLOUDFLARED_TUNNEL_ID: "",
    });
    assert.equal(result.status, 0, result.stderr);
    assert.match(result.stdout, /hostname: shinrai\.shristyverse\.com/);
    assert.match(result.stdout, /hostname: shinrai-api\.shristyverse\.com/);
    assert.match(result.stdout, /63218949-4717-4551-a825-4b1932bca56a/);
});

test("cloudflared render substitutes per-site tunnel and hostnames", () => {
    const result = renderCloudflared({
        SHINRAI_PUBLIC_HOST: "edu.example.jp",
        SHINRAI_API_PUBLIC_HOST: "edu-api.example.jp",
        CLOUDFLARED_TUNNEL_ID: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
    });
    assert.equal(result.status, 0, result.stderr);
    assert.match(result.stdout, /hostname: edu\.example\.jp/);
    assert.match(result.stdout, /hostname: edu-api\.example\.jp/);
    assert.match(result.stdout, /aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee/);
    assert.doesNotMatch(result.stdout, /shinrai\.shristyverse\.com/);
});

test("product compose mounts an env-driven cloudflared config path", () => {
    const source = readFileSync(composeYml, "utf8");
    assert.match(source, /CLOUDFLARED_CONFIG_FILE/);
});

test("ws-product-deploy.sh renders cloudflared config before compose", () => {
    const source = readFileSync(deployScript, "utf8");
    assert.match(source, /shinrai_render_cloudflared_config/);
});

test("client runtime install dry-run lists only licensed units", () => {
    const result = spawnSync(
        bash,
        [clientInstallScript],
        {
            encoding: "utf8",
            env: {
                PATH: process.env.PATH,
                HOME: process.env.HOME,
                SHINRAI_ALLOWED_PRODUCTS: "education",
                SHINRAI_SYSTEMD_DRY_RUN: "1",
                SHINRAI_WS_ROOT: repo,
            },
        },
    );
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout.trim(), "shinrai-hermes@education");
});
