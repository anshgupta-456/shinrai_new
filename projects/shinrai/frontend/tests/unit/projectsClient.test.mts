// projectsClient.test.mts — where a project item opens, and how the create / edit forms read lists.
import assert from "node:assert/strict";
import test from "node:test";

import { itemHref, splitList } from "../../src/lib/projectLinks.ts";

test("each kind of project item opens where it lives", () => {
    assert.equal(itemHref("corporate", "email_thread", "1a2b"), "/corporate/email?thread=1a2b");
    assert.equal(itemHref("corporate", "file", "att_x y"), "/corporate/files?file=att_x%20y");
    assert.equal(itemHref("corporate", "meeting", "gmeet-abc-defg-hij-2026-11-23"), "/corporate/meetings?meeting=gmeet-abc-defg-hij-2026-11-23");
    assert.equal(itemHref("corporate", "chat", "dock-project-1"), "/corporate/assistant?chat=dock-project-1");
});

test("a list typed into a form is split on commas, new lines and Japanese commas", () => {
    assert.deepEqual(splitList("Orion, launch ,\nQ3"), ["Orion", "launch", "Q3"]);
    assert.deepEqual(splitList("信頼、プロジェクト，X"), ["信頼", "プロジェクト", "X"]);
    assert.deepEqual(splitList(" , ,"), []);
});
