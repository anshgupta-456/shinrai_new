/**
 * nsDb.test.mts — Core vs FACTORY DB plane routing (sacred separation).
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";

import { openTestPlanes } from "../../src/lib/nsDb.ts";

describe("openTestPlanes — Core⟂Factory file isolation", () => {
    let tmp: string;

    beforeEach(() => {
        tmp = mkdtempSync(join(tmpdir(), "shinrai-nsdb-"));
    });

    afterEach(() => {
        rmSync(tmp, { recursive: true, force: true });
    });

    it("factory inbox rows live only on the factory plane file", () => {
        const corePath = join(tmp, "core", "shinrai.db");
        const factoryPath = join(tmp, "factory", "shinrai.db");
        const { core, factory, close } = openTestPlanes(corePath, factoryPath);
        try {
            const corp = core.open("tenant-corp-0001", "corporate");
            const fac = factory.open("tenant-corp-0001", "factory");

            corp.upsertInboxThread({
                thread_id: "t-corp",
                account_id: "ga-corp",
                subject: "Corp thread",
                last_message_at: "2026-01-01T00:00:00.000Z",
            });
            fac.upsertInboxThread({
                thread_id: "t-factory",
                account_id: "ga-factory",
                subject: "Factory drawing RFQ",
                labels: "INBOX,drawing",
                unread: 1,
                last_message_at: "2026-01-02T00:00:00.000Z",
            });

            assert.equal(corp.listInboxThreads().length, 1);
            assert.equal(corp.listInboxThreads()[0]!.thread_id, "t-corp");
            assert.equal(fac.listInboxThreads().length, 1);
            assert.equal(fac.listInboxThreads()[0]!.thread_id, "t-factory");

            assert.throws(
                () => core.open("tenant-corp-0001", "factory"),
                /factory namespaces must use getFactoryDb/,
            );
            assert.throws(
                () => factory.open("tenant-corp-0001", "corporate"),
                /factory plane refuses product/,
            );
        } finally {
            close();
        }
    });
});
