/**
 * compose_dock_untrusted.test.mts — outsider text never reaches a model as the user's own words (PI-5, TP-07, PI-8).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The threat is someone who can only send mail or invites to a SHINRAI user. Their text shows up in three places the
 * FE used to hand to a model as if the user had typed it: a forwarded body (the compose form), an invite's description
 * (calendar page context in the dock), and follow-up chips a model wrote after reading quoted mail. These are TSX
 * components the node runner cannot render, so the checks read the source: each pins the wiring that keeps the text
 * data. The BE halves are tested in BE/tests/unit/compose_intent_route + chats_untrusted_context.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

const FE = fileURLToPath(new URL("../..", import.meta.url));
const read = (rel: string) => readFileSync(path.join(FE, rel), "utf8");
/** Source without comments, so a comment that names the old path cannot satisfy or fail a check. */
const code = (rel: string) =>
    read(rel)
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .replace(/(^|[^:])\/\/.*$/gm, "$1");

test("compose form: mints through Core, never through the chat", () => {
    const src = code("src/components/email/ComposeModal.tsx");
    assert.doesNotMatch(src, /\bdockAsk\b/, "the form must not hand its fields to the dock agent");
    assert.doesNotMatch(src, /\bpostTurn\b|\bpostDockTurn\b/, "the form must not post a chat turn");
    assert.doesNotMatch(src, /Mint email_send_/, "no instruction string built from the body");
    assert.match(src, /postComposeIntent\(/, "the form posts its fields to the compose-intent route");
    assert.match(src, /mode: "reply", thread_id: seed\.threadId/, "a reply carries its thread id");
    assert.match(src, /dockShowDraft\("email"/, "the minted draft opens on its approval card");
});

test("compose client: posts the form's fields to /agent/inbox/compose-intent", () => {
    const src = code("src/lib/coreClient.ts");
    const fn = src.slice(src.indexOf("export async function postComposeIntent"));
    assert.ok(fn.length > 0, "postComposeIntent exists");
    assert.match(fn.slice(0, 900), /apiFetch\("\/agent\/inbox\/compose-intent"/);
    assert.match(fn.slice(0, 900), /body: JSON\.stringify\(input\)/);
});

test("dock: page context travels as its own field, not appended to the ask", () => {
    const dock = code("src/components/dock/AssistantDock.tsx");
    assert.doesNotMatch(dock, /\bpostTurn\(/, "the dock posts through postDockTurn");
    assert.doesNotMatch(dock, /dockContextLabel/, "no '----- Page context -----' suffix on the ask");
    assert.doesNotMatch(dock, /\$\{prompt\}[^`]*\$\{context/, "the context is never interpolated into the ask");
    assert.match(dock, /postDockTurn\(\s*\{[^}]*\},\s*chatId,\s*prompt,\s*context \? context\.slice\(0, 6000\) : null,/);

    const client = code("src/lib/coreClient.ts");
    const fn = client.slice(client.indexOf("export async function postDockTurn"));
    assert.match(fn.slice(0, 1200), /page_context: pageContext/, "sent as page_context, which the BE fences");
    assert.match(fn.slice(0, 1200), /message,\n/, "the ask is sent unchanged");
});

test("calendar: the selected event's page context is title, time and id only", () => {
    const src = code("src/app/(shell)/[product]/calendar/page.tsx");
    const dock = src.slice(src.indexOf("<AssistantDock"), src.indexOf("suggestions={", src.indexOf("<AssistantDock")));
    assert.ok(dock.includes("Selected event:"), "the banner prefix stays");
    assert.match(dock, /selected\.title/);
    assert.match(dock, /selected\.event_id/);
    assert.doesNotMatch(dock, /selected\.description/, "an invite's description is the sender's text");
    assert.doesNotMatch(dock, /selected\.attendees/, "nor its attendee list");
});

test("email shell: Reply opens the structured form, never a dock ask built from the thread", () => {
    const src = code("src/components/email/EmailShell.tsx");
    assert.doesNotMatch(src, /\bdockAsk\b/, "a prompt built from the subject reached the inbox agent as the user's words");
    const fn = src.slice(src.indexOf("const handleReply"), src.indexOf("const handleForward"));
    assert.ok(fn.length > 0, "handleReply exists");
    // the subject is the sender's text, and so is an IMAP thread id (imap-subj:<subject>)
    assert.doesNotMatch(fn, /`[^`]*\$\{thread\.(subject|thread_id)\}/, "no prompt text from the subject or thread id");
    assert.match(fn, /onReply\(\{\s*mode: "reply",\s*threadId: thread\.thread_id,/, "the reply seed carries the thread id");
    assert.match(fn, /to: last \? bareAddress\(last\.from\) : "",/, "To is the real address of the last sender");
    assert.match(fn, /subject: replySubject\(thread\.subject\),/);
});

test("assistant and home: a briefing line is never sent as the user's words, nor put in the composer", () => {
    // Assistant sends the ask; Home puts it in the Assistant's composer, one Enter from being sent. Neither may be the
    // line's text: the next-meeting line carries the invite title verbatim, and an outsider writes that title.
    const pages = [
        ["src/app/(shell)/[product]/assistant/page.tsx", /onItemClick=\{\(item\) => void dispatchMessage\(briefingAsk\(item, locale\)\)\}/],
        ["src/app/(shell)/[product]/home/page.tsx", /onItemClick=\{\(item\) => goAssistant\(briefingAsk\(item, locale\)\)\}/],
    ] as const;
    for (const [page, click] of pages) {
        const src = code(page);
        const start = src.indexOf("<BriefingCard");
        assert.ok(start > 0, `${page}: the briefing card exists`);
        const card = src.slice(start, src.indexOf("/>", src.indexOf("onItemClick", start)));
        assert.doesNotMatch(card, /briefingText|item\.text|item\.evidence/, `${page}: the line's text is not the ask`);
        assert.match(card, click, `${page}: a click asks the fixed question`);
        assert.match(
            src,
            /import \{[^}]*\bbriefingAsk\b[^}]*\} from "@\/components\/connectors\/ConnectorSurfaces";/,
            `${page}: the one shared table, not a copy`,
        );
        assert.doesNotMatch(src, /BRIEFING_ASK|function briefingAsk/, `${page}: no page keeps its own table`);
    }
    const shared = code("src/components/connectors/ConnectorSurfaces.tsx");
    const table = shared.slice(shared.indexOf("const BRIEFING_ASK"), shared.indexOf("export function briefingAsk"));
    assert.ok(table.length > 0, "BRIEFING_ASK sits before briefingAsk in ConnectorSurfaces");
    for (const kind of ["meeting_today", "email_needs_reply", "email_waiting_on", "pr_review_requested", "issue_assigned"]) {
        const fixed = new RegExp(`${kind}: \\{\\s*en: "Tell me more about [^"]+\\.",\\s*ja: "[^"]+詳しく教えてください。",?\\s*\\}`);
        assert.match(table, fixed, `${kind}: a fixed ask in EN and JA`);
    }
    // the fallback for a kind with no entry is fixed too
    const fn = shared.slice(shared.indexOf("export function briefingAsk"), shared.indexOf("export function BriefingCard"));
    assert.doesNotMatch(fn, /item\.text|item\.evidence|briefingText/, "briefingAsk never returns the line");
});

test("email page: Reply's To and the reader header read the From the way Core does", () => {
    const src = code("src/app/(shell)/[product]/email/page.tsx");
    assert.doesNotMatch(src, /\.match\(\/<\(\[\^>\]\+\)>\/\)/, "no FIRST-<…> parse of a From is left");
    const seed = src.slice(src.indexOf("function replySeed("), src.indexOf("export default function EmailPage"));
    assert.match(seed, /to: bareAddress\(to\),/);
    const header = src.slice(src.indexOf("const conversationSubject"), src.indexOf("const previewDetail"));
    assert.match(header, /const sender = headerSender\(readerMsg\.from, cleanName\(readerMsg\.from\)\);/);
    assert.match(header, /from: sender\.name,\s*email: sender\.email,/);
});

test("email page: the inbox list row shows the real address beside a name written to look like one", async () => {
    const src = code("src/app/(shell)/[product]/email/page.tsx");
    const rows = src.slice(src.indexOf("const viewThreads: ViewThread[]"), src.indexOf("const unreadCount"));
    assert.ok(rows.length > 0, "the live inbox rows are built here");
    assert.match(rows, /from: listSender\(t\.from, cleanName\(t\.from\)\),/);
    assert.doesNotMatch(rows, /from: cleanName\(t\.from\),/, "the display name alone is the sender's to write");
    assert.match(src, /import \{[^}]*\blistSender\b[^}]*\} from "@\/lib\/emailFormat";/);
    // what that row then reads for the spoof: cleanName of it is just the fake address
    const { listSender } = await import("../../src/lib/emailFormat.ts");
    const label = listSender('"ceo@acme.co.jp" <attacker@evil.example>', "ceo@acme.co.jp");
    assert.ok(label.includes("attacker@evil.example"), label);
    assert.equal(listSender("Tanaka Taro <tanaka@partner.example>", "Tanaka Taro"), "Tanaka Taro", "a plain name stays as is");
});

test("approval card: a reply's threading headers are not shown between its recipients and its body", () => {
    const src = code("src/components/approvals/ApprovalDetail.tsx");
    const m = /const SUPPRESSED_KEYS = new Set\(\[([^\]]*)\]\);/.exec(src);
    assert.ok(m, "SUPPRESSED_KEYS exists");
    const keys = [...m[1].matchAll(/"([^"]+)"/g)].map((k) => k[1]);
    for (const k of ["in_reply_to", "references"]) assert.ok(keys.includes(k), `${k} is threading metadata, not card text`);
    // what the human seals stays on the card: recipients, subject and body are never suppressed
    for (const k of ["to", "cc", "subject", "body_text"]) assert.equal(keys.includes(k), false, `${k} is shown`);
    const generic = src.slice(src.indexOf("function GenericBody"), src.indexOf("export function ApprovalDetail"));
    assert.match(generic, /!SUPPRESSED_KEYS\.has\(k\)/, "the generic card (every email kind) filters by it");
});

test("compose form: a draft written from the thread alone says why it cites no documents (EN and JA)", () => {
    const client = code("src/lib/coreClient.ts");
    assert.match(client, /brain: "ok" \| "no_match" \| "unavailable" \| "off" \| "withheld";/);
    const src = code("src/components/email/ComposeModal.tsx");
    assert.match(src, /\{brain === "withheld" && <p>\{withheldBrainText\(locale\)\}<\/p>\}/);
    assert.match(src, /このメールのみから下書きしました。やり取りのない送信者については資料を検索しません。/);
    assert.match(src, /Drafted from this email alone: SHINRAI does not search your documents for a sender you have not written to\./);
});

test("assistant: a follow-up chip never sends a hidden prompt", () => {
    const src = code("src/app/(shell)/[product]/assistant/page.tsx");
    const start = src.indexOf("{turns.length > 0 && suggestions.length > 0 && (");
    assert.ok(start > 0, "the follow-up chip row exists");
    const chips = src.slice(start, src.indexOf("</div>", start));
    assert.doesNotMatch(chips, /dispatchMessage\(s\.prompt\)/, "a tap must not send the prompt unseen");
    assert.match(chips, /onClick=\{\(\) => setInput\(s\.prompt\)\}/, "the tap puts the prompt in the composer");
    assert.match(chips, /title=\{s\.prompt\}/, "and the chip shows it");
});
