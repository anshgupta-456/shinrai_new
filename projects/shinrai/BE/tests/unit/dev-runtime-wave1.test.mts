/**
 * Phase 6 Wave 1 — Developer Runtime unit tests (sandbox + tools + pipeline).
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import {
    mkdtempSync,
    rmSync,
    writeFileSync,
    mkdirSync,
    symlinkSync,
    readFileSync,
    readdirSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-p6w1-"));
const sandboxDir = join(dir, "repo");
mkdirSync(sandboxDir);
writeFileSync(join(sandboxDir, "hello.ts"), "export const n = 42;\n");
writeFileSync(join(sandboxDir, "readme.md"), "# hi\nsearch_me_token\n");
mkdirSync(join(sandboxDir, "src"));
writeFileSync(join(sandboxDir, "src", "a.ts"), "const x = 1;\n");

const prevEnv = {
    SHINRAI_DB_PATH: process.env.SHINRAI_DB_PATH,
    SHINRAI_FACTORY_DB_PATH: process.env.SHINRAI_FACTORY_DB_PATH,
    SHINRAI_WORKSPACE_RUNTIME: process.env.SHINRAI_WORKSPACE_RUNTIME,
    SHINRAI_DEV_RUNTIME: process.env.SHINRAI_DEV_RUNTIME,
    SUPABASE_JWT_SECRET: process.env.SUPABASE_JWT_SECRET,
    SHINRAI_MOAT_SECRET: process.env.SHINRAI_MOAT_SECRET,
    SIL_BASE_URL: process.env.SIL_BASE_URL,
    SIL_INTEL_TOKEN: process.env.SIL_INTEL_TOKEN,
};
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SHINRAI_WORKSPACE_RUNTIME = "1";
process.env.SHINRAI_DEV_RUNTIME = "1";
process.env.SUPABASE_JWT_SECRET = process.env.SUPABASE_JWT_SECRET || "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = process.env.SHINRAI_MOAT_SECRET || "b".repeat(48);
delete process.env.SIL_BASE_URL;
delete process.env.SIL_INTEL_TOKEN;

const {
    openSandboxRoot,
    resolveSandboxPath,
    DevSandboxError,
    fsRead,
    fsList,
    repoSearch,
    diffFileAgainstText,
    previewPatch,
    runReadonlyTerminal,
    buildCodeIndex,
    tryExecuteDevLocalTool,
    runDevViaPipeline,
    runDevViaToolInvoke,
    isDevRuntimeEnabled,
} = await import("../../src/lib/devRuntime/index.ts");

const {
    getWorkspaceLifecycle,
    getProjectLifecycle,
    listTools,
    listRecipes,
    resolveToolCapability,
    resolveRecipe,
    authorizeToolInvocation,
    WorkspaceError,
    _resetWorkspaceRuntimeForTests,
} = await import("../../src/lib/workspace/index.ts");

before(() => {
    _resetWorkspaceRuntimeForTests();
});

after(() => {
    _resetWorkspaceRuntimeForTests();
    for (const [k, v] of Object.entries(prevEnv)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
    try {
        rmSync(dir, { recursive: true, force: true });
    } catch {
        /* ignore */
    }
});

async function seedProject() {
    _resetWorkspaceRuntimeForTests();
    const ws = await getWorkspaceLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "owner",
        title: "P6W1",
    });
    const project = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "Dev",
    });
    return { ws, project };
}

test("feature flag exact match", () => {
    assert.equal(isDevRuntimeEnabled({ SHINRAI_DEV_RUNTIME: "1" }), true);
    assert.equal(isDevRuntimeEnabled({ SHINRAI_DEV_RUNTIME: "true" }), false);
    assert.equal(isDevRuntimeEnabled({}), false);
});

test("sandbox rejects path traversal and absolute paths", () => {
    const sb = openSandboxRoot(sandboxDir);
    assert.throws(() => resolveSandboxPath(sb, "../outside"), (e: unknown) => {
        assert.ok(e instanceof DevSandboxError);
        assert.equal(e.code, "path_traversal");
        return true;
    });
    assert.throws(() => resolveSandboxPath(sb, "/etc/passwd"), (e: unknown) => {
        assert.ok(e instanceof DevSandboxError);
        assert.equal(e.code, "path_traversal");
        return true;
    });
    assert.throws(() => resolveSandboxPath(sb, "foo\0bar"), (e: unknown) => {
        assert.ok(e instanceof DevSandboxError);
        return true;
    });
});

test("sandbox rejects symlink escape when present", () => {
    const link = join(sandboxDir, "escape-link");
    try {
        symlinkSync(tmpdir(), link);
    } catch {
        // Windows may require admin for symlinks — skip if unsupported
        return;
    }
    const sb = openSandboxRoot(sandboxDir);
    assert.throws(() => resolveSandboxPath(sb, "escape-link"), (e: unknown) => {
        assert.ok(e instanceof DevSandboxError);
        assert.equal(e.code, "path_traversal");
        return true;
    });
});

test("fs read/list + search + index", () => {
    const r = fsRead(sandboxDir, "hello.ts");
    assert.match(r.content, /export const n/);
    const list = fsList(sandboxDir, ".");
    assert.ok(list.entries.some((e) => e.name === "hello.ts"));
    const hits = repoSearch(sandboxDir, "search_me_token");
    assert.ok(hits.hits.some((h) => h.path.includes("readme.md")));
    const idx = buildCodeIndex(sandboxDir);
    assert.ok(idx.file_count >= 3);
    assert.ok(idx.by_extension[".ts"] >= 2);
});

test("diff + patch preview never apply", () => {
    const d = diffFileAgainstText(sandboxDir, "hello.ts", "export const n = 99;\n");
    assert.equal(d.identical, false);
    assert.match(d.unified, /99/);
    const p = previewPatch(sandboxDir, [
        { path: "hello.ts", new_text: "export const n = 7;\n" },
    ]);
    assert.equal(p.applied, false);
    assert.ok(p.combined_unified.includes("7"));
    // original untouched
    assert.match(fsRead(sandboxDir, "hello.ts").content, /42/);
});

test("read-only terminal — allowlist + reject shell meta / git", () => {
    const ok = runReadonlyTerminal(sandboxDir, "ls");
    assert.equal(ok.exit_code, 0);
    assert.match(ok.stdout, /hello\.ts/);
    const bad = runReadonlyTerminal(sandboxDir, "rm -rf /");
    assert.notEqual(bad.exit_code, 0);
    const git = runReadonlyTerminal(sandboxDir, "git status");
    assert.notEqual(git.exit_code, 0);
    const pipe = runReadonlyTerminal(sandboxDir, "ls | cat");
    assert.notEqual(pipe.exit_code, 0);
});

test("catalogue includes Wave 1 tools + recipes", () => {
    assert.ok(listTools().some((t) => t.tool_ref === "dev.search"));
    assert.equal(resolveToolCapability("dev.search").execution, "local_sandbox");
    assert.ok(listRecipes().some((r) => r.recipe_id === "code.search_v1"));
    assert.equal(resolveRecipe("code.search_v1").execution, "local_sandbox");
    authorizeToolInvocation({ product: "corporate", toolRef: "dev.explore", args: {} });
});

test("flag off rejects local tool execution", async () => {
    await assert.rejects(
        () =>
            tryExecuteDevLocalTool(
                "dev.fs_read",
                { workspace_root: sandboxDir, path: "hello.ts" },
                { ...process.env, SHINRAI_DEV_RUNTIME: "0" },
            ),
        (e: unknown) => e instanceof DevSandboxError && e.code === "dev_runtime_disabled",
    );
});

test("Tool Runtime invoke local sandbox (no SIL)", async () => {
    const { project } = await seedProject();
    const out = await runDevViaToolInvoke({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        principalId: "owner",
        toolRef: "dev.search",
        workspaceRoot: sandboxDir,
        args: { query: "search_me_token" },
        message: "search",
    });
    assert.equal(out.invocation.state, "completed");
    assert.ok(String(out.sil?.runId).startsWith("local_"));
    const result = JSON.parse(out.invocation.result_json);
    assert.equal(result.execution, "local_sandbox");
    assert.ok(result.result.hits.length >= 1);
});

test("Pipeline path: Scheduler → Recipe → Tool → local sandbox", async () => {
    const { project } = await seedProject();
    const out = await runDevViaPipeline({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        principalId: "owner",
        recipeRef: "code.explore_v1",
        toolRef: "dev.explore",
        workspaceRoot: sandboxDir,
        args: { path: "." },
        message: "explore",
    });
    assert.equal(out.pipeline.state, "completed");
    assert.ok(out.tool_invocation_id);
    assert.ok(String(out.sil_run_id).startsWith("local_"));
    const ctx = JSON.parse(out.pipeline.context_json);
    assert.equal(ctx.execution, "local_sandbox");
    assert.ok(ctx.chain.includes("toolport_local_sandbox"));
    assert.equal(ctx.chain.includes("spark"), false);
});

test("architecture fence: workspace/ still bans silClient + product kernels", () => {
    const root = join(process.cwd(), "src/lib/workspace");
    const files = readdirSync(root).filter((f) => f.endsWith(".ts"));
    const banned = [
        /sparkClient/,
        /sparkIdentity/,
        /hermes/,
        /factoryCases/,
        /factoryCaseSchema/,
        /meetingCatalog/,
        /meetingTranscript/,
        /meetingMinutes/,
        /silClient/,
        /silStrangler/,
    ];
    for (const f of files) {
        const text = readFileSync(join(root, f), "utf8");
        const importish = text
            .split(/\r?\n/)
            .filter((line) => /^\s*import\b|^\s*export\s+.+\bfrom\b|\brequire\s*\(/.test(line))
            .join("\n");
        for (const re of banned) {
            assert.equal(re.test(importish), false, `${f} matches ${re}`);
        }
    }
});

test("architecture fence: no OS shell spawn / git mutation in devRuntime (except processSandbox)", () => {
    const root = join(process.cwd(), "src/lib/devRuntime");
    const files = readdirSync(root).filter((f) => f.endsWith(".ts"));
    const allowGitDenyLists = new Set(["processSandbox.ts", "git.ts", "terminalExec.ts"]);
    for (const f of files) {
        const text = readFileSync(join(root, f), "utf8");
        const importish = text
            .split(/\r?\n/)
            .filter((line) => /^\s*import\b|^\s*export\s+.+\bfrom\b|\brequire\s*\(/.test(line))
            .join("\n");
        if (f === "processSandbox.ts") {
            assert.equal(/node:child_process/.test(importish), true, "processSandbox must own spawn");
            continue;
        }
        assert.equal(
            /node:child_process|child_process['"]/.test(importish),
            false,
            `${f} imports child_process`,
        );
        if (!allowGitDenyLists.has(f)) {
            assert.equal(/\bgit\s+(add|commit|push|checkout|reset)\b/.test(text), false, f);
        }
    }
});

test("SIL tools still require SIL when DEV_RUNTIME on", async () => {
    const { project } = await seedProject();
    const { getToolRuntime } = await import("../../src/lib/workspace/index.ts");
    await assert.rejects(
        () =>
            getToolRuntime().invoke({
                tenantId: "t1",
                product: "corporate",
                projectId: project.project_id,
                principalId: "owner",
                toolRef: "shinrai_files_read",
                message: "read",
            }),
        (e: unknown) => e instanceof WorkspaceError && e.code === "sil_unavailable",
    );
});
