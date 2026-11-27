// What the Corporate Files library lists.
//
// Records that own a cockpit of their own (recordings, minutes, grading submissions) stay out of Files. A meeting's
// transcript used to stay out too, so a meeting left nothing anyone could open in Files; since 2026-11-27 the BE writes
// every meeting transcript as a Markdown document (BE lib/transcriptDocument.ts) and Files lists it in its Transcripts
// folder — the meeting's own transcript only: not one set aside for a fuller transcript of the same meeting, and not one
// whose document has not been written yet.
//
// Kept pure and dependency-free so the unit tests can import it without React or Next.

const RECORD_KINDS = new Set(["recording", "transcript", "minutes", "submission"]);

function metaOf(row: { meta?: string | null }): Record<string, unknown> {
    try {
        const m = JSON.parse(row.meta || "{}") as unknown;
        return m && typeof m === "object" && !Array.isArray(m) ? (m as Record<string, unknown>) : {};
    } catch {
        return {};
    }
}

/** A transcript document's name in Files: its file name (`<meeting> — transcript (<day>).md`), not the recording's title. */
export function transcriptDocName(row: { kind: string; name: string; meta?: string | null }): string | null {
    if (row.kind !== "transcript") return null;
    const m = metaOf(row);
    return typeof m.blob_ext === "string" && m.blob_ext.toLowerCase() === ".md" && row.name.toLowerCase().endsWith(".md") ? row.name : null;
}

/**
 * A transcript's Files badge, from what its row records about the Brain (`brain`): its chunk count is only recorded since
 * 2026-11-27, and a transcript indexed before that showed "Not indexed" though the Brain held it. null: not a transcript.
 */
export function transcriptBadge(row: { kind: string; meta?: string | null }): "indexed" | "embedding" | "unindexed" | null {
    if (row.kind !== "transcript") return null;
    const brain = metaOf(row).brain;
    if (brain === "indexed") return "indexed";
    if (brain === "pending" || brain === undefined) return "embedding";
    return "unindexed";
}

export function shownInFiles(row: { kind: string; meta?: string | null }): boolean {
    if (row.kind === "transcript") {
        const m = metaOf(row);
        return m.superseded !== true && typeof m.blob_ext === "string" && m.blob_ext.toLowerCase() === ".md";
    }
    return !RECORD_KINDS.has(row.kind);
}
