/**
 * htmlText.test.mts — plain text from an HTML email body (src/lib/htmlText.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Pure function; no network, db or fs. These pin what matters for email: the visible text survives intact
 * (words are not split, entities decode exactly once), and nothing that is not text — style blocks, scripts,
 * comments, tags — reaches the inbox snippet, the triage prompts or the Brain.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { htmlToPlainText } from "../../src/lib/htmlText.ts";

test("an itinerary: tags, head and style vanish; the visible sentences survive", () => {
    const html =
        '<html><head><style>body{font-family:Arial}</style></head><body><div class="x"><p>Your flight <b>NH 205</b> departs at 09:40 on 15 November.</p><p>Gate &amp; terminal: T2 &mdash; see you there.</p></div></body></html>';
    assert.equal(
        htmlToPlainText(html),
        "Your flight NH 205 departs at 09:40 on 15 November.\nGate & terminal: T2 — see you there.",
    );
});

test("script, style, title, comments and Outlook conditional blocks contribute nothing", () => {
    const html =
        "<title>Newsletter</title><!--[if mso]><style>.a{x:y}</style><![endif]--><script>alert('x')</script><style>.b{c:d}</style><p>Only this.</p><!-- tracking pixel -->";
    assert.equal(htmlToPlainText(html), "Only this.");
});

test("inline tags never split a word, but table cells and blocks stay separated", () => {
    assert.equal(htmlToPlainText("inter<b>national</b> <span>trade</span>"), "international trade");
    assert.equal(
        htmlToPlainText("<table><tr><td>Item</td><td>Price</td></tr><tr><td>Pump</td><td>4,250</td></tr></table>"),
        "Item Price\nPump 4,250",
    );
    assert.equal(htmlToPlainText("line one<br>line two<br/>line three"), "line one\nline two\nline three");
});

test("entities decode exactly once, numeric forms work, unknown ones are left as written", () => {
    assert.equal(htmlToPlainText("&amp;lt;b&amp;gt;"), "&lt;b&gt;", "&amp;lt; must become the text &lt;, not <");
    assert.equal(htmlToPlainText("&#65;&#x42;&#12354;"), "ABあ");
    assert.equal(htmlToPlainText("&nbsp;a&nbsp;&nbsp;b"), "a b", "non-breaking spaces collapse");
    assert.equal(htmlToPlainText("&notanentity; &#0; &#xD800;"), "&notanentity; &#0; &#xD800;");
});

test("Japanese text and full-width spaces survive", () => {
    assert.equal(htmlToPlainText("<p>見積書を添付します。　ご確認ください。</p>"), "見積書を添付します。 ご確認ください。");
});

test("a bare less-than in text is not mistaken for a tag", () => {
    assert.equal(htmlToPlainText("<p>if a < b then c</p>"), "if a < b then c");
});

test("empty and whitespace-only input give an empty string", () => {
    assert.equal(htmlToPlainText(""), "");
    assert.equal(htmlToPlainText("  <div> </div>\n<p>&nbsp;</p> "), "");
});

test("a very large body is converted in linear time", () => {
    const html = "<div><p>row <b>x</b> &amp; y</p></div>".repeat(60_000); // ~2.3 MB
    const t0 = Date.now();
    const out = htmlToPlainText(html);
    assert.ok(Date.now() - t0 < 3000, `took ${Date.now() - t0} ms`);
    assert.ok(out.startsWith("row x & y\n\nrow x & y"), "a paragraph inside a div leaves one blank line between blocks");
});

test("an unclosed block does not swallow the rest of the message", () => {
    // <style> with no closing tag: the regex needs the close to match, so the text after it must still be present
    assert.ok(htmlToPlainText("<style>.a{b:c}<p>Visible after an unclosed style.</p>").includes("Visible after an unclosed style."));
});

test("the doctype and the invisible preheader filler of marketing mail are dropped", () => {
    const filler = "\u034f&zwnj; ".repeat(40);
    const out = htmlToPlainText(
        `<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"><html><body><div>${filler}</div><p>Stats 2026</p>\u200b&zwj;&shy;</body></html>`,
    );
    assert.equal(out, "Stats 2026");
    // ordinary text keeps its characters, Japanese included
    assert.equal(htmlToPlainText("<p>\u5951\u7d04\u66f8 &amp; terms</p>"), "\u5951\u7d04\u66f8 & terms");
});
