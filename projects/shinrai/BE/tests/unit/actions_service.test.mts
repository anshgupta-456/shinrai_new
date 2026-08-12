/**
 * actions_service.test.mts — dedup, ordering, filtering, lifecycle (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The service is what stops surfaces from disagreeing. If Home and Email both
 * call these functions, they cannot show different "most important" work, and a
 * dismissed Action cannot reappear on one page but not another.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    compareActions,
    dedupeActions,
    filterActions,
} from "../../src/lib/actions/service.ts";
import { ACTION_TRANSITIONS, type Action } from "../../src/lib/actions/types.ts";

const NOW = "2026-08-06T09:00:00.000Z";

function action(over: Partial<Action> = {}): Action {
    return {
        id: "gmail:email_thread:th-1:approve",
        title: "Q3 budget",
        description: "Can you approve the Q3 budget?",
        action_type: "approve",
        source: "Gmail",
        source_connector: "gmail",
        source_reference: { kind: "email_thread", id: "th-1" },
        owner: "me@corp.com",
        assignee: "me@corp.com",
        priority: "normal",
        deadline: null,
        created_at: NOW,
        updated_at: NOW,
        status: "suggested",
        confidence: 0.9,
        evidence: [{ kind: "message", ref: "msg-1" }],
        reasoning: "the message asks for an approval",
        suggested_by: "deterministic",
        accepted_by: null,
        completed_at: null,
        ...over,
    };
}

/* ── deduplication ──────────────────────────────────────────────────────── */

test("the same work from the same object collapses to ONE Action", () => {
    const out = dedupeActions([action(), action()]);
    assert.equal(out.length, 1);
});

test("different work from the same object stays separate", () => {
    const out = dedupeActions([
        action(),
        action({ id: "gmail:email_thread:th-1:reply", action_type: "reply" }),
    ]);
    assert.equal(out.length, 2);
});

test("on collision the HIGHER-confidence Action wins its fields", () => {
    // A deterministic rule must always beat an inference about the same work.
    const out = dedupeActions([
        action({ confidence: 0.55, suggested_by: "llm", title: "inferred title" }),
        action({ confidence: 0.9, suggested_by: "deterministic", title: "deterministic title" }),
    ]);
    assert.equal(out.length, 1);
    assert.equal(out[0]?.title, "deterministic title");
    assert.equal(out[0]?.suggested_by, "deterministic");
});

test("evidence from BOTH sides is unioned — more proof is strictly better", () => {
    const out = dedupeActions([
        action({ confidence: 0.9, evidence: [{ kind: "message", ref: "msg-1" }] }),
        action({ confidence: 0.55, evidence: [{ kind: "inferred_from", ref: "msg-1", quote: "q" }] }),
    ]);
    assert.equal(out[0]?.evidence.length, 2);
});

test("duplicate evidence entries are not double-counted", () => {
    const ev = [{ kind: "message", ref: "msg-1" }];
    const out = dedupeActions([action({ confidence: 0.9, evidence: ev }), action({ confidence: 0.5, evidence: ev })]);
    assert.equal(out[0]?.evidence.length, 1);
});

test("the EARLIEST sighting is kept — 'waiting since' must not reset", () => {
    const out = dedupeActions([
        action({ created_at: "2026-08-06T09:00:00.000Z" }),
        action({ created_at: "2026-08-01T09:00:00.000Z", confidence: 0.95 }),
    ]);
    assert.equal(out[0]?.created_at, "2026-08-01T09:00:00.000Z");
});

test("a stated deadline survives a merge with a dateless duplicate", () => {
    const out = dedupeActions([
        action({ confidence: 0.95, deadline: null }),
        action({ confidence: 0.5, deadline: "2026-08-07T23:59:59.000Z" }),
    ]);
    assert.equal(out[0]?.deadline, "2026-08-07T23:59:59.000Z");
});

test("dedupe of an empty list is empty, not a throw", () => {
    assert.deepEqual(dedupeActions([]), []);
});

/* ── ordering: defined once, for every surface ──────────────────────────── */

test("open work sorts before completed and dismissed work", () => {
    const sorted = [
        action({ id: "c", status: "completed" }),
        action({ id: "d", status: "dismissed" }),
        action({ id: "s", status: "suggested" }),
    ].sort(compareActions);
    assert.deepEqual(sorted.map((a) => a.id), ["s", "c", "d"]);
});

test("within a status, priority decides", () => {
    const sorted = [
        action({ id: "low", priority: "low" }),
        action({ id: "urgent", priority: "urgent" }),
        action({ id: "normal", priority: "normal" }),
        action({ id: "high", priority: "high" }),
    ].sort(compareActions);
    assert.deepEqual(sorted.map((a) => a.id), ["urgent", "high", "normal", "low"]);
});

test("within a priority, the soonest stated deadline wins", () => {
    const sorted = [
        action({ id: "later", deadline: "2026-09-01T00:00:00Z" }),
        action({ id: "sooner", deadline: "2026-08-07T00:00:00Z" }),
    ].sort(compareActions);
    assert.deepEqual(sorted.map((a) => a.id), ["sooner", "later"]);
});

test("undated work sorts AFTER dated work of the same priority", () => {
    const sorted = [
        action({ id: "undated", deadline: null }),
        action({ id: "dated", deadline: "2026-09-01T00:00:00Z" }),
    ].sort(compareActions);
    assert.deepEqual(sorted.map((a) => a.id), ["dated", "undated"]);
});

/* ── filtering + search ─────────────────────────────────────────────────── */

const CORPUS = [
    action({ id: "a1", status: "suggested", source_connector: "gmail", action_type: "approve", priority: "urgent" }),
    action({ id: "a2", status: "accepted", source_connector: "github", action_type: "review", priority: "normal", title: "Fix retry backoff" }),
    action({ id: "a3", status: "dismissed", source_connector: "google_calendar", action_type: "attend", deadline: "2026-08-07T00:00:00Z" }),
];

test("filters by single status and by a status list", () => {
    assert.equal(filterActions(CORPUS, { status: "accepted" }).length, 1);
    assert.equal(filterActions(CORPUS, { status: ["suggested", "accepted"] }).length, 2);
});

test("filters by connector, type and priority", () => {
    assert.equal(filterActions(CORPUS, { connector: "github" })[0]?.id, "a2");
    assert.equal(filterActions(CORPUS, { action_type: "attend" })[0]?.id, "a3");
    assert.equal(filterActions(CORPUS, { priority: "urgent" })[0]?.id, "a1");
});

test("search is case-insensitive across title, description and reasoning", () => {
    assert.equal(filterActions(CORPUS, { q: "RETRY" })[0]?.id, "a2");
    assert.equal(filterActions(CORPUS, { q: "approval" }).length, 3); // in `reasoning`
    assert.equal(filterActions(CORPUS, { q: "nonexistent" }).length, 0);
});

test("due_before excludes undated work rather than assuming a date", () => {
    const out = filterActions(CORPUS, { due_before: "2026-08-08T00:00:00Z" });
    assert.deepEqual(out.map((a) => a.id), ["a3"]);
});

test("an empty query returns everything", () => {
    assert.equal(filterActions(CORPUS, {}).length, 3);
});

/* ── lifecycle rules ────────────────────────────────────────────────────── */

test("the documented lifecycle allows exactly the intended moves", () => {
    assert.deepEqual(ACTION_TRANSITIONS.suggested.sort(), ["accepted", "completed", "dismissed", "scheduled"]);
    assert.deepEqual(ACTION_TRANSITIONS.accepted.sort(), ["completed", "dismissed", "scheduled"]);
});

test("completed and dismissed are TERMINAL — a decision is a record, not a draft", () => {
    assert.deepEqual(ACTION_TRANSITIONS.completed, []);
    assert.deepEqual(ACTION_TRANSITIONS.dismissed, []);
});
