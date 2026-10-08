/**
 * loadLocalEnv.test.mts — BE/.env reaches every module, because it is loaded before any of them.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * server.ts used to load .env in its own body. ES modules evaluate every import first, so a module that read a
 * setting as it loaded saw it unset: SHINRAI_BRAIN_SEARCH_TIMEOUT_MS=180000 in .env never applied, and grounding gave
 * up after the 5 s default (2026-10-07: a reply draft lost its sources to a cold Japanese search).
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { loadLocalEnv } from "../../src/loadLocalEnv.ts";

test("keys load; comments, blanks and malformed lines are skipped; quotes are removed", () => {
    const dir = mkdtempSync(join(tmpdir(), "shinrai-env-"));
    try {
        const path = join(dir, ".env");
        writeFileSync(
            path,
            ["# a comment", "", "A_KEY=plain", 'B_KEY="double quoted"', "C_KEY='single quoted'", "not a pair", "D_KEY=a=b"].join("\r\n"),
        );
        const env: NodeJS.ProcessEnv = {};
        assert.equal(loadLocalEnv(path, env), 4);
        assert.deepEqual(env, { A_KEY: "plain", B_KEY: "double quoted", C_KEY: "single quoted", D_KEY: "a=b" });
    } finally {
        rmSync(dir, { recursive: true, force: true });
    }
});

test("a variable already in the environment wins, and the first of two lines wins", () => {
    const dir = mkdtempSync(join(tmpdir(), "shinrai-env-"));
    try {
        const path = join(dir, ".env");
        writeFileSync(path, "A_KEY=from-file\nB_KEY=first\nB_KEY=second\n");
        const env: NodeJS.ProcessEnv = { A_KEY: "from-shell" };
        loadLocalEnv(path, env);
        assert.equal(env.A_KEY, "from-shell");
        assert.equal(env.B_KEY, "first");
    } finally {
        rmSync(dir, { recursive: true, force: true });
    }
});

test("no file, nothing loaded", () => {
    assert.equal(loadLocalEnv(join(tmpdir(), "definitely-not-here", ".env"), {}), 0);
});

test("server.ts loads .env with its FIRST import, before any module can read a setting", () => {
    const src = readFileSync(new URL("../../src/server.ts", import.meta.url), "utf8");
    const firstImport = /^import\s+[^\n]*$/m.exec(src)?.[0] ?? "";
    assert.equal(firstImport, 'import "./loadLocalEnv.ts";');
});
