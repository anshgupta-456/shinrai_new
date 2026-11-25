/**
 * htmlText.ts — plain text from an HTML email body.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Used where a message has NO text/plain part. The Gmail parser falls back to the HTML part, and without this
 * the raw markup (`<style>…`, `<div class=…>`) became the message's body_text: stored as the inbox snippet,
 * fed to the triage/summary prompts, and indexed into the Brain as retrieval text.
 *
 * Not a sanitiser: the output is plain text and is never rendered as HTML (the reader shows body_html in a
 * sandboxed iframe). Pure and dependency-free.
 */

const NAMED_ENTITIES: Record<string, string> = {
    nbsp: " ",
    amp: "&",
    lt: "<",
    gt: ">",
    quot: '"',
    apos: "'",
    mdash: "—",
    ndash: "–",
    hellip: "…",
    bull: "•",
    middot: "·",
    copy: "©",
    reg: "®",
    yen: "¥",
    euro: "€",
    pound: "£",
    laquo: "«",
    raquo: "»",
    lsquo: "‘",
    rsquo: "’",
    ldquo: "“",
    rdquo: "”",
    // Invisible joiners and the soft hyphen: preheader filler in marketing mail (a grapheme joiner and &zwnj;, hundreds of times).
    zwnj: "",
    zwj: "",
    shy: "",
};

/** One pass, so `&amp;lt;` becomes the text `&lt;` and is not decoded a second time. */
function decodeEntities(s: string): string {
    return s.replace(/&(#x[0-9a-f]+|#[0-9]+|[a-z][a-z0-9]*);/gi, (whole, body: string) => {
        if (body[0] === "#") {
            const code = body[1].toLowerCase() === "x" ? parseInt(body.slice(2), 16) : parseInt(body.slice(1), 10);
            // 0 and the surrogate range are not characters; leave the entity as written rather than emit junk
            if (!Number.isFinite(code) || code <= 0 || code > 0x10ffff || (code >= 0xd800 && code <= 0xdfff)) return whole;
            return String.fromCodePoint(code);
        }
        return NAMED_ENTITIES[body.toLowerCase()] ?? whole;
    });
}

export function htmlToPlainText(html: string): string {
    let s = html;
    // Comments first (Outlook's conditional `<!--[if mso]> … <![endif]-->` is one), then blocks that hold no text.
    s = s.replace(/<!--[\s\S]*?-->/g, " ");
    // The document type declaration (`<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 …">`) is not a tag the rule below reads.
    s = s.replace(/<!doctype\b[^>]*>/gi, " ");
    s = s.replace(/<(script|style|head|title|noscript|svg)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, " ");
    // Structure becomes whitespace: line breaks for blocks, a space between table cells.
    s = s.replace(/<(br|hr)\b[^>]*>/gi, "\n");
    s = s.replace(/<\/(p|div|tr|li|ul|ol|table|blockquote|section|article|header|footer|pre|h[1-6])\s*>/gi, "\n");
    s = s.replace(/<\/(td|th)\s*>/gi, " ");
    // Every other tag is dropped WITHOUT inserting a space, so `inter<b>national</b>` stays one word.
    s = s.replace(/<\/?[a-z][^>]*>/gi, "");
    s = decodeEntities(s);
    // Invisible filler characters carry no text (a grapheme joiner, zero-width spaces and joiners, the BOM, soft hyphens).
    s = s.replace(/[\u034F\u200B-\u200D\u2060\uFEFF\u00AD]+/gu, "");
    return s
        .replace(/[ \t 　]+/g, " ")
        .replace(/ *\n */g, "\n")
        .replace(/\n{3,}/g, "\n\n")
        .trim();
}
