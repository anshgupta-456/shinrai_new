/**
 * tenant-runtime-homes.test.mjs — §5.1 per-tenant hermes homes, deploy side.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The env slug is a CONTRACT ACROSS TWO LANGUAGES: ops/lib/ws-product-env.sh
 * mints `SHINRAI_AGENT_RUNTIME_URL_EDUCATION__T_<SLUG>` and
 * BE/src/lib/agentRuntime.ts `tenantEnvSlug` reads it. If they drift, a tenant
 * home is minted and started and simply never used — the deployment looks
 * healthy and every school keeps sharing one memory. So this imports the REAL
 * TypeScript function and compares it to the REAL shell function, rather than
 * asserting a literal on either side.
 */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { tenantEnvSlug } from "../../projects/shinrai/BE/src/lib/agentRuntime.ts";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const helper = join(repo, "ops/lib/ws-product-env.sh");
const resyncScript = join(repo, "ops/ws-runtime-resync.sh");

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

function sh(script, env = {}) {
    return spawnSync(
        bash,
        ["-c", ["set -uo pipefail", `source ${JSON.stringify(helper)}`, script].join("; ")],
        { encoding: "utf8", env: { PATH: process.env.PATH, HOME: process.env.HOME, ...env } },
    );
}

test("the shell slug matches agentRuntime.ts tenantEnvSlug for every shape", () => {
    const cases = [
        "school-a",
        "SCHOOL-A",
        "school.a.jp",
        "tenant_1",
        "a",
        "Mixed-Case_Tenant.99",
        "x".repeat(80), // the 64-char cap
    ];
    for (const tenant of cases) {
        const out = sh(`shinrai_tenant_env_slug ${JSON.stringify(tenant)}`);
        assert.equal(out.status, 0, out.stderr);
        assert.equal(
            out.stdout,
            tenantEnvSlug(tenant),
            `slug drift for ${JSON.stringify(tenant)}: shell mints one name, Core reads another`,
        );
    }
});

test("unset SHINRAI_RUNTIME_TENANTS mints nothing (today's behaviour, unchanged)", () => {
    const out = sh('shinrai_runtime_tenants; echo "count=${#SHINRAI_RUNTIME_TENANT_LIST[@]}"');
    assert.equal(out.status, 0, out.stderr);
    assert.match(out.stdout, /count=0/);
});

test("a tenant list parses from commas and whitespace alike", () => {
    const out = sh(
        'shinrai_runtime_tenants; IFS="|"; printf "%s\\n" "${SHINRAI_RUNTIME_TENANT_LIST[*]}"',
        { SHINRAI_RUNTIME_TENANTS: " school-a, school-b  school-c " },
    );
    assert.equal(out.status, 0, out.stderr);
    assert.match(out.stdout, /school-a\|school-b\|school-c/);
});

test("two tenants that collapse to ONE env slug are REFUSED, not silently merged", () => {
    // "school.a" and "school-a" both slug to SCHOOL_A. Minting both would put
    // two schools on one HERMES_HOME — the exact leak §5.1 closes.
    const out = sh("shinrai_runtime_tenants", { SHINRAI_RUNTIME_TENANTS: "school.a,school-a" });
    assert.notEqual(out.status, 0, "collision must fail closed");
    assert.match(out.stderr, /collides with an earlier tenant/);
});

test("a malformed tenant id is refused", () => {
    // Note the grammar: whitespace is a SEPARATOR here (same convention as
    // shinrai_parse_sku_seen), so "a b" is two ids, not one bad one. What must
    // be refused is a token that is not a tenant id at all.
    for (const bad of ["../etc", "-leading", "a@b", ".hidden", "school/../other"]) {
        const out = sh("shinrai_runtime_tenants", { SHINRAI_RUNTIME_TENANTS: `ok,${bad}` });
        assert.notEqual(out.status, 0, `accepted a bad tenant id: ${JSON.stringify(bad)}`);
        assert.match(out.stderr, /invalid tenant id/);
    }
});

test("a path-traversal tenant id cannot reach the runtime root", () => {
    // The id becomes a home DIRECTORY name via shinrai_tenant_runtime_label, so
    // an id that escapes the runtime root would write outside it.
    const out = sh("shinrai_runtime_tenants", { SHINRAI_RUNTIME_TENANTS: "../../etc/passwd" });
    assert.notEqual(out.status, 0);
});

test("tenant ports are deterministic and never collide with the shared product ports", () => {
    const out = sh('shinrai_tenant_runtime_port 0; echo; shinrai_tenant_runtime_port 3');
    assert.equal(out.status, 0, out.stderr);
    const [first, second] = out.stdout.trim().split(/\s+/);
    assert.equal(first, "8810");
    assert.equal(second, "8813");

    // Base pushed onto the shared Education runtime must fail, not steal :8802.
    const clash = sh("shinrai_tenant_runtime_port 1", { SHINRAI_RUNTIME_TENANT_PORT_BASE: "8801" });
    assert.notEqual(clash.status, 0, "a tenant home must not take a shared product port");
    assert.match(clash.stderr, /collides with a shared product runtime port/);
});

test("home labels are stable, filesystem-safe, and product-scoped", () => {
    const out = sh('shinrai_tenant_runtime_label education "School.A"');
    assert.equal(out.status, 0, out.stderr);
    assert.equal(out.stdout, "education-t-school-a");
});

test("the generated compose override names every variable explicitly", () => {
    const dir = mkdtempSync(join(tmpdir(), "shinrai-tenant-"));
    const outPath = join(dir, "override.yml");
    try {
        const out = sh(
            [
                'PAIRS=("SHINRAI_AGENT_RUNTIME_URL_EDUCATION__T_SCHOOL_A=http://host.docker.internal:8810" ' +
                    '"SHINRAI_AGENT_RUNTIME_KEY_EDUCATION__T_SCHOOL_A=secret-key")',
                `shinrai_render_tenant_runtime_compose ${JSON.stringify(outPath)} PAIRS`,
            ].join("; "),
        );
        assert.equal(out.status, 0, out.stderr);
        const yml = readFileSync(outPath, "utf8");
        assert.match(yml, /services:\s*\n\s*core-be:\s*\n\s*environment:/);
        assert.match(
            yml,
            /SHINRAI_AGENT_RUNTIME_URL_EDUCATION__T_SCHOOL_A: http:\/\/host\.docker\.internal:8810/,
        );
        assert.match(yml, /SHINRAI_AGENT_RUNTIME_KEY_EDUCATION__T_SCHOOL_A: secret-key/);
        // The boundary this preserves: no env_file, no blanket passthrough.
        assert.doesNotMatch(yml, /env_file/);
    } finally {
        rmSync(dir, { recursive: true, force: true });
    }
});

test("an empty pair list renders NO override file at all", () => {
    const dir = mkdtempSync(join(tmpdir(), "shinrai-tenant-"));
    const outPath = join(dir, "override.yml");
    try {
        const out = sh(
            `PAIRS=(); shinrai_render_tenant_runtime_compose ${JSON.stringify(outPath)} PAIRS`,
        );
        assert.notEqual(out.status, 0, "no tenants → no override, not an empty one");
        assert.equal(existsSync(outPath), false);
    } finally {
        rmSync(dir, { recursive: true, force: true });
    }
});

test("resync writes BOTH halves of the resolver pair and starts the tenant gateway", () => {
    // Core's runtimeFor honours a tenant home only when URL *and* KEY are set;
    // writing one half leaves that tenant silently on the shared home.
    const src = readFileSync(resyncScript, "utf8");
    assert.match(src, /SHINRAI_AGENT_RUNTIME_URL_\$\{_suffix\}__T_\$\{_slug\}=/);
    assert.match(src, /SHINRAI_AGENT_RUNTIME_KEY_\$\{_suffix\}__T_\$\{_slug\}=/);
    assert.match(src, /TENANT_RUNTIME_LABELS\+=\("\$_label"\)/);
    assert.match(src, /for _label in \$\{TENANT_RUNTIME_LABELS\[@\]\+/);
    // And the override must actually reach the core-be recreate.
    assert.match(src, /CORE_COMPOSE_EXTRA\+=\(-f "\$TENANT_COMPOSE_OVERRIDE"\)/);
    // …and it must reach Core through the canonical Compose helper, not a bare
    // `docker compose` (auth boundary, K-032).
    assert.match(src, /shinrai_core_compose "\$ENV_FILE"/);
});

test("resync is valid bash", () => {
    const out = spawnSync(bash, ["-n", resyncScript], { encoding: "utf8" });
    assert.equal(out.status, 0, out.stderr);
});

test("the helper library is valid bash", () => {
    const out = spawnSync(bash, ["-n", helper], { encoding: "utf8" });
    assert.equal(out.status, 0, out.stderr);
});
