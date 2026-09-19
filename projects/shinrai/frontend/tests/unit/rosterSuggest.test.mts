/**
 * rosterSuggest.test.mts — name-block candidates sort first, never replace the list.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { rankRosterByHint } from "../../src/lib/rosterSuggest.ts";

test("suggested ids come first, in hint order, without dropping the rest", () => {
    const students = [
        { student_id: "a", roster_name: "Ada" },
        { student_id: "b", roster_name: "山田太郎" },
        { student_id: "c", roster_name: "佐藤" },
    ];
    const ranked = rankRosterByHint(students, ["b"]);
    assert.deepEqual(
        ranked.map((s) => s.student_id),
        ["b", "a", "c"],
    );
});

test("unknown suggested ids are ignored; empty hint leaves order", () => {
    const students = [
        { student_id: "a", roster_name: "Ada" },
        { student_id: "b", roster_name: "Bob" },
    ];
    assert.deepEqual(
        rankRosterByHint(students, ["nope"]).map((s) => s.student_id),
        ["a", "b"],
    );
    assert.deepEqual(
        rankRosterByHint(students, []).map((s) => s.student_id),
        ["a", "b"],
    );
});
