/**
 * htmlTableToMarkdown.ts — flatten the vision lane's HTML tables to Markdown.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Unlimited-OCR reconstructs tabular layout as real `<table><tr><td>` HTML.
 * That is GOOD extraction — the structure is the part deterministic OCR loses —
 * but it must not reach the index as raw markup:
 *
 *   · Files renders the extract as PLAIN TEXT, so the reader sees tag soup
 *     instead of a table (live 2026-08-22: 65 `<td>` in one screenshot).
 *   · Retrieval is worse for it too — `td`/`tr` are meaningless tokens that
 *     dilute both the embedding and BM25 against the words that matter.
 *
 * So the structure is kept and the markup is not: one Markdown pipe table per
 * `<table>`. Fail-soft by construction — anything that does not parse as a
 * table degrades to its text content rather than throwing or being dropped.
 */

const TABLE_RE = /<table\b[^>]*>([\s\S]*?)<\/table>/gi;
const ROW_RE = /<tr\b[^>]*>([\s\S]*?)<\/tr>/gi;
const CELL_RE = /<t[dh]\b[^>]*>([\s\S]*?)<\/t[dh]>/gi;
// Only table-structural tags are stripped as a fallback. A document may legitimately
// contain other angle-bracket text (code, generics, JA arrows) — never eat that.
const TABLE_TAG_RE = /<\/?(?:table|thead|tbody|tfoot|tr|td|th|caption|colgroup|col)\b[^>]*>/gi;
const ANY_TAG_RE = /<[^>]{1,200}>/g;

function decodeEntities(s: string): string {
    return s
        .replace(/&nbsp;/gi, " ")
        .replace(/&lt;/gi, "<")
        .replace(/&gt;/gi, ">")
        .replace(/&quot;/gi, '"')
        .replace(/&#0?39;|&apos;/gi, "'")
        // ampersand LAST so "&amp;lt;" does not become "<"
        .replace(/&amp;/gi, "&");
}

/** One cell's visible text: inner markup gone, entities decoded, pipes escaped. */
function cellText(raw: string): string {
    return decodeEntities(raw.replace(ANY_TAG_RE, " "))
        .replace(/\s+/g, " ")
        .trim()
        .replace(/\|/g, "\\|");
}

function rowsOf(tableInner: string): string[][] {
    const rows: string[][] = [];
    for (const rowMatch of tableInner.matchAll(ROW_RE)) {
        const cells: string[] = [];
        for (const cellMatch of rowMatch[1].matchAll(CELL_RE)) cells.push(cellText(cellMatch[1]));
        if (cells.length) rows.push(cells);
    }
    return rows;
}

function toPipeTable(rows: string[][]): string {
    const width = Math.max(...rows.map((r) => r.length));
    const pad = (r: string[]) => [...r, ...Array(width - r.length).fill("")];
    const line = (r: string[]) => `| ${pad(r).join(" | ")} |`;
    // The generator's first row is the header row; a leading empty corner cell
    // (row/column label tables) is normal and stays, so columns keep aligning.
    const out = [line(rows[0]), `| ${Array(width).fill("---").join(" | ")} |`];
    for (const r of rows.slice(1)) out.push(line(r));
    return out.join("\n");
}

/**
 * Replace every `<table>` in `md` with an equivalent Markdown pipe table.
 * Non-table content passes through untouched; leftover table tags are stripped.
 */
export function htmlTablesToMarkdown(md: string): string {
    if (!md || !/<table\b/i.test(md)) return md;
    const converted = md.replace(TABLE_RE, (whole, inner: string) => {
        const rows = rowsOf(inner);
        if (!rows.length) {
            // Not a table we understand — keep the words, drop the markup.
            const text = cellText(whole);
            return text ? `\n${text}\n` : "";
        }
        return `\n${toPipeTable(rows)}\n`;
    });
    // An unclosed <table> leaves structural tags behind; they are never content.
    // Collapse runs of spaces ONLY outside table rows: a padded empty cell is
    // "|  |", and a global collapse corrupts the alignment just built.
    return converted
        .replace(TABLE_TAG_RE, " ")
        .split("\n")
        .map((line) => (line.trimStart().startsWith("|") ? line : line.replace(/[ \t]{2,}/g, " ")))
        .join("\n");
}
