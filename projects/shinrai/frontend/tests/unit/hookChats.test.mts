/**
 * hookChats.test.mts — LMS deliver_only records stay out of the dock (E-019).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * hook:<route> chats are the durable webhook ledger. They must never match a
 * page dock id, or a teacher opening the dock would feed untrusted LMS text
 * into the next grading turn.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { isDockPageChat, isHookChat, hookChatsOf } from "../../src/lib/hookChats.ts";

test("a webhook record id is a hook chat and not a grading dock chat", () => {
    assert.equal(isHookChat("hook:lms-submission"), true);
    assert.equal(isDockPageChat("hook:lms-submission", "grading"), false);
});

test("a grading dock id is not a hook chat", () => {
    assert.equal(isHookChat("dock-grading"), false);
    assert.equal(isHookChat("dock-grading-ab12cd34"), false);
    assert.equal(isDockPageChat("dock-grading", "grading"), true);
    assert.equal(isDockPageChat("dock-grading-ab12cd34", "grading"), true);
});

test("an empty hook prefix is not a record", () => {
    assert.equal(isHookChat("hook:"), false);
    assert.equal(isHookChat("hook"), false);
    assert.equal(isHookChat(""), false);
});

test("hookChatsOf keeps only hook records and ignores the dock", () => {
    const rows = hookChatsOf([
        { chat_id: "dock-grading", title: "Grading" },
        { chat_id: "hook:lms-submission", title: "✦ lms-submission" },
        { chat_id: "hook:", title: "empty" },
        { chat_id: "assistant", title: "Main" },
    ]);
    assert.deepEqual(
        rows.map((r) => r.chat_id),
        ["hook:lms-submission"],
    );
});
