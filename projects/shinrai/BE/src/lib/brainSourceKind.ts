/**
 * brainSourceKind.ts — what each Brain search hit IS: a mail thread, a mail attachment, a meeting transcript or a document.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The Brain page's tabs (Documents / Mail / Meetings) and each hit's label need it, and the search answer did not carry it,
 * so every hit read "Document" and the Mail and Meetings tabs always said 0. Mail and attachments are told apart by the ids
 * this backend gives them; a transcript is a files row whose kind says so (the same rule the transcript indexer uses).
 */
import { EMAIL_THREAD_DOC_PREFIX } from "./google/emailBrainIndex.ts";
import { EMAIL_ATTACHMENT_ID_PREFIX } from "./google/emailAttachmentIngest.ts";
import { transcriptRowKind } from "./transcriptBrainIndex.ts";

export type BrainSourceKind = "email" | "email_attachment" | "meeting_transcript" | "document";

export interface SourceFileRow {
    kind: string;
    meta: string | null;
}

function parseMeta(raw: string | null): Record<string, unknown> {
    try {
        const v = JSON.parse(raw || "{}");
        return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
    } catch {
        return {};
    }
}

/** The kind of one indexed document, from its id and (for files) its files row. */
export function brainSourceKind(documentId: string, file: SourceFileRow | null): BrainSourceKind {
    if (documentId.startsWith(EMAIL_THREAD_DOC_PREFIX)) return "email";
    if (documentId.startsWith(EMAIL_ATTACHMENT_ID_PREFIX)) return "email_attachment";
    if (file && transcriptRowKind(file, parseMeta(file.meta)) !== null) return "meeting_transcript";
    return "document";
}

/**
 * The search answer with `source_kind` on every hit. Anything that is not a `{ results: [...] }` answer is returned as it
 * came; a hit without a string document_id is left alone. `getFile` is asked once per distinct document.
 */
export function labelSearchSources(body: unknown, getFile: (documentId: string) => SourceFileRow | null): unknown {
    if (!body || typeof body !== "object" || !Array.isArray((body as { results?: unknown }).results)) return body;
    const kinds = new Map<string, BrainSourceKind>();
    const results = (body as { results: unknown[] }).results.map((r) => {
        if (!r || typeof r !== "object") return r;
        const id = (r as { document_id?: unknown }).document_id;
        if (typeof id !== "string") return r;
        let kind = kinds.get(id);
        if (kind === undefined) {
            let file: SourceFileRow | null = null;
            if (!id.startsWith(EMAIL_THREAD_DOC_PREFIX) && !id.startsWith(EMAIL_ATTACHMENT_ID_PREFIX)) {
                try {
                    file = getFile(id);
                } catch {
                    file = null; // a store that cannot answer leaves the hit a document
                }
            }
            kind = brainSourceKind(id, file);
            kinds.set(id, kind);
        }
        return { ...(r as object), source_kind: kind };
    });
    return { ...(body as object), results };
}
