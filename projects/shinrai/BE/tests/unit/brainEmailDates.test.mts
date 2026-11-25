/**
 * brainEmailDates.test.mts — the Assistant's grounding gives each email's sent day, not a UTC timestamp.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * groundInBrain against a fake GBrain that returns one email excerpt ("your interview today at 3:00 PM", sent two days
 * ago) and one company document carrying the same kind of line. Pinned: the email's Date line is the user's day, weekday
 * and "N days before today"; the document is untouched; the sources block says what "today" in a mail means.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

process.env.SHINRAI_DB_PATH = join(mkdtempSync(join(tmpdir(), "shinrai-brain-dates-")), "core.db");
process.env.SHINRAI_DEFAULT_TZ = "Asia/Kolkata";
delete process.env.SHINRAI_MULTIQUERY;

const sent = new Date(Date.now() - 2 * 86_400_000).toISOString();

const row = (document_id: string, content: string, score: number) => ({
    chunk_id: `${document_id}:chunk:0`,
    document_id,
    title: document_id,
    chunk_index: 0,
    content,
    char_start: 0,
    char_end: content.length,
    page_start: 1,
    page_end: 1,
    evidence_type: "chunk",
    table_index: null,
    bbox: null,
    score,
});

test("an email excerpt's Date line is the user's day and how long ago; a document is untouched", async () => {
    const brain = createServer((req, res) => {
        req.resume();
        req.on("end", () => {
            res.setHeader("content-type", "application/json");
            res.end(
                JSON.stringify({
                    abstained: false,
                    results: [
                        row("email-thread-t1", `[Email thread_id: t1 | Subject: Interview]\nFrom: info@tndrr.in  Date: ${sent}\nYour interview is today at 3:00 PM.`, 2.5),
                        row("file-policy", `Policy text. Date: ${sent}`, 1.2),
                    ],
                }),
            );
        });
    });
    await new Promise<void>((r) => brain.listen(0, "127.0.0.1", r));
    process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${(brain.address() as { port: number }).port}`;
    try {
        const { groundInBrain } = await import("../../src/lib/brainClient.ts");
        const g = await groundInBrain("tenant-a", "corporate", "when is my interview?");
        assert.ok(g, "grounded");
        const block = g!.contextBlock;
        assert.match(block, /Date: \w+day, \d{1,2} \w{3} \d{4}, \d{2}:\d{2} — 2 days before today \("today" in this message means \w+day, \d{1,2} \w{3} \d{4}; "tomorrow" means \w+day, \d{1,2} \w{3} \d{4}\)\nYour interview is today \[= \w+day, \d{1,2} \w{3}\] at 3:00 PM\./);
        // Live 2026-11-25: told the age, the model still followed the subject's "today"; the block now opens with the date.
        assert.match(block, /\nToday is \w+day, \d{1,2} \w{3} \d{4}\. The excerpts below are older/);
        assert.ok(block.includes(`Policy text. Date: ${sent}`), "the company's own document is shown as written");
        assert.match(block, /"today", "tomorrow" and similar words mean relative to that message's Date line/);
    } finally {
        brain.close();
    }
});
