/**
 * emailBrainTextFormat.test.mts — mail indexed in an older form of Brain text is indexed again, once.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A "plain text" part that is really an HTML page went into the Brain tag for tag until such text was read as HTML
 * (emailBrainIndex.ts readableBody). The fix applied only to mail indexed after it: a thread is indexed again only when a
 * new message arrives, so 1,509 of the operator's 6,897 threads kept `<!DOCTYPE html PUBLIC …` and a screen of blank lines
 * as their Brain text, and the Assistant cited them that way (2026-11-26). email_brain_index now records the form of the
 * text (text_format); the column's arrival marks those threads once, and every later mark writes the current form.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import Database from "better-sqlite3";
import { openDbAt, EMAIL_BRAIN_TEXT_FORMAT } from "../../src/db/shinraiDb.ts";

const T = "tenant-a";
const P = "corporate" as const;
const AT = "2026-10-20T09:00:00.000Z";

function seed(path: string): void {
    const db = openDbAt(path);
    const h = db.open(T, P);
    const bodies: Record<string, string> = {
        page: "<!DOCTYPE html PUBLIC '-//W3C//DTD XHTML 1.0 Transitional//EN'><html><body><p>r/TeluguJournals: a post</p></body></html>",
        spaced: "\n  <html><body>Weekly digest</body></html>",
        plain: "Thanks, the invoice is attached.",
        lessThan: "<3 see you soon", // starts with "<" but is no page; indexing it again is harmless
    };
    for (const [id, body] of Object.entries(bodies)) {
        h.upsertInboxThread({ thread_id: id, account_id: "google-primary", subject: `Subject ${id}`, last_message_at: AT });
        h.upsertInboxMessage({ message_id: `${id}-m1`, thread_id: id, from_addr: "a@example.com", sent_at: AT, body_text: body });
        h.markThreadBrainIndexed(id, AT);
    }
    db.close();
}

const pending = (path: string) => {
    const db = openDbAt(path);
    const ids = db.open(T, P).listThreadsPendingBrainIndex(50).map((t) => t.thread_id).sort();
    db.close();
    return ids;
};

test("a database from before the text format queues its HTML-page threads again, and nothing else", () => {
    const path = join(mkdtempSync(join(tmpdir(), "shinrai-brain-format-")), "s.db");
    seed(path);
    assert.deepEqual(pending(path), [], "freshly marked threads are not pending");

    // The column did not exist before this change.
    const raw = new Database(path);
    raw.exec("ALTER TABLE email_brain_index DROP COLUMN text_format");
    raw.close();

    assert.deepEqual(pending(path), ["lessThan", "page", "spaced"]);
});

test("the one-time mark happens once: a re-indexed thread stays done across restarts", () => {
    const path = join(mkdtempSync(join(tmpdir(), "shinrai-brain-format-")), "s.db");
    seed(path);
    const raw = new Database(path);
    raw.exec("ALTER TABLE email_brain_index DROP COLUMN text_format");
    raw.close();

    let db = openDbAt(path);
    const h = db.open(T, P);
    for (const t of h.listThreadsPendingBrainIndex(50)) h.markThreadBrainIndexed(t.thread_id, t.last_message_at);
    db.close();

    assert.deepEqual(pending(path), [], "nothing pending once indexed again");
    assert.deepEqual(pending(path), [], "and a second start does not queue them again");

    db = openDbAt(path);
    const format = new Database(path, { readonly: true })
        .prepare("SELECT DISTINCT text_format AS f FROM email_brain_index")
        .all()
        .map((r) => (r as { f: number }).f);
    db.close();
    assert.deepEqual(format, [EMAIL_BRAIN_TEXT_FORMAT]);
});

test("a thread marked in an older form than the current one is pending; the current form is not", () => {
    const path = join(mkdtempSync(join(tmpdir(), "shinrai-brain-format-")), "s.db");
    seed(path);
    const raw = new Database(path);
    raw.prepare("UPDATE email_brain_index SET text_format = ? WHERE thread_id = 'plain'").run(EMAIL_BRAIN_TEXT_FORMAT - 1);
    raw.close();
    assert.deepEqual(pending(path), ["plain"]);
});

test("a new message still makes a thread pending, as before", () => {
    const path = join(mkdtempSync(join(tmpdir(), "shinrai-brain-format-")), "s.db");
    seed(path);
    const db = openDbAt(path);
    const h = db.open(T, P);
    const later = "2026-11-26T06:00:00.000Z";
    h.upsertInboxMessage({ message_id: "plain-m2", thread_id: "plain", from_addr: "b@example.com", sent_at: later, body_text: "Received." });
    h.upsertInboxThread({ thread_id: "plain", account_id: "google-primary", subject: "Subject plain", last_message_at: later });
    db.close();
    assert.deepEqual(pending(path), ["plain"]);
});
