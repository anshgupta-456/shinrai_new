/**
 * webhookDeliveries.test.mts — durable webhook idempotency (E-020).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The in-process delivery cache forgets on restart, so a replayed deliver_only
 * event double-records. The ledger is ns-gated SQLite: first claim wins, a
 * second handle on the same file still refuses, and a foreign ns cannot see it.
 */
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { openDbAt } from "../../src/db/shinraiDb.ts";

delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;

function tmpPath() {
    return join(mkdtempSync(join(tmpdir(), "shinrai-hook-dlv-")), "edu.db");
}

test("first claim of a delivery id succeeds; the second is a duplicate", () => {
    const db = openDbAt(tmpPath());
    const h = db.open("tenant-a", "education");
    assert.equal(h.claimWebhookDelivery("lms-submission", "dlv-1"), true);
    assert.equal(h.claimWebhookDelivery("lms-submission", "dlv-1"), false);
});

test("a new handle on the same db still refuses — the restart case", () => {
    const path = tmpPath();
    const first = openDbAt(path);
    assert.equal(first.open("tenant-a", "education").claimWebhookDelivery("lms", "dlv-restart"), true);
    first.close?.();
    const second = openDbAt(path);
    assert.equal(second.open("tenant-a", "education").claimWebhookDelivery("lms", "dlv-restart"), false);
});

test("a foreign ns does not see the claim", () => {
    const db = openDbAt(tmpPath());
    const edu = db.open("tenant-a", "education");
    const corp = db.open("tenant-a", "corporate");
    const other = db.open("tenant-b", "education");
    assert.equal(edu.claimWebhookDelivery("lms", "dlv-ns"), true);
    assert.equal(corp.claimWebhookDelivery("lms", "dlv-ns"), true, "corporate is a different ns");
    assert.equal(other.claimWebhookDelivery("lms", "dlv-ns"), true, "other tenant is a different ns");
    assert.equal(edu.claimWebhookDelivery("lms", "dlv-ns"), false);
});

test("the same id on a different route is a distinct delivery", () => {
    const db = openDbAt(tmpPath());
    const h = db.open("tenant-a", "education");
    assert.equal(h.claimWebhookDelivery("route-a", "dlv-x"), true);
    assert.equal(h.claimWebhookDelivery("route-b", "dlv-x"), true);
});
