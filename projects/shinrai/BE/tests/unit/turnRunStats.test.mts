/**
 * turnRunStats.test.mts — what the runtime measured for an answer rides WITH the stored turn.
 *
 * The context meter and the answer's token line are built from `run_finished`. Like the citations before them,
 * they lived only in the live stream, so a reloaded chat lost them. These tests pin the three places that keep
 * them: the column (also on a database created before it existed), the write, and the safe read-back.
 *
 * Hermetic: `:memory:` databases, one temp file for the old-database case.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import Database from "better-sqlite3";

import { openDbAt } from "../../src/db/shinraiDb.ts";
import { runStatsJson, storedRunStats } from "../../src/lib/runStats.ts";

const STATS = {
    usage: { input_tokens: 23200, output_tokens: 71 },
    context: { used_tokens: 11900, window_tokens: 32768, steps: 2, history_dropped: 0, results_pruned: 0 },
};

test("an answer's run stats are stored with the turn and listed back", () => {
    const db = openDbAt(":memory:");
    try {
        const h = db.open("t", "corporate");
        h.upsertChat({ chat_id: "c1", title: "" });
        h.appendTurn("c1", { role: "user", content: "what is in my inbox?" });
        const written = h.appendTurn("c1", { role: "assistant", content: "two threads", run_stats: runStatsJson(STATS) });
        assert.equal(written.run_stats, JSON.stringify(STATS));
        const [user, assistant] = h.listTurns("c1");
        assert.equal(user!.run_stats, "", "a turn written without stats stores none");
        assert.deepEqual(storedRunStats(assistant!.run_stats), STATS);
    } finally {
        db.close();
    }
});

test("stats stay inside their tenant and product", () => {
    const db = openDbAt(":memory:");
    try {
        const corp = db.open("t", "corporate");
        corp.upsertChat({ chat_id: "c1", title: "" });
        corp.appendTurn("c1", { role: "assistant", content: "a", run_stats: runStatsJson(STATS) });
        assert.deepEqual(db.open("t", "education").listTurns("c1"), []);
        assert.deepEqual(db.open("other", "corporate").listTurns("c1"), []);
    } finally {
        db.close();
    }
});

test("a database created before the column existed gains it, and its old turns read as 'no stats'", () => {
    const dir = mkdtempSync(join(tmpdir(), "shinrai-runstats-"));
    const file = join(dir, "old.db");
    try {
        const raw = new Database(file);
        raw.exec(`CREATE TABLE chat_turns (
            tenant_id TEXT NOT NULL, product TEXT NOT NULL, chat_id TEXT NOT NULL, seq INTEGER NOT NULL,
            role TEXT NOT NULL, content TEXT NOT NULL, persona TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, chat_id, seq));
            INSERT INTO chat_turns VALUES ('t', 'corporate', 'c1', 1, 'assistant', 'an old answer', '', '2026-01-01T00:00:00Z');`);
        raw.close();
        const db = openDbAt(file);
        try {
            const h = db.open("t", "corporate");
            const [old] = h.listTurns("c1");
            assert.equal(old!.content, "an old answer");
            assert.equal(old!.run_stats, "");
            assert.equal(storedRunStats(old!.run_stats), null);
            const fresh = h.appendTurn("c1", { role: "assistant", content: "a new answer", run_stats: runStatsJson(STATS) });
            assert.equal(fresh.seq, 2);
            assert.deepEqual(storedRunStats(h.listTurns("c1")[1]!.run_stats), STATS);
        } finally {
            db.close();
        }
    } finally {
        rmSync(dir, { recursive: true, force: true });
    }
});

test("nothing is stored for an empty report, and a corrupt stored value reads as 'no stats'", () => {
    assert.equal(runStatsJson({}), "");
    assert.equal(runStatsJson(undefined), "");
    assert.equal(runStatsJson({ usage: STATS.usage }), JSON.stringify({ usage: STATS.usage }));
    for (const raw of ["", "not json", "[]", "null", "7", '{"usage":"x"}', '{"context":{"used_tokens":5,"window_tokens":0}}']) {
        assert.equal(storedRunStats(raw), null, JSON.stringify(raw));
    }
    // What is read back is re-checked, never trusted: an edited row cannot put a string where the page divides.
    assert.deepEqual(storedRunStats('{"usage":{"input_tokens":5,"output_tokens":1},"context":{"used_tokens":"9","window_tokens":10}}'), {
        usage: { input_tokens: 5, output_tokens: 1 },
    });
});
