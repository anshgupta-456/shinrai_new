/**
 * qa-workspace.seed.test.mjs — the local all-SKU test tenant must be
 * non-vacuous: Education has submissions + exam sources, Factory has a
 * drawing chat/file and RFQ cases, and a second run must not duplicate.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test } from "node:test";

import { EDU_TENANT, FACTORY_TENANT, seedQaWorkspace } from "../src/seed/seed-qa-workspace.mjs";
import { listFactoryCases } from "../src/lib/factoryCases.ts";
import { getFactoryDb, openDbAt } from "../src/db/shinraiDb.ts";

const dir = mkdtempSync(join(tmpdir(), "shinrai-qa-ws-"));
const corePath = join(dir, "core", "shinrai.db");
const factoryPath = join(dir, "factory", "shinrai.db");
mkdirSync(dirname(corePath), { recursive: true });
mkdirSync(dirname(factoryPath), { recursive: true });

test("seedQaWorkspace fills education + factory so every SKU is testable", () => {
    process.env.SHINRAI_FACTORY_DB_PATH = factoryPath;
    const first = seedQaWorkspace(corePath, factoryPath);
    assert.equal(first.education.tenant, EDU_TENANT);
    assert.ok(first.education.submissions >= 1, "grading cockpit needs kind=submission");
    assert.ok(first.education.exam_sources >= 1, "exams cockpit needs kind=exam_source");
    assert.equal(first.factory.tenant, FACTORY_TENANT);
    assert.ok(first.factory.chats >= 1);
    assert.ok(first.factory.files >= 1);
    assert.ok(first.factory.cases >= 1, "Factory Cases needs seeded RFQ folders");

    const core = openDbAt(corePath, "core");
    const edu = core.open(EDU_TENANT, "education");
    const kinds = new Set(edu.listFiles().map((f) => f.kind));
    assert.ok(kinds.has("submission"));
    assert.ok(kinds.has("exam_source"));
    assert.equal(edu.listFiles().filter((f) => f.tenant_id !== EDU_TENANT).length, 0);
    core.close();

    const factory = openDbAt(factoryPath, "factory");
    const fac = factory.open(FACTORY_TENANT, "factory");
    assert.ok(fac.listChats().length >= 1);
    assert.ok(fac.listFiles().every((f) => f.product === "factory" && f.tenant_id === FACTORY_TENANT));
    factory.close();

    assert.ok(listFactoryCases(FACTORY_TENANT, "factory", 10).length >= 1);
});

test("seedQaWorkspace is idempotent on a second call", () => {
    process.env.SHINRAI_FACTORY_DB_PATH = factoryPath;
    const before = seedQaWorkspace(corePath, factoryPath);
    const after = seedQaWorkspace(corePath, factoryPath);
    assert.deepEqual(after.education, before.education);
    assert.equal(after.factory.chats, before.factory.chats);
    assert.equal(after.factory.files, before.factory.files);
    assert.equal(after.factory.cases, before.factory.cases);
});

test.after(() => {
    try {
        getFactoryDb().close();
    } catch {
        /* already closed */
    }
    try {
        rmSync(dir, { recursive: true, force: true });
    } catch (err) {
        if (err && err.code !== "EBUSY") throw err;
    }
});
