/**
 * agentSessions.test.mts — isolated Hermes sessions per work unit.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import test from "node:test";

import { isolatedAgentChatId } from "../../src/lib/agentSessions.ts";
import { calendarSuggestionWorkId } from "../../src/lib/google/extraction.ts";

test("isolatedAgentChatId is unique per work id and never the dock page", () => {
    const a = isolatedAgentChatId("grading", "file_aaa");
    const b = isolatedAgentChatId("dock-grading", "file_bbb");
    const exam = isolatedAgentChatId("exams", "file_src");
    assert.equal(a, "dock-grading:file_aaa");
    assert.equal(b, "dock-grading:file_bbb");
    assert.equal(exam, "dock-exams:file_src");
    assert.notEqual(a, "dock-grading");
    assert.notEqual(exam, "dock-exams");
    assert.notEqual(a, b);
});

test("calendar work ids differ per email and stay provenance-safe", () => {
    const cand = {
        title: "Meet",
        starts_at: "2026-08-28T09:00:00.000Z",
        ends_at: "2026-08-28T10:00:00.000Z",
    };
    const a = calendarSuggestionWorkId({ subject: "A", from_addr: "a@b.com" }, cand);
    const b = calendarSuggestionWorkId({ subject: "B", from_addr: "a@b.com" }, cand);
    assert.notEqual(a, b);
    assert.equal(
        calendarSuggestionWorkId({ subject: "A", from_addr: "a@b.com" }, cand, "msg-1"),
        "msg-1",
    );
    assert.match(isolatedAgentChatId("calendar", a), /^dock-calendar:[a-f0-9]{24}$/);
});
