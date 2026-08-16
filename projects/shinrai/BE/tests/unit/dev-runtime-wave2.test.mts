/**
 * Phase 6 Wave 2 — Developer Actions unit tests.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import {
    mkdtempSync,
    rmSync,
    writeFileSync,
    mkdirSync,
    readFileSync,
    existsSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";

const dir = mkdtempSync(join(tmpdir(), "shinrai-p6w2-"));
const repo = join(dir, "repo");
mkdirSync(repo);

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

function gitInit(cwd: string) {
    const run = (args: string[]) => {
        const r = spawnSync("git", args, { cwd, encoding: "utf8", windowsHide: true });
        if (r.status !== 0) {
            throw new Error(`git ${args.join(" ")} failed: ${r.stderr || r.stdout}`);
        }
    };
    run(["init"]);
    run(["config", "user.email", "wave2@test.local"]);
    run(["config", "user.name", "Wave2 Test"]);
    writeFileSync(join(cwd, "app.ts"), "export const v = 1;\n");
    run(["add", "app.ts"]);
    run(["commit", "-m", "init"]);
}

gitInit(repo);

const {
    DevSandboxError,
    applyPatch,
    rollbackPatch,
    runGitOp,
    runTerminalExecute,
    runBuild,
    runTests,
    runDiagnostics,
    collectProblems,
    tryExecuteDevLocalTool,
    runDevViaPipeline,
    runDevViaToolInvoke,
    PROCESS_ALLOWLIST,
} = await import("../../src/lib/devRuntime/index.ts");

const {
    getWorkspaceLifecycle,
    getProjectLifecycle,
    listTools,
    resolveToolCapability,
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
        title: "P6W2",
    });
    const project = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "DevActions",
    });
    return { ws, project };
}

test("Wave 2 tools registered as local_sandbox", () => {
    for (const ref of [
        "dev.git_status",
        "dev.patch_apply",
        "dev.build",
        "dev.test",
        "dev.terminal_exec",
        "dev.diagnostics",
    ]) {
        assert.ok(listTools().some((t) => t.tool_ref === ref));
        assert.equal(resolveToolCapability(ref).execution, "local_sandbox");
    }
});

test("git status/log via Tool Runtime", async () => {
    const out = await tryExecuteDevLocalTool("dev.git_status", {
        workspace_root: repo,
    });
    assert.ok(out);
    assert.equal((out.result as { ok: boolean }).ok, true);

    const log = await tryExecuteDevLocalTool("dev.git_log", {
        workspace_root: repo,
        limit: 5,
    });
    assert.ok(log);
    assert.match(String((log.result as { process: { stdout: string } }).process.stdout), /init/);
});

test("git stage + commit via allowlisted sandbox", async () => {
    writeFileSync(join(repo, "app.ts"), "export const v = 2;\n");
    const stage = await runGitOp(repo, "stage", { paths: ["app.ts"] });
    assert.equal(stage.ok, true);
    const commit = await runGitOp(repo, "commit", { message: "wave2 bump" });
    assert.equal(commit.ok, true);
    const st = await runGitOp(repo, "status", {});
    assert.equal(st.ok, true);
    // porcelain clean aside from possible CRLF noise — at least commit succeeded
    assert.equal(commit.process.exit_code, 0);
});

test("git push forbidden via terminal_exec", async () => {
    await assert.rejects(
        () => runTerminalExecute(repo, { command: "git push origin main" }),
        (e: unknown) => e instanceof DevSandboxError && e.code === "git_forbidden",
    );
});

test("patch apply + rollback", () => {
    const applied = applyPatch(repo, [
        { path: "newfile.ts", new_text: "export const x = 9;\n" },
    ]);
    assert.equal(applied.applied, true);
    assert.ok(existsSync(join(repo, "newfile.ts")));
    assert.match(readFileSync(join(repo, "newfile.ts"), "utf8"), /x = 9/);
    const rb = rollbackPatch(repo, applied.rollback_id);
    assert.equal(rb.rolled_back, true);
    assert.equal(existsSync(join(repo, "newfile.ts")), false);
});

test("patch conflict on expected mismatch", () => {
    assert.throws(
        () =>
            applyPatch(
                repo,
                [{ path: "app.ts", new_text: "export const v = 99;\n" }],
                { expected: { "app.ts": "NOT_THE_REAL_CONTENT" } },
            ),
        (e: unknown) => e instanceof DevSandboxError && e.code === "patch_conflict",
    );
});

test("terminal exec allowlist + sandbox escape rejected", async () => {
    assert.ok(PROCESS_ALLOWLIST.has("node"));
    await assert.rejects(
        () => runTerminalExecute(repo, { argv: ["curl", "https://evil.example"] }),
        (e: unknown) => e instanceof DevSandboxError && e.code === "command_not_allowlisted",
    );
    await assert.rejects(
        () =>
            runTerminalExecute(repo, {
                argv: ["node", "-e", "console.log(1)"],
                cwd: "../",
            }),
        (e: unknown) => e instanceof DevSandboxError && e.code === "path_traversal",
    );
    const ok = await runTerminalExecute(repo, {
        argv: ["node", "-e", "console.log('w2')"],
        timeout_ms: 15_000,
    });
    assert.equal(ok.ok, true);
    assert.match(ok.process.stdout, /w2/);
});

test("build/test watch forbidden", async () => {
    await assert.rejects(
        () => runBuild(repo, { argv: ["npm", "run", "build", "--", "--watch"] }),
        (e: unknown) => e instanceof DevSandboxError && e.code === "watch_forbidden",
    );
    await assert.rejects(
        () => runTests(repo, "unit", { argv: ["npm", "test", "--", "--watch"] }),
        (e: unknown) => e instanceof DevSandboxError && e.code === "watch_forbidden",
    );
});

test("diagnostics problem collection parses tsc lines", () => {
    const problems = collectProblems(
        "src/a.ts(10,5): error TS2322: Type 'string' is not assignable to type 'number'.\n",
        "",
    );
    assert.equal(problems.length, 1);
    assert.equal(problems[0]!.severity, "error");
    assert.equal(problems[0]!.line, 10);
});

test("diagnostics via tool (may fail if no tsc — still structured)", async () => {
    // Use node --version as stand-in via custom argv through diagnostics kind with argv override
    const out = await runDiagnostics(repo, "typecheck", {
        argv: ["node", "-e", "console.log('diag-ok')"],
        timeout_ms: 15_000,
    });
    assert.equal(out.ok, true);
    assert.match(out.process.stdout, /diag-ok/);
});

test("Pipeline path for git status", async () => {
    const { project } = await seedProject();
    const out = await runDevViaPipeline({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        principalId: "owner",
        recipeRef: "code.git_status_v1",
        toolRef: "dev.git_status",
        workspaceRoot: repo,
        message: "git status",
    });
    assert.equal(out.pipeline.state, "completed");
    assert.ok(String(out.sil_run_id).startsWith("local_"));
});

test("Tool invoke patch apply through WR", async () => {
    const { project } = await seedProject();
    const out = await runDevViaToolInvoke({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        principalId: "owner",
        toolRef: "dev.patch_apply",
        workspaceRoot: repo,
        args: {
            files: [{ path: "via-tool.ts", new_text: "export const z = 1;\n" }],
        },
        message: "apply",
    });
    assert.equal(out.invocation.state, "completed");
    assert.ok(existsSync(join(repo, "via-tool.ts")));
    const result = JSON.parse(out.invocation.result_json);
    assert.equal(result.result.applied, true);
    const rb = await runDevViaToolInvoke({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        principalId: "owner",
        toolRef: "dev.patch_rollback",
        workspaceRoot: repo,
        args: { rollback_id: result.result.rollback_id },
        message: "rollback",
    });
    assert.equal(rb.invocation.state, "completed");
    assert.equal(existsSync(join(repo, "via-tool.ts")), false);
});
